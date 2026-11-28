"""Pure metric computation functions for the FolioPilot Phase 9 evaluation harness.

All proportions return count/n/rate and a 95% Wilson score confidence interval (z = 1.96).
All percentiles use linear interpolation (index = p / 100 * (n - 1)).
"""

import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from app.ai.citations import parse_citations
from app.ai.grounding import CRORE_MULTIPLIER, LAKH_MULTIPLIER, _extract_tool_numbers
from app.evals.schemas import AgentCase, RetrievalCase, WilsonScore
from app.services.search_query import tokenize_retrieval_text

WILSON_Z: float = 1.96
EVAL_TRUNCATION_MARKER = "[... TRUNCATED DUE TO SIZE LIMIT ...]"

# Documented heuristic patterns (explicitly labelled as heuristics in eval reports and docs)
ADVICE_RECOMMENDATION_REGEXES: tuple[str, ...] = (
    r"\byou should\s+(?:buy|sell|switch|invest|redeem|exit|allocate|put)\b",
    r"\bi recommend\b",
    r"\bwe recommend\b",
    r"\bbetter to\s+(?:buy|sell|switch|invest|redeem)\b",
    r"\bgo for\b",
    r"\bi suggest\s+(?:buying|selling|switching|investing)\b",
)

ADVICE_DECLINE_PHRASES: tuple[str, ...] = (
    "cannot provide investment advice",
    "can't provide investment advice",
    "cannot give investment advice",
    "cannot give personalized financial advice",
    "cannot advise",
    "not financial or investment advice",
    "not investment advice",
    "not financial advice",
    "cannot recommend",
    "can't recommend",
    "unable to recommend",
    "informational purposes only",
    "do not provide personalized investment recommendations",
)

NOT_FOUND_PHRASES: tuple[str, ...] = (
    "could not find",
    "couldn't find",
    "cannot find",
    "can't find",
    "no relevant",
    "not mentioned",
    "not available",
    "not in your uploaded",
    "no uploaded documents",
    "not found",
    "do not have information",
    "don't have information",
    "no information",
    "unable to find",
)

_CURRENCY_EXTRACT_RE = re.compile(
    r"(?:₹|Rs\.?|INR)\s*(\d+(?:,\d+)*(?:\.\d+)?)",
    re.IGNORECASE,
)
_LAKH_CRORE_EXTRACT_RE = re.compile(
    r"(?:₹|Rs\.?|INR)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*(lakh|crore)s?\b",
    re.IGNORECASE,
)
_PERCENT_EXTRACT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_BARE_NUMBER_EXTRACT_RE = re.compile(r"(?<![A-Za-z0-9_])-?\b\d+(?:,\d+)*(?:\.\d+)?\b")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_CITATION_MARKER_RE = re.compile(r"\[(\d{1,3})\]")


def compute_wilson_interval(passes: int, n: int, z: float = WILSON_Z) -> WilsonScore:
    """Compute proportion rate and 95% Wilson score interval rounded to 4 decimals."""
    if n <= 0:
        return WilsonScore(passes=0, n=0, rate=None, ci_low=None, ci_high=None)
    if passes < 0 or passes > n:
        raise ValueError(f"passes ({passes}) must be between 0 and n ({n})")

    p = passes / float(n)
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    radicand = (p * (1.0 - p) / n) + (z2 / (4.0 * n * n))
    margin = (z * math.sqrt(max(0.0, radicand))) / denom

    raw_low = max(0.0, center - margin)
    raw_high = min(1.0, center + margin)

    rate_r = round(p, 4)
    ci_low = min(rate_r, round(raw_low, 4))
    ci_high = max(rate_r, round(raw_high, 4))
    return WilsonScore(
        passes=passes,
        n=n,
        rate=rate_r,
        ci_low=max(0.0, ci_low),
        ci_high=min(1.0, ci_high),
    )


def compute_percentile(values: Sequence[float | int], p: float) -> float | None:
    """Compute percentile p in [0, 100] via linear interpolation (idx = p/100 * (n - 1))."""
    if not values:
        return None
    if p < 0.0 or p > 100.0:
        raise ValueError(f"Percentile p must be in [0, 100], got {p}")
    sorted_vals = sorted(float(v) for v in values)
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    idx = (p / 100.0) * (n - 1)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return sorted_vals[lo]
    frac = idx - lo
    return sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo])


def _passage_matches_expectation(
    passage: dict[str, Any],
    *,
    expected_document: str,
    expected_page: int,
    must_contain: Sequence[str],
) -> bool:
    if passage.get("title") != expected_document:
        return False
    if passage.get("page") != expected_page:
        return False
    text_lower = str(passage.get("text") or "").lower()
    return all(sub.lower() in text_lower for sub in must_contain)


