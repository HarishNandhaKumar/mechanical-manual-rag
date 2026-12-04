"""Tests for app.ingest.tables.

Unit tests use made-up rows (always run). Integration tests use the real Blackmer torque table
on page 46; they skip automatically when the PDF isn't downloaded (e.g. in CI).
"""

from pathlib import Path

import pdfplumber
import pymupdf
import pytest

from app.ingest.tables import (
    Cell,
    ExtractedTable,
    clean_cell,
    extract_page_tables,
    merge_tables,
    normalize_rows,
    overlap_ratio,
    table_to_markdown,
)

BLACKMER_PDF = Path(__file__).parents[1] / "data/raw/pump-blackmer-centrifugal-1301-c00.pdf"
TORQUE_PAGE = 46  # 1-based, as a PDF viewer shows it


# --- Unit tests: pure helpers ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, ""),
        ("  13 (1.5) ", "13 (1.5)"),
        ("Steel Grade 5\nin-lbf  (N-m)", "Steel Grade 5 in-lbf (N-m)"),
        ("Nut|Bolt", r"Nut\|Bolt"),
    ],
)
def test_clean_cell(raw: Cell, expected: str) -> None:
    assert clean_cell(raw) == expected


def test_normalize_rows_drops_empty_rows_and_columns_and_pads_ragged_rows() -> None:
    rows: list[list[Cell]] = [["Part", None, "Torque"], ["Nut", None], [None, None, None]]
    assert normalize_rows(rows) == [["Part", "Torque"], ["Nut", ""]]


def test_table_to_markdown_renders_header_separator_and_body() -> None:
    markdown = table_to_markdown([["Item", "Torque"], ["Drain Plug", "30 (41)"]])
    assert markdown == "| Item | Torque |\n| --- | --- |\n| Drain Plug | 30 (41) |"


@pytest.mark.parametrize(
    "rows",
    [
        [],  # nothing found
        [["Header only", "x"]],  # no data row
        [["Just one column"], ["WARNING"]],  # boxed note, not a table
        [[None, None], ["", " "]],  # all empty
    ],
)
def test_table_to_markdown_rejects_non_tables(rows: list[list[Cell]]) -> None:
    assert table_to_markdown(rows) is None


def test_overlap_ratio() -> None:
    assert overlap_ratio((0, 0, 10, 10), (0, 0, 100, 100)) == 1.0  # fully inside
    assert overlap_ratio((0, 0, 10, 10), (5, 0, 100, 100)) == 0.5  # half inside
    assert overlap_ratio((0, 0, 10, 10), (20, 20, 30, 30)) == 0.0  # disjoint


def _table(bbox: tuple[float, float, float, float]) -> ExtractedTable:
    return ExtractedTable(markdown="| a | b |", bbox=bbox, n_rows=2, n_cols=2)


def test_merge_tables_drops_duplicates_and_sorts_top_to_bottom() -> None:
    primary = _table((0, 300, 100, 400))
    duplicate = _table((0, 310, 100, 390))  # inside primary -> same table, dropped
    missed = _table((0, 50, 100, 150))  # region primary missed -> kept, and comes first
    assert merge_tables([primary], [duplicate, missed]) == [missed, primary]


# --- Integration tests: real torque table (Blackmer 1301-C00, page 46) ----------------------


@pytest.fixture(scope="module")
def torque_tables() -> list[ExtractedTable]:
    if not BLACKMER_PDF.exists():
        pytest.skip(f"{BLACKMER_PDF.name} not downloaded (see data/raw/manifest.csv)")
    with pymupdf.open(BLACKMER_PDF) as doc, pdfplumber.open(BLACKMER_PDF) as plumber:
        return extract_page_tables(doc[TORQUE_PAGE - 1], plumber.pages[TORQUE_PAGE - 1])


def test_torque_page_has_two_tables(torque_tables: list[ExtractedTable]) -> None:
    assert len(torque_tables) == 2


def test_small_table_rows(torque_tables: list[ExtractedTable]) -> None:
    assert "| Frame S Retainer Cover | 13 (1.5) |" in torque_tables[0].markdown.splitlines()


def test_torque_table_keeps_all_four_columns_and_header(
    torque_tables: list[ExtractedTable],
) -> None:
    """Regression: pdfplumber alone found only 2 of these 4 columns."""
    table = torque_tables[1]
    assert (table.n_rows, table.n_cols) == (28, 4)
    assert table.markdown.splitlines()[0] == (
        "| Bolt Size | Item | Steel Grade 5 ft-lbf (N-m) | Stainless Steel ft-lbf (N-m) |"
    )


@pytest.mark.parametrize(
    "row",
    [
        "| .62 -11 | Casings | 150 (203) | 100 (136) |",
        "| .75 -10 | Casing Feet | 260 (352) | 175 (237) |",
        "| .75-14 NPT | Drain Plug | 30 (41) |  |",
    ],
)
def test_torque_table_known_rows(torque_tables: list[ExtractedTable], row: str) -> None:
    assert row in torque_tables[1].markdown.splitlines()
