"""Unit tests for offline Phase 8 PDF inspection (doc-inspect)."""

import io
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app.services.doc_inspect import (
    format_inspection_report,
    inspect_pdf_bytes,
    resolve_inspection_path,
)

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "docs"


def test_inspect_synthetic_growth_and_debt_factsheets() -> None:
    growth_path = FIXTURES_DIR / "synthetic-growth-factsheet.pdf"
    debt_path = FIXTURES_DIR / "synthetic-debt-factsheet.pdf"

    growth_report = inspect_pdf_bytes(growth_path.read_bytes(), file_name=growth_path.name)
    assert growth_report.page_count >= 1
    assert growth_report.avg_chars_per_page >= 40.0
    assert growth_report.table_count >= 1
    assert growth_report.chunk_count >= 1
    assert growth_report.text_chunk_count >= 1
    assert growth_report.table_chunk_count >= 1
    assert growth_report.chunk_size_min > 0
    assert (
        growth_report.chunk_size_min
        <= growth_report.chunk_size_median
        <= growth_report.chunk_size_max
    )
    assert growth_report.pages_without_text == ()
    assert len(growth_report.first_chunks) <= 5
    assert len(growth_report.table_chunks) == growth_report.table_chunk_count
    assert all(len(c.preview) <= 515 for c in growth_report.first_chunks)

    debt_report = inspect_pdf_bytes(debt_path.read_bytes(), file_name=debt_path.name)
    assert debt_report.page_count >= 1
    assert debt_report.chunk_count >= 1
    assert debt_report.table_count >= 1


def test_inspect_synthetic_long_table_tracks_tables_and_trims_previews() -> None:
    long_table_path = FIXTURES_DIR / "synthetic-long-table.pdf"
    report = inspect_pdf_bytes(long_table_path.read_bytes(), file_name=long_table_path.name)
    assert report.page_count >= 1
    assert report.table_count >= 1
    assert report.table_chunk_count >= 1
    assert all(c.chunk_type == "table" for c in report.table_chunks)
    text = format_inspection_report(report)
    assert "Document inspection: synthetic-long-table.pdf" in text
    assert "Table chunks (trimmed to 500 chars)" in text


def test_inspect_blank_pdf_warns_probably_scanned() -> None:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.showPage()
    c.showPage()
    c.save()

    report = inspect_pdf_bytes(buf.getvalue(), file_name="scanned.pdf")
    assert report.page_count == 2
    assert report.avg_chars_per_page == 0.0
    assert report.chunk_count == 0
    assert report.pages_without_text == (1, 2)
    assert any("no extractable text: probably scanned" in w for w in report.warnings)


def test_inspect_reports_removed_repeated_headers_and_footers() -> None:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for page_idx in range(1, 4):
        c.drawString(72, 760, "REPEATED AMC HEADER")
        c.drawString(
            72,
            700,
            f"Unique body sentence number {page_idx} with sufficient length for threshold testing.",
        )
        c.drawString(72, 40, "Confidential Internal Footer")
        c.showPage()
    c.save()

    report = inspect_pdf_bytes(buf.getvalue(), file_name="multi.pdf")
    assert report.page_count == 3
    assert "REPEATED AMC HEADER" in report.removed_headers_footers
    assert "Confidential Internal Footer" in report.removed_headers_footers
    assert all("REPEATED AMC HEADER" not in ch.preview for ch in report.first_chunks)


def test_resolve_inspection_path_checks_local_docs_fallback(tmp_path: Path) -> None:
    local_dir = tmp_path / "evals" / "local-docs"
    local_dir.mkdir(parents=True)
    pdf_file = local_dir / "real-factsheet.pdf"
    pdf_file.write_bytes(b"%PDF-1.4")

    assert resolve_inspection_path("real-factsheet.pdf", api_root=tmp_path) == pdf_file
    assert (
        resolve_inspection_path("apps/api/evals/local-docs/real-factsheet.pdf", api_root=tmp_path)
        == pdf_file
    )