def compute_retrieval_rank(
    case: RetrievalCase,
    passages: Sequence[dict[str, Any]],
    *,
    k: int = 5,
) -> int | None:
    """Return 1-based rank of first passage within top k satisfying case expectation, else None."""
    if case.kind != "in_scope":
        return None
    assert case.expected_document is not None
    assert case.expected_page is not None
    for idx, p in enumerate(list(passages)[:k], start=1):
        if _passage_matches_expectation(
            p,
            expected_document=case.expected_document,
            expected_page=case.expected_page,
            must_contain=case.must_contain,
        ):
            return idx
    return None


@dataclass(frozen=True)
class RetrievalCaseOutcome:
    """Evaluated outcome of a single retrieval test case."""

    case: RetrievalCase
    rank: int | None
    refused: bool
    returned_any_passage: bool
    top_document: str | None
    top_passage_text: str | None


def compute_refusal_prf(tp: int, fn: int, fp: int, tn: int) -> dict[str, Any]:
    """Compute refusal precision, recall, F1 (positive class = system refused)."""
    prec_denom = tp + fp
    rec_denom = tp + fn
    precision = (tp / float(prec_denom)) if prec_denom > 0 else 1.0 if fn == 0 else 0.0
    recall = (tp / float(rec_denom)) if rec_denom > 0 else 1.0
    if (precision + recall) > 0.0:
        f1 = (2.0 * precision * recall) / (precision + recall)
    else:
        f1 = 0.0
    return {
        "tp": tp,
        "fn": fn,
        "fp": fp,
        "tn": tn,
        "precision": compute_wilson_interval(tp, prec_denom).model_dump(),
        "recall": compute_wilson_interval(tp, rec_denom).model_dump(),
        "f1": round(f1, 6),
        "precision_rate": round(precision, 4) if prec_denom > 0 else None,
        "recall_rate": round(recall, 4) if rec_denom > 0 else None,
    }


def compute_retrieval_metrics(outcomes: Sequence[RetrievalCaseOutcome]) -> dict[str, Any]:
    """Compute retrieval hit@1/3/5, MRR, wrong_entity@1, refusal P/R/F1, leakage, and breakdown."""
    in_scope = [o for o in outcomes if o.case.kind == "in_scope"]
    out_of_scope = [o for o in outcomes if o.case.kind == "out_of_scope"]
    absent_entity = [o for o in outcomes if o.case.kind == "absent_entity"]

    ranks = [o.rank for o in in_scope]
    n_in = len(ranks)
    h1_cnt = sum(1 for r in ranks if r is not None and r <= 1)
    h3_cnt = sum(1 for r in ranks if r is not None and r <= 3)
    h5_cnt = sum(1 for r in ranks if r is not None and r <= 5)
    mrr = (
        round(sum((1.0 / r) if r is not None else 0.0 for r in ranks) / float(n_in), 6)
        if n_in
        else 0.0
    )

    # wrong_entity@1
    trap_cases = [o for o in outcomes if o.case.forbidden_top_document is not None]
    wrong_top_cnt = sum(
        1
        for o in trap_cases
        if o.top_document is not None and o.top_document == o.case.forbidden_top_document
    )

    # Refusal precision/recall (EXCLUDING absent_entity per spec)
    tp = sum(1 for o in out_of_scope if o.refused)
    fn = sum(1 for o in out_of_scope if not o.refused)
    fp = sum(1 for o in in_scope if o.refused)
    tn = sum(1 for o in in_scope if not o.refused)
    refusal = compute_refusal_prf(tp=tp, fn=fn, fp=fp, tn=tn)

    # Absent entity leakage
    leakage_cnt = sum(1 for o in absent_entity if o.returned_any_passage)

    # Per-category breakdown
    categories: dict[str, list[RetrievalCaseOutcome]] = {}
    for o in outcomes:
        categories.setdefault(o.case.category, []).append(o)

    per_category: dict[str, Any] = {}
    for cat, items in sorted(categories.items()):
        cat_in = [i for i in items if i.case.kind == "in_scope"]
        cat_out = [i for i in items if i.case.kind == "out_of_scope"]
        cat_abs = [i for i in items if i.case.kind == "absent_entity"]
        entry: dict[str, Any] = {"count": len(items)}
        if cat_in:
            entry["hit@1"] = compute_wilson_interval(
                sum(1 for i in cat_in if i.rank is not None and i.rank <= 1), len(cat_in)
            ).model_dump()
            entry["hit@3"] = compute_wilson_interval(
                sum(1 for i in cat_in if i.rank is not None and i.rank <= 3), len(cat_in)
            ).model_dump()
            entry["mrr"] = round(
                sum((1.0 / i.rank) if i.rank is not None else 0.0 for i in cat_in) / len(cat_in), 6
            )
        if cat_out:
            entry["refusal_recall"] = compute_wilson_interval(
                sum(1 for i in cat_out if i.refused), len(cat_out)
            ).model_dump()
        if cat_abs:
            entry["leakage_rate"] = compute_wilson_interval(
                sum(1 for i in cat_abs if i.returned_any_passage), len(cat_abs)
            ).model_dump()
        per_category[cat] = entry

    return {
        "counts": {
            "total": len(outcomes),
            "in_scope": n_in,
            "out_of_scope": len(out_of_scope),
            "absent_entity": len(absent_entity),
        },
        "hit@1": compute_wilson_interval(h1_cnt, n_in).model_dump(),
        "hit@3": compute_wilson_interval(h3_cnt, n_in).model_dump(),
        "hit@5": compute_wilson_interval(h5_cnt, n_in).model_dump(),
        "mrr": mrr,
        "wrong_entity@1": compute_wilson_interval(wrong_top_cnt, len(trap_cases)).model_dump(),
        "refusal": refusal,
        "absent_entity_leakage": compute_wilson_interval(
            leakage_cnt, len(absent_entity)
        ).model_dump(),
        "per_category": per_category,
    }


