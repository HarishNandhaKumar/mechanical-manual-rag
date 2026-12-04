"""Parse a PDF into pages of text blocks (with heading flags) and Markdown tables.

PyMuPDF gives text with font size/bold info (for heading detection). Tables come from
`tables.py` (PyMuPDF primary, pdfplumber fallback). Both libraries use PDF points with a
top-left origin, so their boxes line up.

Output is a `ParsedDocument`; the chunker consumes this and never touches raw PDFs.

Debug a page from the terminal:
    uv run python -m app.ingest.pdf_parser data/raw/<file>.pdf --page 46
"""

import argparse
import re
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pdfplumber
import pymupdf

from app.ingest.tables import BBox, ExtractedTable, extract_page_tables

HEADING_SIZE_RATIO = 1.15  # heading if font >= 1.15x body size ...
HEADING_MAX_CHARS = 100  # ... and short
REPEATED_PAGE_RATIO = 0.5  # text on >= 50% of pages = header/footer
MIN_PAGES_FOR_REPEAT_FILTER = 4  # too few pages to tell furniture from content
BOLD_FLAG = 16  # PyMuPDF span flag bit for bold
DEFAULT_BODY_SIZE = 10.0
TEXT_FLAGS = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES  # skip image data (faster)

RawPage = dict[str, Any]  # PyMuPDF get_text("dict") output


@dataclass(frozen=True, slots=True)
class TextBlock:
    """A paragraph-like block of text on a page."""

    text: str
    bbox: BBox
    font_size: float
    is_heading: bool


@dataclass(frozen=True, slots=True)
class ParsedPage:
    """Everything extracted from one page."""

    page_number: int  # 1-based, as a PDF viewer shows it; used in citations
    blocks: list[TextBlock]
    tables: list[ExtractedTable]


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    """A whole PDF, page by page."""

    path: Path
    pages: list[ParsedPage]

    @property
    def page_count(self) -> int:
        return len(self.pages)


def parse_pdf(path: Path) -> ParsedDocument:
    """Parse every page of a PDF into text blocks and tables."""
    with pymupdf.open(path) as doc, pdfplumber.open(path) as plumber:
        raw_pages: list[RawPage] = [
            page.get_text("dict", flags=TEXT_FLAGS, sort=True) for page in doc
        ]
        body_size = body_font_size(raw_pages)
        pages = [
            _parse_page(raw, doc[i], plumber.pages[i], i + 1, body_size)
            for i, raw in enumerate(raw_pages)
        ]
    return ParsedDocument(path=path, pages=drop_repeated_blocks(pages))


def body_font_size(raw_pages: list[RawPage]) -> float:
    """Most common font size in the document, weighted by number of characters."""
    sizes: Counter[float] = Counter()
    for raw in raw_pages:
        for span in _iter_spans(raw):
            sizes[round(span["size"], 1)] += len(span["text"].strip())
    return sizes.most_common(1)[0][0] if sizes else DEFAULT_BODY_SIZE


def is_heading(text: str, font_size: float, all_bold: bool, body_size: float) -> bool:
    """Short, letter-containing, non-sentence text that is bigger than body or fully bold."""
    if len(text) > HEADING_MAX_CHARS or text.endswith(".") or not any(c.isalpha() for c in text):
        return False
    return font_size >= body_size * HEADING_SIZE_RATIO or (all_bold and font_size >= body_size)


def center_inside(inner: BBox, outer: BBox) -> bool:
    """True if the centre point of `inner` lies within `outer`."""
    cx, cy = (inner[0] + inner[2]) / 2, (inner[1] + inner[3]) / 2
    return outer[0] <= cx <= outer[2] and outer[1] <= cy <= outer[3]


def drop_repeated_blocks(pages: list[ParsedPage]) -> list[ParsedPage]:
    """Remove running headers/footers: text that repeats on most pages (digits ignored)."""
    if len(pages) < MIN_PAGES_FOR_REPEAT_FILTER:
        return pages
    page_hits = Counter(
        key for page in pages for key in {_furniture_key(b.text) for b in page.blocks}
    )
    min_hits = REPEATED_PAGE_RATIO * len(pages)
    repeated = {key for key, hits in page_hits.items() if hits >= min_hits}
    return [
        replace(page, blocks=[b for b in page.blocks if _furniture_key(b.text) not in repeated])
        for page in pages
    ]


def _parse_page(
    raw: RawPage,
    mu_page: pymupdf.Page,
    plumber_page: pdfplumber.page.Page,
    page_number: int,
    body_size: float,
) -> ParsedPage:
    tables = extract_page_tables(mu_page, plumber_page)
    blocks = _text_blocks(raw, body_size, exclude=[t.bbox for t in tables])
    return ParsedPage(page_number=page_number, blocks=blocks, tables=tables)


def _text_blocks(raw: RawPage, body_size: float, exclude: list[BBox]) -> list[TextBlock]:
    """Build text blocks, dropping individual lines that sit inside a table (already stored).

    Filtering per line, not per block: PyMuPDF often groups a whole table region into one
    block, and a partially detected table would otherwise take its undetected columns with it.
    """
    blocks: list[TextBlock] = []
    for block in raw.get("blocks", []):
        if block.get("type") != 0:  # 0 = text, 1 = image
            continue
        lines = [
            line
            for line in block["lines"]
            if _line_text(line)
            and not any(center_inside(_as_bbox(line["bbox"]), b) for b in exclude)
        ]
        if not lines:
            continue
        spans = [s for line in lines for s in line["spans"] if s["text"].strip()]
        text = "\n".join(_line_text(line) for line in lines)
        size = max(s["size"] for s in spans)
        all_bold = all(s["flags"] & BOLD_FLAG for s in spans)
        blocks.append(
            TextBlock(
                text=text,
                bbox=_lines_bbox(lines),
                font_size=round(size, 1),
                is_heading=is_heading(text, size, all_bold, body_size),
            )
        )
    return blocks


def _line_text(line: dict[str, Any]) -> str:
    return "".join(span["text"] for span in line["spans"]).strip()


def _as_bbox(values: list[float]) -> BBox:
    x0, top, x1, bottom = (float(v) for v in values)
    return (x0, top, x1, bottom)


def _lines_bbox(lines: list[dict[str, Any]]) -> BBox:
    boxes = [_as_bbox(line["bbox"]) for line in lines]
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def _iter_spans(raw: RawPage) -> list[dict[str, Any]]:
    return [
        span
        for block in raw.get("blocks", [])
        if block.get("type") == 0
        for line in block["lines"]
        for span in line["spans"]
    ]


def _furniture_key(text: str) -> str:
    """Normalize so 'Page 7 of 56' and 'Page 12 of 56' compare equal."""
    return re.sub(r"\d+", "#", " ".join(text.lower().split()))


def main() -> None:
    parser = argparse.ArgumentParser(description="Print the parsed content of one PDF page.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--page", type=int, default=1, help="1-based page number")
    args = parser.parse_args()

    doc = parse_pdf(args.pdf)
    page = doc.pages[args.page - 1]
    print(
        f"{args.pdf.name}: {doc.page_count} pages | page {page.page_number}: "
        f"{len(page.blocks)} blocks, {len(page.tables)} tables\n"
    )
    for block in page.blocks:
        tag = "## " if block.is_heading else ""
        print(f"{tag}{block.text}\n")
    for i, table in enumerate(page.tables, start=1):
        print(f"[table {i}: {table.n_rows}x{table.n_cols}]\n{table.markdown}\n")


if __name__ == "__main__":
    main()
