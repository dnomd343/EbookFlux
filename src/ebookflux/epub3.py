"""Independent EPUB 3 serialization using the standard library."""

from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from ._images import image_info
from ._labels import Labels
from .models import Book

XHTML = 'http://www.w3.org/1999/xhtml'
EPUB = 'http://www.idpf.org/2007/ops'
OPF = 'http://www.idpf.org/2007/opf'
DC = 'http://purl.org/dc/elements/1.1/'
CONTAINER = 'urn:oasis:names:tc:opendocument:xmlns:container'


def _validate_text(value: str, field: str) -> None:
    if not value.strip():
        raise ValueError(f'{field} must not be blank')
    if any(
        not (c in '\t\n\r' or '\u0020' <= c <= '\ud7ff' or '\ue000' <= c <= '\ufffd' or ord(c) >= 0x10000)
        for c in value
    ):
        raise ValueError(f'{field} contains characters invalid in XML')


def _validate(book: Book) -> None:
    for field, value in (('name', book.name), ('unique_id', book.unique_id), ('language', book.language)):
        _validate_text(value, field)
    if book.publisher is not None:
        _validate_text(book.publisher, 'publisher')
    for field, values in (
        ('authors', book.authors),
        ('producers', book.producers),
        ('links', book.links),
        ('blurb', book.blurb),
    ):
        for index, value in enumerate(values):
            _validate_text(value, f'{field}[{index}]')
    if not book.chapters:
        raise ValueError('A book needs at least one chapter')
    for index, chapter in enumerate(book.chapters):
        field = f'chapters[{index}]'
        if not isinstance(chapter.title, tuple) or len(chapter.title) != 1:
            raise ValueError(f'{field}.title must be a tuple of one string')
        _validate_text(chapter.title[0], f'{field}.title[0]')
        if not chapter.paragraphs:
            raise ValueError(f'{field} needs at least one paragraph')
        for paragraph_index, paragraph in enumerate(chapter.paragraphs):
            _validate_text(paragraph, f'{field}.paragraphs[{paragraph_index}]')


def _modified(value: datetime | None) -> str:
    value = value if value is not None else datetime.now(UTC)
    if value.utcoffset() is None:
        raise ValueError('modified must include a timezone')
    return value.astimezone(UTC).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _element(parent: ET.Element, tag: str, text: str | None = None, **attributes: str) -> ET.Element:
    element = ET.SubElement(parent, tag, attributes)
    element.text = text
    return element


def _xml(root: ET.Element) -> bytes:
    def format_tree(element: ET.Element, level: int = 0) -> None:
        # Preserve literal text and br tails inside paragraphs.
        if not len(element) or element.tag == 'p':
            return
        element.text = '\n' + '  ' * (level + 1)
        for child in element:
            format_tree(child, level + 1)
            child.tail = '\n' + '  ' * (level + 1)
        element[-1].tail = '\n' + '  ' * level

    format_tree(root)
    declaration, document = ET.tostring(root, encoding='utf-8', xml_declaration=True).split(b'\n', 1)
    declaration = declaration.replace(b"'", b'"')
    if root.tag == 'html':
        document = b'<!DOCTYPE html>\n' + document
    return declaration + b'\n' + document


def _document(title: str, language: str, *, style: str | None = None) -> tuple[ET.Element, ET.Element]:
    root = ET.Element('html', {'xmlns': XHTML, 'xmlns:epub': EPUB, 'xml:lang': language, 'lang': language})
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
    body.set('epub:type', 'frontmatter titlepage' if title_page else 'bodymatter chapter')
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
    body.set('epub:type', 'cover')
    svg = _element(
        body,
        'svg',
        xmlns='http://www.w3.org/2000/svg',
        **{'xmlns:xlink': 'http://www.w3.org/1999/xlink'},
        width='100%',
        height='100%',
        viewBox=f'0 0 {width} {height}',
        role='img',
        **{'aria-labelledby': 'cover-title'},
    )
    _element(svg, 'title', title, id='cover-title')
    _element(svg, 'image', width=str(width), height=str(height), **{'xlink:href': name})
    return _xml(root)


def _navigation(book: Book, labels: Labels, width: int, *, cover_page: bool) -> bytes:
    root, body = _document(labels.toc, book.language)
    toc = _element(body, 'nav', **{'epub:type': 'toc', 'role': 'doc-toc'})
    entries = _element(toc, 'ol')
    for index, chapter in enumerate(book.chapters, 1):
        _element(_element(entries, 'li'), 'a', chapter.title[0], href=f'chapter-{index:0{width}d}.xhtml')
    landmarks = _element(body, 'nav', **{'epub:type': 'landmarks'}, hidden='hidden')
    entries = _element(landmarks, 'ol')
    targets = [
        ('titlepage', labels.title_page, 'titlepage.xhtml'),
        ('bodymatter', labels.text, f'chapter-{1:0{width}d}.xhtml'),
    ]
    if book.cover is not None and cover_page:
        targets.insert(0, ('cover', labels.cover, 'cover.xhtml'))
    for kind, title, href in targets:
        _element(_element(entries, 'li'), 'a', title, href=href, **{'epub:type': kind})
    return _xml(root)


