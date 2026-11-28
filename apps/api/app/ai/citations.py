"""Pure post-loop citation extraction and advisory issue detection."""

import re
from typing import Any

from app.core.constants import PASSAGE_MAX_CHARS

_CITATION_MARKER_RE = re.compile(r"\[(\d{1,3})\]")


def parse_citations(
    answer_text: str,
    retrieved_passages: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse [n] markers in answer text against passages retrieved during the turn.

    Returns (citations, citation_issues):
    - citations: ordered unique valid passage citations with stored snippets.
    - citation_issues:
        - INVALID_MARKER: answer contains [n] not matching any retrieved passage.
        - NO_CITATIONS: passages were retrieved, yet answer cites none of them.
    """
    passages_by_n: dict[int, dict[str, Any]] = {}
    for p in retrieved_passages:
        n_val = p.get("n")
        if isinstance(n_val, int):
            passages_by_n[n_val] = p

    raw_markers = [int(m.group(1)) for m in _CITATION_MARKER_RE.finditer(answer_text or "")]

    citations: list[dict[str, Any]] = []
    citation_issues: list[dict[str, Any]] = []
    seen_valid: set[int] = set()
    seen_invalid: set[int] = set()

    for n in raw_markers:
        passage = passages_by_n.get(n)
        if passage is None:
            if n not in seen_invalid:
                seen_invalid.add(n)
                citation_issues.append(
                    {
                        "code": "INVALID_MARKER",
                        "marker": n,
                        "message": f"Citation marker [{n}] does not match any retrieved passage.",
                    }
                )
            continue

        if n not in seen_valid:
            seen_valid.add(n)
            snippet_raw = str(passage.get("text") or "")
            citations.append(
                {
                    "n": n,
                    "document_id": passage.get("document_id"),
                    "title": passage.get("title"),
                    "page": passage.get("page"),
                    "section": passage.get("section"),
                    "chunk_id": passage.get("chunk_id"),
                    "snippet": snippet_raw[:PASSAGE_MAX_CHARS],
                    "as_of_date": passage.get("as_of_date"),
                }
            )

    if len(retrieved_passages) > 0 and len(citations) == 0:
        citation_issues.append(
            {
                "code": "NO_CITATIONS",
                "marker": None,
                "message": "Document passages were retrieved, but the answer did not cite any sources.",
            }
        )

    return citations, citation_issues
