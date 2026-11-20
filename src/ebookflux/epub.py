"""EPUB 2 serialization using the standard library."""

import re
from enum import StrEnum
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from ._images import image_info
from ._labels import Labels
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
CONTAINER = 'urn:oasis:names:tc:opendocument:xmlns:container'
XML = 'http://www.w3.org/XML/1998/namespace'

ET.register_namespace('dc', DC)
ET.register_namespace('opf', OPF)


def _validate_text(value: str, field: str, *, allow_blank: bool = False) -> None:
    if not allow_blank and not value.strip():
        raise ValueError(f'{field} must not be blank')
    if any(
        not (c in '\t\n\r' or '\u0020' <= c <= '\ud7ff' or '\ue000' <= c <= '\ufffd' or ord(c) >= 0x10000)
        for c in value
    ):
        raise ValueError(f'{field} contains characters invalid in XML')


def _validate(book: Book, heading_style: HeadingStyle) -> None:
    """Check required content, title arity, and XML characters."""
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
    title_length = 1 if heading_style in (HeadingStyle.DEFAULT, HeadingStyle.CENTER) else 2
    for index, chapter in enumerate(book.chapters):
        field = f'chapters[{index}]'
        if not isinstance(chapter.title, tuple) or len(chapter.title) != title_length:
            raise ValueError(f'{field}.title must be a tuple of {title_length} strings for {heading_style.value}')
        for line, value in enumerate(chapter.title):
            _validate_text(value, f'{field}.title[{line}]', allow_blank=title_length == 2)
        if not chapter.paragraphs:
            raise ValueError(f'{field} needs at least one paragraph')
        for paragraph_index, paragraph in enumerate(chapter.paragraphs):
            _validate_text(paragraph, f'{field}.paragraphs[{paragraph_index}]')


def _element(
    parent: ET.Element,
    tag: str,
    text: str | None = None,
    **attributes: str,
) -> ET.Element:
    element = ET.SubElement(parent, tag, attributes)
    element.text = text
    return element


def _xml(root: ET.Element) -> bytes:
    # Preserve mixed content: indentation around br would alter paragraph text.
    def format_tree(element: ET.Element, level: int = 0) -> None:
        if not len(element) or element.tag in {'p', 'h1', 'h2', 'title', 'text'}:
            return
        element.text = '\n' + '  ' * (level + 1)
        for child in element:
            format_tree(child, level + 1)
            child.tail = '\n' + '  ' * (level + 1)
        element[-1].tail = '\n' + '  ' * level

    format_tree(root)
    declaration, document = ET.tostring(root, encoding='utf-8', xml_declaration=True).split(b'\n', 1)
    declaration = declaration.replace(b"'", b'"')
    # The XHTML 1.1 DTD does not allow the cover's inline SVG.
    if root.tag == 'html' and root.find('.//svg') is None:
        doctype = b'<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">'
        document = doctype + b'\n' + document
    data = declaration + b'\n' + document
    # HTML parsers require explicit closing tags for empty spans.
    return re.sub(rb'<span(\s[^<>]*?)? />', rb'<span\1></span>', data)


def _page(
    title: tuple[str, ...],
    heading: str,
    paragraphs: list[str],
    language: str,
    *,
    heading_style: HeadingStyle,
) -> bytes:
    root = ET.Element('html', {'xmlns': XHTML, f'{{{XML}}}lang': language})
    head = _element(root, 'head')
    _element(head, 'meta', **{'http-equiv': 'Content-Type', 'content': 'text/html; charset=utf-8'})
    _element(head, 'title', ' '.join(title))
    _element(head, 'link', rel='stylesheet', type='text/css', href='style.css')
    body = _element(root, 'body')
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
    cover = ET.Element('html', {'xmlns': XHTML, f'{{{XML}}}lang': language})
    cover_head = _element(cover, 'head')
    _element(cover_head, 'meta', **{'http-equiv': 'Content-Type', 'content': 'text/html; charset=utf-8'})
    _element(cover_head, 'title', title)
    _element(
        cover_head,
        'style',
        """
      @page { margin: 0; padding: 0; }
      html, body { margin: 0; padding: 0; height: 100%; }
      svg { display: block; }
    """,
        type='text/css',
    )
    svg = _element(
        _element(cover, 'body'),
        'svg',
        xmlns='http://www.w3.org/2000/svg',
        **{'xmlns:xlink': 'http://www.w3.org/1999/xlink'},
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
        **{'xlink:href': name},
    )
    return _xml(cover)


def _write_entry(archive: ZipFile, name: str, data: str | bytes, *, compress_type: int = ZIP_DEFLATED) -> None:
    # ZipInfo defaults to a fixed timestamp, keeping identical builds reproducible.
    entry = ZipInfo(name)
    entry.compress_type = compress_type
    archive.writestr(entry, data)


def _write_cover_image(archive: ZipFile, path: Path) -> tuple[str, str, int, int]:
    with path.open('rb') as source:
        name, media_type, width, height = image_info(source)
        source.seek(0)
        with archive.open(name, 'w') as destination:
            copyfileobj(source, destination)
    return name, media_type, width, height


