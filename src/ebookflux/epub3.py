"""Independent EPUB 3 serialization using lxml."""

from datetime import UTC, datetime

import lxml.etree as ET

from ._container import EpubContainer
from ._epub import EpubCompression, chapter_id, read_cover
from ._labels import Labels
from ._output import ByteWriter
from ._styles import COVER_CSS, compact_css, stylesheet
from .epub import HeadingStyle, _heading_css, _validate
from .models import Book

XHTML = 'http://www.w3.org/1999/xhtml'
EPUB = 'http://www.idpf.org/2007/ops'
OPF = 'http://www.idpf.org/2007/opf'
DC = 'http://purl.org/dc/elements/1.1/'
SVG = 'http://www.w3.org/2000/svg'
XLINK = 'http://www.w3.org/1999/xlink'
XML = 'http://www.w3.org/XML/1998/namespace'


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


def _document(
    title: str, language: str, *, style: str | None = None, stylesheet: bool = True
) -> tuple[ET._Element, ET._Element]:
    root = ET.Element(
        f'{{{XHTML}}}html', {f'{{{XML}}}lang': language, 'lang': language}, nsmap={None: XHTML, 'epub': EPUB}
    )
    head = _element(root, 'head')
    _element(head, 'title', title)
    if style is not None:
        _element(head, 'style', style)
    elif stylesheet:
        _element(head, 'link', rel='stylesheet', href='style.css')
    return root, _element(root, 'body')


def _page(
    title: tuple[str, ...], paragraphs: list[str], language: str, *, title_page: bool, heading_style: HeadingStyle
) -> ET._Element:
    root, body = _document(' '.join(title), language)
    body.set(f'{{{EPUB}}}type', 'frontmatter titlepage' if title_page else 'bodymatter chapter')
    heading = _element(body, 'h1' if title_page else 'h2')
    if not title_page and heading_style in (HeadingStyle.FADE_LINE, HeadingStyle.DIAMOND_LINE):
        heading.set('class', 'chapter-heading')
        _element(heading, 'span', title[0], **{'class': 'chapter-number'}).tail = ' '
        rule = _element(heading, 'span', '', **{'class': 'chapter-rule'})
        if heading_style == HeadingStyle.DIAMOND_LINE:
            _element(rule, 'span', '', **{'class': 'chapter-diamond'})
        _element(heading, 'span', title[1], **{'class': 'chapter-title'})
    else:
        heading.text = title[0]
    for text in paragraphs:
        lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
        paragraph = _element(body, 'p', lines[0])
        for line in lines[1:]:
            _element(paragraph, 'br').tail = line
    return root


def _cover_page(title: str, language: str, name: str, width: int, height: int, *, compact: bool = False) -> ET._Element:
    root, body = _document(title, language, style=compact_css(COVER_CSS, compact=compact))
    body.set(f'{{{EPUB}}}type', 'cover')
    svg = ET.SubElement(
        body,
        f'{{{SVG}}}svg',
        {
            'width': '100%',
            'height': '100%',
            'viewBox': f'0 0 {width} {height}',
        },
        nsmap={None: SVG, 'xlink': XLINK},
    )
    _element(svg, 'image', width=str(width), height=str(height), **{f'{{{XLINK}}}href': name})
    return root


def _navigation(book: Book, labels: Labels, width: int, *, cover_page: bool, compact: bool) -> ET._Element:
    root, body = _document(labels.toc, book.language, stylesheet=False)
    toc = _element(body, 'nav', **{f'{{{EPUB}}}type': 'toc', 'role': 'doc-toc'})
    entries = _element(toc, 'ol')
    for index, chapter in enumerate(book.chapters, 1):
        _element(
            _element(entries, 'li'),
            'a',
            ' '.join(chapter.title),
            href=f'{chapter_id(index, width, compact=compact)}.xhtml',
        )
    landmarks = _element(body, 'nav', **{f'{{{EPUB}}}type': 'landmarks'}, hidden='')
    entries = _element(landmarks, 'ol')
    targets = [
        ('titlepage', labels.title_page, 'titlepage.xhtml'),
        ('bodymatter', labels.text, f'{chapter_id(1, width, compact=compact)}.xhtml'),
    ]
    if book.cover is not None and cover_page:
        targets.insert(0, ('cover', labels.cover, 'cover.xhtml'))
    for kind, title, href in targets:
        _element(_element(entries, 'li'), 'a', title, href=href, **{f'{{{EPUB}}}type': kind})
    return root


