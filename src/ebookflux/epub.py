"""EPUB 2 serialization using lxml."""

from enum import StrEnum
from importlib.metadata import version

from lxml import etree as ET

from ._container import Compression, EpubContainer
from ._epub import read_cover, validate_metadata, validate_text
from ._labels import Labels
from ._output import ByteWriter
from ._styles import COVER_CSS, DECORATED_HEADING_CSS, DIAMOND_LINE_CSS, FADE_LINE_CSS, LEFT_HEADING_CSS, stylesheet
from .models import Book


class HeadingStyle(StrEnum):
    """Chapter heading presentation."""

    DEFAULT = 'default'
    CENTER = 'center'
    FADE_LINE = 'fade-line'
    DIAMOND_LINE = 'diamond-line'


XHTML = 'http://www.w3.org/1999/xhtml'
OPF = 'http://www.idpf.org/2007/opf'
DC = 'http://purl.org/dc/elements/1.1/'
NCX = 'http://www.daisy.org/z3986/2005/ncx/'
SVG = 'http://www.w3.org/2000/svg'
XLINK = 'http://www.w3.org/1999/xlink'
XML = 'http://www.w3.org/XML/1998/namespace'


def _validate(book: Book, heading_style: HeadingStyle) -> None:
    """Check required content, title arity, and XML characters."""
    validate_metadata(book)
    title_length = 1 if heading_style in (HeadingStyle.DEFAULT, HeadingStyle.CENTER) else 2
    for index, chapter in enumerate(book.chapters):
        field = f'chapters[{index}]'
        if not isinstance(chapter.title, tuple) or len(chapter.title) != title_length:
            raise ValueError(f'{field}.title must be a tuple of {title_length} strings for {heading_style.value}')
        for line, value in enumerate(chapter.title):
            validate_text(value, f'{field}.title[{line}]', allow_blank=title_length == 2)
        if not chapter.paragraphs:
            raise ValueError(f'{field} needs at least one paragraph')
        for paragraph_index, paragraph in enumerate(chapter.paragraphs):
            validate_text(paragraph, f'{field}.paragraphs[{paragraph_index}]')


def _element(
    parent: ET._Element,
    tag: str,
    text: str | None = None,
    **attributes: str,
) -> ET._Element:
    namespace = ET.QName(parent).namespace
    if namespace and not tag.startswith('{'):
        tag = f'{{{namespace}}}{tag}'
    element = ET.SubElement(parent, tag, attributes)
    # An empty text node keeps decorative spans explicitly closed.
    element.text = '' if tag == f'{{{XHTML}}}span' and text is None else text
    return element


def _xml(root: ET._Element) -> bytes:
    doctype = None
    if root.tag == f'{{{XHTML}}}html' and root.find(f'.//{{{SVG}}}svg') is None:
        doctype = '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">'
    data = ET.tostring(root, encoding='utf-8', xml_declaration=True, pretty_print=True, doctype=doctype)
    declaration, document = data.split(b'\n', 1)
    return declaration.replace(b"'", b'"') + b'\n' + document


def _document(title: str, language: str, *, style: str | None = None) -> tuple[ET._Element, ET._Element]:
    root = ET.Element(f'{{{XHTML}}}html', {f'{{{XML}}}lang': language}, nsmap={None: XHTML})
    head = _element(root, 'head')
    _element(head, 'meta', **{'http-equiv': 'Content-Type', 'content': 'text/html; charset=utf-8'})
    _element(head, 'title', title)
    if style is None:
        _element(head, 'link', rel='stylesheet', type='text/css', href='style.css')
    else:
        _element(head, 'style', style, type='text/css')
    return root, _element(root, 'body')


def _page(
    title: tuple[str, ...],
    heading: str,
    paragraphs: list[str],
    language: str,
    *,
    heading_style: HeadingStyle,
) -> bytes:
    root, body = _document(' '.join(title), language)
    element = _element(body, heading)
    if heading == 'h2' and heading_style in (HeadingStyle.FADE_LINE, HeadingStyle.DIAMOND_LINE):
        element.set('class', 'chapter-heading')
        _element(element, 'span', title[0], **{'class': 'chapter-number'}).tail = ' '
        rule = _element(element, 'span', **{'class': 'chapter-rule'})
        if heading_style == HeadingStyle.DIAMOND_LINE:
            _element(rule, 'span', **{'class': 'chapter-diamond'})
        _element(element, 'span', title[1], **{'class': 'chapter-title'})
    else:
        element.text = title[0]
    for text in paragraphs:
        lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
        paragraph = _element(body, 'p', lines[0])
        for line in lines[1:]:
            _element(paragraph, 'br').tail = line
    return _xml(root)


def _cover_page(title: str, language: str, name: str, width: int, height: int) -> bytes:
    root, body = _document(title, language, style=COVER_CSS)
    svg = ET.SubElement(
        body,
        f'{{{SVG}}}svg',
        nsmap={None: SVG, 'xlink': XLINK},
        version='1.1',
        width='100%',
        height='100%',
        viewBox=f'0 0 {width} {height}',
    )
    _element(
        svg,
        'image',
        width=str(width),
        height=str(height),
        **{f'{{{XLINK}}}href': name},
    )
    return _xml(root)