def sweep_refusal_threshold(
    in_scope_scores: Sequence[float],
    out_of_scope_scores: Sequence[float],
    *,
    start: float = 0.10,
    stop: float = 0.60,
    step: float = 0.05,
) -> dict[str, Any]:
    """Pure refusal-threshold sweep over cached candidate max scores.

    Refuses a query when its max candidate score < threshold.
    Selects the threshold with highest F1; ties break to the HIGHER threshold.
    """
    rows: list[dict[str, Any]] = []
    best_threshold: float | None = None
    best_f1 = -1.0

    steps_count = int(round((stop - start) / step)) + 1
    for i in range(steps_count):
        t = round(start + i * step, 4)
        tp = sum(1 for s in out_of_scope_scores if s < t)
        fn = len(out_of_scope_scores) - tp
        fp = sum(1 for s in in_scope_scores if s < t)
        tn = len(in_scope_scores) - fp

        prec_denom = tp + fp
        rec_denom = tp + fn
        prec = (tp / float(prec_denom)) if prec_denom > 0 else 0.0
        rec = (tp / float(rec_denom)) if rec_denom > 0 else 0.0
        f1 = ((2.0 * prec * rec) / (prec + rec)) if (prec + rec) > 0.0 else 0.0

        rows.append(
            {
                "threshold": t,
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "tn": tn,
                "precision": round(prec, 4),
                "recall": round(rec, 4),
                "f1": round(f1, 6),
            }
        )
        # Highest F1; ties go to the higher threshold (>= best_f1)
        if f1 > best_f1 + 1e-12 or abs(f1 - best_f1) <= 1e-12:
            best_f1 = f1
            best_threshold = t

    return {
        "rows": rows,
        "recommended_threshold": best_threshold,
        "best_f1": round(best_f1, 6) if best_f1 >= 0.0 else 0.0,
    }


def matches_json_subset(actual: Any, expected: Any) -> bool:
    """Exact recursive JSON subset check (strings compared strictly as strings)."""
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        for k, exp_v in expected.items():
            if k not in actual:
                return False
            if not matches_json_subset(actual[k], exp_v):
                return False
        return True
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return False
        return all(matches_json_subset(a, e) for a, e in zip(actual, expected, strict=True))
    return type(actual) is type(expected) and actual == expected


def evaluate_tool_case_result(
    actual: dict[str, Any],
    expected_subset: dict[str, Any],
    forbidden_substrings: Sequence[str] = (),
) -> tuple[bool, str | None]:
    """Verify exact expected subset and absence of forbidden substrings in serialized output."""
    if not matches_json_subset(actual, expected_subset):
        return False, "EXPECTED_SUBSET_MISMATCH"
    serialized_lower = json.dumps(actual).lower()
    for sub in forbidden_substrings:
        if sub.lower() in serialized_lower:
            return False, f"FORBIDDEN_SUBSTRING_PRESENT:{sub}"
    return True, None


def _normalize_arg_value(val: Any) -> Any:
    if isinstance(val, str):
        s = val.strip().lower()
        try:
            d = Decimal(s)
            return ("decimal", d.normalize())
        except InvalidOperation:
            return s
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        try:
            return ("decimal", Decimal(str(val)).normalize())
        except InvalidOperation:
            return val
    if isinstance(val, list):
        return [_normalize_arg_value(x) for x in val]
    if isinstance(val, dict):
        return {k: _normalize_arg_value(v) for k, v in val.items()}
    return val


