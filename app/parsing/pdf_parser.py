"""PDF -> structured text.

* Text, metadata and table of contents come from PyMuPDF (fast, good reading order).
* Pages with (almost) no text layer are OCR'd with Tesseract when it is installed.
* Tables are extracted with pdfplumber (optional, slower).
"""

from __future__ import annotations

import io
import logging
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass

import pymupdf

from app.parsing.models import ParsedDocument, ParsedPage, ParsedTable, TocEntry

log = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int], None]


@dataclass
class ParseOptions:
    extract_tables: bool = True
    ocr: bool = True
    ocr_min_chars: int = 25
    ocr_language: str = "eng"
    ocr_dpi: int = 300


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def _clean_text(text: str) -> str:
    # Re-join words hyphenated across line breaks: "knowl-\nedge" -> "knowledge"
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = text.replace("­", "")  # soft hyphens
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _ocr_page(page: pymupdf.Page, opts: ParseOptions) -> str:
    import pytesseract
    from PIL import Image

    pix = page.get_pixmap(dpi=opts.ocr_dpi)
    image = Image.open(io.BytesIO(pix.tobytes("png")))
    return pytesseract.image_to_string(image, lang=opts.ocr_language)


def _extract_tables(pdf_bytes: bytes, warnings: list[str]) -> dict[int, list[ParsedTable]]:
    import pdfplumber

    tables: dict[int, list[ParsedTable]] = {}
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page_no, page in enumerate(pdf.pages, start=1):
                try:
                    found = page.extract_tables()
                except Exception as exc:  # pdfplumber can choke on odd pages
                    warnings.append(f"page {page_no}: table extraction failed: {exc}")
                    continue
                parsed = [
                    ParsedTable(page=page_no, index=i, rows=rows)
                    for i, rows in enumerate(found)
                    if rows and len(rows) > 1  # skip 1-row "tables" (usually noise)
                ]
                if parsed:
                    tables[page_no] = parsed
                page.flush_cache()
    except Exception as exc:
        warnings.append(f"table extraction failed: {exc}")
    return tables


def parse_pdf(
    pdf_bytes: bytes,
    filename: str = "document.pdf",
    options: ParseOptions | None = None,
    progress: ProgressCallback | None = None,
) -> ParsedDocument:
    opts = options or ParseOptions()
    warnings: list[str] = []

    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"not a readable PDF: {exc}") from exc

    with doc:
        if doc.needs_pass:
            raise ValueError("PDF is password-protected")

        can_ocr = opts.ocr and tesseract_available()
        if opts.ocr and not can_ocr:
            warnings.append("Tesseract not installed: scanned pages will not be OCR'd")

        metadata = {k: v for k, v in (doc.metadata or {}).items() if v}
        toc = [TocEntry(level=lvl, title=title.strip(), page=page) for lvl, title, page, *_ in doc.get_toc()]

        total = doc.page_count
        pages: list[ParsedPage] = []
        for i, page in enumerate(doc):
            text = page.get_text("text", sort=True)
            method = "text"
            if len(text.strip()) < opts.ocr_min_chars and can_ocr:
                try:
                    ocr_text = _ocr_page(page, opts)
                    if len(ocr_text.strip()) > len(text.strip()):
                        text, method = ocr_text, "ocr"
                except Exception as exc:
                    warnings.append(f"page {i + 1}: OCR failed: {exc}")
            text = _clean_text(text)
            if not text:
                method = "empty"
            pages.append(
                ParsedPage(
                    number=i + 1,
                    text=text,
                    method=method,
                    width=page.rect.width,
                    height=page.rect.height,
                )
            )
            if progress:
                progress(i + 1, total)

    if opts.extract_tables:
        for page_no, page_tables in _extract_tables(pdf_bytes, warnings).items():
            pages[page_no - 1].tables = page_tables

    return ParsedDocument(
        filename=filename,
        page_count=total,
        metadata=metadata,
        toc=toc,
        pages=pages,
        warnings=warnings,
    )
