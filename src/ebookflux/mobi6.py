"""KF7 (MOBI version 6) serialization with flat INDX chapter navigation."""

from hashlib import sha256
from html import escape
from locale import windows_locale
from struct import pack, pack_into

from ._epub import read_cover, validate_metadata, validate_text
from ._heading_image import diamond_line_gif, fade_line_gif
from ._mobi_index import IndexEntry, build_index, trailing_index
from ._output import ByteWriter, write_all
from ._palmdoc import py_compress_doc
from .epub import HeadingStyle
from .models import Book

_RECORD_SIZE = 4096
_NULL = 0xFFFFFFFF


def _validate_book(book: Book) -> None:
    validate_metadata(book)
    for index, chapter in enumerate(book.chapters):
        field = f'chapters[{index}]'
        if not isinstance(chapter.title, tuple) or not chapter.title:
            raise ValueError(f'{field}.title must be a nonempty tuple of strings')
        for line, text in enumerate(chapter.title):
            validate_text(text, f'{field}.title[{line}]')
        if not chapter.paragraphs:
            raise ValueError(f'{field} needs at least one paragraph')
        for number, text in enumerate(chapter.paragraphs):
            validate_text(text, f'{field}.paragraphs[{number}]')


def _html(
    book: Book, *, indent: bool, cover_page: bool, heading_style: HeadingStyle = HeadingStyle.DEFAULT
) -> tuple[bytes, list[IndexEntry]]:
    _validate_book(book)
    heading_style = HeadingStyle(heading_style)
    decorated = heading_style in (HeadingStyle.FADE_LINE, HeadingStyle.DIAMOND_LINE)
    if decorated and any(len(chapter.title) != 2 for chapter in book.chapters):
        raise ValueError('Decorated MOBI6 chapter titles must contain two strings')
    parts = [
        '<html><head><meta http-equiv="Content-Type" content="text/html; charset=utf-8">',
        f'<title>{escape(book.name)}</title></head><body>',
    ]
    if cover_page and book.cover is not None:
        parts.append('<p align="center"><img recindex="00001"></p><mbp:pagebreak/>')
    parts.append(f'<h1 align="center">{escape(book.name)}</h1>')

    content = bytearray(''.join(parts).encode('utf-8'))
    positions: list[tuple[str, int]] = []

    def append(value: str) -> None:
        content.extend(value.encode('utf-8'))

    def paragraph(text: str) -> None:
        text = escape(text.replace('\r\n', '\n').replace('\r', '\n')).replace('\n', '<br/>')
        append(f'<p width="{"2em" if indent else "0"}">{text}</p>')

    for text in book.blurb:
        paragraph(text)
    for chapter in book.chapters:
        append('<mbp:pagebreak/>')
        positions.append((' '.join(chapter.title), len(content)))
        if decorated:
            resource = 2 if book.cover is not None else 1
            append(
                '<h2 align="center"><font size="3">'
                + escape(chapter.title[0])
                + f'</font><br/><img recindex="{resource:05}" width="156" height="13" alt=""/>'
                + '<br/><font size="5">'
                + escape(chapter.title[1])
                + '</font></h2>'
            )
        else:
            align = ' align="center"' if heading_style == HeadingStyle.CENTER else ''
            append(f'<h2{align}>' + '<br/>'.join(escape(t) for t in chapter.title) + '</h2>')
        for text in chapter.paragraphs:
            paragraph(text)
    body_end = len(content)
    append('</body></html>')
    entries = []
    for index, (title, offset) in enumerate(positions):
        end = positions[index + 1][1] if index + 1 < len(positions) else body_end
        entries.append(IndexEntry(title, offset, end - offset))
    return bytes(content), entries


def _exth(book: Book) -> bytes:
    records: list[bytes] = []

    def add(kind: int, value: str | bytes) -> None:
        data = value.encode('utf-8') if isinstance(value, str) else value
        records.append(pack('>II', kind, len(data) + 8) + data)

    for author in book.authors:
        add(100, author)
    if book.publisher is not None:
        add(101, book.publisher)
    if book.blurb:
        add(103, '\n'.join(book.blurb))
    for producer in book.producers:
        add(108, producer)
    for link in book.links:
        add(112, link)  # Source; EXTH 118 is reserved for retail price.
    add(112, book.unique_id)
    # Leave CDE type (EXTH 501) unset: PDOC can hide the Kindle library button.
    add(503, book.name)
    add(524, book.language)
    if book.cover is not None:
        add(201, pack('>I', 0))  # Relative to the first image record.
    data = b''.join(records)
    padding = bytes(-(12 + len(data)) % 4)
    return b'EXTH' + pack('>II', 12 + len(data) + len(padding), len(records)) + data + padding