def _stylesheet(indent: bool) -> str:
    text_indent = '2em' if indent else '0'
    return f"""\
@page {{
  margin-top: 5pt;
  margin-bottom: 5pt;
}}
body {{
  font-size: 1em;
  margin: 0 5pt;
  padding: 0;
}}
h1, h2 {{
  font-weight: bold;
  line-height: 1.2;
  text-align: center;
  text-indent: 0;
  page-break-after: avoid;
}}
h1 {{
  font-size: 2em;
  margin: 1em 0;
}}
h2 {{
  font-size: 1.5em;
  margin: 0.8em 0;
}}
p {{
  line-height: 1.5;
  text-indent: {text_indent};
  margin: 0 0 0.5em;
  padding: 0;
}}
"""


def _write_entry(archive: ZipFile, name: str, data: str | bytes, *, compress_type: int = ZIP_DEFLATED) -> None:
    entry = ZipInfo(name)
    entry.compress_type = compress_type
    archive.writestr(entry, data)


def _write_archive(
    book: Book,
    archive: ZipFile,
    *,
    indent: bool,
    cover_page: bool,
    modified: datetime | None,
) -> None:
    _validate(book)
    timestamp = _modified(modified)
    labels = Labels.for_language(book.language)
    width = len(str(len(book.chapters)))
    package = ET.Element('package', {'xmlns': OPF, 'version': '3.0', 'unique-identifier': 'book-id'})
    metadata = _element(package, 'metadata', **{'xmlns:dc': DC})
    _element(metadata, 'dc:identifier', book.unique_id, id='book-id')
    _element(metadata, 'dc:title', book.name)
    _element(metadata, 'dc:language', book.language)
    _element(metadata, 'meta', timestamp, property='dcterms:modified', scheme='dcterms:W3CDTF')
    for tag, prefix, role, names in (
        ('dc:creator', 'author', 'aut', book.authors),
        ('dc:contributor', 'producer', 'bkp', book.producers),
    ):
        for index, name in enumerate(names, 1):
            identifier = prefix if len(names) == 1 else f'{prefix}-{index}'
            _element(metadata, tag, name, id=identifier)
            _element(metadata, 'meta', role, refines=f'#{identifier}', property='role', scheme='marc:relators')
    if book.publisher is not None:
        _element(metadata, 'dc:publisher', book.publisher)
    for link in book.links:
        _element(metadata, 'dc:relation', link)
    if book.blurb:
        _element(metadata, 'dc:description', '\n'.join(book.blurb))
    manifest = _element(package, 'manifest')
    _element(manifest, 'item', id='nav', href='nav.xhtml', **{'media-type': 'application/xhtml+xml'}, properties='nav')
    _element(manifest, 'item', id='style', href='style.css', **{'media-type': 'text/css'})
    spine = _element(package, 'spine')

    def write_page(identifier: str, name: str, data: bytes, *, cover: bool = False) -> None:
        _write_entry(archive, name, data)
        attributes = {'properties': 'svg'} if cover else {}
        _element(manifest, 'item', id=identifier, href=name, **{'media-type': 'application/xhtml+xml'}, **attributes)
        reference = _element(spine, 'itemref', idref=identifier)
        if cover:
            reference.set('linear', 'no')

    _write_entry(archive, 'mimetype', 'application/epub+zip', compress_type=ZIP_STORED)
    container = ET.Element('container', {'xmlns': CONTAINER, 'version': '1.0'})
    _element(
        _element(container, 'rootfiles'),
        'rootfile',
        **{'full-path': 'content.opf', 'media-type': 'application/oebps-package+xml'},
    )
    _write_entry(archive, 'META-INF/container.xml', _xml(container))
    _write_entry(archive, 'style.css', _stylesheet(indent))
    if book.cover is not None:
        with book.cover.open('rb') as source:
            name, media_type, image_width, image_height = image_info(source)
            source.seek(0)
            entry = ZipInfo(name)
            entry.compress_type = ZIP_DEFLATED
            with archive.open(entry, 'w') as destination:
                copyfileobj(source, destination)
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
    _write_entry(archive, 'nav.xhtml', _navigation(book, labels, width, cover_page=cover_page))
    _write_entry(archive, 'content.opf', _xml(package))


def render_epub3(
    book: Book,
    *,
    indent: bool = False,
    cover_page: bool = True,
    modified: datetime | None = None,
) -> bytes:
    """Return EPUB 3 bytes; a fixed timezone-aware modified value makes builds reproducible."""
    output = BytesIO()
    with ZipFile(output, 'w', compression=ZIP_DEFLATED) as archive:
        _write_archive(book, archive, indent=indent, cover_page=cover_page, modified=modified)
    return output.getvalue()


def write_epub3(
    book: Book,
    path: str | Path,
    *,
    indent: bool = False,
    cover_page: bool = True,
    modified: datetime | None = None,
) -> Path:
    """Write an EPUB 3 atomically; the parent directory must exist."""
    destination = Path(path)
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(
            dir=destination.parent,
            prefix=f'.{destination.name}.',
            suffix='.tmp',
            delete=False,
        ) as file:
            temporary = Path(file.name)
            with ZipFile(file, 'w', compression=ZIP_DEFLATED) as archive:
                _write_archive(book, archive, indent=indent, cover_page=cover_page, modified=modified)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return destination
