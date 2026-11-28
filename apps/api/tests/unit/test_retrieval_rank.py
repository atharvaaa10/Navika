"""Unit tests for Reciprocal Rank Fusion (RRF), hand-computed examples, and relevance gate."""

import uuid
from datetime import date

from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.retrieval_rank import (
    CandidateChunk,
    apply_relevance_gate,
    compute_keyword_overlap,
    fuse_rrf,
)


def _cand(
    chunk_id: str,
    *,
    content: str = "Exit load is 1% within 12 months",
    page_number: int = 1,
    chunk_index: int = 0,
    cosine: float | None = None,
) -> CandidateChunk:
    return CandidateChunk(
        chunk_id=uuid.UUID(chunk_id),
        document_id=uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
        title="Growth Factsheet",
        doc_type="factsheet",
        scheme_code=999101,
        fund_name="Synthetic Equity Growth",
        as_of_date=date(2026, 10, 31),
        page_number=page_number,
        chunk_index=chunk_index,
        chunk_type="text",
        section="Fees",
        content=content,
        cosine_similarity=cosine,
    )


def test_fuse_rrf_hand_computed_scores_and_tie_breakers() -> None:
    c_a = _cand("00000000-0000-0000-0000-000000000001", chunk_index=2, cosine=0.81)
    c_b = _cand("00000000-0000-0000-0000-000000000002", chunk_index=1, cosine=None)
    c_c = _cand("00000000-0000-0000-0000-000000000003", chunk_index=0, cosine=0.85)

    # Keyword ranks: [B (#1), A (#2)]
    # Vector ranks:  [C (#1), A (#2)]
    fused = fuse_rrf([c_b, c_a], [c_c, c_a], rrf_k=60)
    by_id = {str(item.chunk_id): score for item, score in fused}

    # A = 1/62 + 1/62 = 2/62
    assert abs(by_id[str(c_a.chunk_id)] - (2.0 / 62.0)) < 1e-12
    # B = 1/61, C = 1/61; equal RRF -> C has higher cosine (0.85 vs None), so A then C then B
    assert [item.chunk_id for item, _ in fused] == [c_a.chunk_id, c_c.chunk_id, c_b.chunk_id]


def test_apply_relevance_gate_thresholds_and_per_page_cap() -> None:
    q_tokens = ["exit", "load", "months"]
    c_kw_pass = _cand(
        "00000000-0000-0000-0000-000000000010",
        content="Exit load applies within 12 months",
        page_number=1,
        chunk_index=0,
        cosine=0.10,
    )
    c_vec_pass = _cand(
        "00000000-0000-0000-0000-000000000011",
        content="Redemption fee schedule applies for early withdrawal",
        page_number=1,
        chunk_index=1,
        cosine=0.55,
    )
    c_noise_fail = _cand(
        "00000000-0000-0000-0000-000000000012",
        content="Totally unrelated equity benchmark commentary",
        page_number=1,
        chunk_index=2,
        cosine=0.45,
    )
    # 4th candidate on page 1 that would pass, but page cap is 3
    c_p1_extra1 = _cand(
        "00000000-0000-0000-0000-000000000013",
        content="Exit load table detail",
        page_number=1,
        chunk_index=3,
        cosine=0.50,
    )
    c_p1_extra2 = _cand(
        "00000000-0000-0000-0000-000000000014",
        content="Exit load notes for SIP",
        page_number=1,
        chunk_index=4,
        cosine=0.50,
    )

    fused = fuse_rrf(
        [c_kw_pass, c_vec_pass, c_noise_fail, c_p1_extra1, c_p1_extra2],
        [],
        rrf_k=60,
    )
    kept = apply_relevance_gate(fused, q_tokens, limit=5, max_per_page=3)
    kept_ids = [p.chunk_id for p in kept]
    assert c_kw_pass.chunk_id in kept_ids
    assert c_vec_pass.chunk_id in kept_ids
    assert c_noise_fail.chunk_id not in kept_ids
    assert c_p1_extra1.chunk_id in kept_ids
    assert c_p1_extra2.chunk_id not in kept_ids  # capped at 3 per page


def test_compute_keyword_overlap_handles_empty() -> None:
    assert compute_keyword_overlap(set(), {"exit"}) == 0.0
    assert compute_keyword_overlap({"a", "b"}, {"a", "c"}) == 0.5


@given(n=st.integers(min_value=0, max_value=12))
@settings(max_examples=25, deadline=None)
def test_rrf_score_bounds_property(n: int) -> None:
    cands = [_cand(f"00000000-0000-0000-0000-0000000000{i:02x}", chunk_index=i) for i in range(n)]
    fused = fuse_rrf(cands, list(reversed(cands)), rrf_k=60)
    assert len(fused) == n
    max_possible = 2.0 / 61.0
    for _, score in fused:
        assert 0.0 < score <= max_possible + 1e-12
