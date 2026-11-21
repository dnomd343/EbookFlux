"""Independent EPUB 3 serialization using lxml."""

from datetime import UTC, datetime

from lxml import etree as ET

from ._epub import read_cover, stylesheet, validate_metadata, validate_text
from ._labels import Labels
from ._output import ByteWriter
from ._zip import ZipWriter
from .models import Book

XHTML = 'http://www.w3.org/1999/xhtml'
EPUB = 'http://www.idpf.org/2007/ops'
OPF = 'http://www.idpf.org/2007/opf'
DC = 'http://purl.org/dc/elements/1.1/'
CONTAINER = 'urn:oasis:names:tc:opendocument:xmlns:container'
SVG = 'http://www.w3.org/2000/svg'
XLINK = 'http://www.w3.org/1999/xlink'
XML = 'http://www.w3.org/XML/1998/namespace'


def _validate(book: Book) -> None:
    validate_metadata(book)
    for index, chapter in enumerate(book.chapters):
        field = f'chapters[{index}]'
        if not isinstance(chapter.title, tuple) or len(chapter.title) != 1:
            raise ValueError(f'{field}.title must be a tuple of one string')
        validate_text(chapter.title[0], f'{field}.title[0]')
        if not chapter.paragraphs:
            raise ValueError(f'{field} needs at least one paragraph')
        for paragraph_index, paragraph in enumerate(chapter.paragraphs):
            validate_text(paragraph, f'{field}.paragraphs[{paragraph_index}]')


def _modified(value: datetime | None) -> str:
    value = value if value is not None else datetime.now(UTC)
    if value.utcoffset() is None:
        raise ValueError('modified must include a timezone')
    return value.astimezone(UTC).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _element(parent: ET._Element, tag: str, text: str | None = None, **attributes: str) -> ET._Element:
    namespace = ET.QName(parent).namespace
    if namespace and not tag.startswith('{'):
        tag = f'{{{namespace}}}{tag}'
    element = ET.SubElement(parent, tag, attributes)
    element.text = text
    return element


def _xml(root: ET._Element) -> bytes:
    doctype = '<!DOCTYPE html>' if root.tag == f'{{{XHTML}}}html' else None
    data = ET.tostring(root, encoding='utf-8', xml_declaration=True, pretty_print=True, doctype=doctype)
    declaration, document = data.split(b'\n', 1)
    return declaration.replace(b"'", b'"') + b'\n' + document


def _document(title: str, language: str, *, style: str | None = None) -> tuple[ET._Element, ET._Element]:
    root = ET.Element(
        f'{{{XHTML}}}html', {f'{{{XML}}}lang': language, 'lang': language}, nsmap={None: XHTML, 'epub': EPUB}
    )
    head = _element(root, 'head')
    _element(head, 'meta', **{'http-equiv': 'Content-Type', 'content': 'text/html; charset=utf-8'})
    _element(head, 'title', title)
    if style is None:
        _element(head, 'link', rel='stylesheet', type='text/css', href='style.css')
    else:
        _element(head, 'style', style, type='text/css')
    return root, _element(root, 'body')


def _page(title: str, paragraphs: list[str], language: str, *, title_page: bool) -> bytes:
    root, body = _document(title, language)
    body.set(f'{{{EPUB}}}type', 'frontmatter titlepage' if title_page else 'bodymatter chapter')
    _element(body, 'h1' if title_page else 'h2', title)
    for text in paragraphs:
        lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
        paragraph = _element(body, 'p', lines[0])
        for line in lines[1:]:
            _element(paragraph, 'br').tail = line
    return _xml(root)


def _cover_page(title: str, language: str, name: str, width: int, height: int) -> bytes:
    root, body = _document(
        title,
        language,
        style="""
      @page { margin: 0; padding: 0; }
      html, body { margin: 0; padding: 0; height: 100%; }
      svg { display: block; }
    """,
    )
    body.set(f'{{{EPUB}}}type', 'cover')
    svg = ET.SubElement(
        body,
        f'{{{SVG}}}svg',
        {
            'width': '100%',
            'height': '100%',
            'viewBox': f'0 0 {width} {height}',
            'role': 'img',
            'aria-labelledby': 'cover-title',
        },
        nsmap={None: SVG, 'xlink': XLINK},
    )
    _element(svg, 'title', title, id='cover-title')
    _element(svg, 'image', width=str(width), height=str(height), **{f'{{{XLINK}}}href': name})
    return _xml(root)


