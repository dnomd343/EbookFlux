"""Standalone KF8 (MOBI version 8 / AZW3) serialization."""

from html import escape
from re import finditer
from struct import pack, pack_into

from ._epub import read_cover
from ._heading_image import diamond_png, fade_line_png
from ._mobi_index import IndexEntry, _align, _key, _labels, _vwi, build_tagged_index, trailing_index
from ._output import ByteWriter, write_all
from ._palmdoc import py_compress_doc
from ._styles import DECORATED_HEADING_CSS, DIAMOND_RULE_CSS
from .epub import HeadingStyle, _heading_css
from .mobi6 import _NULL, _RECORD_SIZE, _pdb, _record0, _validate_book
from .models import Book

_CHUNK_SIZE = 8192


def _chunks(content: bytes) -> list[bytes]:
    """Bound fragments without cutting UTF-8 characters, tags or entities."""
    chunks = []
    buffer = bytearray()
    for match in finditer(rb'<[^>]*>|&[^;]*;|[^<&]+', content):
        token = match.group()
        if token.startswith((b'<', b'&')):
            if len(token) > _CHUNK_SIZE:
                raise ValueError('MOBI8 markup token exceeds the 8192-byte chunk capacity')
            if len(buffer) + len(token) > _CHUNK_SIZE:
                chunks.append(bytes(buffer))
                buffer.clear()
            buffer.extend(token)
            continue
        start = 0
        while start < len(token):
            stop = min(start + _CHUNK_SIZE - len(buffer), len(token))
            while stop < len(token) and token[stop] & 0xC0 == 0x80:
                stop -= 1
            if stop == start:
                chunks.append(bytes(buffer))
                buffer.clear()
                continue
            buffer.extend(token[start:stop])
            start = stop
            if len(buffer) == _CHUNK_SIZE:
                chunks.append(bytes(buffer))
                buffer.clear()
    if buffer:
        chunks.append(bytes(buffer))
    return chunks


def _row(key: bytes, control: int, values: tuple[int, ...]) -> tuple[bytes, bytes]:
    return key, bytes([control]) + b''.join(_vwi(value) for value in values)


def _text(value: str) -> str:
    return escape(value.replace('\r\n', '\n').replace('\r', '\n')).replace('\n', '<br/>')


