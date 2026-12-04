"""Find tables on a PDF page and convert them to Markdown.

Plain-text extraction scrambles tables ("Frame M Retainer Cover 18 (24) Back Cover ...").
Markdown keeps each row intact, which both the embedder and the LLM read reliably.

Two detectors, because neither wins everywhere (measured on our corpus):
- PyMuPDF `find_tables()` (primary): finds all columns of wide tables and detects header rows
  that sit outside the ruled grid.
- pdfplumber (fallback): catches small tables PyMuPDF misses; only kept where PyMuPDF found
  nothing, so a table is never stored twice.

The pure functions (`clean_cell`, `normalize_rows`, `table_to_markdown`, `overlap_ratio`,
`merge_tables`) work on plain values, so they can be unit-tested without a PDF.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import pymupdf
from pdfplumber.page import Page as PlumberPage

MIN_ROWS = 2  # header + at least one data row
MIN_COLS = 2  # 1-column "tables" are usually boxed warnings/notes, not data
DUPLICATE_OVERLAP = 0.3  # fallback table >= 30% inside a primary table = same table

Cell = str | None
BBox = tuple[float, float, float, float]  # (x0, top, x1, bottom) in PDF points


@dataclass(frozen=True, slots=True)
class ExtractedTable:
    """One table found on a page, ready to become its own chunk."""

    markdown: str
    bbox: BBox  # parser skips text inside this box so table content isn't stored twice
    n_rows: int
    n_cols: int


# --- Pure helpers ---------------------------------------------------------------------------


def clean_cell(cell: Cell) -> str:
    """Collapse whitespace/newlines to single spaces and escape Markdown pipes."""
    if cell is None:
        return ""
    return " ".join(cell.split()).replace("|", r"\|")


def normalize_rows(rows: Sequence[Sequence[Cell]]) -> list[list[str]]:
    """Clean cells, drop empty rows/columns, and pad ragged rows to equal width."""
    cleaned = [[clean_cell(cell) for cell in row] for row in rows]
    non_empty = [row for row in cleaned if any(row)]
    if not non_empty:
        return []

    width = max(len(row) for row in non_empty)
    padded = [row + [""] * (width - len(row)) for row in non_empty]
    keep_cols = [i for i in range(width) if any(row[i] for row in padded)]
    return [[row[i] for i in keep_cols] for row in padded]


def is_real_table(rows: list[list[str]]) -> bool:
    """Reject layout boxes that detectors mistake for tables."""
    return len(rows) >= MIN_ROWS and len(rows[0]) >= MIN_COLS


def rows_to_markdown(rows: list[list[str]]) -> str:
    """Render normalized rows as a Markdown table (first row = header)."""
    header, *body = rows
    lines = [_md_row(header), _md_row(["---"] * len(header))]
    lines.extend(_md_row(row) for row in body)
    return "\n".join(lines)


def table_to_markdown(rows: Sequence[Sequence[Cell]]) -> str | None:
    """Raw detector rows -> Markdown, or None if it isn't a real table."""
    normalized = normalize_rows(rows)
    return rows_to_markdown(normalized) if is_real_table(normalized) else None


def overlap_ratio(inner: BBox, outer: BBox) -> float:
    """Fraction of `inner`'s area that lies inside `outer` (0.0 to 1.0)."""
    width = min(inner[2], outer[2]) - max(inner[0], outer[0])
    height = min(inner[3], outer[3]) - max(inner[1], outer[1])
    area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    if width <= 0 or height <= 0 or area <= 0:
        return 0.0
    return (width * height) / area


def merge_tables(
    primary: list[ExtractedTable], fallback: list[ExtractedTable]
) -> list[ExtractedTable]:
    """Keep all primary tables, add fallback tables in regions primary missed; top-to-bottom."""
    extra = [
        table
        for table in fallback
        if all(overlap_ratio(table.bbox, p.bbox) < DUPLICATE_OVERLAP for p in primary)
    ]
    return sorted(primary + extra, key=lambda t: (t.bbox[1], t.bbox[0]))


# --- Detectors --------------------------------------------------------------------------------


def extract_page_tables(mu_page: pymupdf.Page, plumber_page: PlumberPage) -> list[ExtractedTable]:
    """All real tables on one page: PyMuPDF first, pdfplumber for anything it missed."""
    return merge_tables(_pymupdf_tables(mu_page), _pdfplumber_tables(plumber_page))


def _pymupdf_tables(page: pymupdf.Page) -> list[ExtractedTable]:
    tables: list[ExtractedTable] = []
    for found in page.find_tables().tables:
        rows = found.extract()
        bbox = _as_bbox(found.bbox)
        if found.header.external:  # header row sits above the grid: prepend it
            rows = [list(found.header.names), *rows]
            bbox = _union(bbox, _as_bbox(found.header.bbox))
        if table := _build(rows, bbox):
            tables.append(table)
    return tables


def _pdfplumber_tables(page: PlumberPage) -> list[ExtractedTable]:
    return [
        table
        for found in page.find_tables()
        if (table := _build(found.extract(), _as_bbox(found.bbox)))
    ]


def _build(raw_rows: Sequence[Sequence[Cell]], bbox: BBox) -> ExtractedTable | None:
    rows = normalize_rows(raw_rows)
    if not is_real_table(rows):
        return None
    return ExtractedTable(
        markdown=rows_to_markdown(rows), bbox=bbox, n_rows=len(rows), n_cols=len(rows[0])
    )


def _as_bbox(values: Sequence[float]) -> BBox:
    x0, top, x1, bottom = (float(v) for v in values)
    return (x0, top, x1, bottom)


def _union(a: BBox, b: BBox) -> BBox:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _md_row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"