def _navigation(book: Book, labels: Labels, width: int, *, cover_page: bool) -> bytes:
    root, body = _document(labels.toc, book.language)
    toc = _element(body, 'nav', **{f'{{{EPUB}}}type': 'toc', 'role': 'doc-toc'})
    entries = _element(toc, 'ol')
    for index, chapter in enumerate(book.chapters, 1):
        _element(_element(entries, 'li'), 'a', chapter.title[0], href=f'chapter-{index:0{width}d}.xhtml')
    landmarks = _element(body, 'nav', **{f'{{{EPUB}}}type': 'landmarks'}, hidden='hidden')
    entries = _element(landmarks, 'ol')
    targets = [
        ('titlepage', labels.title_page, 'titlepage.xhtml'),
        ('bodymatter', labels.text, f'chapter-{1:0{width}d}.xhtml'),
    ]
    if book.cover is not None and cover_page:
        targets.insert(0, ('cover', labels.cover, 'cover.xhtml'))
    for kind, title, href in targets:
        _element(_element(entries, 'li'), 'a', title, href=href, **{f'{{{EPUB}}}type': kind})
    return _xml(root)


def _write_archive(
    book: Book,
    archive: ZipWriter,
    *,
    indent: bool,
    cover_page: bool,
    modified: datetime | None,
) -> None:
    _validate(book)
    timestamp = _modified(modified)
    labels = Labels.for_language(book.language)
    width = len(str(len(book.chapters)))
    package = ET.Element(f'{{{OPF}}}package', {'version': '3.0', 'unique-identifier': 'book-id'}, nsmap={None: OPF})
    metadata = ET.SubElement(package, f'{{{OPF}}}metadata', nsmap={'dc': DC})
    _element(metadata, f'{{{DC}}}identifier', book.unique_id, id='book-id')
    _element(metadata, f'{{{DC}}}title', book.name)
    _element(metadata, f'{{{DC}}}language', book.language)
    _element(metadata, 'meta', timestamp, property='dcterms:modified', scheme='dcterms:W3CDTF')
    for tag, prefix, role, names in (
        (f'{{{DC}}}creator', 'author', 'aut', book.authors),
        (f'{{{DC}}}contributor', 'producer', 'bkp', book.producers),
    ):
        for index, name in enumerate(names, 1):
            identifier = prefix if len(names) == 1 else f'{prefix}-{index}'
            _element(metadata, tag, name, id=identifier)
            _element(metadata, 'meta', role, refines=f'#{identifier}', property='role', scheme='marc:relators')
    if book.publisher is not None:
        _element(metadata, f'{{{DC}}}publisher', book.publisher)
    for link in book.links:
        _element(metadata, f'{{{DC}}}relation', link)
    if book.blurb:
        _element(metadata, f'{{{DC}}}description', '\n'.join(book.blurb))
    manifest = _element(package, 'manifest')
    _element(manifest, 'item', id='nav', href='nav.xhtml', **{'media-type': 'application/xhtml+xml'}, properties='nav')
    _element(manifest, 'item', id='style', href='style.css', **{'media-type': 'text/css'})
    spine = _element(package, 'spine')

    def write_page(identifier: str, name: str, data: bytes, *, cover: bool = False) -> None:
        archive.write(name, data)
        attributes = {'properties': 'svg'} if cover else {}
        _element(manifest, 'item', id=identifier, href=name, **{'media-type': 'application/xhtml+xml'}, **attributes)
        reference = _element(spine, 'itemref', idref=identifier)
        if cover:
            reference.set('linear', 'no')

    archive.write('mimetype', b'application/epub+zip', compress=False)
    container = ET.Element(f'{{{CONTAINER}}}container', version='1.0', nsmap={None: CONTAINER})
    _element(
        _element(container, 'rootfiles'),
        'rootfile',
        **{'full-path': 'content.opf', 'media-type': 'application/oebps-package+xml'},
    )
    archive.write('META-INF/container.xml', _xml(container))
    archive.write('style.css', stylesheet(indent).encode('utf-8'))
    if book.cover is not None:
        name, media_type, image_width, image_height, data = read_cover(book.cover)
        archive.write(name, data)
        _element(manifest, 'item', id='cover', href=name, **{'media-type': media_type}, properties='cover-image')
        if cover_page:
            write_page(
                'cover-page',
                'cover.xhtml',
                _cover_page(labels.cover, book.language, name, image_width, image_height),
                cover=True,
            )
    write_page('title-page', 'titlepage.xhtml', _page(book.name, book.blurb, book.language, title_page=True))
    for index, chapter in enumerate(book.chapters, 1):
        identifier = f'chapter-{index:0{width}d}'
        write_page(
            identifier,
            f'{identifier}.xhtml',
            _page(chapter.title[0], chapter.paragraphs, book.language, title_page=False),
        )
    archive.write('nav.xhtml', _navigation(book, labels, width, cover_page=cover_page))
    archive.write('content.opf', _xml(package))


def write_epub3(
    book: Book,
    output: ByteWriter,
    *,
    indent: bool = False,
    cover_page: bool = True,
    modified: datetime | None = None,
) -> None:
    """Build EPUB3 in memory and write it without closing or flushing output."""
    archive = ZipWriter(output)
    _write_archive(book, archive, indent=indent, cover_page=cover_page, modified=modified)
    archive.finish()
