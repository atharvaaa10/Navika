"""Pure Reciprocal Rank Fusion (RRF), keyword overlap, and relevance gate."""

import uuid
from dataclasses import dataclass
from datetime import date

from app.core.constants import (
    PASSAGE_MAX_CHARS,
    RETRIEVAL_MIN_COSINE,
    RETRIEVAL_MIN_KEYWORD_OVERLAP,
    RRF_K,
)
from app.services.search_query import tokenize_retrieval_text


@dataclass(frozen=True)
class CandidateChunk:
    """Intermediate retrieval candidate combining keyword and vector ranking signals."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    doc_type: str
    scheme_code: int | None
    fund_name: str | None
    as_of_date: date | None
    page_number: int
    chunk_index: int
    chunk_type: str
    section: str | None
    content: str
    keyword_rank: int | None = None
    vector_rank: int | None = None
    cosine_similarity: float | None = None


@dataclass(frozen=True)
class RankedPassage:
    """Final gated passage with deterministic string-formatted scores."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    doc_type: str
    scheme_code: int | None
    fund_name: str | None
    as_of_date: date | None
    page: int
    chunk_index: int
    section: str | None
    chunk_type: str
    text: str
    rrf_score: str
    cosine_score: str | None
    keyword_overlap: str
    _rrf_raw: float
    _cosine_raw: float | None


def compute_keyword_overlap(query_tokens: set[str], content_tokens: set[str]) -> float:
    """Compute distinct query token overlap fraction against chunk tokens."""
    if not query_tokens:
        return 0.0
    matched = len(query_tokens & content_tokens)
    return matched / float(len(query_tokens))


def fuse_rrf(
    keyword_candidates: list[CandidateChunk],
    vector_candidates: list[CandidateChunk],
    *,
    rrf_k: int = RRF_K,
) -> list[tuple[CandidateChunk, float]]:
    """Fuse ranked keyword and vector candidate lists with Reciprocal Rank Fusion.

    Rank starts at 1 in each list.
    Score = sum(1 / (rrf_k + rank)).
    Tie-break: higher cosine similarity, then lower chunk_index, then lexicographical chunk_id.
    """
    merged: dict[uuid.UUID, tuple[CandidateChunk, float]] = {}

    for rank, item in enumerate(keyword_candidates, start=1):
        entry = merged.get(item.chunk_id)
        if entry is None:
            merged[item.chunk_id] = (item, 1.0 / (rrf_k + rank))
        else:
            existing_item, existing_score = entry
            merged[item.chunk_id] = (existing_item, existing_score + 1.0 / (rrf_k + rank))

    for rank, item in enumerate(vector_candidates, start=1):
        entry = merged.get(item.chunk_id)
        if entry is None:
            merged[item.chunk_id] = (item, 1.0 / (rrf_k + rank))
        else:
            existing_item, existing_score = entry
            updated_item = existing_item
            if item.cosine_similarity is not None:
                updated_item = CandidateChunk(
                    chunk_id=existing_item.chunk_id,
                    document_id=existing_item.document_id,
                    title=existing_item.title,
                    doc_type=existing_item.doc_type,
                    scheme_code=existing_item.scheme_code,
                    fund_name=existing_item.fund_name,
                    as_of_date=existing_item.as_of_date,
                    page_number=existing_item.page_number,
                    chunk_index=existing_item.chunk_index,
                    chunk_type=existing_item.chunk_type,
                    section=existing_item.section,
                    content=existing_item.content,
                    keyword_rank=existing_item.keyword_rank,
                    vector_rank=rank,
                    cosine_similarity=item.cosine_similarity,
                )
            merged[item.chunk_id] = (updated_item, existing_score + 1.0 / (rrf_k + rank))

    fused: list[tuple[CandidateChunk, float]] = list(merged.values())

    fused.sort(
        key=lambda pair: (
            -pair[1],
            -(pair[0].cosine_similarity if pair[0].cosine_similarity is not None else -1.0),
            pair[0].chunk_index,
            str(pair[0].chunk_id),
        )
    )
    return fused


def apply_relevance_gate(
    fused_candidates: list[tuple[CandidateChunk, float]],
    query_tokens: list[str],
    *,
    limit: int = 4,
    min_keyword_overlap: float = RETRIEVAL_MIN_KEYWORD_OVERLAP,
    min_cosine: float = RETRIEVAL_MIN_COSINE,
    max_per_page: int = 3,
    passage_max_chars: int = PASSAGE_MAX_CHARS,
) -> list[RankedPassage]:
    """Filter fused candidates by keyword overlap or cosine threshold and cap per-page/limit."""
    q_set = set(query_tokens)
    kept: list[RankedPassage] = []
    page_counts: dict[tuple[uuid.UUID, int], int] = {}

    for cand, rrf_val in fused_candidates:
        searchable_text = f"{cand.section} {cand.content}" if cand.section else cand.content
        c_tokens = set(tokenize_retrieval_text(searchable_text))
        overlap = compute_keyword_overlap(q_set, c_tokens)
        if overlap < min_keyword_overlap and cand.keyword_rank is not None:
            names = set(tokenize_retrieval_text(f"{cand.title} {cand.fund_name or ''}"))
            if q_set and q_set <= names:
                overlap = 1.0
        cos = cand.cosine_similarity

        passes_kw = overlap >= min_keyword_overlap
        passes_vec = cos is not None and cos >= min_cosine
        if not (passes_kw or passes_vec):
            continue

        page_key = (cand.document_id, cand.page_number)
        if page_counts.get(page_key, 0) >= max_per_page:
            continue

        page_counts[page_key] = page_counts.get(page_key, 0) + 1
        snippet = cand.content[:passage_max_chars]

        kept.append(
            RankedPassage(
                chunk_id=cand.chunk_id,
                document_id=cand.document_id,
                title=cand.title,
                doc_type=cand.doc_type,
                scheme_code=cand.scheme_code,
                fund_name=cand.fund_name,
                as_of_date=cand.as_of_date,
                page=cand.page_number,
                chunk_index=cand.chunk_index,
                section=cand.section,
                chunk_type=cand.chunk_type,
                text=snippet,
                rrf_score=f"{rrf_val:.6f}",
                cosine_score=f"{cos:.4f}" if cos is not None else None,
                keyword_overlap=f"{overlap:.4f}",
                _rrf_raw=rrf_val,
                _cosine_raw=cos,
            )
        )
        if len(kept) >= limit:
            break

    return kept
