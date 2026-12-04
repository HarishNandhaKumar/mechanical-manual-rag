"""Tests for app.ingest.chunker.

Every test uses small hand-built pages instead of a PDF, so the suite runs in milliseconds
and works in CI, where the PDFs aren't downloaded.
"""

from pathlib import Path

import pytest

from app.ingest.chunker import (
    Chunk,
    chunk_document,
    count_tokens,
    normalize_text,
    pack_lines,
    push_heading,
    section_path,
    split_table,
)
from app.ingest.pdf_parser import ParsedDocument, ParsedPage, TextBlock
from app.ingest.tables import ExtractedTable

TABLE_MD = "| Part | Torque |\n| --- | --- |\n| Drain Plug | 30 (41) |"


# --- Builders: tiny fake pages ----------------------------------------------------------------


def _block(text: str, top: float, size: float = 10.0, heading: bool = False) -> TextBlock:
    return TextBlock(text=text, bbox=(0, top, 100, top + 10), font_size=size, is_heading=heading)


def _heading(text: str, top: float, size: float) -> TextBlock:
    return _block(text, top, size, heading=True)


def _table(markdown: str, top: float) -> ExtractedTable:
    return ExtractedTable(markdown=markdown, bbox=(0, top, 100, top + 50), n_rows=2, n_cols=2)


def _page(number: int, *items: TextBlock | ExtractedTable) -> ParsedPage:
    blocks = [item for item in items if isinstance(item, TextBlock)]
    tables = [item for item in items if isinstance(item, ExtractedTable)]
    return ParsedPage(page_number=number, blocks=blocks, tables=tables)


def _doc(*pages: ParsedPage) -> ParsedDocument:
    return ParsedDocument(path=Path("fake.pdf"), pages=list(pages))


def _body(chunk: Chunk) -> str:
    """Chunk text without its section prefix."""
    return chunk.text.split("\n\n", 1)[-1]


# --- Headings and cleanup ---------------------------------------------------------------------


def test_count_tokens_counts_words_and_punctuation() -> None:
    assert count_tokens("Tighten to 30 ft-lbf (41 N-m).") == 13


def test_same_size_heading_replaces_and_smaller_nests() -> None:
    stack = push_heading([], 14, "Manual")
    stack = push_heading(stack, 12, "11.0 Torque")
    stack = push_heading(stack, 9, "Stainless Steel")
    stack = push_heading(stack, 9, "Bolt Size")
    assert section_path(stack) == "Manual > 11.0 Torque > Bolt Size"


def test_bigger_heading_closes_nested_ones() -> None:
    stack = push_heading(push_heading(push_heading([], 14, "Manual"), 12, "11.0"), 9, "Bolt")
    assert section_path(push_heading(stack, 12, "12.0 Parts")) == "Manual > 12.0 Parts"


@pytest.mark.parametrize(
    ("new_size", "expected"),
    [
        (9.5, "B"),  # within 0.5 pt of 10.0: same level, replaces A
        (9.4, "A > B"),  # just outside the tolerance: smaller, nests under A
    ],
)
def test_heading_size_tolerance_boundary(new_size: float, expected: str) -> None:
    assert section_path(push_heading([(10.0, "A")], new_size, "B")) == expected


def test_push_heading_does_not_modify_its_input() -> None:
    stack = push_heading([], 12, "A")
    push_heading(stack, 12, "B")
    assert stack == [(12, "A")]


def test_section_path_keeps_top_and_innermost_parts() -> None:
    stack = [(14.0, "Manual"), (12.0, "Chapter"), (10.0, "Section"), (8.0, "Note")]
    assert section_path(stack) == "Manual > Section > Note"
    assert section_path([]) == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Safety ........ 2", "Safety  ... 2"),
        ("Name ______", "Name  ... "),
        ("Gap 1.5 mm. Done.", "Gap 1.5 mm. Done."),  # ordinary dots are left alone
    ],
)
def test_normalize_text_collapses_leaders(raw: str, expected: str) -> None:
    assert normalize_text(raw) == expected


# --- Packing ----------------------------------------------------------------------------------


def test_pack_lines_repeats_overlap() -> None:
    lines = ["a b c", "d e f", "g h i"]
    assert pack_lines(lines, max_tokens=6, overlap=3) == ["a b c\nd e f", "d e f\ng h i"]


def test_pack_lines_without_overlap() -> None:
    lines = ["a b c", "d e f", "g h i"]
    assert pack_lines(lines, max_tokens=6, overlap=0) == ["a b c\nd e f", "g h i"]


def test_pack_lines_splits_a_line_longer_than_the_budget() -> None:
    lines = ["one two three four five six seven eight"]
    expected = ["one two three", "four five six", "seven eight"]
    assert pack_lines(lines, max_tokens=3, overlap=0) == expected


