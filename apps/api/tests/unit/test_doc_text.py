"""Unit tests for pure PDF text normalization and header/footer stripping."""

from app.services.doc_text import (
    clean_document_pages,
    clean_page_text,
    sanitize_filename,
    strip_repeated_headers_footers,
)


def test_sanitize_filename_paths_and_control_chars() -> None:
    assert sanitize_filename(None) == "document.pdf"
    assert sanitize_filename("") == "document.pdf"
    assert sanitize_filename("../../../etc/factsheet.pdf") == "factsheet.pdf"
    assert sanitize_filename(r"C:\Users\hp\docs\HDFC\scheme.pdf") == "scheme.pdf"
    assert sanitize_filename("bad\x00name\n\t.pdf") == "badname.pdf"

    very_long = "a" * 300 + ".pdf"
    sanitized = sanitize_filename(very_long)
    assert len(sanitized) == 255
    assert sanitized.endswith(".pdf")


def test_clean_page_text_normalizes_unicode_control_chars_and_hyphenation() -> None:
    raw = "ﬁxed income\x00   allocation\r\nexit-\nload is   1% and 1-\n2 years.\x07"
    cleaned = clean_page_text(raw)
    assert cleaned == "fixed income allocation\nexitload is 1% and 1-\n2 years."


def test_strip_repeated_headers_footers_majority_pages() -> None:
    pages = [
        "Monthly Mutual Fund Factsheet\nOverview of Equity Fund\nPage Footer Corp",
        "Monthly Mutual Fund Factsheet\nPerformance Metrics Table\nPage Footer Corp",
        "Monthly Mutual Fund Factsheet\nRisk Ratios and Exit Load\nPage Footer Corp",
        "Different Cover Header\nUnique Page Four Body\nPage Footer Corp",
    ]
    stripped = strip_repeated_headers_footers(pages)
    assert "Monthly Mutual Fund Factsheet" not in stripped[0]
    assert "Page Footer Corp" not in stripped[3]
    assert "Different Cover Header" in stripped[3]
    assert "Overview of Equity Fund" in stripped[0]

    # Single page never stripped
    single = strip_repeated_headers_footers(["Only Header\nBody"])
    assert single == ["Only Header\nBody"]


def test_clean_document_pages_end_to_end() -> None:
    raw_pages = [
        "XYZ AMC Factsheet\nTop hold-\nings include HDFC Bank.\nConfidential",
        "XYZ AMC Factsheet\nTER is 0.45% for Direct Growth.\nConfidential",
        "XYZ AMC Factsheet\nExit Load is 1% within 12 months.\nConfidential",
    ]
    cleaned = clean_document_pages(raw_pages)
    assert "Top holdings include HDFC Bank." in cleaned[0]
    assert "XYZ AMC Factsheet" not in cleaned[1]
    assert "Exit Load is 1% within 12 months." in cleaned[2]