def _heading_css(heading_style: HeadingStyle) -> str:
    if heading_style == HeadingStyle.DEFAULT:
        return """h2 {
  text-align: left;
}
"""
    if heading_style == HeadingStyle.CENTER:
        return ''
    css = """h2 .chapter-number, h2 .chapter-title {
  display: block;
}
h2.chapter-heading {
  font-size: 1.25em;
  font-weight: normal;
  line-height: 1.2;
  margin: 1.2em 0 1.5em;
  page-break-inside: avoid;
}
.chapter-number {
  font-size: 0.82em;
  font-weight: normal;
  letter-spacing: 0.12em;
  padding-left: 0.12em;
  opacity: 0.65;
}
.chapter-rule {
  display: block;
  width: 6.5em;
  max-width: 60%;
  height: 1px;
  margin: 0.5em auto 0.55em;
  opacity: 0.5;
}
.chapter-title {
  font-size: 1.2em;
  font-weight: bold;
  line-height: 1.25;
  letter-spacing: 0.05em;
  padding-left: 0.05em;
}
"""
    if heading_style == HeadingStyle.FADE_LINE:
        return (
            css
            + """.chapter-rule {
  background: currentColor;
  background: linear-gradient(to right, transparent, currentColor 50%, transparent);
}
"""
        )
    return (
        css
        + """.chapter-rule {
  position: relative;
  height: 0.4em;
}
.chapter-rule:before, .chapter-rule:after {
  content: "";
  position: absolute;
  top: 50%;
  width: 40%;
  border-top: 1px solid;
}
.chapter-rule:before {
  left: 0;
}
.chapter-rule:after {
  right: 0;
}
.chapter-diamond {
  position: absolute;
  top: 50%;
  left: 50%;
  width: 0.30em;
  height: 0.30em;
  margin: -0.15em 0 0 -0.15em;
  border: 1px solid;
  box-sizing: border-box;
  transform: rotate(45deg);
}
"""
    )


def _write_archive(
    book: Book,
    archive: ZipFile,
    *,
    indent: bool,
    cover_page: bool,
    heading_style: HeadingStyle,
) -> None:
    heading_style = HeadingStyle(heading_style)
    _validate(book, heading_style)
    labels = Labels.for_language(book.language)
    package = ET.Element(
        'package',
        {
            'xmlns': OPF,
            'version': '2.0',
            'unique-identifier': 'book-id',
        },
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

    _write_entry(archive, 'mimetype', 'application/epub+zip', compress_type=ZIP_STORED)
    container = ET.Element('container', {'xmlns': CONTAINER, 'version': '1.0'})
    _element(
        _element(container, 'rootfiles'),
        'rootfile',
        **{'full-path': 'content.opf', 'media-type': 'application/oebps-package+xml'},
    )
    _write_entry(archive, 'META-INF/container.xml', _xml(container))

    text_indent = '2em' if indent else '0'
    _write_entry(
        archive,
        'style.css',
        f"""\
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
        + _heading_css(heading_style),
    )
    _element(manifest, 'item', id='style', href='style.css', **{'media-type': 'text/css'})

    if book.cover is not None:
        name, media_type, width, height = _write_cover_image(archive, book.cover)
        _element(manifest, 'item', id='cover', href=name, **{'media-type': media_type})
        _element(metadata, 'meta', name='cover', content='cover')
        if cover_page:
            _write_entry(archive, 'cover.xhtml', _cover_page(labels.cover, book.language, name, width, height))
            _element(manifest, 'item', id='cover-page', href='cover.xhtml', **{'media-type': 'application/xhtml+xml'})
            _element(spine, 'itemref', idref='cover-page', linear='no')
            _element(guide, 'reference', type='cover', title=labels.cover, href='cover.xhtml')

    ncx = ET.Element('ncx', {'xmlns': NCX, 'version': '2005-1', f'{{{XML}}}lang': book.language})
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
    pages: list[tuple[str, tuple[str, ...], list[str], str]] = [('title-page', (book.name,), book.blurb, 'h1')]
    pages.extend(
        (f'chapter-{index:0{width}d}', chapter.title, chapter.paragraphs, 'h2')
        for index, chapter in enumerate(book.chapters, 1)
    )
    for order, (page_id, title, paragraphs, heading) in enumerate(pages, 1):
        name = 'titlepage.xhtml' if page_id == 'title-page' else f'{page_id}.xhtml'
        _write_entry(archive, name, _page(title, heading, paragraphs, book.language, heading_style=heading_style))
        _element(manifest, 'item', id=page_id, href=name, **{'media-type': 'application/xhtml+xml'})
        _element(spine, 'itemref', idref=page_id)
        if page_id == 'title-page':
            _element(guide, 'reference', type='title-page', title=labels.title_page, href=name)
        else:
            if order == 2:
                _element(guide, 'reference', type='text', title=labels.text, href=name)
            point = _element(navigation, 'navPoint', id=page_id, playOrder=str(order - 1))
            _element(_element(point, 'navLabel'), 'text', ' '.join(title))
            _element(point, 'content', src=name)

    _write_entry(archive, 'toc.ncx', _xml(ncx))
    _write_entry(archive, 'content.opf', _xml(package))


def render_epub(
    book: Book,
    *,
    indent: bool = False,
    cover_page: bool = True,
    heading_style: HeadingStyle = HeadingStyle.DEFAULT,
) -> bytes:
    """Return EPUB 2 bytes; indent=True sets a 2em first-line paragraph indent."""
    output = BytesIO()
    with ZipFile(output, 'w', compression=ZIP_DEFLATED) as archive:
        _write_archive(book, archive, indent=indent, cover_page=cover_page, heading_style=heading_style)
    return output.getvalue()


def write_epub(
    book: Book,
    path: str | Path,
    *,
    indent: bool = False,
    cover_page: bool = True,
    heading_style: HeadingStyle = HeadingStyle.DEFAULT,
) -> Path:
    """Write an EPUB atomically and return its path; the parent directory must exist."""
    destination = Path(path)
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(
            dir=destination.parent, prefix=f'.{destination.name}.', suffix='.tmp', delete=False
        ) as file:
            temporary = Path(file.name)
            with ZipFile(file, 'w', compression=ZIP_DEFLATED) as archive:
                _write_archive(book, archive, indent=indent, cover_page=cover_page, heading_style=heading_style)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return destination