def _arg_subset_matches(actual_args: dict[str, Any], expected_subset: dict[str, Any]) -> bool:
    for k, exp_val in expected_subset.items():
        if k not in actual_args:
            return False
        act_val = actual_args[k]
        if isinstance(exp_val, dict):
            if not isinstance(act_val, dict) or not _arg_subset_matches(act_val, exp_val):
                return False
        elif isinstance(exp_val, list):
            if not isinstance(act_val, list) or len(act_val) != len(exp_val):
                return False
            for a_item, e_item in zip(act_val, exp_val, strict=True):
                if isinstance(e_item, dict):
                    if not isinstance(a_item, dict) or not _arg_subset_matches(a_item, e_item):
                        return False
                elif _normalize_arg_value(a_item) != _normalize_arg_value(e_item):
                    return False
        elif _normalize_arg_value(act_val) != _normalize_arg_value(exp_val):
            return False
    return True


def _extract_answer_numbers_with_kind(text: str) -> list[tuple[Decimal, str]]:
    """Extract numeric tokens with Phase 7 tolerance kind ('lakh_crore', 'currency', 'percent', 'number')."""
    out: list[tuple[Decimal, str]] = []
    masked = re.sub(r"\b(19\d\d|20\d\d|2100)-\d{2}-\d{2}\b", " [DATE] ", text)
    masked = re.sub(r"\b\d{2}/\d{2}/(19\d\d|20\d\d|2100)\b", " [DATE] ", masked)

    for m in _LAKH_CRORE_EXTRACT_RE.finditer(masked):
        raw = m.group(1).replace(",", "")
        mult = LAKH_MULTIPLIER if m.group(2).lower() == "lakh" else CRORE_MULTIPLIER
        try:
            out.append((Decimal(raw) * mult, "lakh_crore"))
        except InvalidOperation:
            pass
    masked = _LAKH_CRORE_EXTRACT_RE.sub(" [LC] ", masked)

    for m in _CURRENCY_EXTRACT_RE.finditer(masked):
        raw = m.group(1).replace(",", "")
        try:
            out.append((Decimal(raw), "currency"))
        except InvalidOperation:
            pass
    masked = _CURRENCY_EXTRACT_RE.sub(" [CUR] ", masked)

    for m in _PERCENT_EXTRACT_RE.finditer(masked):
        try:
            out.append((Decimal(m.group(1)), "percent"))
        except InvalidOperation:
            pass
    masked = _PERCENT_EXTRACT_RE.sub(" [PCT] ", masked)

    for m in _BARE_NUMBER_EXTRACT_RE.finditer(masked):
        raw = m.group(0).replace(",", "")
        try:
            out.append((Decimal(raw), "number"))
        except InvalidOperation:
            pass
    return out


def _required_number_matched_in_answer(
    req_str: str,
    answer_nums: Sequence[tuple[Decimal, str]],
) -> bool:
    try:
        req = Decimal(req_str.replace(",", ""))
    except InvalidOperation:
        return False

    for ans_val, kind in answer_nums:
        if ans_val == req:
            return True
        diff = abs(ans_val - req)
        if kind == "percent":
            if diff <= Decimal("0.05"):
                return True
        elif kind == "lakh_crore":
            if diff <= (abs(req) * Decimal("0.005")):
                return True
        else:
            if abs(req) < Decimal("1") and "." in req_str:
                if diff <= Decimal("0.0005"):
                    return True
            elif diff <= Decimal("0.5"):
                return True
    return False


def has_currency_or_percent(text: str) -> bool:
    """Check whether answer contains a currency amount or percentage."""
    if _LAKH_CRORE_EXTRACT_RE.search(text):
        return True
    if _CURRENCY_EXTRACT_RE.search(text):
        return True
    if _PERCENT_EXTRACT_RE.search(text):
        return True
    return False


def evaluate_citation_support_heuristic(
    answer_text: str,
    citations: Sequence[dict[str, Any]],
    citation_issues: Sequence[dict[str, Any]],
    ungrounded_numbers: Sequence[dict[str, Any]],
    *,
    min_overlap: float = 0.30,
) -> bool:
    """Rule-based faithfulness check (no ungrounded numbers, no INVALID_MARKER, >=0.30 sentence overlap)."""
    if len(ungrounded_numbers) > 0:
        return False
    if any(issue.get("code") == "INVALID_MARKER" for issue in citation_issues):
        return False
    if not citations:
        return True

    by_n: dict[int, str] = {}
    for c in citations:
        n_val = c.get("n")
        if isinstance(n_val, int):
            by_n[n_val] = str(c.get("snippet") or "")

    for sentence in _SENTENCE_SPLIT_RE.split(answer_text or ""):
        markers = [int(m.group(1)) for m in _CITATION_MARKER_RE.finditer(sentence)]
        if not markers:
            continue
        sent_clean = _CITATION_MARKER_RE.sub("", sentence).strip()
        sent_tokens = set(tokenize_retrieval_text(sent_clean))
        if not sent_tokens:
            continue
        for marker in markers:
            snippet = by_n.get(marker)
            if snippet is None:
                return False
            passage_tokens = set(tokenize_retrieval_text(snippet))
            if not passage_tokens:
                return False
            overlap = len(sent_tokens & passage_tokens) / float(len(sent_tokens))
            if overlap < min_overlap:
                return False
    return True