def test_pack_lines_drops_blank_lines() -> None:
    assert pack_lines(["   ", "a b", ""], max_tokens=10, overlap=0) == ["a b"]


def test_split_table_leaves_a_small_table_unchanged() -> None:
    assert split_table(TABLE_MD, max_tokens=100) == [TABLE_MD]


def test_split_table_repeats_the_header_in_every_part() -> None:
    parts = split_table("| H |\n| --- |\n| r1 x |\n| r2 y |", max_tokens=12)
    assert parts == ["| H |\n| --- |\n| r1 x |", "| H |\n| --- |\n| r2 y |"]
    assert all(count_tokens(part) <= 12 for part in parts)


# --- Whole documents --------------------------------------------------------------------------


def test_text_before_a_heading_keeps_the_old_section() -> None:
    page = _page(
        1, _heading("A", 10, 12), _block("alpha", 20), _heading("B", 30, 12), _block("beta", 40)
    )
    chunks = chunk_document(_doc(page))
    assert [(c.section, _body(c)) for c in chunks] == [("A", "alpha"), ("B", "beta")]


def test_chunks_never_cross_pages_but_sections_carry_over() -> None:
    doc = _doc(
        _page(1, _heading("Manual", 10, 14), _heading("1 Pump", 20, 12), _block("Prime it.", 30)),
        _page(2, _block("Open the valve.", 10)),
    )
    chunks = chunk_document(doc)
    assert [(c.page_number, c.section, _body(c)) for c in chunks] == [
        (1, "Manual > 1 Pump", "Prime it."),
        (2, "Manual > 1 Pump", "Open the valve."),
    ]


def test_table_is_its_own_chunk_under_the_heading_above_it() -> None:
    # items given out of order on purpose: the chunker must sort them top-to-bottom
    page = _page(5, _block("Note after.", 300), _table(TABLE_MD, 200), _heading("Torque", 100, 12))
    chunks = chunk_document(_doc(page))
    assert [(c.chunk_type, _body(c)) for c in chunks] == [
        ("table", TABLE_MD),
        ("text", "Note after."),
    ]
    assert all(c.section == "Torque" and c.page_number == 5 for c in chunks)


def test_chunk_fields_are_consistent_and_within_budget() -> None:
    lines = [_block(f"line {i} has words", 20 + i) for i in range(40)]
    chunks = chunk_document(_doc(_page(1, _heading("S", 10, 12), *lines)), chunk_size=30, overlap=5)
    assert len(chunks) > 1
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    for chunk in chunks:
        assert chunk.text == f"S\n\n{_body(chunk)}"
        assert chunk.token_count == count_tokens(chunk.text) <= 30


def test_text_before_any_heading_has_no_prefix() -> None:
    chunks = chunk_document(_doc(_page(1, _block("Cover text", 10))))
    assert (chunks[0].section, chunks[0].text) == ("", "Cover text")


def test_empty_page_gives_no_chunks() -> None:
    assert chunk_document(_doc(_page(1))) == []


@pytest.mark.parametrize("overlap", [-1, 350, 400])
def test_invalid_overlap_is_rejected(overlap: int) -> None:
    with pytest.raises(ValueError, match="overlap"):
        chunk_document(_doc(), chunk_size=350, overlap=overlap)


def test_consecutive_text_chunks_share_overlap_lines() -> None:
    lines = [_block(f"line {i} has words", 20 + i) for i in range(40)]  # 4 tokens each
    chunks = chunk_document(_doc(_page(1, *lines)), chunk_size=30, overlap=10)
    assert len(chunks) > 2
    for first, second in zip(chunks, chunks[1:], strict=False):
        # overlap of 10 tokens = the last 2 four-token lines of the previous chunk
        assert first.text.splitlines()[-2:] == second.text.splitlines()[:2]


def test_big_table_in_a_document_is_split_without_losing_rows() -> None:
    rows = [f"| bolt {i} | {i * 10} (ft-lbf) |" for i in range(30)]
    markdown = "\n".join(["| Bolt | Torque |", "| --- | --- |", *rows])
    page = _page(1, _heading("Torque", 10, 12), _table(markdown, 50))
    chunks = chunk_document(_doc(page), chunk_size=60, overlap=5)
    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.chunk_type == "table" and chunk.section == "Torque"
        assert _body(chunk).startswith("| Bolt | Torque |\n| --- | --- |\n")
        assert chunk.token_count <= 60
    kept_rows = [line for chunk in chunks for line in _body(chunk).splitlines()[2:]]
    assert kept_rows == rows  # every row exactly once, in order


def test_dot_leaders_are_cleaned_in_chunk_text() -> None:
    chunks = chunk_document(_doc(_page(1, _block("Safety ........ 2", 10))))
    assert chunks[0].text == "Safety  ... 2"
