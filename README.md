# EbookFlux

A Python library for organizing plain-text books and exporting them as EPUB 2, EPUB 3, KF7/MOBI6, and UTF-8 TXT.

## Usage

```python
from ebookflux import Book, Chapter, write_epub, write_epub3, write_mobi6, write_txt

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

with open('book.txt', 'wb') as output:
    write_txt(book, output, indent=True)
```

`Book` also accepts `producers`, `publisher`, `links`, and a JPEG `cover` as a `pathlib.Path`. Chapter titles are tuples of plain-text strings; paragraphs are plain text, with embedded line breaks preserved.

`write_epub()` and `write_epub3()` accept `compact=True` to disable XML formatting indentation, the newline after the XML declaration, and the trailing newline, and to minify embedded and external CSS. Chapter IDs and filenames use `c1`, `c2`, … and `c1.xhtml`, `c2.xhtml`, … without zero padding. Text whitespace is preserved; the default is `compact=False`.

EPUB output is written incrementally to a binary stream requiring only `write(bytes) -> int`; seeking is not required. The stream is left open and is not flushed. An error can leave partial output. ZIP records contain no comments, extra fields, permissions, encryption, or data descriptors; ZIP64 is not supported.

EPUB compression uses the bundled libdeflate in `deflate==0.9.0`, defaulting to level 6. Internal standard, high and extreme presets map to levels 6, 9 and 12. JPEG/PNG cover images are stored without ZIP compression.

All exporters write to binary streams and return `None`. Open files with `wb`; the caller is responsible for closing them.

## License

MIT ©2026 [@dnomd343](https://github.com/dnomd343)
