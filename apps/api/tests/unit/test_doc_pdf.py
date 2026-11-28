"""Unit tests for safe PDF validation and table-separated extraction."""

import io

import pytest
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.errors import DocumentFileInvalidError
from app.services.doc_pdf import DocumentExtractionError, extract_pdf_pages, validate_pdf_bytes


def _make_sample_pdf_bytes() -> bytes:
    buf = io.BytesIO()
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(buf, pagesize=letter)
    story = [
        Paragraph("SYNTHETIC FUND OVERVIEW", styles["Heading2"]),
        Paragraph(
            "Direct Plan TER is 0.42% per annum. Exit load is 1% within 12 months.",
            styles["Normal"],
        ),
        Spacer(1, 12),
        Table(
            [["Metric", "Value"], ["Benchmark", "NIFTY 50 TRI"], ["Fund Manager", "A. Sharma"]],
            style=TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]),
        ),
    ]
    doc.build(story)
    return buf.getvalue()


def _make_blank_pdf_bytes(num_pages: int = 1) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for _ in range(num_pages):
        c.showPage()
    c.save()
    return buf.getvalue()


def test_validate_and_extract_pdf_separates_prose_and_tables() -> None:
    pdf_bytes = _make_sample_pdf_bytes()
    assert validate_pdf_bytes(pdf_bytes) == 1

    pages = extract_pdf_pages(pdf_bytes)
    assert len(pages) == 1
    assert "0.42%" in pages[0].prose_text
    assert "NIFTY 50 TRI" not in pages[0].prose_text
    assert len(pages[0].tables) == 1
    assert ["Benchmark", "NIFTY 50 TRI"] in pages[0].tables[0]


def test_validate_pdf_bytes_rejects_invalid_and_encrypted_and_oversize() -> None:
    with pytest.raises(DocumentFileInvalidError):
        validate_pdf_bytes(b"")

    with pytest.raises(DocumentFileInvalidError):
        validate_pdf_bytes(b"not a pdf file at all")

    with pytest.raises(DocumentFileInvalidError):
        validate_pdf_bytes(b"%PDF-1.4 corrupt garbage content %%%")

    too_many_pages = _make_blank_pdf_bytes(num_pages=61)
    with pytest.raises(DocumentFileInvalidError):
        validate_pdf_bytes(too_many_pages)

    buf = io.BytesIO()
    enc = StandardEncryption("secret", canPrint=0)
    c = canvas.Canvas(buf, pagesize=letter, encrypt=enc)
    c.drawString(72, 720, "Protected text")
    c.save()
    with pytest.raises(DocumentFileInvalidError):
        validate_pdf_bytes(buf.getvalue())


def test_extract_pdf_pages_rejects_no_extractable_text() -> None:
    blank = _make_blank_pdf_bytes(num_pages=1)
    assert validate_pdf_bytes(blank) == 1
    with pytest.raises(DocumentExtractionError) as exc_info:
        extract_pdf_pages(blank)
    assert exc_info.value.failure_code == "DOCUMENT_NO_TEXT"
