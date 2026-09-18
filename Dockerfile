FROM python:3.12-slim

# System libraries required by the PDF stack:
#   - ghostscript   -> camelot-py (lattice/stream table extraction)
#   - poppler-utils -> pdf2image
#   - tesseract-ocr -> pytesseract (OCR on scanned pages)
#   - libgl1        -> opencv-python-headless (camelot dependency)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ghostscript \
    poppler-utils \
    tesseract-ocr \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install dependencies first for better layer caching
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

# Then copy the rest of the source and install the project itself
COPY . .
RUN uv sync --frozen

ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000

# Adjust "app.main:app" once you've added your FastAPI entrypoint
CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
