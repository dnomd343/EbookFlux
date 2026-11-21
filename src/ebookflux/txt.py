"""UTF-8 plain-text export."""

from collections.abc import Iterator

from ._labels import Labels
from ._output import ByteWriter, write_all
from .models import Book


def _chunks(book: Book, *, indent: bool, compact: bool, with_producers: bool, with_publisher: bool) -> Iterator[bytes]:
    prefix = '\u3000\u3000' if indent else ''
    paragraph_separator = '\n' if compact else '\n\n'
    chapter_separator = '\n\n' if compact else '\n\n\n'
    labels = Labels.for_language(book.language)

    def encode(text: str) -> bytes:
        return text.replace('\r\n', '\n').replace('\r', '\n').encode('utf-8')

    header = [book.name]
    if book.authors:
        header.append(labels.author + labels.name_separator.join(book.authors))
    if with_producers and book.producers:
        header.append(labels.producer + labels.name_separator.join(book.producers))
    if with_publisher and book.publisher is not None:
        header.append(labels.publisher + book.publisher)
    yield encode('\n'.join(header))
    for index, paragraph in enumerate(book.blurb):
        yield encode(('\n\n' if index == 0 else paragraph_separator) + prefix + paragraph)
    for chapter in book.chapters:
        yield encode(chapter_separator + ' '.join(chapter.title))
        for index, paragraph in enumerate(chapter.paragraphs):
            yield encode(('\n\n' if index == 0 else paragraph_separator) + prefix + paragraph)
    yield b'\n'


def write_txt(
    book: Book,
    output: ByteWriter,
    *,
    indent: bool = False,
    compact: bool = False,
    with_producers: bool = True,
    with_publisher: bool = True,
) -> None:
    """Build UTF-8 bytes in memory and write without closing or flushing output."""
    data = b''.join(
        _chunks(book, indent=indent, compact=compact, with_producers=with_producers, with_publisher=with_publisher)
    )
    write_all(output, data)
