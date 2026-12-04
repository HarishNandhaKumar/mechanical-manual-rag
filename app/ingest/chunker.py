"""Split a ParsedDocument into retrieval chunks.

Rules:
- Text is grouped under its open headings (the "section") and packed into chunks of about
  `chunk_size` tokens, repeating about `overlap` tokens between neighbours so a fact on a
  boundary appears whole in at least one chunk.
- A chunk never crosses a page, so every chunk cites exactly one page.
- Each table is its own chunk. Tables too big for one chunk are split by rows, repeating the
  header row in every part.
- Chunk text starts with its section path, so the embedder and the LLM see the context.
- Headings nest by font size, like a book's contents: a new heading closes open headings of
  the same or smaller size. Bold body-size labels therefore become sub-sections under the
  real (bigger) heading instead of replacing it: "11.0 FASTENER TORQUE VALUES > Bolt Size".

Debug from the terminal:
    uv run python -m app.ingest.chunker data/raw/<file>.pdf --page 46
"""

import argparse
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.ingest.pdf_parser import ParsedDocument, ParsedPage, TextBlock, parse_pdf
from app.ingest.tables import ExtractedTable

DEFAULT_CHUNK_TOKENS = 350
DEFAULT_OVERLAP_TOKENS = 50
MAX_SECTION_PARTS = 3  # section path keeps the top heading + the last nested ones
SECTION_SEPARATOR = " > "
HEADING_SIZE_TOLERANCE = 0.5  # font sizes within 0.5 pt count as the same heading level
TABLE_HEADER_LINES = 2  # header row + "| --- |" separator
TOKEN_RE = re.compile(r"\w+|[^\w\s]")
LEADER_RE = re.compile(r"(?:\.\s?){4,}|_{4,}")  # ToC dot leaders, form-fill underscores

ChunkType = Literal["text", "table"]
TokenCounter = Callable[[str], int]
HeadingStack = list[tuple[float, str]]  # (font size, heading text), outermost first


def count_tokens(text: str) -> int:
    """Approximate tokens as words + punctuation marks.

    Slightly below what bge's WordPiece tokenizer counts (it splits rare words further),
    so a 350 target stays safely under the model's 512-token limit.
    """
    return len(TOKEN_RE.findall(text))


@dataclass(frozen=True, slots=True)
class Chunk:
    """One retrieval unit: embedded, searched, and cited as a single row."""

    chunk_index: int  # 0-based position within the document
    page_number: int  # 1-based, as a PDF viewer shows it
    chunk_type: ChunkType
    section: str  # heading path; "" before the first heading
    text: str  # section line + body: what gets embedded, searched and shown
    token_count: int


@dataclass(frozen=True, slots=True)
class _Piece:
    page_number: int
    chunk_type: ChunkType
    section: str
    body: str


# --- Headings and text cleanup --------------------------------------------------------------


def push_heading(stack: HeadingStack, font_size: float, text: str) -> HeadingStack:
    """Close open headings of the same or smaller size, then open this one."""
    kept = list(stack)
    while kept and kept[-1][0] <= font_size + HEADING_SIZE_TOLERANCE:
        kept.pop()
    return [*kept, (font_size, text)]


def section_path(stack: HeadingStack) -> str:
    """'Top > ... > Innermost', keeping the top heading and the innermost ones."""
    texts = [text for _, text in stack]
    if len(texts) > MAX_SECTION_PARTS:
        texts = [texts[0], *texts[-(MAX_SECTION_PARTS - 1) :]]
    return SECTION_SEPARATOR.join(texts)


def normalize_text(text: str) -> str:
    """Collapse dot leaders / underscore runs, which carry no meaning but inflate tokens."""
    return LEADER_RE.sub(" ... ", text)


# --- Packing ------------------------------------------------------------------------------


def _split_long_line(line: str, max_tokens: int, count: TokenCounter) -> list[str]:
    """Split a line that alone exceeds max_tokens into word groups; drop empty lines."""
    if not line:
        return []
    if count(line) <= max_tokens:
        return [line]
    parts: list[str] = []
    current: list[str] = []
    current_tokens = 0
    for word in line.split():
        tokens = count(word)
        if current and current_tokens + tokens > max_tokens:
            parts.append(" ".join(current))
            current, current_tokens = [], 0
        current.append(word)
        current_tokens += tokens
    if current:
        parts.append(" ".join(current))
    return parts


def _tail(units: list[str], max_tokens: int, count: TokenCounter) -> list[str]:
    """The last units whose total is <= max_tokens (the overlap for the next chunk)."""
    tail: list[str] = []
    total = 0
    for unit in reversed(units):
        tokens = count(unit)
        if total + tokens > max_tokens:
            break
        tail.insert(0, unit)
        total += tokens
    return tail


def pack_lines(
    lines: list[str], max_tokens: int, overlap: int, count: TokenCounter = count_tokens
) -> list[str]:
    """Greedily pack lines into chunks of <= max_tokens, repeating ~overlap tokens of tail."""
    units = [unit for line in lines for unit in _split_long_line(line.strip(), max_tokens, count)]
    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0
    for unit in units:
        tokens = count(unit)
        if current and current_tokens + tokens > max_tokens:
            chunks.append("\n".join(current))
            current = _tail(current, overlap, count)
            current_tokens = sum(count(u) for u in current)
            if current_tokens + tokens > max_tokens:  # overlap + this unit won't fit: drop overlap
                current, current_tokens = [], 0
        current.append(unit)
        current_tokens += tokens
    if current:
        chunks.append("\n".join(current))
    return chunks