def _heading_css(heading_style: HeadingStyle) -> str:
    if heading_style == HeadingStyle.DEFAULT:
        return LEFT_HEADING_CSS
    if heading_style == HeadingStyle.CENTER:
        return ''
    decoration = FADE_LINE_CSS if heading_style == HeadingStyle.FADE_LINE else DIAMOND_LINE_CSS
    return DECORATED_HEADING_CSS + decoration


def _write_archive(
    book: Book,
    archive: EpubContainer,
    *,
    indent: bool,
    cover_page: bool,
    heading_style: HeadingStyle,
) -> None:
    heading_style = HeadingStyle(heading_style)
    _validate(book, heading_style)
    labels = Labels.for_language(book.language)
    package = ET.Element(
        f'{{{OPF}}}package',
        {
            'version': '2.0',
            'unique-identifier': 'book-id',
        },
        nsmap={None: OPF, 'dc': DC, 'opf': OPF},
    )
    metadata = _element(package, 'metadata')
    _element(metadata, f'{{{DC}}}identifier', book.unique_id, id='book-id')
    _element(metadata, f'{{{DC}}}title', book.name)
    _element(metadata, f'{{{DC}}}language', book.language)
    for author in book.authors:
        _element(metadata, f'{{{DC}}}creator', author, **{f'{{{OPF}}}role': 'aut'})
    for producer in book.producers:
        _element(metadata, f'{{{DC}}}contributor', producer, **{f'{{{OPF}}}role': 'bkp'})
    if book.publisher is not None:
        _element(metadata, f'{{{DC}}}publisher', book.publisher)
    for link in book.links:
        _element(metadata, f'{{{DC}}}relation', link)
    if book.blurb:
        _element(metadata, f'{{{DC}}}description', '\n'.join(book.blurb))
    manifest = _element(package, 'manifest')
    _element(manifest, 'item', id='ncx', href='toc.ncx', **{'media-type': 'application/x-dtbncx+xml'})
    spine = _element(package, 'spine', toc='ncx')
    guide = _element(package, 'guide')

    archive.write('style.css', stylesheet(indent, _heading_css(heading_style)).encode('utf-8'))
    _element(manifest, 'item', id='style', href='style.css', **{'media-type': 'text/css'})

    if book.cover is not None:
        name, media_type, width, height, data = read_cover(book.cover)
        archive.write(name, data)
        _element(manifest, 'item', id='cover', href=name, **{'media-type': media_type})
        _element(metadata, 'meta', name='cover', content='cover')
        if cover_page:
            archive.write('cover.xhtml', _cover_page(labels.cover, book.language, name, width, height))
            _element(manifest, 'item', id='cover-page', href='cover.xhtml', **{'media-type': 'application/xhtml+xml'})
            _element(spine, 'itemref', idref='cover-page', linear='no')
            _element(guide, 'reference', type='cover', title=labels.cover, href='cover.xhtml')

    ncx = ET.Element(f'{{{NCX}}}ncx', {'version': '2005-1', f'{{{XML}}}lang': book.language}, nsmap={None: NCX})
    head = _element(ncx, 'head')
    for name, content in (
        ('dtb:uid', book.unique_id),
        ('dtb:generator', f'EbookFlux {version("ebookflux")}'),
        ('dtb:depth', '1'),
        ('dtb:totalPageCount', '0'),
        ('dtb:maxPageNumber', '0'),
    ):
        _element(head, 'meta', name=name, content=content)
    _element(_element(ncx, 'docTitle'), 'text', book.name)
    navigation = _element(ncx, 'navMap')

    width = len(str(len(book.chapters)))

    def write_page(page_id: str, name: str, title: tuple[str, ...], paragraphs: list[str], heading: str) -> None:
        archive.write(name, _page(title, heading, paragraphs, book.language, heading_style=heading_style))
        _element(manifest, 'item', id=page_id, href=name, **{'media-type': 'application/xhtml+xml'})
        _element(spine, 'itemref', idref=page_id)

    write_page('title-page', 'titlepage.xhtml', (book.name,), book.blurb, 'h1')
    _element(guide, 'reference', type='title-page', title=labels.title_page, href='titlepage.xhtml')
    for order, chapter in enumerate(book.chapters, 1):
        page_id = f'chapter-{order:0{width}d}'
        name = f'{page_id}.xhtml'
        write_page(page_id, name, chapter.title, chapter.paragraphs, 'h2')
        if order == 1:
            _element(guide, 'reference', type='text', title=labels.text, href=name)
        point = _element(navigation, 'navPoint', id=page_id, playOrder=str(order))
        _element(_element(point, 'navLabel'), 'text', ' '.join(chapter.title))
        _element(point, 'content', src=name)

    archive.write_xml('toc.ncx', ncx)
    archive.write_xml('content.opf', package)


def write_epub(
    book: Book,
    output: ByteWriter,
    *,
    indent: bool = False,
    cover_page: bool = True,
    heading_style: HeadingStyle = HeadingStyle.DEFAULT,
) -> None:
    """Build EPUB in memory and write it without closing or flushing output."""
    archive = EpubContainer(output, compression=Compression.STANDARD)
    _write_archive(book, archive, indent=indent, cover_page=cover_page, heading_style=heading_style)
    archive.finish()
