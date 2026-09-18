# book-knowledge-graph-creation

Sample project scaffold (no application code included yet — see `pyproject.toml`
for the installed dependencies).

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

(`app/main.py` doesn't exist yet — add your FastAPI entrypoint there, or
point the command above at wherever you put `app = FastAPI()`.)

## Local development (with Docker)

```bash
cp .env.example .env
docker compose up --build
```

This starts:

- `backend` — FastAPI app on http://localhost:8000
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
