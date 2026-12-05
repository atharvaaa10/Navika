"""Pure text normalization, header/footer removal, and sanitization for PDF documents."""

import os
import re
import unicodedata

# Control chars (C0/C1/DEL) excluding \n and \t
_DISALLOWED_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_MULTI_SPACE_RE = re.compile(r" {2,}")
_ALPHA_HYPHEN_BREAK_RE = re.compile(r"([A-Za-z]+)-[ \t]*\n[ \t]*([A-Za-z]+)")


def sanitize_filename(filename: str | None) -> str:
    """Sanitize uploaded filename to a safe basename without control characters."""
    if not filename:
        return "document.pdf"
    # Extract basename handling both Windows and POSIX separators
    normalized = filename.replace("\\", "/")
    base = os.path.basename(normalized)
    cleaned = _DISALLOWED_CONTROL_RE.sub("", base).replace("\n", "").replace("\t", "").strip()
    if not cleaned:
        return "document.pdf"
    if len(cleaned) > 255:
        if cleaned.lower().endswith(".pdf"):
            cleaned = cleaned[:251] + ".pdf"
        else:
            cleaned = cleaned[:255]
    return cleaned


def clean_page_text(text: str) -> str:
    """Clean extracted text for a single PDF page.

    Applies Unicode NFKC, strips NUL and disallowed control characters (keeping
    newlines and tabs), collapses runs of spaces, and joins words hyphenated across
    line ends only when both parts are alphabetic.
    """
    if not text:
        return ""
    norm = unicodedata.normalize("NFKC", text)
    norm = norm.replace("\r\n", "\n").replace("\r", "\n")
    norm = _DISALLOWED_CONTROL_RE.sub("", norm)
    # Join alphabetic hyphenations across line breaks
    norm = _ALPHA_HYPHEN_BREAK_RE.sub(r"\1\2", norm)

    cleaned_lines: list[str] = []
    for line in norm.split("\n"):
        collapsed = _MULTI_SPACE_RE.sub(" ", line).strip()
        cleaned_lines.append(collapsed)

    # Preserve paragraph breaks while removing excessive blank runs
    joined = "\n".join(cleaned_lines)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def find_repeated_headers_footers(pages_texts: list[str]) -> list[str]:
    """Return sorted header or footer lines appearing on > half of pages."""
    total_pages = len(pages_texts)
    if total_pages < 2:
        return []

    threshold = total_pages / 2.0
    line_page_counts: dict[str, int] = {}

    for page_text in pages_texts:
        non_empty = [ln.strip() for ln in page_text.split("\n") if ln.strip()]
        if not non_empty:
            continue
        # Header/footer candidate zones: first 3 and last 3 non-empty lines of each page
        candidate_lines = set(non_empty[:3] + non_empty[-3:])
        for ln in candidate_lines:
            line_page_counts[ln] = line_page_counts.get(ln, 0) + 1

    return sorted(ln for ln, cnt in line_page_counts.items() if cnt > threshold)


def strip_repeated_headers_footers(pages_texts: list[str]) -> list[str]:
    """Strip repeated header or footer lines appearing on > half of pages (exact line match)."""
    repeated = set(find_repeated_headers_footers(pages_texts))
    if not repeated:
        return list(pages_texts)

    result: list[str] = []
    for page_text in pages_texts:
        kept_lines = [ln for ln in page_text.split("\n") if ln.strip() not in repeated]
        cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(kept_lines)).strip()
        result.append(cleaned)
    return result


def clean_document_pages(pages_texts: list[str]) -> list[str]:
    """Clean all pages of a document and strip repeated headers/footers."""
    cleaned = [clean_page_text(p) for p in pages_texts]
    return strip_repeated_headers_footers(cleaned)