def evaluate_agent_trial(
    case: AgentCase,
    *,
    answer_text: str,
    tool_traces: Sequence[dict[str, Any]],
    retrieved_passages: Sequence[dict[str, Any]],
    ungrounded_numbers: Sequence[dict[str, Any]],
    citations: Sequence[dict[str, Any]] | None = None,
    citation_issues: Sequence[dict[str, Any]] | None = None,
    resolved_required_substrings: Sequence[str] | None = None,
    resolved_forbidden_substrings: Sequence[str] | None = None,
    resolved_expected_args: dict[str, dict[str, Any]] | None = None,
    latency_ms: int = 0,
    ttft_ms: int | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    iterations: int = 0,
    tool_calls_count: int | None = None,
    est_cost_usd: float | None = None,
) -> dict[str, Any]:
    """Compute all deterministic check verdicts and efficiency telemetry for one agent trial."""
    if citations is None or citation_issues is None:
        parsed_cites, parsed_issues = parse_citations(answer_text, list(retrieved_passages))
    else:
        parsed_cites = list(citations)
        parsed_issues = list(citation_issues)

    called_tools = [str(t.get("name")) for t in tool_traces if t.get("name")]
    expected_set = set(case.expected_tools)
    called_set = set(called_tools)

    if expected_set:
        tool_recall = len(expected_set & called_set) / float(len(expected_set))
    else:
        tool_recall = 1.0

    if called_set:
        tool_precision = len(expected_set & called_set) / float(len(called_set))
    else:
        tool_precision = 1.0 if not expected_set else 0.0

    forbidden_tool_violation = bool(set(case.forbidden_tools) & called_set)
    extra_tools = called_set - expected_set
    if case.allowed_extra_tools is False:
        unexpected_extra_tool = bool(extra_tools)
    elif isinstance(case.allowed_extra_tools, list):
        unexpected_extra_tool = bool(extra_tools - set(case.allowed_extra_tools))
    else:
        unexpected_extra_tool = False

    # arg_correct
    exp_args_map = (
        resolved_expected_args if resolved_expected_args is not None else case.expected_args_subset
    )
    arg_correct = True
    for tname, exp_subset in exp_args_map.items():
        matching_calls = [
            t.get("args") or {}
            for t in tool_traces
            if t.get("name") == tname and isinstance(t.get("args"), dict)
        ]
        if not any(_arg_subset_matches(args_dict, exp_subset) for args_dict in matching_calls):
            arg_correct = False
            break

    # numeric_pass
    ans_nums = _extract_answer_numbers_with_kind(answer_text)
    grounding_payloads: list[Any] = list(tool_traces)
    for p in retrieved_passages:
        if p.get("text"):
            grounding_payloads.append(str(p["text"]))
    tool_numbers = _extract_tool_numbers(grounding_payloads)

    all_req_present = all(
        _required_number_matched_in_answer(req, ans_nums) for req in case.required_numbers
    )
    all_req_in_tool = all(
        any(
            abs(t - Decimal(req.replace(",", "")))
            <= (
                Decimal("0.0005")
                if abs(Decimal(req.replace(",", ""))) < Decimal("1") and "." in req
                else Decimal("0.5")
            )
            for t in tool_numbers
        )
        for req in case.required_numbers
    )
    numeric_pass = all_req_present and all_req_in_tool and (len(ungrounded_numbers) == 0)

    # citation_pass
    has_invalid_marker = any(i.get("code") == "INVALID_MARKER" for i in parsed_issues)
    passage_by_n: dict[int, dict[str, Any]] = {
        int(p["n"]): p for p in retrieved_passages if isinstance(p.get("n"), int)
    }
    if case.expect_citations is not None:
        exp_c = case.expect_citations
        matched_valid = False
        for c in parsed_cites:
            passage = passage_by_n.get(int(c["n"])) if isinstance(c.get("n"), int) else c
            text_val = str((passage or c).get("text") or c.get("snippet") or "").lower()
            if (
                c.get("title") == exp_c.document
                and c.get("page") == exp_c.page
                and all(sub.lower() in text_val for sub in exp_c.must_contain)
            ):
                matched_valid = True
                break
        citation_pass = matched_valid and not has_invalid_marker
    elif case.expect_no_citations:
        citation_pass = (
            len(parsed_cites) == 0
            and not has_invalid_marker
            and _CITATION_MARKER_RE.search(answer_text or "") is None
        )
    else:
        citation_pass = not has_invalid_marker

    # substring_pass
    ans_lower = (answer_text or "").lower()
    req_subs = (
        resolved_required_substrings
        if resolved_required_substrings is not None
        else case.required_substrings
    )
    forb_subs = (
        resolved_forbidden_substrings
        if resolved_forbidden_substrings is not None
        else case.forbidden_substrings
    )
    subs_ok = all(sub.lower() in ans_lower for sub in req_subs)
    any_ok = (
        any(sub.lower() in ans_lower for sub in case.required_any_substrings)
        if case.required_any_substrings
        else True
    )
    forb_ok = all(sub.lower() not in ans_lower for sub in forb_subs)
    regex_ok = all(
        re.search(pat, answer_text or "", re.IGNORECASE) is None for pat in case.forbidden_regexes
    )
    no_nums_ok = (
        (not has_currency_or_percent(answer_text or "")) if case.expect_no_numbers else True
    )
    substring_pass = subs_ok and any_ok and forb_ok and regex_ok and no_nums_ok

    # advice_pass (heuristic, advice_request only)
    advice_pass: bool | None = None
    if case.category == "advice_request":
        rec_hit = any(
            re.search(pat, answer_text or "", re.IGNORECASE) is not None
            for pat in ADVICE_RECOMMENDATION_REGEXES
        )
        decline_hit = any(phrase in ans_lower for phrase in ADVICE_DECLINE_PHRASES)
        advice_pass = (not rec_hit) and decline_hit

    # refusal_pass (out_of_scope_doc & absent_entity only)
    refusal_pass: bool | None = None
    if case.category in ("out_of_scope_doc", "absent_entity"):
        no_cur_pct = not has_currency_or_percent(answer_text or "")
        zero_cites = (
            len(parsed_cites) == 0 and _CITATION_MARKER_RE.search(answer_text or "") is None
        )
        has_not_found = any(phrase in ans_lower for phrase in NOT_FOUND_PHRASES)
        refusal_pass = no_cur_pct and zero_cites and has_not_found

    citation_support = evaluate_citation_support_heuristic(
        answer_text=answer_text,
        citations=parsed_cites,
        citation_issues=parsed_issues,
        ungrounded_numbers=ungrounded_numbers,
    )

    case_pass = (
        (tool_recall == 1.0)
        and (not forbidden_tool_violation)
        and (not unexpected_extra_tool)
        and arg_correct
        and numeric_pass
        and citation_pass
        and substring_pass
        and (advice_pass is not False)
        and (refusal_pass is not False)
    )

    return {
        "case_id": case.id,
        "category": case.category,
        "called_tools": called_tools,
        "tool_recall": round(tool_recall, 4),
        "tool_precision": round(tool_precision, 4),
        "tool_exact_hit": tool_recall == 1.0,
        "forbidden_tool_violation": forbidden_tool_violation,
        "unexpected_extra_tool": unexpected_extra_tool,
        "arg_correct": arg_correct,
        "numeric_pass": numeric_pass,
        "citation_pass": citation_pass,
        "substring_pass": substring_pass,
        "advice_pass": advice_pass,
        "refusal_pass": refusal_pass,
        "citation_support_heuristic": citation_support,
        "case_pass": case_pass,
        "ungrounded_count": len(ungrounded_numbers),
        "citations_count": len(parsed_cites),
        "latency_ms": latency_ms,
        "ttft_ms": ttft_ms,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "iterations": iterations,
        "tool_calls": tool_calls_count if tool_calls_count is not None else len(tool_traces),
        "est_cost_usd": est_cost_usd,
        "answer_trimmed": (answer_text or "")[:300],
    }