def write_mobi8(
    book: Book,
    output: ByteWriter,
    *,
    indent: bool = False,
    cover_page: bool = True,
    compress: bool = True,
    heading_style: HeadingStyle = HeadingStyle.CENTER,
) -> None:
    """Write standalone KF8 with flat navigation, preserving JPEG/PNG cover bytes.

    Shares PalmDOC compression with write_mobi6. Use .azw3 for the filename.
    Headings default to centered. Decorated styles use two title strings for
    the chapter number and subtitle, sharing the EPUB 2 heading CSS.
    The central diamond or gradient PNG is generated in memory and embedded
    once for all chapters. Diamond headings retain their CSS side rules.
    The stream is left open; no KF7 fallback or DRM is included.
    """
    # Apply the same metadata, title and paragraph validation as KF7 before writing.
    _validate_book(book)
    heading_style = HeadingStyle(heading_style)
    decorated = heading_style in (HeadingStyle.FADE_LINE, HeadingStyle.DIAMOND_LINE)
    if decorated and any(len(chapter.title) != 2 for chapter in book.chapters):
        raise ValueError('Decorated MOBI8 chapter titles must contain two strings')
    heading_css = _heading_css(heading_style)
    cover = read_cover(book.cover) if book.cover is not None else None
    rule_image = None
    if decorated:
        diamond = heading_style == HeadingStyle.DIAMOND_LINE
        rule_image = diamond_png() if diamond else fade_line_png()
        if heading_style == HeadingStyle.DIAMOND_LINE:
            heading_css = (
                DECORATED_HEADING_CSS + DIAMOND_RULE_CSS + '.chapter-diamond{position:absolute;top:50%;left:50%;'
                'width:0.5em;height:0.5em;margin:-0.25em 0 0 -0.25em;border:0}'
            )
        else:
            heading_css = (
                DECORATED_HEADING_CSS + '.chapter-rule{width:6em;height:auto;line-height:0;opacity:1}'
                '.chapter-rule img{display:block;width:100%;height:auto;margin:0 auto}'
            )
    front = ''
    if cover_page and cover is not None:
        front += (
            f'<div style="text-align:center"><img src="kindle:embed:0001" alt="{escape(book.name, quote=True)}"/></div>'
        )
    front += f'<h1>{escape(book.name)}</h1>'
    front += ''.join(f'<p>{_text(text)}</p>' for text in book.blurb)
    sections = [front]
    for chapter in book.chapters:
        if decorated:
            resource = 2 if cover is not None else 1
            image_class = ' class="chapter-diamond"' if heading_style == HeadingStyle.DIAMOND_LINE else ''
            ornament = f'<img{image_class} src="kindle:embed:{resource:04}" alt=""/>'
            heading = (
                '<h2 class="chapter-heading">'
                f'<span class="chapter-number">{escape(chapter.title[0])}</span> '
                f'<span class="chapter-rule">{ornament}</span>'
                f'<span class="chapter-title">{escape(chapter.title[1])}</span></h2>'
            )
        else:
            heading = '<h2>' + '<br/>'.join(escape(line) for line in chapter.title) + '</h2>'
        sections.append(heading + ''.join(f'<p>{_text(text)}</p>' for text in chapter.paragraphs))

    text = bytearray()
    skeletons = []
    entries = []
    extents = []
    labels = []
    buffer = bytearray()
    for number, body in enumerate(sections):
        aid = f'{number:08d}'
        head = (
            '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
            '<meta http-equiv="Content-Type" content="text/html; charset=utf-8"/>'
            f'<title>{escape(book.name)}</title>'
            '<style type="text/css">h1,h2{text-align:center;text-indent:0}'
            'h1{padding-top:2em}'
            f'p{{text-indent:{"2em" if indent else "0"};margin:0 0 0.5em}}{heading_css}</style>'
            f'</head><body aid="{aid}">'
        ).encode()
        skeleton = head + b'</body></html>'
        content = body.encode('utf-8')
        chunks = _chunks(content)
        start = len(text)
        # Skeleton and NCX keys must sort lexicographically for device B-tree
        # lookups, including across the 0xFF -> 0x100 boundary.
        skel_key = f'SKEL{number:010}'.encode('ascii')
        skeletons.append(
            _row(
                bytes([len(skel_key)]) + skel_key,
                0x0A,
                (len(chunks), len(chunks), start, len(skeleton), start, len(skeleton)),
            )
        )
        selector = f"P-//*[@aid='{aid}']".encode('ascii')
        label = _vwi(len(selector)) + selector
        if len(buffer) + len(label) > 0xFC00:
            labels.append(_align(bytes(buffer)))
            buffer.clear()
        label_offset = len(labels) * 0x10000 + len(buffer)
        buffer.extend(label)
        first_chunk = len(entries)
        offset = 0
        for chunk in chunks:
            insert = str(start + len(head) + offset).zfill(10).encode('ascii')
            # Geometry is relative to the end of this skeleton; insertion
            # positions include all preceding chunks in the rebuilt document.
            entries.append(
                _row(bytes([len(insert)]) + insert, 15, (label_offset, number, len(entries), offset, len(chunk)))
            )
            offset += len(chunk)
        # Navigation positions refer to reconstructed markup, not the stored
        # chunk bytes following the closing skeleton tags.
        extents.append((start + len(head), first_chunk))
        text.extend(skeleton)
        text.extend(content)

    navigation = [
        IndexEntry(
            ' '.join(chapter.title),
            extents[section][0],
            (extents[section + 1][0] if section + 1 < len(extents) else len(text)) - extents[section][0],
        )
        for section, chapter in enumerate(book.chapters, 1)
    ]
    trailers = trailing_index(navigation, len(text), tbs_type=8)
    records = [b'']
    for offset in range(0, len(text), _RECORD_SIZE):
        block = bytes(text[offset : offset + _RECORD_SIZE])
        stop = offset + len(block)
        end = stop
        while end < len(text) and text[end] & 0xC0 == 0x80:
            end += 1
        # The overlap completes the last UTF-8 character for readers that
        # decode individual records. It is not part of the declared text.
        overlap = bytes(text[stop:end])
        encoded = py_compress_doc(block) if compress else block
        records.append(encoded + overlap + bytes([len(overlap)]) + trailers[offset // _RECORD_SIZE])
    count = len(records) - 1
    if count > 0xFFFF - 4:
        raise ValueError('MOBI8 exceeds the PalmDB record limit')
    chunk_index = len(records)
    labels.append(_align(bytes(buffer)))
    records.extend(build_tagged_index(entries, [(2, 1, 1, 0), (3, 1, 2, 0), (4, 1, 4, 0), (6, 2, 8, 0)], labels))
    skel_index = len(records)
    records.extend(build_tagged_index(skeletons, [(1, 1, 3, 0), (6, 2, 12, 0)], []))
    ncx_index = len(records)
    labels, offsets = _labels(navigation)
    rows = []
    key_width = max(2, len(f'{len(navigation) - 1:X}'))
    for number, entry in enumerate(navigation):
        section = number + 1
        _, first_chunk = extents[section]
        rows.append(
            _row(
                _key(number, width=key_width),
                0x8F,
                (entry.offset, entry.length, offsets[entry.title], 0, first_chunk, 0),
            )
        )
    records.extend(
        build_tagged_index(rows, [(1, 1, 1, 0), (2, 1, 2, 0), (3, 1, 4, 0), (4, 1, 8, 0), (6, 2, 128, 0)], labels)
    )
    image = _NULL
    if cover is not None:
        image = len(records)
        records.append(cover[4])
    if rule_image is not None:
        if image == _NULL:
            image = len(records)
        records.append(rule_image)
    fdst = len(records)
    records.append(b'FDST' + pack('>IIII', 12, 1, 0, len(text)))
    flis = len(records)
    records.append(pack('>4s8I', b'FLIS', 8, 0x410000, 0, _NULL, 0x10003, 3, 1, _NULL))
    fcis = len(records)
    records.append(
        b'FCIS'
        + pack('>5I', 20, 16, 2, 0, len(text))
        + bytes.fromhex('00000000 00000028 00000000 00000028 00000008 00010001 00000000')
    )
    records.append(b'\xe9\x8e\r\n')
    if len(records) > 0xFFFF:
        raise ValueError('MOBI8 exceeds the PalmDB limit of 65535 records')
    # KF8 extends the shared PalmDOC/MOBI metadata layout by 32 bytes.
    # Relocate the full title with EXTH, then replace the KF8-specific fields.
    header = bytearray(_record0(book, len(text), count, image, flis, fcis, compress=compress, index=ncx_index))
    title_offset = int.from_bytes(header[84:88], 'big') + 32
    header[248:248] = bytes(32)
    for offset, value in {
        20: 264,
        36: 8,
        84: title_offset,
        104: 8,
        128: 0x50,
        192: fdst,
        196: 1,
        240: 3,  # UTF-8 overlap and KF8 TBS trailers, appended after compression.
        248: chunk_index,
        252: skel_index,
        256: _NULL,
        260: _NULL,
        264: _NULL,
        272: _NULL,
    }.items():
        pack_into('>I', header, offset, value)
    records[0] = bytes(header)
    write_all(output, _pdb(book, records))
