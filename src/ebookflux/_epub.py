"""Shared EPUB input validation and resources; format-specific XML stays in exporters."""

from pathlib import Path

from ._images import image_info
from .models import Book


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


def stylesheet(indent: bool) -> str:
    text_indent = '2em' if indent else '0'
    return f"""\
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


def read_cover(path: Path) -> tuple[str, str, int, int, bytes]:
    """Read and identify a cover once, independently of the archive backend."""
    with path.open('rb') as source:
        name, media_type, width, height = image_info(source)
        source.seek(0)
        return name, media_type, width, height, source.read()
