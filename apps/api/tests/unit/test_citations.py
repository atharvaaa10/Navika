"""Unit tests for post-loop citation marker parsing and issue detection."""

from app.ai.citations import parse_citations
from app.core.constants import PASSAGE_MAX_CHARS


def _passage(n: int, text: str = "Exit load is 1% within 12 months.") -> dict[str, object]:
    return {
        "n": n,
        "document_id": f"00000000-0000-0000-0000-00000000000{n}",
        "title": f"Factsheet {n}",
        "page": n,
        "section": "Key Details",
        "chunk_id": f"10000000-0000-0000-0000-00000000000{n}",
        "text": text,
        "as_of_date": "2026-10-31",
    }


def test_parse_citations_deduplicates_and_truncates_snippets() -> None:
    long_text = "x" * (PASSAGE_MAX_CHARS + 500)
    passages = [_passage(1, long_text), _passage(2, "TER is 0.45%.")]
    citations, issues = parse_citations(
        "The fund has an exit load [1], TER of 0.45% [2], as noted earlier [1].",
        passages,
    )
    assert issues == []
    assert [c["n"] for c in citations] == [1, 2]
    assert len(citations[0]["snippet"]) == PASSAGE_MAX_CHARS
    assert citations[1]["title"] == "Factsheet 2"


def test_parse_citations_flags_invalid_marker_and_missing_citations() -> None:
    passages = [_passage(1)]
    citations, issues = parse_citations("This relies on [9] without valid citations.", passages)
    assert citations == []
    codes = {i["code"] for i in issues}
    assert codes == {"INVALID_MARKER", "NO_CITATIONS"}


def test_parse_citations_no_issues_when_no_passages_retrieved() -> None:
    citations, issues = parse_citations("Plain portfolio answer without docs.", [])
    assert citations == []
    assert issues == []