def split_table(markdown: str, max_tokens: int, count: TokenCounter = count_tokens) -> list[str]:
    """Split a Markdown table by rows into parts of <= max_tokens, repeating the header."""
    lines = markdown.split("\n")
    header, rows = lines[:TABLE_HEADER_LINES], lines[TABLE_HEADER_LINES:]
    if count(markdown) <= max_tokens or not rows:
        return [markdown]

    header_tokens = count("\n".join(header))
    row_budget = max(max_tokens - header_tokens, max_tokens // 2)
    rows = [part for row in rows for part in _split_long_line(row, row_budget, count)]
    parts: list[str] = []
    current: list[str] = []
    current_tokens = header_tokens
    for row in rows:
        tokens = count(row)
        if current and current_tokens + tokens > max_tokens:
            parts.append("\n".join(header + current))
            current, current_tokens = [], header_tokens
        current.append(row)
        current_tokens += tokens
    if current:
        parts.append("\n".join(header + current))
    return parts


# --- Page-level logic -----------------------------------------------------------------------


def _reading_order(page: ParsedPage) -> list[TextBlock | ExtractedTable]:
    """Blocks and tables interleaved top-to-bottom, so a table follows its heading."""
    items: list[TextBlock | ExtractedTable] = [*page.blocks, *page.tables]
    return sorted(items, key=lambda item: (item.bbox[1], item.bbox[0]))


def _budget(section: str, chunk_size: int, count: TokenCounter) -> int:
    """Tokens left for the body once the section prefix is added (never below half)."""
    return max(chunk_size - count(section), chunk_size // 2)


def _with_section(section: str, body: str) -> str:
    return f"{section}\n\n{body}" if section else body


def _text_pieces(
    lines: list[str],
    page_number: int,
    section: str,
    chunk_size: int,
    overlap: int,
    count: TokenCounter,
) -> list[_Piece]:
    """Pack the buffered lines into text pieces, then empty the buffer."""
    if not lines:
        return []
    budget = _budget(section, chunk_size, count)
    bodies = pack_lines(lines, budget, min(overlap, budget // 2), count)
    lines.clear()
    return [_Piece(page_number, "text", section, body) for body in bodies]


def _chunk_page(
    page: ParsedPage, headings: HeadingStack, chunk_size: int, overlap: int, count: TokenCounter
) -> tuple[list[_Piece], HeadingStack]:
    """Chunk one page; returns its pieces and the headings still open at the page end."""
    pieces: list[_Piece] = []
    lines: list[str] = []

    for item in _reading_order(page):
        section = section_path(headings)
        if isinstance(item, ExtractedTable):
            pieces += _text_pieces(lines, page.page_number, section, chunk_size, overlap, count)
            budget = _budget(section, chunk_size, count)
            pieces += [
                _Piece(page.page_number, "table", section, part)
                for part in split_table(normalize_text(item.markdown), budget, count)
            ]
        elif item.is_heading:
            pieces += _text_pieces(lines, page.page_number, section, chunk_size, overlap, count)
            headings = push_heading(headings, item.font_size, " ".join(item.text.split()))
        else:
            lines.extend(normalize_text(item.text).split("\n"))

    section = section_path(headings)
    pieces += _text_pieces(lines, page.page_number, section, chunk_size, overlap, count)
    return pieces, headings


# --- Public API -----------------------------------------------------------------------------


def chunk_document(
    doc: ParsedDocument,
    chunk_size: int = DEFAULT_CHUNK_TOKENS,
    overlap: int = DEFAULT_OVERLAP_TOKENS,
    count: TokenCounter = count_tokens,
) -> list[Chunk]:
    """Turn a parsed PDF into an ordered list of chunks."""
    if not 0 <= overlap < chunk_size:
        raise ValueError("overlap must be >= 0 and smaller than chunk_size")

    pieces: list[_Piece] = []
    headings: HeadingStack = []  # carried across pages: a section can span pages, a chunk can't
    for page in doc.pages:
        page_pieces, headings = _chunk_page(page, headings, chunk_size, overlap, count)
        pieces.extend(page_pieces)

    chunks: list[Chunk] = []
    for index, piece in enumerate(pieces):
        text = _with_section(piece.section, piece.body)
        chunks.append(
            Chunk(
                chunk_index=index,
                page_number=piece.page_number,
                chunk_type=piece.chunk_type,
                section=piece.section,
                text=text,
                token_count=count(text),
            )
        )
    return chunks


def main() -> None:
    parser = argparse.ArgumentParser(description="Print the chunks of a PDF (or one page).")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--page", type=int, help="only show chunks from this 1-based page")
    args = parser.parse_args()

    chunks = chunk_document(parse_pdf(args.pdf))
    tokens = [c.token_count for c in chunks]
    tables = sum(c.chunk_type == "table" for c in chunks)
    print(
        f"{args.pdf.name}: {len(chunks)} chunks ({tables} table) | tokens "
        f"min={min(tokens, default=0)} avg={sum(tokens) // max(len(chunks), 1)} "
        f"max={max(tokens, default=0)}\n"
    )
    for chunk in chunks:
        if args.page is None or chunk.page_number == args.page:
            print(
                f"--- #{chunk.chunk_index} p{chunk.page_number} {chunk.chunk_type} "
                f"{chunk.token_count} tok ---\n{chunk.text}\n"
            )


if __name__ == "__main__":
    main()
