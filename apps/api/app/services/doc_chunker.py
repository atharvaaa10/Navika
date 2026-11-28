"""Pure page-aware prose and table chunking for mutual fund documents."""

import re
from dataclasses import dataclass

from app.core.constants import (
    CHUNK_MAX_CHARS,
    CHUNK_OVERLAP_CHARS,
    CHUNK_TARGET_CHARS,
    DOCUMENT_MAX_CHUNKS,
    TABLE_CHUNK_TARGET_CHARS,
)
from app.services.doc_pdf import DocumentExtractionError

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class ChunkPageInput:
    """Cleaned prose text and structured tables for one page."""

    page_number: int
    prose_text: str
    tables: list[list[list[str]]]


@dataclass(frozen=True)
class DocumentChunkData:
    """Single deterministic output chunk ready for bulk persistence."""

    chunk_index: int
    page_number: int
    chunk_type: str  # "text" | "table"
    section: str | None
    content: str
    char_count: int


def _is_heading_line(line: str) -> bool:
    """Heuristic for short section headings (<= 80 chars, ALL CAPS, colon-ended, or short title)."""
    stripped = line.strip()
    if not stripped or len(stripped) > 80:
        return False
    if "|" in stripped:
        return False
    has_alpha = any(c.isalpha() for c in stripped)
    if not has_alpha:
        return False
    if stripped.endswith(":"):
        return True
    if stripped == stripped.upper():
        return True
    words = stripped.split()
    return (
        1 <= len(words) <= 5
        and len(stripped) <= 50
        and stripped[0].isupper()
        and not stripped.endswith(".")
        and not any(c.isdigit() for c in stripped)
        and ":" not in stripped
        and "%" not in stripped
    )


def _last_heading_in_text(text: str, current_section: str | None) -> str | None:
    """Scan lines in text to find the most recent section heading."""
    section = current_section
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if _is_heading_line(line):
            section = line.rstrip(":").strip() or line
    return section


def _split_long_unit_word_boundary(unit: str, max_chars: int) -> list[str]:
    """Split a single unit exceeding max_chars cleanly at word boundaries."""
    parts: list[str] = []
    remaining = unit.strip()
    while remaining:
        if len(remaining) <= max_chars:
            parts.append(remaining)
            break
        # Find last whitespace within max_chars
        cut = remaining.rfind(" ", 0, max_chars + 1)
        if cut <= 0:
            # No space inside limit: hard slice single continuous token
            parts.append(remaining[:max_chars])
            remaining = remaining[max_chars:].lstrip()
        else:
            parts.append(remaining[:cut].rstrip())
            remaining = remaining[cut:].lstrip()
    return parts


def _split_into_sentences(text: str) -> list[str]:
    """Split paragraph text into whole sentences."""
    cleaned = text.strip()
    if not cleaned:
        return []
    raw_sentences = _SENTENCE_SPLIT_RE.split(cleaned)
    return [s.strip() for s in raw_sentences if s.strip()]


def _chunk_prose(
    prose_text: str,
    page_number: int,
    starting_section: str | None,
    target_chars: int = CHUNK_TARGET_CHARS,
    max_chars: int = CHUNK_MAX_CHARS,
    overlap_chars: int = CHUNK_OVERLAP_CHARS,
) -> tuple[list[tuple[str, str | None]], str | None]:
    """Split prose on one page into bounded overlapping text chunks with section labels."""
    stripped = prose_text.strip()
    if not stripped:
        return [], starting_section

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", stripped) if p.strip()]
    units: list[
        tuple[str, str, str | None, bool]
    ] = []  # (text, sep_before, section_after, is_hard)
    current_section = starting_section

    for p_idx, para in enumerate(paragraphs):
        current_section = _last_heading_in_text(para, current_section)
        sentences = _split_into_sentences(para) or [para]
        for s_idx, sent in enumerate(sentences):
            sep = "\n\n" if (p_idx > 0 and s_idx == 0) else " "
            if len(sent) <= max_chars:
                units.append((sent, sep, current_section, False))
            else:
                for sub_idx, part in enumerate(_split_long_unit_word_boundary(sent, max_chars)):
                    sub_sep = sep if sub_idx == 0 else " "
                    units.append((part, sub_sep, current_section, True))

    chunks: list[tuple[str, str | None]] = []
    current_units: list[tuple[str, str, bool]] = []  # (unit_text, sep_before, was_hard)
    current_chunk_section: str | None = None

    def _render(items: list[tuple[str, str, bool]]) -> str:
        if not items:
            return ""
        parts = [items[0][0]]
        for t, s, _ in items[1:]:
            parts.append(s)
            parts.append(t)
        return "".join(parts)

    def _joined_len(items: list[tuple[str, str, bool]]) -> int:
        if not items:
            return 0
        return len(items[0][0]) + sum(len(s) + len(t) for t, s, _ in items[1:])

    for idx, (unit_text, sep_before, unit_sec, is_hard) in enumerate(units):
        candidate_len = (
            (_joined_len(current_units) + len(sep_before) + len(unit_text))
            if current_units
            else len(unit_text)
        )

        should_flush = bool(current_units) and (
            candidate_len > max_chars
            or (_joined_len(current_units) >= target_chars)
            or (
                candidate_len > target_chars
                and _joined_len(current_units) >= (target_chars * 3) // 4
            )
        )
        if should_flush:
            chunk_str = _render(current_units)
            chunks.append((chunk_str, current_chunk_section))

            overlap_items: list[tuple[str, str, bool]] = []
            running_overlap = 0
            for prev_t, prev_sep, prev_hard in reversed(current_units):
                if prev_hard:
                    break
                added = len(prev_t) + (len(overlap_items[0][1]) if overlap_items else 0)
                if running_overlap + added <= overlap_chars:
                    overlap_items.insert(0, (prev_t, prev_sep, prev_hard))
                    running_overlap += added
                else:
                    break

            if overlap_items:
                test_len = _joined_len(overlap_items) + len(sep_before) + len(unit_text)
                if test_len > max_chars:
                    overlap_items = []

            current_units = overlap_items
            if current_units:
                current_chunk_section = _last_heading_in_text(
                    _render(current_units), current_chunk_section
                )
            else:
                current_chunk_section = unit_sec

        if not current_units:
            current_chunk_section = unit_sec
        elif unit_sec is not None:
            current_chunk_section = unit_sec

        current_units.append((unit_text, sep_before, is_hard))

        if idx == len(units) - 1 and current_units:
            chunks.append((_render(current_units), current_chunk_section))
            current_units = []

    if current_units:
        chunks.append((_render(current_units), current_chunk_section))

    return chunks, current_section


