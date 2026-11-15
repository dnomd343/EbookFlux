"""UTF-8 plain-text export."""

from collections.abc import Iterator
from pathlib import Path
from tempfile import NamedTemporaryFile

from ._labels import Labels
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


def render_txt(
    book: Book,
    *,
    indent: bool = False,
    compact: bool = False,
    with_producers: bool = True,
    with_publisher: bool = True,
) -> bytes:
    """Return UTF-8 bytes; indent=True prefixes paragraphs with two full-width spaces."""
    return b''.join(
        _chunks(book, indent=indent, compact=compact, with_producers=with_producers, with_publisher=with_publisher)
    )


def write_txt(
    book: Book,
    path: str | Path,
    *,
    indent: bool = False,
    compact: bool = False,
    with_producers: bool = True,
    with_publisher: bool = True,
) -> Path:
    """Write TXT atomically and return its path; the parent directory must exist."""
    destination = Path(path)
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(
            dir=destination.parent, prefix=f'.{destination.name}.', suffix='.tmp', delete=False
        ) as file:
            temporary = Path(file.name)
            file.writelines(
                _chunks(
                    book, indent=indent, compact=compact, with_producers=with_producers, with_publisher=with_publisher
                )
            )
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return destination