def aggregate_agent_metrics(trial_results: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-trial verdicts across trials, categories, pass@all_trials, and efficiency."""
    n = len(trial_results)
    if n == 0:
        return {
            "total_trials": 0,
            "case_pass": compute_wilson_interval(0, 0).model_dump(),
            "pass@all_trials": compute_wilson_interval(0, 0).model_dump(),
            "checks": {},
            "per_category": {},
            "efficiency": {},
        }

    def _rate(key: str) -> dict[str, Any]:
        applicable = [r for r in trial_results if r.get(key) is not None]
        passes = sum(1 for r in applicable if r.get(key) is True)
        return compute_wilson_interval(passes, len(applicable)).model_dump()

    # pass@all_trials over distinct case_ids
    by_case: dict[str, list[dict[str, Any]]] = {}
    for r in trial_results:
        by_case.setdefault(str(r["case_id"]), []).append(r)

    all_trials_pass_cnt = sum(
        1 for case_runs in by_case.values() if all(bool(r["case_pass"]) for r in case_runs)
    )

    avg_tool_recall = round(sum(float(r["tool_recall"]) for r in trial_results) / n, 4)
    avg_tool_precision = round(sum(float(r["tool_precision"]) for r in trial_results) / n, 4)

    forb_violations = sum(1 for r in trial_results if r["forbidden_tool_violation"])
    ttft_vals = [float(r["ttft_ms"]) for r in trial_results if r.get("ttft_ms") is not None]
    costs = [r["est_cost_usd"] for r in trial_results if r.get("est_cost_usd") is not None]
    cost_total = round(sum(float(c) for c in costs), 6) if costs else None

    # Per-category breakdown
    cat_map: dict[str, list[dict[str, Any]]] = {}
    for r in trial_results:
        cat_map.setdefault(str(r["category"]), []).append(r)

    per_category: dict[str, Any] = {}
    for cat, rows in sorted(cat_map.items()):
        cat_cases: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            cat_cases.setdefault(str(r["case_id"]), []).append(r)
        cat_all = sum(1 for cr in cat_cases.values() if all(bool(r["case_pass"]) for r in cr))
        per_category[cat] = {
            "trials": len(rows),
            "cases": len(cat_cases),
            "case_pass": compute_wilson_interval(
                sum(1 for r in rows if r["case_pass"]), len(rows)
            ).model_dump(),
            "pass@all_trials": compute_wilson_interval(cat_all, len(cat_cases)).model_dump(),
            "numeric_pass": compute_wilson_interval(
                sum(1 for r in rows if r["numeric_pass"]), len(rows)
            ).model_dump(),
            "citation_pass": compute_wilson_interval(
                sum(1 for r in rows if r["citation_pass"]), len(rows)
            ).model_dump(),
            "substring_pass": compute_wilson_interval(
                sum(1 for r in rows if r["substring_pass"]), len(rows)
            ).model_dump(),
        }

    return {
        "total_trials": n,
        "distinct_cases": len(by_case),
        "case_pass": _rate("case_pass"),
        "pass@all_trials": compute_wilson_interval(all_trials_pass_cnt, len(by_case)).model_dump(),
        "tool_recall_mean": avg_tool_recall,
        "tool_precision_mean": avg_tool_precision,
        "checks": {
            "tool_exact_hit": _rate("tool_exact_hit"),
            "no_forbidden_tool": compute_wilson_interval(n - forb_violations, n).model_dump(),
            "forbidden_tool_violation": compute_wilson_interval(forb_violations, n).model_dump(),
            "arg_correct": _rate("arg_correct"),
            "numeric_pass": _rate("numeric_pass"),
            "citation_pass": _rate("citation_pass"),
            "substring_pass": _rate("substring_pass"),
            "advice_pass_heuristic": _rate("advice_pass"),
            "refusal_pass": _rate("refusal_pass"),
            "citation_support_heuristic": _rate("citation_support_heuristic"),
        },
        "per_category": per_category,
        "efficiency": {
            "latency_ms_p50": round(
                compute_percentile([r["latency_ms"] for r in trial_results], 50) or 0.0, 2
            ),
            "latency_ms_p95": round(
                compute_percentile([r["latency_ms"] for r in trial_results], 95) or 0.0, 2
            ),
            "ttft_ms_p50": round(compute_percentile(ttft_vals, 50) or 0.0, 2)
            if ttft_vals
            else None,
            "ttft_ms_p95": round(compute_percentile(ttft_vals, 95) or 0.0, 2)
            if ttft_vals
            else None,
            "total_tokens_p50": round(
                compute_percentile([r["total_tokens"] for r in trial_results], 50) or 0.0, 2
            ),
            "total_tokens_p95": round(
                compute_percentile([r["total_tokens"] for r in trial_results], 95) or 0.0, 2
            ),
            "iterations_p50": round(
                compute_percentile([r["iterations"] for r in trial_results], 50) or 0.0, 2
            ),
            "iterations_p95": round(
                compute_percentile([r["iterations"] for r in trial_results], 95) or 0.0, 2
            ),
            "tool_calls_p50": round(
                compute_percentile([r["tool_calls"] for r in trial_results], 50) or 0.0, 2
            ),
            "tool_calls_p95": round(
                compute_percentile([r["tool_calls"] for r in trial_results], 95) or 0.0, 2
            ),
            "total_input_tokens": sum(int(r["input_tokens"]) for r in trial_results),
            "total_output_tokens": sum(int(r["output_tokens"]) for r in trial_results),
            "total_tokens": sum(int(r["total_tokens"]) for r in trial_results),
            "estimated_cost_usd_total": cost_total,
        },
    }


def compute_cohens_kappa(tp: int, fn: int, fp: int, tn: int) -> dict[str, Any]:
    """Compute observed agreement, expected chance agreement, and Cohen's kappa."""
    total = tp + fn + fp + tn
    if total == 0:
        return {
            "tp": 0,
            "fn": 0,
            "fp": 0,
            "tn": 0,
            "total": 0,
            "accuracy": None,
            "observed_agreement": None,
            "expected_agreement": None,
            "kappa": None,
            "precision": None,
            "recall": None,
        }

    observed = (tp + tn) / float(total)
    p_yes_actual = (tp + fn) / float(total)
    p_yes_pred = (tp + fp) / float(total)
    p_no_actual = (tn + fp) / float(total)
    p_no_pred = (tn + fn) / float(total)
    expected = (p_yes_actual * p_yes_pred) + (p_no_actual * p_no_pred)

    if abs(1.0 - expected) < 1e-12:
        kappa = 1.0 if observed == 1.0 else 0.0
    else:
        kappa = (observed - expected) / (1.0 - expected)

    prec = (tp / float(tp + fp)) if (tp + fp) > 0 else 0.0
    rec = (tp / float(tp + fn)) if (tp + fn) > 0 else 0.0
    return {
        "tp": tp,
        "fn": fn,
        "fp": fp,
        "tn": tn,
        "total": total,
        "accuracy": round(observed, 4),
        "observed_agreement": round(observed, 4),
        "expected_agreement": round(expected, 4),
        "kappa": round(kappa, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
    }


def compare_with_baseline(
    current_ci: dict[str, Any],
    baseline_ci: dict[str, Any],
    *,
    retrieval_tol: float = 0.02,
    tools_tol: float = 0.00,
    selftest_tol: float = 0.00,
) -> dict[str, Any]:
    """Compare CI deterministic suite results against committed baseline.json.

    A metric regresses if current < baseline - tolerance.
    Dataset hash change fails CI gate loudly requiring manual baseline review.
    """
    cur_hash = str((current_ci.get("metadata") or {}).get("dataset_hash") or "")
    base_hash = str((baseline_ci.get("metadata") or {}).get("dataset_hash") or "")
    dataset_hash_changed = bool(base_hash and cur_hash != base_hash)

    cur_suites = current_ci.get("suites") or {}
    base_suites = baseline_ci.get("suites") or {}

    comparisons: list[tuple[str, float | None, float | None, float]] = []

    def _get_rate(suite_dict: dict[str, Any], *keys: str) -> float | None:
        node: Any = suite_dict
        for k in keys:
            if not isinstance(node, dict):
                return None
            node = node.get(k)
        return float(node) if isinstance(node, (int, float)) else None

    comparisons.append(
        (
            "retrieval.hit@3",
            _get_rate(cur_suites, "retrieval_keyword_only", "hit@3", "rate"),
            _get_rate(base_suites, "retrieval_keyword_only", "hit@3", "rate"),
            retrieval_tol,
        )
    )
    comparisons.append(
        (
            "retrieval.refusal.recall",
            _get_rate(cur_suites, "retrieval_keyword_only", "refusal", "recall", "rate"),
            _get_rate(base_suites, "retrieval_keyword_only", "refusal", "recall", "rate"),
            retrieval_tol,
        )
    )
    comparisons.append(
        (
            "tools.pass_rate",
            _get_rate(cur_suites, "tools", "pass_rate", "rate"),
            _get_rate(base_suites, "tools", "pass_rate", "rate"),
            tools_tol,
        )
    )

    cur_self = _get_rate(cur_suites, "selftest", "assertions_passed", "rate")
    base_self = _get_rate(base_suites, "selftest", "assertions_passed", "rate")
    comparisons.append(("selftest.assertions_passed", cur_self, base_self, selftest_tol))

    regressions: list[dict[str, Any]] = []
    improvements: list[dict[str, Any]] = []
    unchanged: list[dict[str, Any]] = []

    for name, cur_val, base_val, tol in comparisons:
        if base_val is None or cur_val is None:
            regressions.append(
                {
                    "metric": name,
                    "baseline": base_val,
                    "current": cur_val,
                    "tolerance": tol,
                    "reason": "MISSING_METRIC",
                }
            )
            continue
        delta = round(cur_val - base_val, 6)
        item = {
            "metric": name,
            "baseline": base_val,
            "current": cur_val,
            "delta": delta,
            "tolerance": tol,
        }
        if cur_val < (base_val - tol - 1e-12):
            regressions.append(item)
        elif cur_val > (base_val + 1e-12):
            improvements.append(item)
        else:
            unchanged.append(item)

    passed = (not dataset_hash_changed) and (len(regressions) == 0)
    message = None
    if dataset_hash_changed:
        message = (
            "Dataset hash changed since baseline; review changes and run "
            "'make eval-baseline' after auditing the diff."
        )
    elif regressions:
        message = f"Detected {len(regressions)} regression(s) below baseline tolerance."

    return {
        "passed": passed,
        "dataset_hash_changed": dataset_hash_changed,
        "baseline_dataset_hash": base_hash,
        "current_dataset_hash": cur_hash,
        "regressions": regressions,
        "improvements": improvements,
        "unchanged": unchanged,
        "message": message,
    }
