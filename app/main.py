import logging
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse

from app import books
from app.books import Book
from app.config import get_settings
from app.parsing import ParsedDocument, ParsedPage
from app.parsing.pdf_parser import tesseract_available
from app.storage import Storage, get_storage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title="Book Knowledge Graph", version="0.1.0")
STATIC_DIR = Path(__file__).parent / "static"


def _book_or_404(storage: Storage, book_id: str) -> Book:
    try:
        return books.get_book(storage, book_id)
    except (KeyError, ValueError):
        raise HTTPException(404, f"book {book_id} not found") from None


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "storage_backend": settings.storage_backend,
        "ocr_available": tesseract_available(),
    }


@app.post("/books", response_model=Book, status_code=201)
async def upload_book(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    parse: bool = Query(True, description="Start parsing right after upload"),
    extract_tables: bool | None = Query(None, description="Override EXTRACT_TABLES"),
    ocr: bool = Query(True, description="OCR pages without a text layer"),
    storage: Storage = Depends(get_storage),
):
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(413, f"file larger than {get_settings().max_upload_mb} MB")
    try:
        book = books.create_book(storage, file.filename or "upload.pdf", data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if parse:
        book = books.mark_parsing(storage, book)
        background.add_task(books.run_parse, storage, book.id, extract_tables, ocr)
    return book


@app.get("/books", response_model=list[Book])
def list_books(storage: Storage = Depends(get_storage)):
    return books.list_books(storage)


@app.get("/books/{book_id}", response_model=Book)
def get_book(book_id: str, storage: Storage = Depends(get_storage)):
    return _book_or_404(storage, book_id)


@app.post("/books/{book_id}/parse", response_model=Book, status_code=202)
def parse_book(
    book_id: str,
    background: BackgroundTasks,
    extract_tables: bool | None = Query(None),
    ocr: bool = Query(True),
    storage: Storage = Depends(get_storage),
):
    book = _book_or_404(storage, book_id)
    if book.status == "parsing":
        raise HTTPException(409, "book is already being parsed")
    book = books.mark_parsing(storage, book)
    background.add_task(books.run_parse, storage, book_id, extract_tables, ocr)
    return book


def _parsed_or_404(storage: Storage, book_id: str) -> ParsedDocument:
    book = _book_or_404(storage, book_id)
    if book.status != "parsed":
        raise HTTPException(409, f"book is not parsed (status: {book.status})")
    return books.get_parsed(storage, book_id)


@app.get("/books/{book_id}/parsed", response_model=ParsedDocument)
def get_parsed(book_id: str, storage: Storage = Depends(get_storage)):
    return _parsed_or_404(storage, book_id)


@app.get("/books/{book_id}/text", response_class=PlainTextResponse)
def get_text(book_id: str, storage: Storage = Depends(get_storage)):
    _parsed_or_404(storage, book_id)
    return books.get_text(storage, book_id)


@app.get("/books/{book_id}/pages/{page}", response_model=ParsedPage)
def get_page(book_id: str, page: int, storage: Storage = Depends(get_storage)):
    parsed = _parsed_or_404(storage, book_id)
    if not 1 <= page <= parsed.page_count:
        raise HTTPException(404, f"page must be between 1 and {parsed.page_count}")
    return parsed.pages[page - 1]
