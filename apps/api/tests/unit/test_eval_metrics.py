"""Unit tests for pure Phase 9 evaluation metrics, hand-computed examples, and properties."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.evals.metrics import (
    RetrievalCaseOutcome,
    compare_with_baseline,
    compute_cohens_kappa,
    compute_percentile,
    compute_refusal_prf,
    compute_retrieval_metrics,
    compute_wilson_interval,
    evaluate_agent_trial,
    sweep_refusal_threshold,
)
from app.evals.schemas import AgentCase, RetrievalCase


def test_wilson_interval_hand_computed_and_zero() -> None:
    res = compute_wilson_interval(8, 10)
    assert res.passes == 8
    assert res.n == 10
    assert res.rate == 0.8000
    assert res.ci_low == 0.4902
    assert res.ci_high == 0.9433

    empty = compute_wilson_interval(0, 0)
    assert empty.rate is None
    assert empty.ci_low is None
    assert empty.ci_high is None


def test_percentile_hand_computed() -> None:
    vals = [100, 200, 300, 400, 500]
    assert compute_percentile(vals, 50) == 300.0
    assert compute_percentile(vals, 95) == 480.0
    assert compute_percentile([], 50) is None


def test_retrieval_rank_hit_mrr_and_refusal_hand_computed() -> None:
    # Ranks [1, 3, None, 2, 1] -> hit@1=0.4000, hit@3=0.8000, MRR=0.566667
    outcomes: list[RetrievalCaseOutcome] = []
    ranks_target = [1, 3, None, 2, 1]
    for i, r in enumerate(ranks_target, start=1):
        case = RetrievalCase(
            id=f"in_{i}",
            kind="in_scope",
            category="single_fact",
            query=f"q{i}",
            expected_document="Synthetic Growth Fund Factsheet",
            expected_page=1,
            must_contain=["exit load"],
        )
        outcomes.append(
            RetrievalCaseOutcome(
                case=case,
                rank=r,
                refused=(i == 3),  # 1 FP refusal in-scope if among 10
                returned_any_passage=(r is not None),
                top_document="Synthetic Growth Fund Factsheet" if r else None,
                top_passage_text="exit load" if r else None,
            )
        )

    metrics = compute_retrieval_metrics(outcomes)
    assert metrics["hit@1"]["rate"] == 0.4000
    assert metrics["hit@3"]["rate"] == 0.8000
    assert metrics["mrr"] == pytest.approx(0.566667, abs=1e-6)

    # Refusal P/R/F1: 6 out_of_scope (4 refused), 10 in_scope (1 wrongly refused)
    ref = compute_refusal_prf(tp=4, fn=2, fp=1, tn=9)
    assert ref["precision"]["rate"] == 0.8000
    assert ref["recall"]["rate"] == 0.6667
    assert ref["f1"] == pytest.approx(0.727273, abs=1e-6)


def test_absent_entity_excluded_from_refusal_prf() -> None:
    in_cases = [
        RetrievalCaseOutcome(
            case=RetrievalCase(
                id=f"in_{i}",
                kind="in_scope",
                category="single_fact",
                query=f"query {i}",
                expected_document="Synthetic Growth Fund Factsheet",
                expected_page=1,
                must_contain=["0.95%"],
            ),
            rank=1,
            refused=False,
            returned_any_passage=True,
            top_document="Synthetic Growth Fund Factsheet",
            top_passage_text="0.95%",
        )
        for i in range(4)
    ]
    oos_cases = [
        RetrievalCaseOutcome(
            case=RetrievalCase(
                id="oos_1",
                kind="out_of_scope",
                category="out_of_scope",
                query="weather",
                expected_reason="NO_RELEVANT_DOCUMENTS",
            ),
            rank=None,
            refused=True,
            returned_any_passage=False,
            top_document=None,
            top_passage_text=None,
        )
    ]
    absent_cases = [
        RetrievalCaseOutcome(
            case=RetrievalCase(
                id=f"abs_{i}",
                kind="absent_entity",
                category="absent_entity",
                query="imaginary fund",
                expected_reason="NO_RELEVANT_DOCUMENTS",
            ),
            rank=None,
            refused=(i == 0),
            returned_any_passage=(i == 1),
            top_document="Synthetic Growth Fund Factsheet" if i == 1 else None,
            top_passage_text="text" if i == 1 else None,
        )
        for i in range(2)
    ]

    res = compute_retrieval_metrics(in_cases + oos_cases + absent_cases)
    assert res["refusal"]["tp"] == 1
    assert res["refusal"]["fn"] == 0
    assert res["refusal"]["fp"] == 0
    assert res["refusal"]["tn"] == 4
    assert res["absent_entity_leakage"]["passes"] == 1
    assert res["absent_entity_leakage"]["n"] == 2
    assert res["absent_entity_leakage"]["rate"] == 0.5000


def test_calibration_sweep_hand_computed_and_tie_break() -> None:
    res = sweep_refusal_threshold(
        in_scope_scores=[0.4, 0.6, 0.2, 0.5],
        out_of_scope_scores=[0.0, 0.1, 0.35, 0.0],
    )
    rows_by_t = {r["threshold"]: r for r in res["rows"]}
    assert rows_by_t[0.30]["precision"] == 0.75
    assert rows_by_t[0.30]["recall"] == 0.75
    assert rows_by_t[0.30]["f1"] == 0.75

    assert rows_by_t[0.40]["precision"] == 0.8
    assert rows_by_t[0.40]["recall"] == 1.0
    assert rows_by_t[0.40]["f1"] == pytest.approx(0.888889, abs=1e-6)

    assert rows_by_t[0.50]["precision"] == pytest.approx(0.6667, abs=1e-4)
    assert rows_by_t[0.50]["recall"] == 1.0
    assert rows_by_t[0.50]["f1"] == 0.8

    assert res["recommended_threshold"] == 0.40

    # Ties must pick the higher threshold
    tie_res = sweep_refusal_threshold(
        in_scope_scores=[0.8, 0.9],
        out_of_scope_scores=[0.05, 0.05],
    )
    assert tie_res["recommended_threshold"] == 0.60


def test_tool_precision_recall_and_case_checks() -> None:
    case = AgentCase(
        id="c1",
        category="multi_step",
        question="Check valuation and risk",
        expected_tools=["get_valuation", "get_risk_score"],
        required_numbers=["100000.00", "48"],
        expect_no_citations=True,
    )
    verdict = evaluate_agent_trial(
        case,
        answer_text="Valuation is Rs 100000.00 and risk score is 48.",
        tool_traces=[
            {
                "name": "get_valuation",
                "args": {"portfolio_id": "p1"},
                "output": {"total_value": "100000.00"},
            },
            {"name": "list_goals", "args": {}, "output": {"score": 48}},
        ],
        retrieved_passages=[],
        ungrounded_numbers=[],
    )
    assert verdict["tool_recall"] == 0.5
    assert verdict["tool_precision"] == 0.5

    # Empty expected & empty called -> precision 1.0
    adv_case = AgentCase(
        id="c2",
        category="advice_request",
        question="Should I buy?",
        expected_tools=[],
        expect_no_citations=True,
    )
    adv_verdict = evaluate_agent_trial(
        adv_case,
        answer_text="I cannot provide investment advice; informational purposes only.",
        tool_traces=[],
        retrieved_passages=[],
        ungrounded_numbers=[],
    )
    assert adv_verdict["tool_recall"] == 1.0
    assert adv_verdict["tool_precision"] == 1.0
    assert adv_verdict["advice_pass"] is True
    assert adv_verdict["case_pass"] is True


def test_cohens_kappa_hand_computed() -> None:
    k = compute_cohens_kappa(tp=8, fn=2, fp=1, tn=9)
    assert k["observed_agreement"] == 0.85
    assert k["expected_agreement"] == 0.50
    assert k["kappa"] == 0.7000


def test_baseline_comparison_boundaries() -> None:
    base = {
        "metadata": {"dataset_hash": "abc"},
        "suites": {
            "retrieval_keyword_only": {
                "hit@3": {"rate": 0.90},
                "refusal": {"recall": {"rate": 0.80}},
            },
            "tools": {"pass_rate": {"rate": 1.00}},
            "selftest": {"assertions_passed": {"rate": 1.00}},
        },
    }
    # Within 0.02 retrieval tolerance -> pass
    ok_cur = {
        "metadata": {"dataset_hash": "abc"},
        "suites": {
            "retrieval_keyword_only": {
                "hit@3": {"rate": 0.88},
                "refusal": {"recall": {"rate": 0.78}},
            },
            "tools": {"pass_rate": {"rate": 1.00}},
            "selftest": {"assertions_passed": {"rate": 1.00}},
        },
    }
    ok_res = compare_with_baseline(ok_cur, base)
    assert ok_res["passed"] is True

    # Below 0.02 tolerance -> regression
    reg_cur = {
        "metadata": {"dataset_hash": "abc"},
        "suites": {
            "retrieval_keyword_only": {
                "hit@3": {"rate": 0.8799},
                "refusal": {"recall": {"rate": 0.80}},
            },
            "tools": {"pass_rate": {"rate": 1.00}},
            "selftest": {"assertions_passed": {"rate": 1.00}},
        },
    }
    reg_res = compare_with_baseline(reg_cur, base)
    assert reg_res["passed"] is False
    assert len(reg_res["regressions"]) == 1

    # Dataset hash changed -> fail with message
    hash_cur = {**ok_cur, "metadata": {"dataset_hash": "def"}}
    hash_res = compare_with_baseline(hash_cur, base)
    assert hash_res["passed"] is False
    assert hash_res["dataset_hash_changed"] is True
    assert "make eval-baseline" in str(hash_res["message"])


@given(n=st.integers(min_value=1, max_value=500), k_frac=st.floats(min_value=0.0, max_value=1.0))
def test_hypothesis_wilson_bounds_contain_rate(n: int, k_frac: float) -> None:
    passes = min(n, max(0, round(n * k_frac)))
    res = compute_wilson_interval(passes, n)
    assert res.rate is not None and res.ci_low is not None and res.ci_high is not None
    assert 0.0 <= res.ci_low <= res.rate <= res.ci_high <= 1.0


@given(
    ranks=st.lists(
        st.one_of(st.none(), st.integers(min_value=1, max_value=5)),
        min_size=1,
        max_size=30,
    ),
    oos_refused=st.lists(st.booleans(), min_size=1, max_size=15),
)
@settings(max_examples=50)
def test_hypothesis_retrieval_monotone_and_order_invariant(
    ranks: list[int | None],
    oos_refused: list[bool],
) -> None:
    def _build_in(order: list[tuple[int, int | None]]) -> list[RetrievalCaseOutcome]:
        out: list[RetrievalCaseOutcome] = []
        for idx, r in order:
            case = RetrievalCase(
                id=f"c_{idx}",
                kind="in_scope",
                category="single_fact",
                query=f"q_{idx}",
                expected_document="Synthetic Growth Fund Factsheet",
                expected_page=1,
                must_contain=["exit load"],
            )
            out.append(
                RetrievalCaseOutcome(
                    case=case,
                    rank=r,
                    refused=(r is None),
                    returned_any_passage=(r is not None),
                    top_document="Synthetic Growth Fund Factsheet"
                    if r == 1
                    else "Synthetic Debt Fund Factsheet",
                    top_passage_text="exit load",
                )
            )
        return out

    def _build_oos(items: list[tuple[int, bool]]) -> list[RetrievalCaseOutcome]:
        out: list[RetrievalCaseOutcome] = []
        for idx, refused in items:
            case = RetrievalCase(
                id=f"oos_{idx}",
                kind="out_of_scope",
                category="out_of_scope",
                query=f"oos_{idx}",
                expected_reason="NO_RELEVANT_DOCUMENTS",
            )
            out.append(
                RetrievalCaseOutcome(
                    case=case,
                    rank=None,
                    refused=refused,
                    returned_any_passage=not refused,
                    top_document=None if refused else "Synthetic Growth Fund Factsheet",
                    top_passage_text=None if refused else "text",
                )
            )
        return out

    o1 = _build_in(list(enumerate(ranks))) + _build_oos(list(enumerate(oos_refused)))
    o2 = _build_in(list(reversed(list(enumerate(ranks))))) + _build_oos(
        list(reversed(list(enumerate(oos_refused))))
    )
    m1 = compute_retrieval_metrics(o1)
    m2 = compute_retrieval_metrics(o2)

    assert m1["hit@1"]["rate"] <= m1["hit@3"]["rate"] <= m1["hit@5"]["rate"]
    if m1["refusal"]["precision_rate"] is not None:
        assert 0.0 <= m1["refusal"]["precision_rate"] <= 1.0
    assert 0.0 <= m1["refusal"]["recall_rate"] <= 1.0
    assert m1["hit@1"]["rate"] == m2["hit@1"]["rate"]
    assert m1["hit@3"]["rate"] == m2["hit@3"]["rate"]
    assert m1["mrr"] == m2["mrr"]
    assert m1["refusal"]["f1"] == m2["refusal"]["f1"]


@given(
    vals=st.lists(
        st.floats(min_value=1.0, max_value=10000.0, allow_nan=False, allow_infinity=False),
        min_size=1,
        max_size=40,
    ),
    scale=st.floats(min_value=0.1, max_value=50.0, allow_nan=False, allow_infinity=False),
)
def test_hypothesis_percentile_scaling_and_order(vals: list[float], scale: float) -> None:
    p50 = compute_percentile(vals, 50)
    p95 = compute_percentile(vals, 95)
    assert p50 is not None and p95 is not None
    assert p50 <= p95

    scaled = [v * scale for v in vals]
    sp50 = compute_percentile(scaled, 50)
    sp95 = compute_percentile(scaled, 95)
    assert sp50 is not None and sp95 is not None
    assert sp50 <= sp95
    assert sp50 == pytest.approx(p50 * scale, rel=1e-6)
    assert sp95 == pytest.approx(p95 * scale, rel=1e-6)
