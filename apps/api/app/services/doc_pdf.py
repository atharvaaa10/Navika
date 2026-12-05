"""Safe PDF inspection and page extraction (the sole module importing pdfplumber)."""

import io
from dataclasses import dataclass
from typing import Any

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect

from app.core.constants import (
    DOCUMENT_MAX_BYTES,
    DOCUMENT_MAX_PAGES,
    DOCUMENT_MIN_CHARS_PER_PAGE,
)
from app.core.errors import DocumentFileInvalidError


class DocumentExtractionError(Exception):
    """Background PDF extraction failure carrying canonical document failure_code."""

    def __init__(self, failure_code: str, message: str) -> None:
        super().__init__(message)
        self.failure_code = failure_code
        self.message = message


@dataclass(frozen=True)
class ExtractedPage:
    """Raw extracted prose text and tables for a single 1-based PDF page."""

    page_number: int
    prose_text: str
    tables: list[list[list[str]]]


def _char_in_bboxes(obj: dict[str, Any], bboxes: list[tuple[float, float, float, float]]) -> bool:
    """Return True if a pdfplumber character lies inside any extracted table bounding box."""
    x0 = float(obj.get("x0", 0.0))
    x1 = float(obj.get("x1", 0.0))
    top = float(obj.get("top", 0.0))
    bottom = float(obj.get("bottom", 0.0))
    cx = (x0 + x1) / 2.0
    cy = (top + bottom) / 2.0
    for bx0, btop, bx1, bbottom in bboxes:
        if (bx0 - 1.0) <= cx <= (bx1 + 1.0) and (btop - 1.0) <= cy <= (bbottom + 1.0):
            return True
    return False


def validate_pdf_bytes(pdf_bytes: bytes) -> int:
    """Validate PDF header, encryption status, and page count before persistence.

    Returns page_count on success; raises DocumentFileInvalidError on invalid inputs.
    """
    if not pdf_bytes:
        raise DocumentFileInvalidError(
            "Uploaded file is empty",
            details={"reason": "empty_file"},
        )
    if len(pdf_bytes) > DOCUMENT_MAX_BYTES:
        raise DocumentFileInvalidError(
            f"PDF exceeds max bytes {DOCUMENT_MAX_BYTES}",
            details={"reason": "too_large"},
        )
    if not pdf_bytes.startswith(b"%PDF-"):
        raise DocumentFileInvalidError(
            "Uploaded file does not have a valid %PDF- signature",
            details={"reason": "not_a_pdf"},
        )

    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            # Check explicit encryption metadata when available
            if getattr(pdf.doc, "encryption", None) is not None:
                raise DocumentFileInvalidError(
                    "Encrypted PDFs are not supported",
                    details={"reason": "encrypted"},
                )
            page_count = len(pdf.pages)
    except DocumentFileInvalidError:
        raise
    except PDFPasswordIncorrect as exc:
        raise DocumentFileInvalidError(
            "Encrypted PDFs are not supported",
            details={"reason": "encrypted"},
        ) from exc
    except Exception as exc:
        msg_lower = str(exc).lower()
        if "password" in msg_lower or "encrypt" in msg_lower:
            raise DocumentFileInvalidError(
                "Encrypted PDFs are not supported",
                details={"reason": "encrypted"},
            ) from exc
        raise DocumentFileInvalidError(
            "Uploaded file could not be parsed as a valid PDF",
            details={"reason": "invalid_pdf"},
        ) from exc

    if page_count <= 0:
        raise DocumentFileInvalidError(
            "PDF contains no pages",
            details={"reason": "empty_pdf"},
        )
    if page_count > DOCUMENT_MAX_PAGES:
        raise DocumentFileInvalidError(
            f"PDF has {page_count} pages, exceeding the limit of {DOCUMENT_MAX_PAGES}",
            details={
                "reason": "too_many_pages",
                "page_count": page_count,
                "max_pages": DOCUMENT_MAX_PAGES,
            },
        )
    return page_count


def extract_raw_pdf_pages(pdf_bytes: bytes) -> tuple[list[ExtractedPage], float]:
    """Validate and extract raw per-page prose/tables plus average characters per page.

    Does not enforce ``DOCUMENT_MIN_CHARS_PER_PAGE`` so inspection tools can still
    report statistics and scanned-PDF warnings on low-text documents.
    """
    validate_pdf_bytes(pdf_bytes)

    extracted_pages: list[ExtractedPage] = []
    total_chars = 0
    page_count = 0

    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            page_count = len(pdf.pages)
            for idx, page in enumerate(pdf.pages, start=1):
                found_tables = page.find_tables()
                table_bboxes: list[tuple[float, float, float, float]] = []
                clean_tables: list[list[list[str]]] = []

                for tbl in found_tables:
                    if tbl.bbox is not None:
                        table_bboxes.append(
                            (
                                float(tbl.bbox[0]),
                                float(tbl.bbox[1]),
                                float(tbl.bbox[2]),
                                float(tbl.bbox[3]),
                            )
                        )
                    raw_rows = tbl.extract() or []
                    norm_rows: list[list[str]] = []
                    for row in raw_rows:
                        if row is None:
                            continue
                        norm_row = [
                            " ".join(str(cell or "").replace("\r", " ").replace("\n", " ").split())
                            for cell in row
                        ]
                        if any(norm_row):
                            norm_rows.append(norm_row)
                    if norm_rows:
                        clean_tables.append(norm_rows)

                # Filter table bounding boxes out from prose so table text is never duplicated
                if table_bboxes:

                    def _keep_prose_obj(
                        obj: dict[str, Any],
                        bboxes: list[tuple[float, float, float, float]] = table_bboxes,
                    ) -> bool:
                        return obj.get("object_type") != "char" or not _char_in_bboxes(obj, bboxes)

                    prose_page = page.filter(_keep_prose_obj)
                    prose_text = prose_page.extract_text() or ""
                else:
                    prose_text = page.extract_text() or ""

                extracted_pages.append(
                    ExtractedPage(
                        page_number=idx,
                        prose_text=prose_text,
                        tables=clean_tables,
                    )
                )

                # Tally extractable non-whitespace-adjusted characters
                total_chars += len(prose_text.strip())
                for tbl_rows in clean_tables:
                    for tbl_row in tbl_rows:
                        total_chars += sum(len(c) for c in tbl_row)

    except DocumentFileInvalidError as exc:
        raise DocumentExtractionError("DOCUMENT_PARSE_FAILED", exc.message) from exc
    except Exception as exc:
        raise DocumentExtractionError(
            "DOCUMENT_PARSE_FAILED", f"PDF parsing failed: {exc}"
        ) from exc

    avg_chars = total_chars / max(page_count, 1)
    return extracted_pages, avg_chars


def extract_pdf_pages(pdf_bytes: bytes) -> list[ExtractedPage]:
    """Extract per-page prose (excluding table regions) and structured tables from PDF bytes."""
    extracted_pages, avg_chars = extract_raw_pdf_pages(pdf_bytes)
    if avg_chars < DOCUMENT_MIN_CHARS_PER_PAGE:
        raise DocumentExtractionError(
            "DOCUMENT_NO_TEXT",
            (
                f"Average extractable characters per page ({avg_chars:.1f}) is below "
                f"minimum {DOCUMENT_MIN_CHARS_PER_PAGE}. OCR for scanned PDFs is not supported."
            ),
        )

    return extracted_pages
