"""Offline PDF inspection service running Phase 8 extraction, cleanup, and chunking."""

from dataclasses import dataclass
from pathlib import Path
from statistics import median

from app.core.constants import DOCUMENT_MIN_CHARS_PER_PAGE
from app.services.doc_chunker import ChunkPageInput, DocumentChunkData, chunk_document_pages
from app.services.doc_pdf import extract_raw_pdf_pages
from app.services.doc_text import (
    clean_page_text,
    find_repeated_headers_footers,
    strip_repeated_headers_footers,
)


@dataclass(frozen=True)
class ChunkPreview:
    """Truncated chunk preview for terminal inspection."""

    chunk_index: int
    page_number: int
    chunk_type: str
    section: str | None
    char_count: int
    preview: str


@dataclass(frozen=True)
class DocumentInspectionReport:
    """Summary statistics and previews produced by Phase 8 offline inspection."""

    file_name: str
    page_count: int
    avg_chars_per_page: float
    table_count: int
    chunk_count: int
    text_chunk_count: int
    table_chunk_count: int
    chunk_size_min: int
    chunk_size_median: float
    chunk_size_max: int
    pages_without_text: tuple[int, ...]
    removed_headers_footers: tuple[str, ...]
    first_chunks: tuple[ChunkPreview, ...]
    table_chunks: tuple[ChunkPreview, ...]
    warnings: tuple[str, ...]


def _trim_preview(text: str, limit: int = 500) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "... [trimmed]"


def _to_preview(chunk: DocumentChunkData) -> ChunkPreview:
    return ChunkPreview(
        chunk_index=chunk.chunk_index,
        page_number=chunk.page_number,
        chunk_type=chunk.chunk_type,
        section=chunk.section,
        char_count=chunk.char_count,
        preview=_trim_preview(chunk.content, 500),
    )


def inspect_pdf_bytes(
    pdf_bytes: bytes, *, file_name: str = "document.pdf"
) -> DocumentInspectionReport:
    """Run Phase 8 extraction, cleaning, and chunking on raw PDF bytes without DB or network."""
    extracted_pages, avg_chars = extract_raw_pdf_pages(pdf_bytes)
    page_count = len(extracted_pages)
    table_count = sum(len(page.tables) for page in extracted_pages)

    pages_without_text = tuple(
        page.page_number
        for page in extracted_pages
        if not page.prose_text.strip() and not page.tables
    )

    cleaned_raw_prose = [clean_page_text(p.prose_text) for p in extracted_pages]
    removed_hf = tuple(find_repeated_headers_footers(cleaned_raw_prose))
    cleaned_prose_list = strip_repeated_headers_footers(cleaned_raw_prose)

    chunk_inputs: list[ChunkPageInput] = []
    for ext_page, clean_prose in zip(extracted_pages, cleaned_prose_list, strict=True):
        cleaned_tables = [
            [[clean_page_text(cell) for cell in row] for row in tbl] for tbl in ext_page.tables
        ]
        chunk_inputs.append(
            ChunkPageInput(
                page_number=ext_page.page_number,
                prose_text=clean_prose,
                tables=cleaned_tables,
            )
        )

    chunks = chunk_document_pages(chunk_inputs)
    sizes = [c.char_count for c in chunks]
    text_chunk_count = sum(1 for c in chunks if c.chunk_type == "text")
    table_chunk_count = sum(1 for c in chunks if c.chunk_type == "table")

    warnings: list[str] = []
    if len(pages_without_text) == page_count or avg_chars == 0.0:
        warnings.append("no extractable text: probably scanned")
    elif avg_chars < DOCUMENT_MIN_CHARS_PER_PAGE:
        warnings.append(
            f"low extractable text ({avg_chars:.1f} chars/page < {DOCUMENT_MIN_CHARS_PER_PAGE}): "
            "may be scanned or mostly images; ingestion would fail with DOCUMENT_NO_TEXT"
        )
    if pages_without_text and len(pages_without_text) < page_count:
        warnings.append(
            "pages with no extractable text: " + ", ".join(str(p) for p in pages_without_text)
        )
    if not chunks and avg_chars >= DOCUMENT_MIN_CHARS_PER_PAGE:
        warnings.append("no usable text or table chunks remained after cleaning")

    return DocumentInspectionReport(
        file_name=file_name,
        page_count=page_count,
        avg_chars_per_page=avg_chars,
        table_count=table_count,
        chunk_count=len(chunks),
        text_chunk_count=text_chunk_count,
        table_chunk_count=table_chunk_count,
        chunk_size_min=min(sizes) if sizes else 0,
        chunk_size_median=float(median(sizes)) if sizes else 0.0,
        chunk_size_max=max(sizes) if sizes else 0,
        pages_without_text=pages_without_text,
        removed_headers_footers=removed_hf,
        first_chunks=tuple(_to_preview(c) for c in chunks[:5]),
        table_chunks=tuple(_to_preview(c) for c in chunks if c.chunk_type == "table"),
        warnings=tuple(warnings),
    )


def format_inspection_report(report: DocumentInspectionReport) -> str:
    """Format an inspection report as plain deterministic text for CLI output."""
    lines = [
        f"Document inspection: {report.file_name}",
        f"  page_count: {report.page_count}",
        f"  avg_chars_per_page: {report.avg_chars_per_page:.1f}",
        f"  tables_detected: {report.table_count}",
        (
            f"  chunk_count: {report.chunk_count} "
            f"(text={report.text_chunk_count}, table={report.table_chunk_count})"
        ),
        (
            f"  chunk_size_chars: min={report.chunk_size_min}, "
            f"median={report.chunk_size_median:.1f}, max={report.chunk_size_max}"
        ),
        (
            "  pages_with_no_text: "
            + (", ".join(str(p) for p in report.pages_without_text) or "none")
        ),
        (
            "  removed_headers_footers: "
            + ("; ".join(repr(h) for h in report.removed_headers_footers) or "none")
        ),
    ]
    if report.warnings:
        lines.append("  warnings:")
        for w in report.warnings:
            lines.append(f"    - {w}")
    else:
        lines.append("  warnings: none")

    lines.append("\n--- First 5 chunks (trimmed to 500 chars) ---")
    if not report.first_chunks:
        lines.append("  (none)")
    for ch in report.first_chunks:
        lines.append(
            f"  [chunk {ch.chunk_index} | p.{ch.page_number} | {ch.chunk_type} | "
            f"section={ch.section or '-'} | len={ch.char_count}]"
        )
        lines.append(f"  {ch.preview}")

    lines.append("\n--- Table chunks (trimmed to 500 chars) ---")
    if not report.table_chunks:
        lines.append("  (none)")
    for ch in report.table_chunks:
        lines.append(
            f"  [chunk {ch.chunk_index} | p.{ch.page_number} | table | "
            f"section={ch.section or '-'} | len={ch.char_count}]"
        )
        lines.append(f"  {ch.preview}")

    return "\n".join(lines)


def resolve_inspection_path(raw_path: str, api_root: Path | None = None) -> Path:
    """Resolve user-provided path against CWD, repo apps/api/, or evals/local-docs/."""
    root = api_root or Path.cwd()
    normalized = raw_path.strip().replace("\\", "/")
    candidates = [
        Path(normalized),
        root / normalized,
    ]
    if normalized.startswith("apps/api/"):
        candidates.append(root / normalized[len("apps/api/") :])
    candidates.append(root / "evals" / "local-docs" / Path(normalized).name)

    for cand in candidates:
        if cand.is_file():
            return cand
    return candidates[0]
