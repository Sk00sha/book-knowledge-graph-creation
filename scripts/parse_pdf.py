"""Parse a PDF from the command line, without the web server.

    uv run python scripts/parse_pdf.py path/to/book.pdf               # summary + first page
    uv run python scripts/parse_pdf.py book.pdf -o out.json           # full JSON
    uv run python scripts/parse_pdf.py book.pdf --text -o out.txt     # plain text
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.parsing import ParseOptions, parse_pdf  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("-o", "--output", type=Path, help="write result to this file")
    ap.add_argument("--text", action="store_true", help="output plain text instead of JSON")
    ap.add_argument("--no-tables", action="store_true", help="skip table extraction (faster)")
    ap.add_argument("--no-ocr", action="store_true", help="never OCR pages")
    ap.add_argument("--lang", default="eng", help="Tesseract language(s), e.g. eng+deu")
    args = ap.parse_args()

    opts = ParseOptions(extract_tables=not args.no_tables, ocr=not args.no_ocr, ocr_language=args.lang)

    def progress(done: int, total: int) -> None:
        print(f"\rpage {done}/{total}", end="", file=sys.stderr, flush=True)

    start = time.monotonic()
    doc = parse_pdf(args.pdf.read_bytes(), filename=args.pdf.name, options=opts, progress=progress)
    print(f"\rparsed {doc.page_count} pages in {time.monotonic() - start:.1f}s", file=sys.stderr)
    for w in doc.warnings:
        print(f"warning: {w}", file=sys.stderr)

    if args.output:
        out = doc.full_text if args.text else doc.model_dump_json(indent=2)
        args.output.write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
        return

    if args.text:
        print(doc.full_text)
        return

    tables = sum(len(p.tables) for p in doc.pages)
    ocr = sum(p.method == "ocr" for p in doc.pages)
    empty = sum(p.method == "empty" for p in doc.pages)
    print(f"title:    {doc.metadata.get('title', '-')}")
    print(f"author:   {doc.metadata.get('author', '-')}")
    print(f"pages:    {doc.page_count} ({ocr} OCR'd, {empty} empty)")
    print(f"tables:   {tables}")
    print(f"toc:      {len(doc.toc)} entries")
    for entry in doc.toc[:20]:
        print(f"  {'  ' * (entry.level - 1)}{entry.title} (p. {entry.page})")
    first = next((p for p in doc.pages if p.text), None)
    if first:
        print(f"\n--- page {first.number} ---\n{first.text[:1500]}")


if __name__ == "__main__":
    main()