def _record0(book: Book, text_length: int, count: int, image: int, flis: int, fcis: int, *, index: int) -> bytes:
    exth = _exth(book)
    title = book.name.encode('utf-8')
    # Offsets below are relative to the beginning of record 0, including PalmDOC.
    header = bytearray(248)
    pack_into('>HHIHHHH', header, 0, 2, 0, text_length, count, _RECORD_SIZE, 0, 0)
    header[16:20] = b'MOBI'
    uid = int.from_bytes(sha256(book.unique_id.encode('utf-8')).digest()[:4], 'big')
    language = book.language.replace('-', '_').lower()
    locales = {name.lower(): code for code, name in windows_locale.items()}
    locale = locales.get(
        language,
        next((code & 0x3FF for name, code in locales.items() if name.split('_')[0] == language.split('_')[0]), 0),
    )
    fields = {
        20: 232,
        24: 2,
        28: 65001,
        32: uid,
        36: 6,
        **dict.fromkeys(range(40, 80, 4), _NULL),
        80: count + 1,
        84: len(header) + len(exth),
        88: len(title),
        92: locale,
        104: 6,
        108: image,
        128: 0x40,
        164: _NULL,
        168: _NULL,
        196: 1,
        200: fcis,
        204: 1,
        208: flis,
        212: 1,
        224: _NULL,
        232: _NULL,
        236: _NULL,
        240: 3,  # UTF-8 overlap and TBS trailers, appended after compression.
        244: index,
    }
    for offset, value in fields.items():
        pack_into('>I', header, offset, value)
    pack_into('>HH', header, 192, 1, flis - 1)
    return bytes(header) + exth + title + b'\0'


def _pdb(book: Book, records: list[bytes]) -> bytes:
    count = len(records)
    if count > 0xFFFF:
        raise ValueError('MOBI exceeds the PalmDB limit of 65535 records')
    header = bytearray(78)
    name = book.name.encode('ascii', 'replace').replace(b'\0', b'_')[:31]
    header[: len(name)] = name
    header[60:68] = b'BOOKMOBI'
    pack_into('>IIH', header, 68, 2 * count - 1, 0, count)
    offset = 78 + 8 * count + 2
    entries = bytearray()
    for index, record in enumerate(records):
        if offset + len(record) > _NULL:
            raise ValueError('MOBI exceeds the PalmDB 32-bit size limit')
        entries.extend(pack('>II', offset, 2 * index))
        offset += len(record)
    return bytes(header) + bytes(entries) + b'\0\0' + b''.join(records)


def write_mobi6(
    book: Book,
    output: ByteWriter,
    *,
    indent: bool = False,
    cover_page: bool = True,
    heading_style: HeadingStyle = HeadingStyle.DEFAULT,
) -> None:
    """Write KF7 with PalmDOC compression and flat chapter navigation, leaving output open.

    Each 4096-byte UTF-8 HTML block is compressed independently using PalmDOC LZ77.
    JPEG/PNG cover bytes are preserved.
    Navigation follows Book.chapters; no HTML contents page, KF8, or DRM is added.
    The book title is always centered. Default chapter headings omit alignment attributes,
    leaving their alignment to the reader.
    Explicit CENTER headings use align="center". Decorated styles require two title strings
    and share one opaque grayscale GIF containing the complete divider across chapters.
    """
    heading_style = HeadingStyle(heading_style)
    text, entries = _html(book, indent=indent, cover_page=cover_page, heading_style=heading_style)
    trailers = trailing_index(entries, len(text))
    records = [b'']
    for number, offset in enumerate(range(0, len(text), _RECORD_SIZE)):
        block = text[offset : offset + _RECORD_SIZE]
        stop = offset + len(block)
        end = stop
        while end < len(text) and text[end] & 0xC0 == 0x80:
            end += 1
        # Match KF8: finish a split character without changing text offsets.
        # Overlap bytes and their length marker remain outside compression.
        overlap = text[stop:end]
        encoded = py_compress_doc(block)
        records.append(encoded + overlap + bytes([len(overlap)]) + trailers[number])
    count = len(records) - 1
    if count > 0xFFFF - 4:
        raise ValueError('MOBI6 exceeds the PalmDB record limit')
    index = len(records)
    records.extend(build_index(entries))
    image = _NULL
    if book.cover is not None:
        image = len(records)
        records.append(read_cover(book.cover)[4])
    if heading_style in (HeadingStyle.FADE_LINE, HeadingStyle.DIAMOND_LINE):
        if image == _NULL:
            image = len(records)
        records.append(diamond_line_gif() if heading_style == HeadingStyle.DIAMOND_LINE else fade_line_gif())
    flis = len(records)
    records.append(pack('>4s8I', b'FLIS', 8, 0x410000, 0, _NULL, 0x10003, 3, 1, _NULL))
    fcis = len(records)
    records.append(
        b'FCIS'
        + pack('>4I', 20, 16, 2, 0)
        + pack('>I', len(text))
        + bytes.fromhex('00000000 00000028 00000000 00000028 00000008 00010001 00000000')
    )
    records.append(b'\xe9\x8e\r\n')
    if len(records) > 0xFFFF:
        raise ValueError('MOBI exceeds the PalmDB limit of 65535 records')
    records[0] = _record0(book, len(text), count, image, flis, fcis, index=index)
    write_all(output, _pdb(book, records))