def _write_archive(
    book: Book,
    archive: EpubContainer,
    *,
    compression: EpubCompression,
    indent: bool,
    compact: bool,
    cover_page: bool,
    modified: datetime | None,
    heading_style: HeadingStyle,
) -> None:
    heading_style = HeadingStyle(heading_style)
    _validate(book, heading_style)
    timestamp = _modified(modified)
    labels = Labels.for_language(book.language)
    width = len(str(len(book.chapters)))
    package = ET.Element(
        f'{{{OPF}}}package', {'version': '3.0', 'unique-identifier': 'book-id'}, nsmap={None: OPF, 'dc': DC}
    )
    metadata = _element(package, 'metadata')
    _element(metadata, f'{{{DC}}}identifier', book.unique_id, id='book-id')
    _element(metadata, f'{{{DC}}}title', book.name)
    _element(metadata, f'{{{DC}}}language', book.language)
    _element(metadata, 'meta', timestamp, property='dcterms:modified')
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

    def write_page(identifier: str, name: str, root: ET._Element, *, cover: bool = False) -> None:
        archive.write_xml(name, root)
        attributes = {'properties': 'svg'} if cover else {}
        _element(manifest, 'item', id=identifier, href=name, **{'media-type': 'application/xhtml+xml'}, **attributes)
        reference = _element(spine, 'itemref', idref=identifier)
        if cover:
            reference.set('linear', 'no')

    archive.write('style.css', stylesheet(indent, _heading_css(heading_style), compact=compact).encode('utf-8'))
    if book.cover is not None:
        name, media_type, image_width, image_height, data = read_cover(book.cover)
        archive.write(name, data, compress=compression != EpubCompression.STANDARD)
        _element(manifest, 'item', id='cover', href=name, **{'media-type': media_type}, properties='cover-image')
        if cover_page:
            write_page(
                'cover-page',
                'cover.xhtml',
                _cover_page(labels.cover, book.language, name, image_width, image_height, compact=compact),
                cover=True,
            )
    write_page(
        'title-page',
        'titlepage.xhtml',
        _page((book.name,), book.blurb, book.language, title_page=True, heading_style=heading_style),
    )
    for index, chapter in enumerate(book.chapters, 1):
        identifier = chapter_id(index, width, compact=compact)
        write_page(
            identifier,
            f'{identifier}.xhtml',
            _page(chapter.title, chapter.paragraphs, book.language, title_page=False, heading_style=heading_style),
        )
    archive.write_xml('nav.xhtml', _navigation(book, labels, width, cover_page=cover_page, compact=compact))
    archive.write_xml('content.opf', package)


def write_epub3(
    book: Book,
    output: ByteWriter,
    *,
    compression: EpubCompression = EpubCompression.STANDARD,
    indent: bool = False,
    compact: bool = False,
    cover_page: bool = True,
    modified: datetime | None = None,
    heading_style: HeadingStyle = HeadingStyle.DEFAULT,
) -> None:
    """Write EPUB3 records incrementally without closing or flushing output."""
    with EpubContainer(output, compression=compression, compact=compact) as archive:
        _write_archive(
            book,
            archive,
            compression=compression,
            indent=indent,
            compact=compact,
            cover_page=cover_page,
            modified=modified,
            heading_style=heading_style,
        )
