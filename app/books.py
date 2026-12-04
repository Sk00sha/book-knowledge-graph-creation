"""Book lifecycle: store an uploaded PDF, parse it, persist the results.

Storage layout (same on disk and in MinIO):

    books/<book_id>/book.json      status / metadata manifest
    books/<book_id>/original.pdf   the uploaded file
    books/<book_id>/parsed.json    full ParsedDocument
    books/<book_id>/text.txt       plain text, pages separated by form feeds
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel

from app.config import get_settings
from app.parsing import ParsedDocument, ParseOptions, parse_pdf
from app.storage import Storage, get_json, put_json

log = logging.getLogger(__name__)

Status = Literal["uploaded", "parsing", "parsed", "failed"]
PREFIX = "books"


class Book(BaseModel):
    id: str
    filename: str
    size_bytes: int
    status: Status
    uploaded_at: str
    parse_started_at: str | None = None
    parse_finished_at: str | None = None
    parse_seconds: float | None = None
    pages_done: int = 0
    page_count: int | None = None
    title: str | None = None
    error: str | None = None
    warnings: list[str] = []


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _key(book_id: str, name: str) -> str:
    return f"{PREFIX}/{book_id}/{name}"


def save_book(storage: Storage, book: Book) -> None:
    put_json(storage, _key(book.id, "book.json"), book.model_dump())


def get_book(storage: Storage, book_id: str) -> Book:
    return Book.model_validate(get_json(storage, _key(book_id, "book.json")))


def list_books(storage: Storage) -> list[Book]:
    books = []
    for book_id in storage.list_prefixes(PREFIX):
        try:
            books.append(get_book(storage, book_id))
        except KeyError:
            continue
    return sorted(books, key=lambda b: b.uploaded_at, reverse=True)


def create_book(storage: Storage, filename: str, data: bytes) -> Book:
    if not data.startswith(b"%PDF"):
        raise ValueError("file does not look like a PDF")
    book = Book(
        id=uuid.uuid4().hex[:12],
        filename=filename,
        size_bytes=len(data),
        status="uploaded",
        uploaded_at=_now(),
    )
    storage.put_bytes(_key(book.id, "original.pdf"), data, "application/pdf")
    save_book(storage, book)
    return book


def get_parsed(storage: Storage, book_id: str) -> ParsedDocument:
    return ParsedDocument.model_validate(get_json(storage, _key(book_id, "parsed.json")))


def get_text(storage: Storage, book_id: str) -> str:
    return storage.get_bytes(_key(book_id, "text.txt")).decode()


def mark_parsing(storage: Storage, book: Book) -> Book:
    book.status = "parsing"
    book.parse_started_at = _now()
    book.parse_finished_at = None
    book.parse_seconds = None
    book.pages_done = 0
    book.error = None
    book.warnings = []
    save_book(storage, book)
    return book


def run_parse(storage: Storage, book_id: str, extract_tables: bool | None = None, ocr: bool = True) -> Book:
    """Parse the stored PDF and persist the result. Safe to run in a background task."""
    settings = get_settings()
    book = get_book(storage, book_id)
    if book.status != "parsing":
        book = mark_parsing(storage, book)

    opts = ParseOptions(
        extract_tables=settings.extract_tables if extract_tables is None else extract_tables,
        ocr=ocr,
        ocr_min_chars=settings.ocr_min_chars,
        ocr_language=settings.ocr_language,
        ocr_dpi=settings.ocr_dpi,
    )

    last_save = 0.0

    def progress(done: int, total: int) -> None:
        nonlocal last_save
        book.pages_done, book.page_count = done, total
        if time.monotonic() - last_save > 1.0:  # don't hammer storage
            last_save = time.monotonic()
            try:
                save_book(storage, book)
            except OSError as exc:  # a missed progress update must not fail the parse
                log.warning("could not save progress for %s: %s", book_id, exc)

    started = time.monotonic()
    try:
        pdf = storage.get_bytes(_key(book_id, "original.pdf"))
        parsed = parse_pdf(pdf, filename=book.filename, options=opts, progress=progress)
        put_json(storage, _key(book_id, "parsed.json"), parsed.model_dump())
        text = "\n\f\n".join(p.text for p in parsed.pages)
        storage.put_bytes(_key(book_id, "text.txt"), text.encode(), "text/plain; charset=utf-8")
        book.status = "parsed"
        book.page_count = parsed.page_count
        book.pages_done = parsed.page_count
        book.title = parsed.metadata.get("title") or None
        book.warnings = parsed.warnings
    except Exception as exc:
        log.exception("parsing %s failed", book_id)
        book.status = "failed"
        book.error = str(exc)
    book.parse_finished_at = _now()
    book.parse_seconds = round(time.monotonic() - started, 2)
    save_book(storage, book)
    return book
