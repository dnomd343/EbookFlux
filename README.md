# EbookFlux

Export plain-text books as EPUB 2, EPUB 3, MOBI, AZW3, or UTF-8 TXT. Requires Python 3.12 or later.

## Usage

```python
from ebookflux import Book, Chapter, write_epub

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
```

Each paragraph is plain text; embedded line breaks are preserved. Supply a unique book identifier in `unique_id`. Optional metadata includes `blurb`, `producers`, `publisher`, `links`, and a JPEG/PNG `cover` supplied as a `pathlib.Path`.

Choose an exporter from `ebookflux`:

| Format | Function | Extension |
| --- | --- | --- |
| EPUB 2 | `write_epub` | `.epub` |
| EPUB 3 | `write_epub3` | `.epub` |
| MOBI / KF7 | `write_mobi6` | `.mobi` |
| AZW3 / KF8 | `write_mobi8` | `.azw3` |
| Plain text | `write_txt` | `.txt` |

All exporters accept a binary output stream, return `None`, and leave the stream open. Use `io.BytesIO` to obtain bytes instead of writing a file.

## Options

- All formats: `indent=True` enables paragraph indentation.
- EPUB and MOBI/AZW3: `cover_page=False` hides the cover page while retaining the cover image.
- EPUB: `compact=True` reduces formatting whitespace. Choose `EpubCompression.STANDARD` (default), `HIGH`, or `EXTREME` with `compression=`; higher settings take more time.
- TXT: `compact=True` reduces paragraph spacing; `with_producers=False` and `with_publisher=False` hide those metadata fields.

## Chapter headings

EPUB 2, EPUB 3, MOBI, and AZW3 accept `heading_style`, defaulting to `HeadingStyle.DEFAULT`:

| `HeadingStyle` | Appearance |
| --- | --- |
| `DEFAULT` | Plain headings; alignment follows the format's defaults |
| `CENTER` | Centered headings |
| `FADE_LINE` | Chapter number and subtitle separated by a fading line |
| `DIAMOND_LINE` | Chapter number and subtitle separated by a diamond divider |

With `DEFAULT`, EPUB and AZW3 use left-aligned chapter headings; MOBI leaves alignment to the reader. Select `CENTER` for centered headings.

The book title is centered in EPUB, MOBI, and AZW3, independently of the chapter heading style.

For either divider style, supply the chapter number and subtitle separately:

```python
from ebookflux import HeadingStyle, write_mobi6

book.chapters[0].title = ('Chapter 1', 'A New Beginning')
with open('book.mobi', 'wb') as output:
    write_mobi6(book, output, heading_style=HeadingStyle.DIAMOND_LINE)
```

## License

MIT ©2026 [@dnomd343](https://github.com/dnomd343)
