"""Format-independent book models."""

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True, kw_only=True)
class Chapter:
    """Plain-text paragraphs with an ordered tuple of title lines."""

    title: tuple[str, ...]
    paragraphs: list[str]


@dataclass(slots=True, kw_only=True)
class Book:
    """Book metadata and ordered chapters."""

    name: str
    unique_id: str
    language: str
    chapters: list[Chapter]

    authors: list[str] = field(default_factory=list)
    producers: list[str] = field(default_factory=list)
    publisher: str | None = None
    links: list[str] = field(default_factory=list)
    blurb: list[str] = field(default_factory=list)
    cover: Path | None = None