def _chunk_table(
    rows: list[list[str]],
    section: str | None,
    target_chars: int = TABLE_CHUNK_TARGET_CHARS,
) -> list[tuple[str, str | None]]:
    """Convert a structured table into text chunks splitting strictly between rows with repeated header."""
    if not rows:
        return []

    formatted_rows = [
        " | ".join(cell.strip() for cell in r) for r in rows if any(c.strip() for c in r)
    ]
    if not formatted_rows:
        return []

    full_text = "\n".join(formatted_rows)
    if len(full_text) <= target_chars or len(formatted_rows) == 1:
        return [(full_text, section)]

    header = formatted_rows[0]
    data_rows = formatted_rows[1:]

    chunks: list[tuple[str, str | None]] = []
    current_lines: list[str] = [header]

    for row_line in data_rows:
        candidate_len = sum(len(ln) for ln in current_lines) + len(current_lines) + len(row_line)
        if len(current_lines) > 1 and candidate_len > target_chars:
            chunks.append(("\n".join(current_lines), section))
            current_lines = [header, row_line]
        else:
            current_lines.append(row_line)

    if len(current_lines) > 1:
        chunks.append(("\n".join(current_lines), section))

    return chunks


def chunk_document_pages(
    pages: list[ChunkPageInput],
    *,
    target_chars: int = CHUNK_TARGET_CHARS,
    max_chars: int = CHUNK_MAX_CHARS,
    overlap_chars: int = CHUNK_OVERLAP_CHARS,
    table_target_chars: int = TABLE_CHUNK_TARGET_CHARS,
    max_chunks: int = DOCUMENT_MAX_CHUNKS,
) -> list[DocumentChunkData]:
    """Chunk cleaned pages into ordered text and table chunks without mixing pages."""
    results: list[DocumentChunkData] = []
    chunk_index = 0
    running_section: str | None = None

    for page in sorted(pages, key=lambda p: p.page_number):
        prose_chunks, running_section = _chunk_prose(
            prose_text=page.prose_text,
            page_number=page.page_number,
            starting_section=running_section,
            target_chars=target_chars,
            max_chars=max_chars,
            overlap_chars=overlap_chars,
        )
        # Skip standalone caption-only prose stubs on pages that also carry tables
        # (their heading text is already attached via `section` on each table chunk)
        emit_prose = not (
            len(prose_chunks) == 1 and page.tables and _is_heading_line(prose_chunks[0][0])
        )
        if not emit_prose:
            prose_chunks = []
        for text_content, sec in prose_chunks:
            if not text_content.strip():
                continue
            chunk_index += 1
            if chunk_index > max_chunks:
                raise DocumentExtractionError(
                    "TOO_MANY_CHUNKS",
                    f"Document exceeded maximum chunk limit of {max_chunks}",
                )
            results.append(
                DocumentChunkData(
                    chunk_index=chunk_index - 1,
                    page_number=page.page_number,
                    chunk_type="text",
                    section=sec,
                    content=text_content,
                    char_count=len(text_content),
                )
            )

        for tbl_rows in page.tables:
            tbl_chunks = _chunk_table(
                rows=tbl_rows,
                section=running_section,
                target_chars=table_target_chars,
            )
            for tbl_content, sec in tbl_chunks:
                if not tbl_content.strip():
                    continue
                chunk_index += 1
                if chunk_index > max_chunks:
                    raise DocumentExtractionError(
                        "TOO_MANY_CHUNKS",
                        f"Document exceeded maximum chunk limit of {max_chunks}",
                    )
                results.append(
                    DocumentChunkData(
                        chunk_index=chunk_index - 1,
                        page_number=page.page_number,
                        chunk_type="table",
                        section=sec,
                        content=tbl_content,
                        char_count=len(tbl_content),
                    )
                )

    return results
