# EbookFlux

A Python library for organizing plain-text books and exporting them as EPUB 2, EPUB 3, KF7/MOBI6, KF8/AZW3, and UTF-8 TXT.

## Usage

```python
from ebookflux import Book, Chapter, write_epub, write_epub3, write_mobi6, write_mobi8, write_txt

book = Book(
    name='My Book',
    unique_id='my-book',
    language='en-US',
    authors=['Alice'],
    blurb=['A short introduction.'],
    chapters=[
        Chapter(title=('Chapter 1',), paragraphs=['First paragraph.', 'Second paragraph.']),
    ],
)

with open('book.epub', 'wb') as output:
    write_epub(book, output, indent=True)

with open('book-3.epub', 'wb') as output:
    write_epub3(book, output, indent=True)

with open('book.mobi', 'wb') as output:
    write_mobi6(book, output, indent=True)

with open('book.azw3', 'wb') as output:
    write_mobi8(book, output, indent=True)

with open('book.txt', 'wb') as output:
    write_txt(book, output, indent=True)
```

`Book` also accepts `producers`, `publisher`, `links`, and a JPEG `cover` as a `pathlib.Path`. Chapter titles are tuples of plain-text strings; paragraphs are plain text, with embedded line breaks preserved.

`write_epub()` and `write_epub3()` accept `compact=True` to disable XML formatting indentation, the newline after the XML declaration, and the trailing newline, and to minify embedded and external CSS. Chapter IDs and filenames use `c1`, `c2`, … and `c1.xhtml`, `c2.xhtml`, … without zero padding. Text whitespace is preserved; the default is `compact=False`.

EPUB output is written incrementally to a binary stream requiring only `write(bytes) -> int`; seeking is not required. The stream is left open and is not flushed. An error can leave partial output. ZIP records contain no comments, extra fields, permissions, encryption, or data descriptors; ZIP64 is not supported.

Pass `compression=EpubCompression.HIGH` or `EpubCompression.EXTREME` to either EPUB exporter (import `EpubCompression` from `ebookflux`):

| Preset | Compression |
| --- | --- |
| `STANDARD` (default) | libdeflate level 6 |
| `HIGH` | Zopfli, 30 iterations |
| `EXTREME` | Zopfli, smallest result from 10, 20, 30, 100, 1000 and 3000 iterations |

Zopfli uses unlimited block splitting; files are compressed in parallel with up to 8 worker threads. A bounded queue preserves file order; only the calling thread writes output. HIGH and EXTREME also apply their respective ZIP compression strategies to JPEG/PNG covers, preserving the original image bytes. STANDARD stores covers without ZIP compression.

`write_mobi8()` writes standalone KF8 (MOBI version 8), with XHTML skeleton/chunk indexes, a flat chapter navigation index, and an FDST flow table. It shares PalmDOC compression with `write_mobi6()`; both accept `compress=False` and `cover_page=False`. Use `.azw3` for KF8 files. JPEG/PNG cover bytes are preserved. KF8 output contains no KF7 fallback or DRM.

MOBI8 supports all four heading styles: `DEFAULT` (left-aligned chapter titles), `CENTER`, `FADE_LINE`, and `DIAMOND_LINE`. Omitting `heading_style` selects `CENTER`; the book title stays centered in all styles.

MOBI8 `HeadingStyle.FADE_LINE` and `HeadingStyle.DIAMOND_LINE` generate their PNG ornaments locally in memory during export. No prebuilt PNG files, temporary files, or external image dependencies are needed. Diamond headings keep the pale CSS side rules and use an image only for the central diamond. Each image is embedded once and shared by all chapters. Decorated chapter titles must contain two strings: the chapter number and subtitle.

```python
from ebookflux import HeadingStyle

write_mobi8(book, output, heading_style=HeadingStyle.DIAMOND_LINE)
```

All exporters write to binary streams and return `None`. Open files with `wb`; the caller is responsible for closing them.

## License

MIT ©2026 [@dnomd343](https://github.com/dnomd343)
