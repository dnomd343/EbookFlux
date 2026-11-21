"""Shared EPUB presets, input validation and resources; exporters own format-specific XML."""

from enum import StrEnum
from pathlib import Path

from ._images import image_info
from .models import Book


class EpubCompression(StrEnum):
    """EPUB compression presets; HIGH and EXTREME also compress cover images."""

    STANDARD = 'standard'
    HIGH = 'high'
    EXTREME = 'extreme'


def chapter_id(index: int, width: int, *, compact: bool) -> str:
    """Name chapter resources consistently across manifests and navigation."""
    return f'c{index}' if compact else f'chapter-{index:0{width}d}'


def validate_text(value: str, field: str, *, allow_blank: bool = False) -> None:
    if not allow_blank and not value.strip():
        raise ValueError(f'{field} must not be blank')
    if any(
        not (c in '\t\n\r' or '\u0020' <= c <= '\ud7ff' or '\ue000' <= c <= '\ufffd' or ord(c) >= 0x10000)
        for c in value
    ):
        raise ValueError(f'{field} contains characters invalid in XML')


def validate_metadata(book: Book) -> None:
    for field, value in (('name', book.name), ('unique_id', book.unique_id), ('language', book.language)):
        validate_text(value, field)
    if book.publisher is not None:
        validate_text(book.publisher, 'publisher')
    for field, values in (
        ('authors', book.authors),
        ('producers', book.producers),
        ('links', book.links),
        ('blurb', book.blurb),
    ):
        for index, value in enumerate(values):
            validate_text(value, f'{field}[{index}]')
    if not book.chapters:
        raise ValueError('A book needs at least one chapter')


def read_cover(path: Path) -> tuple[str, str, int, int, bytes]:
    """Read and identify a cover once, independently of the archive backend."""
    with path.open('rb') as source:
        name, media_type, width, height = image_info(source)
        source.seek(0)
        return name, media_type, width, height, source.read()
