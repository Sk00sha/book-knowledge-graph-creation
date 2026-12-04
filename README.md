# book-knowledge-graph-creation

Upload book PDFs and parse them into structured text (pages, table of contents,
metadata, tables, OCR for scanned pages) — the first step towards building a
knowledge graph from a book.

## Stack

- **FastAPI** + **uvicorn** — local backend
- **MinIO** — local S3-compatible object storage for uploaded books
- **PDF parsing** — `pdfplumber`, `pymupdf`, `pypdf`, `camelot-py` (tables),
  `pytesseract` + `pdf2image` (OCR for scanned pages), `pillow`
- **pydantic-settings** — config/env loading
- **uv** — dependency and virtualenv management

## Local development (without Docker)

```bash
uv sync
cp .env.example .env
uv run uvicorn app.main:app --reload
```

Then open **http://localhost:8000**, pick a PDF and click *Upload & parse*.
The page shows parsing progress, and once done you can preview the result or
open the plain text / JSON. Uploads and results are stored under `data/`
(`STORAGE_BACKEND=local`), so no MinIO is needed for local runs.

### Parse from the command line (no server)

```bash
uv run python scripts/parse_pdf.py path/to/book.pdf
```

```bash
uv run python scripts/parse_pdf.py path/to/book.pdf -o book.json
```

```bash
uv run python scripts/parse_pdf.py path/to/book.pdf --text -o book.txt
```

Flags: `--no-tables` (faster), `--no-ocr`, `--lang eng+deu`.

### API

Interactive docs: http://localhost:8000/docs

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/books` | Upload a PDF (multipart field `file`). Parsing starts in the background. Query: `parse`, `extract_tables`, `ocr` |
| `GET` | `/books` | List uploaded books with status |
| `GET` | `/books/{id}` | Status: `uploaded` / `parsing` (with `pages_done`) / `parsed` / `failed` |
| `POST` | `/books/{id}/parse` | Re-run the parser |
| `GET` | `/books/{id}/parsed` | Full result as JSON |
| `GET` | `/books/{id}/text` | Plain text (pages separated by form feeds) |
| `GET` | `/books/{id}/pages/{n}` | One page (text, extraction method, tables) |

```bash
curl -F file=@book.pdf http://localhost:8000/books
```

### How parsing works (`app/parsing/pdf_parser.py`)

- **PyMuPDF** extracts text per page in reading order, plus metadata and the
  PDF outline (table of contents). Words hyphenated across lines are re-joined.
- Pages with almost no text layer (`OCR_MIN_CHARS`) are rendered and OCR'd with
  **Tesseract**, if it is installed (otherwise a warning is recorded).
- **pdfplumber** extracts tables (`EXTRACT_TABLES`, can be disabled per request).

## Local development (with Docker)

```bash
cp .env.example .env
docker compose up --build
```

This starts:

- `backend` — FastAPI app on http://localhost:8000 (uses MinIO for storage)
- `minio` — S3 API on http://localhost:9000, console on http://localhost:9001
- `createbuckets` — one-shot job that creates the `MINIO_BUCKET` bucket on startup

Default MinIO console login is `minioadmin` / `minioadmin` (see `.env.example`).

## Notes on the PDF/table extraction stack

`camelot-py` needs Ghostscript, `pdf2image` needs Poppler, and `pytesseract`
needs the Tesseract binary — all three are installed via `apt` in the
`Dockerfile`. If you run outside Docker, install them locally too:

```bash
# Debian/Ubuntu
sudo apt-get install ghostscript poppler-utils tesseract-ocr
```
