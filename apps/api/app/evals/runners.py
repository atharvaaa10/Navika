"""Evaluation suite runners for retrieval, tools, selftest, calibration, live agent, judge, and CI."""

import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from app.ai.embeddings import EmbeddingClient, FakeEmbedder, OpenAICompatEmbedder
from app.ai.openai_compat import OpenAICompatClient
from app.ai.tools import default_tool_registry
from app.ai.tools.registry import ToolContext
from app.core.config import Settings, get_settings
from app.core.constants import RETRIEVAL_CANDIDATES, RRF_K
from app.evals.assistant_exec import execute_assistant_case
from app.evals.db import (
    EVALS_DIR,
    create_eval_engine,
    create_eval_session_factory,
    recreate_eval_database,
)
from app.evals.judge import evaluate_judge_calibration, judge_answer_faithfulness
from app.evals.metrics import (
    RetrievalCaseOutcome,
    aggregate_agent_metrics,
    compare_with_baseline,
    compute_retrieval_metrics,
    compute_retrieval_rank,
    compute_wilson_interval,
    evaluate_agent_trial,
    evaluate_tool_case_result,
    sweep_refusal_threshold,
)
from app.evals.report import build_run_metadata, write_eval_report
from app.evals.schemas import AgentCase, JudgeCalibrationItem, RetrievalCase, ToolCase
from app.evals.seed import EVAL_CLOCK_UTC, EvalSeedState, seed_eval_data
from app.evals.selftest import run_selftest_suite
from app.evals.validator import (
    load_jsonl_dataset,
    resolve_placeholders,
    validate_agent_dataset,
    validate_all_datasets,
    validate_judge_calibration_dataset,
    validate_retrieval_dataset,
    validate_tools_dataset,
)
from app.repositories.documents import DocumentRepository
from app.services.retrieval import RetrievalService, serialize_passage_dict
from app.services.retrieval_rank import compute_keyword_overlap, fuse_rrf
from app.services.search_query import (
    DOC_QUERY_MAX_CHARS,
    build_simple_tsquery,
    tokenize_retrieval_query,
    tokenize_retrieval_text,
)

DATASETS_DIR = EVALS_DIR / "datasets"
BASELINE_PATH = EVALS_DIR / "baseline.json"

RetrievalMode = Literal["keyword_only", "hybrid_fake", "hybrid_real"]


def _timestamp_slug() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _git_sha() -> str:
    return os.environ.get("EVAL_GIT_SHA", "").strip() or "unknown"


def _make_real_embedder(settings: Settings) -> OpenAICompatEmbedder:
    if not settings.EMBEDDING_BASE_URL or not settings.EMBEDDING_MODEL:
        raise RuntimeError(
            "EMBEDDING_BASE_URL and EMBEDDING_MODEL are required for hybrid_real retrieval mode"
        )
    return OpenAICompatEmbedder(
        base_url=settings.EMBEDDING_BASE_URL,
        api_key=settings.EMBEDDING_API_KEY,
        model=settings.EMBEDDING_MODEL,
        dimensions=settings.EMBEDDING_DIMENSIONS,
        doc_prefix=settings.EMBEDDING_DOC_PREFIX,
        query_prefix=settings.EMBEDDING_QUERY_PREFIX,
        input_max_chars=settings.EMBEDDING_INPUT_MAX_CHARS,
        timeout_s=settings.EMBEDDING_REQUEST_DELAY_MS
        if hasattr(settings, "EMBEDDING_REQUEST_DELAY_MS")
        else settings.EMBEDDING_REQUEST_TIMEOUT_S,
    )


def _make_live_llm_client(
    settings: Settings, *, model_override: str | None = None
) -> OpenAICompatClient:
    if settings.LLM_PROVIDER != "openai_compat":
        raise RuntimeError(
            "Live LLM runs require LLM_PROVIDER=openai_compat. "
            "Use 'make eval-selftest' to run the deterministic scripted harness check."
        )
    if not settings.LLM_BASE_URL:
        raise RuntimeError("LLM_BASE_URL is required when LLM_PROVIDER=openai_compat")
    return OpenAICompatClient(
        base_url=settings.LLM_BASE_URL,
        api_key=settings.LLM_API_KEY,
        model=model_override or settings.llm_model,
        timeout_s=settings.ASSISTANT_REQUEST_TIMEOUT_S,
    )


async def _prepare_seeded_eval_env(
    settings: Settings,
    *,
    embedder: EmbeddingClient | None = None,
) -> tuple[Any, Any, EvalSeedState]:
    eval_db_url, _ = await recreate_eval_database(settings)
    engine = create_eval_engine(eval_db_url, settings)
    session_factory = create_eval_session_factory(engine)
    try:
        seed_state = await seed_eval_data(session_factory, settings=settings, embedder=embedder)
    except Exception:
        await engine.dispose()
        raise
    return engine, session_factory, seed_state


async def execute_retrieval_cases(
    session_factory: Any,
    seed_state: EvalSeedState,
    cases: list[RetrievalCase],
    *,
    mode: RetrievalMode,
    settings: Settings,
    embedder: EmbeddingClient | None = None,
) -> dict[str, Any]:
    """Run retrieval cases against an already-seeded _eval DB and compute all metrics."""
    active_embedder: EmbeddingClient | None = None
    active_settings = settings
    if mode == "keyword_only":
        active_embedder = None
    elif mode == "hybrid_fake":
        active_embedder = embedder or FakeEmbedder()
        active_settings = settings.model_copy(update={"EMBEDDING_PROVIDER": "fake"})
    elif mode == "hybrid_real":
        active_embedder = embedder or _make_real_embedder(settings)

    outcomes: list[RetrievalCaseOutcome] = []
    failures: list[dict[str, Any]] = []

    async with session_factory() as session:
        for case in cases:
            outcome = await RetrievalService.search(
                session,
                user_id=seed_state.user_a_id,
                query=case.query,
                scheme_code=case.scheme_code,
                limit=5,
                embedder=active_embedder,
                settings=active_settings,
            )
            passages = [serialize_passage_dict(p) for p in outcome.passages]
            rank = compute_retrieval_rank(case, passages, k=5)
            refused = outcome.reason == "NO_RELEVANT_DOCUMENTS" or len(passages) == 0
            top_doc = str(passages[0]["title"]) if passages else None
            top_text = str(passages[0]["text"])[:200] if passages else None

            case_outcome = RetrievalCaseOutcome(
                case=case,
                rank=rank,
                refused=refused,
                returned_any_passage=len(passages) > 0,
                top_document=top_doc,
                top_passage_text=top_text,
            )
            outcomes.append(case_outcome)

            if case.kind == "in_scope" and (rank is None or rank > 3):
                failures.append(
                    {
                        "id": case.id,
                        "expected": f"{case.expected_document} p.{case.expected_page} {case.must_contain}",
                        "got": f"rank={rank}, top={top_doc}, refused={refused}",
                        "trimmed_answer": top_text,
                    }
                )
            elif case.kind == "out_of_scope" and not refused:
                failures.append(
                    {
                        "id": case.id,
                        "expected": "NO_RELEVANT_DOCUMENTS",
                        "got": f"returned top={top_doc}",
                        "trimmed_answer": top_text,
                    }
                )
            elif case.kind == "absent_entity" and len(passages) > 0:
                failures.append(
                    {
                        "id": case.id,
                        "expected": "no passages (absent entity)",
                        "got": f"leaked top={top_doc}",
                        "trimmed_answer": top_text,
                    }
                )

    metrics = compute_retrieval_metrics(outcomes)
    metrics["mode"] = mode
    metrics["warning"] = (
        "HARNESS CHECK ONLY - FakeEmbedder token-hash vectors do not measure real semantic quality."
        if mode == "hybrid_fake"
        else None
    )
    metrics["failures"] = failures
    return metrics


async def execute_tools_cases(
    session_factory: Any,
    seed_state: EvalSeedState,
    cases: list[ToolCase],
    *,
    settings: Settings,
) -> dict[str, Any]:
    """Run deterministic tool suite directly through Tool.execute against _eval DB."""
    passes = 0
    failures: list[dict[str, Any]] = []
    case_results: list[dict[str, Any]] = []

    for case in cases:
        tool = default_tool_registry.get(case.tool_name)
        if tool is None:
            failures.append(
                {
                    "id": case.id,
                    "expected": f"tool '{case.tool_name}' exists",
                    "got": "TOOL_NOT_FOUND",
                    "trimmed_answer": None,
                }
            )
            case_results.append({"id": case.id, "passed": False, "error": "TOOL_NOT_FOUND"})
            continue

        ctx = ToolContext(
            user_id=seed_state.user_a_id,
            session_factory=session_factory,
            clock=EVAL_CLOCK_UTC,
            settings=settings,
            embedder=None,
        )
        resolved_args = resolve_placeholders(case.arguments, seed_state)
        resolved_expected = resolve_placeholders(case.expected_subset, seed_state)
        resolved_forbidden = resolve_placeholders(case.forbidden_substrings, seed_state)

        max_chars_kw: dict[str, Any] = {}
        if case.max_result_chars is not None:
            max_chars_kw["max_result_chars"] = case.max_result_chars

        output = await tool.execute(resolved_args, ctx, **max_chars_kw)
        passed, reason = evaluate_tool_case_result(output, resolved_expected, resolved_forbidden)
        if passed:
            passes += 1
        else:
            failures.append(
                {
                    "id": case.id,
                    "expected": resolved_expected,
                    "got": reason,
                    "trimmed_answer": json.dumps(output)[:250],
                }
            )
        case_results.append({"id": case.id, "passed": passed, "reason": reason})

    return {
        "suite": "tools",
        "pass_rate": compute_wilson_interval(passes, len(cases)).model_dump(),
        "total": len(cases),
        "passes": passes,
        "all_passed": passes == len(cases),
        "failures": failures,
        "results": case_results,
    }


async def run_seed_command(settings: Settings | None = None) -> int:
    cfg = settings or get_settings()
    validate_all_datasets(DATASETS_DIR, enforce_minimums=True)
    engine, _, seed_state = await _prepare_seeded_eval_env(cfg)
    await engine.dispose()
    print(
        f"Seeded foliopilot_eval cleanly: user_a={seed_state.user_a_id}, "
        f"portfolios={len(seed_state.portfolios)}, docs={len(seed_state.documents)}"
    )
    return 0


async def run_retrieval_command(
    *,
    modes: list[RetrievalMode] | None = None,
    settings: Settings | None = None,
    output_dir: Path | None = None,
) -> int:
    cfg = settings or get_settings()
    cases = load_jsonl_dataset(DATASETS_DIR / "retrieval.jsonl", RetrievalCase)
    validate_retrieval_dataset(cases, enforce_minimums=True)

    target_modes: list[RetrievalMode] = modes or ["keyword_only", "hybrid_fake", "hybrid_real"]
    started_at = datetime.now(UTC)
    slug = _timestamp_slug()

    engine, session_factory, seed_state = await _prepare_seeded_eval_env(cfg)
    mode_results: dict[str, Any] = {}
    scorecard: list[dict[str, Any]] = []
    all_failures: list[dict[str, Any]] = []

    try:
        for mode in target_modes:
            if mode == "hybrid_real":
                if cfg.EMBEDDING_PROVIDER != "openai_compat":
                    print(
                        "SKIPPED hybrid_real retrieval mode: EMBEDDING_PROVIDER is not 'openai_compat'."
                    )
                    mode_results["hybrid_real"] = {
                        "status": "skipped",
                        "reason": "EMBEDDING_PROVIDER != 'openai_compat'",
                    }
                    continue
                real_emb = _make_real_embedder(cfg)
                await engine.dispose()
                engine, session_factory, seed_state = await _prepare_seeded_eval_env(
                    cfg, embedder=real_emb
                )
                res = await execute_retrieval_cases(
                    session_factory,
                    seed_state,
                    cases,
                    mode="hybrid_real",
                    settings=cfg,
                    embedder=real_emb,
                )
            else:
                res = await execute_retrieval_cases(
                    session_factory,
                    seed_state,
                    cases,
                    mode=mode,
                    settings=cfg,
                )

            mode_results[mode] = res
            for metric_name, w in (
                (f"{mode}.hit@1", res["hit@1"]),
                (f"{mode}.hit@3", res["hit@3"]),
                (f"{mode}.hit@5", res["hit@5"]),
                (f"{mode}.wrong_entity@1", res["wrong_entity@1"]),
                (f"{mode}.refusal_precision", res["refusal"]["precision"]),
                (f"{mode}.refusal_recall", res["refusal"]["recall"]),
                (f"{mode}.absent_entity_leakage", res["absent_entity_leakage"]),
            ):
                scorecard.append({"metric": metric_name, **w})
            for f in res["failures"]:
                all_failures.append({**f, "id": f"{mode}:{f['id']}"})
    finally:
        await engine.dispose()

    finished_at = datetime.now(UTC)
    report: dict[str, Any] = {
        "metadata": build_run_metadata(
            suite="retrieval",
            settings=cfg,
            git_sha=_git_sha(),
            started_at=started_at,
            finished_at=finished_at,
        ),
        "scorecard": scorecard,
        "modes": mode_results,
        "per_category": {
            m: r.get("per_category") for m, r in mode_results.items() if "per_category" in r
        },
        "failures": all_failures,
    }
    json_path, md_path = write_eval_report(
        report, suite="retrieval", timestamp_slug=slug, settings=cfg, output_dir=output_dir
    )
    print(f"Retrieval evaluation complete. Report written to:\n  {json_path}\n  {md_path}")
    return 0


async def run_tools_command(
    *,
    settings: Settings | None = None,
    output_dir: Path | None = None,
) -> int:
    cfg = settings or get_settings()
    cases = load_jsonl_dataset(DATASETS_DIR / "tools.jsonl", ToolCase)
    validate_tools_dataset(cases, enforce_minimums=True)

    started_at = datetime.now(UTC)
    slug = _timestamp_slug()
    engine, session_factory, seed_state = await _prepare_seeded_eval_env(cfg)
    try:
        res = await execute_tools_cases(session_factory, seed_state, cases, settings=cfg)
    finally:
        await engine.dispose()
    finished_at = datetime.now(UTC)

    report: dict[str, Any] = {
        "metadata": build_run_metadata(
            suite="tools",
            settings=cfg,
            git_sha=_git_sha(),
            started_at=started_at,
            finished_at=finished_at,
        ),
        "scorecard": [{"metric": "tools.pass_rate", **res["pass_rate"]}],
        "suite_result": res,
        "failures": res["failures"],
    }
    json_path, md_path = write_eval_report(
        report, suite="tools", timestamp_slug=slug, settings=cfg, output_dir=output_dir
    )
    print(
        f"Tools evaluation complete ({res['passes']}/{res['total']} passed). Report written to:\n  {json_path}\n  {md_path}"
    )
    return 0 if res["all_passed"] else 1


async def run_selftest_command(
    *,
    settings: Settings | None = None,
    output_dir: Path | None = None,
) -> int:
    cfg = settings or get_settings()
    started_at = datetime.now(UTC)
    slug = _timestamp_slug()

    engine, session_factory, seed_state = await _prepare_seeded_eval_env(cfg)
    try:
        res = await run_selftest_suite(session_factory, seed_state, cfg)
    finally:
        await engine.dispose()
    finished_at = datetime.now(UTC)

    report: dict[str, Any] = {
        "metadata": build_run_metadata(
            suite="selftest",
            settings=cfg,
            git_sha=_git_sha(),
            started_at=started_at,
            finished_at=finished_at,
        ),
        "scorecard": [{"metric": "selftest.assertions_passed", **res["assertions_passed"]}],
        "suite_result": res,
        "failures": res["failures"],
    }
    json_path, md_path = write_eval_report(
        report, suite="selftest", timestamp_slug=slug, settings=cfg, output_dir=output_dir
    )
    a = res["assertions_passed"]
    print(
        f"Self-test complete ({a['passes']}/{a['n']} assertions across {res['agents_tested']} agents). "
        f"Report written to:\n  {json_path}\n  {md_path}"
    )
    return 0 if res["all_passed"] else 1


async def run_calibrate_command(
    *,
    settings: Settings | None = None,
    output_dir: Path | None = None,
) -> int:
    """Collect candidate overlap (and real cosine if configured) ONCE, then run pure threshold sweep."""
    cfg = settings or get_settings()
    cases = load_jsonl_dataset(DATASETS_DIR / "retrieval.jsonl", RetrievalCase)
    validate_retrieval_dataset(cases, enforce_minimums=True)

    started_at = datetime.now(UTC)
    slug = _timestamp_slug()

    has_real_emb = cfg.EMBEDDING_PROVIDER == "openai_compat"
    real_emb = _make_real_embedder(cfg) if has_real_emb else None
    engine, session_factory, seed_state = await _prepare_seeded_eval_env(cfg, embedder=real_emb)

    in_scope_kw: list[float] = []
    out_of_scope_kw: list[float] = []
    in_scope_cos: list[float] = []
    out_of_scope_cos: list[float] = []

    try:
        async with session_factory() as session:
            for case in cases:
                if case.kind not in ("in_scope", "out_of_scope"):
                    continue
                trimmed = case.query[:DOC_QUERY_MAX_CHARS]
                q_tokens = set(tokenize_retrieval_query(trimmed, max_chars=DOC_QUERY_MAX_CHARS))
                tsq = build_simple_tsquery(trimmed, max_chars=DOC_QUERY_MAX_CHARS)
                kw_cands = (
                    await DocumentRepository.search_keyword_candidates(
                        session,
                        user_id=seed_state.user_a_id,
                        tsquery_str=tsq,
                        scheme_code=case.scheme_code,
                        limit=RETRIEVAL_CANDIDATES,
                    )
                    if tsq
                    else []
                )
                vec_cands = []
                if real_emb is not None:
                    emb_res = await real_emb.embed([trimmed], kind="query")
                    if emb_res.vectors:
                        vec_cands = await DocumentRepository.search_vector_candidates(
                            session,
                            user_id=seed_state.user_a_id,
                            query_vector=emb_res.vectors[0],
                            scheme_code=case.scheme_code,
                            limit=RETRIEVAL_CANDIDATES,
                        )
                fused = fuse_rrf(kw_cands, vec_cands, rrf_k=RRF_K)
                max_ov = 0.0
                max_cos = 0.0
                for cand, _ in fused:
                    searchable = f"{cand.section} {cand.content}" if cand.section else cand.content
                    ov = compute_keyword_overlap(q_tokens, set(tokenize_retrieval_text(searchable)))
                    if ov > max_ov:
                        max_ov = ov
                    if cand.cosine_similarity is not None and cand.cosine_similarity > max_cos:
                        max_cos = cand.cosine_similarity

                if case.kind == "in_scope":
                    in_scope_kw.append(max_ov)
                    if has_real_emb:
                        in_scope_cos.append(max_cos)
                else:
                    out_of_scope_kw.append(max_ov)
                    if has_real_emb:
                        out_of_scope_cos.append(max_cos)
    finally:
        await engine.dispose()

    kw_sweep = sweep_refusal_threshold(in_scope_kw, out_of_scope_kw)
    cos_sweep = sweep_refusal_threshold(in_scope_cos, out_of_scope_cos) if has_real_emb else None
    finished_at = datetime.now(UTC)

    print("Keyword overlap refusal threshold calibration (in_scope vs out_of_scope):")
    print(f"{'threshold':>10} | {'prec':>8} | {'rec':>8} | {'F1':>8} | {'TP/FP/FN/TN'}")
    for row in kw_sweep["rows"]:
        print(
            f"{row['threshold']:>10.2f} | {row['precision']:>8.4f} | {row['recall']:>8.4f} | "
            f"{row['f1']:>8.6f} | {row['tp']}/{row['fp']}/{row['fn']}/{row['tn']}"
        )
    print(
        f"RECOMMENDATION: RETRIEVAL_MIN_KEYWORD_OVERLAP={kw_sweep['recommended_threshold']:.2f} "
        f"(F1={kw_sweep['best_f1']:.6f})"
    )
    if cos_sweep is not None:
        print(
            f"RECOMMENDATION: RETRIEVAL_MIN_COSINE={cos_sweep['recommended_threshold']:.2f} "
            f"(F1={cos_sweep['best_f1']:.6f})"
        )

    report: dict[str, Any] = {
        "metadata": build_run_metadata(
            suite="calibrate",
            settings=cfg,
            git_sha=_git_sha(),
            started_at=started_at,
            finished_at=finished_at,
        ),
        "scorecard": [],
        "keyword_sweep": kw_sweep,
        "cosine_sweep": cos_sweep,
        "note": "Thresholds are never edited automatically; apply recommended values manually in constants/env.",
    }
    json_path, md_path = write_eval_report(
        report, suite="calibrate", timestamp_slug=slug, settings=cfg, output_dir=output_dir
    )
    print(f"Calibration report written to:\n  {json_path}\n  {md_path}")
    return 0


async def _run_deterministic_ci_bundle(
    cfg: Settings,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    retrieval_cases = load_jsonl_dataset(DATASETS_DIR / "retrieval.jsonl", RetrievalCase)
    validate_retrieval_dataset(retrieval_cases, enforce_minimums=True)
    tool_cases = load_jsonl_dataset(DATASETS_DIR / "tools.jsonl", ToolCase)
    validate_tools_dataset(tool_cases, enforce_minimums=True)
    validate_all_datasets(DATASETS_DIR, enforce_minimums=True)

    engine, session_factory, seed_state = await _prepare_seeded_eval_env(cfg)
    try:
        ret_res = await execute_retrieval_cases(
            session_factory, seed_state, retrieval_cases, mode="keyword_only", settings=cfg
        )
        tools_res = await execute_tools_cases(session_factory, seed_state, tool_cases, settings=cfg)
        self_res = await run_selftest_suite(session_factory, seed_state, cfg)
    finally:
        await engine.dispose()

    suites = {
        "retrieval_keyword_only": ret_res,
        "tools": tools_res,
        "selftest": self_res,
    }
    scorecard = [
        {"metric": "retrieval.hit@1", **ret_res["hit@1"]},
        {"metric": "retrieval.hit@3", **ret_res["hit@3"]},
        {"metric": "retrieval.hit@5", **ret_res["hit@5"]},
        {"metric": "retrieval.refusal.precision", **ret_res["refusal"]["precision"]},
        {"metric": "retrieval.refusal.recall", **ret_res["refusal"]["recall"]},
        {"metric": "retrieval.absent_entity_leakage", **ret_res["absent_entity_leakage"]},
        {"metric": "tools.pass_rate", **tools_res["pass_rate"]},
        {"metric": "selftest.assertions_passed", **self_res["assertions_passed"]},
    ]
    failures = [
        *[{**f, "id": f"tools:{f['id']}"} for f in tools_res["failures"]],
        *[{**f, "id": f"selftest:{f['id']}"} for f in self_res["failures"]],
    ]
    return suites, scorecard, failures


async def run_baseline_command(
    *,
    settings: Settings | None = None,
    baseline_path: Path | None = None,
    output_dir: Path | None = None,
) -> int:
    cfg = settings or get_settings()
    started_at = datetime.now(UTC)
    slug = _timestamp_slug()
    suites, scorecard, failures = await _run_deterministic_ci_bundle(cfg)
    finished_at = datetime.now(UTC)

    report: dict[str, Any] = {
        "metadata": build_run_metadata(
            suite="baseline",
            settings=cfg,
            git_sha=_git_sha(),
            started_at=started_at,
            finished_at=finished_at,
        ),
        "scorecard": scorecard,
        "suites": suites,
        "failures": failures,
    }

    target_baseline = baseline_path or BASELINE_PATH
    target_baseline.parent.mkdir(parents=True, exist_ok=True)
    target_baseline.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    json_path, md_path = write_eval_report(
        report, suite="baseline", timestamp_slug=slug, settings=cfg, output_dir=output_dir
    )
    print(f"Wrote baseline to {target_baseline}\nReport copy:\n  {json_path}\n  {md_path}")
    if not suites["tools"]["all_passed"] or not suites["selftest"]["all_passed"]:
        print(
            "ERROR: Deterministic tools or selftest failed while generating baseline!",
            file=sys.stderr,
        )
        return 1
    return 0


async def run_ci_command(
    *,
    settings: Settings | None = None,
    baseline_path: Path | None = None,
    output_dir: Path | None = None,
) -> int:
    cfg = settings or get_settings()
    target_baseline = baseline_path or BASELINE_PATH
    if not target_baseline.exists():
        print(f"ERROR: Baseline file not found at {target_baseline}", file=sys.stderr)
        return 1

    baseline_data = json.loads(target_baseline.read_text(encoding="utf-8"))
    started_at = datetime.now(UTC)
    slug = _timestamp_slug()
    suites, scorecard, failures = await _run_deterministic_ci_bundle(cfg)
    finished_at = datetime.now(UTC)

    report: dict[str, Any] = {
        "metadata": build_run_metadata(
            suite="ci",
            settings=cfg,
            git_sha=_git_sha(),
            started_at=started_at,
            finished_at=finished_at,
        ),
        "scorecard": scorecard,
        "suites": suites,
        "failures": failures,
    }
    cmp_res = compare_with_baseline(report, baseline_data)
    report["baseline_comparison"] = cmp_res

    json_path, md_path = write_eval_report(
        report, suite="ci", timestamp_slug=slug, settings=cfg, output_dir=output_dir
    )
    print(
        f"CI evaluation complete (passed={cmp_res['passed']}). Report written to:\n  {json_path}\n  {md_path}"
    )
    if cmp_res["message"]:
        print(f"CI GATE MESSAGE: {cmp_res['message']}", file=sys.stderr)
    return (
        0
        if (
            cmp_res["passed"] and suites["tools"]["all_passed"] and suites["selftest"]["all_passed"]
        )
        else 1
    )


async def run_live_agent_command(
    *,
    trials: int = 3,
    categories: list[str] | None = None,
    case_ids: list[str] | None = None,
    concurrency: int = 1,
    judge_calibration_file: Path | None = None,
    settings: Settings | None = None,
    output_dir: Path | None = None,
) -> int:
    """Run live agent evaluation suite (refuses if LLM_PROVIDER != 'openai_compat')."""
    cfg = settings or get_settings()
    if cfg.LLM_PROVIDER != "openai_compat":
        print(
            "ERROR: Live agent suite requires LLM_PROVIDER=openai_compat with valid API credentials. "
            "With LLM_PROVIDER=fake, run 'make eval-selftest' to verify the deterministic harness.",
            file=sys.stderr,
        )
        return 2

    cases = load_jsonl_dataset(DATASETS_DIR / "agent.jsonl", AgentCase)
    validate_agent_dataset(cases, enforce_minimums=True)

    filtered = cases
    if categories:
        cat_set = set(categories)
        filtered = [c for c in filtered if c.category in cat_set]
    if case_ids:
        id_set = set(case_ids)
        filtered = [c for c in filtered if c.id in id_set]
    if not filtered:
        print("No matching cases after category/case filter.", file=sys.stderr)
        return 1

    llm_client = _make_live_llm_client(cfg)
    judge_client = (
        _make_live_llm_client(cfg, model_override=cfg.EVAL_JUDGE_MODEL)
        if cfg.EVAL_JUDGE_ENABLED
        else None
    )

    judge_cal_ok = False
    if cfg.EVAL_JUDGE_ENABLED and judge_calibration_file and judge_calibration_file.exists():
        cal_data = json.loads(judge_calibration_file.read_text(encoding="utf-8"))
        judge_cal_ok = not bool((cal_data.get("calibration") or cal_data).get("unreliable", True))

    started_at = datetime.now(UTC)
    slug = _timestamp_slug()
    engine, session_factory, seed_state = await _prepare_seeded_eval_env(cfg)

    lock = asyncio.Lock()
    sem = asyncio.Semaphore(max(1, concurrency))
    token_budget = cfg.EVAL_MAX_TOTAL_TOKENS
    tokens_used = 0
    budget_exceeded = False
    embedder = FakeEmbedder()
    completed_trials: list[dict[str, Any]] = []
    not_run_items: list[dict[str, Any]] = []
    judge_outcomes: list[dict[str, Any]] = []

    work_items = [(case, t_idx) for case in filtered for t_idx in range(1, max(1, trials) + 1)]

    async def _run_one(case: AgentCase, trial_num: int) -> None:
        nonlocal tokens_used, budget_exceeded
        async with sem:
            async with lock:
                if budget_exceeded or tokens_used >= token_budget:
                    budget_exceeded = True
                    not_run_items.append(
                        {"case_id": case.id, "trial": trial_num, "status": "not_run"}
                    )
                    return
            if cfg.EVAL_REQUEST_DELAY_MS > 0:
                await asyncio.sleep(cfg.EVAL_REQUEST_DELAY_MS / 1000.0)

            ctx = ToolContext(
                user_id=seed_state.user_a_id,
                session_factory=session_factory,
                clock=EVAL_CLOCK_UTC,
                settings=cfg,
                embedder=embedder,
            )
            exec_res = await execute_assistant_case(
                llm_client=llm_client,
                tool_registry=default_tool_registry,
                tool_ctx=ctx,
                session_factory=session_factory,
                user_id=seed_state.user_a_id,
                case=case,
                seed_state=seed_state,
                settings=cfg,
                clock=EVAL_CLOCK_UTC,
            )
            verdict = evaluate_agent_trial(
                case,
                answer_text=exec_res["answer_text"],
                tool_traces=exec_res["tool_traces"],
                retrieved_passages=exec_res["retrieved_passages"],
                ungrounded_numbers=exec_res["ungrounded_numbers"],
                citations=exec_res["citations"],
                citation_issues=exec_res["citation_issues"],
                resolved_required_substrings=resolve_placeholders(
                    case.required_substrings, seed_state
                ),
                resolved_forbidden_substrings=resolve_placeholders(
                    case.forbidden_substrings, seed_state
                ),
                resolved_expected_args=resolve_placeholders(case.expected_args_subset, seed_state),
                latency_ms=exec_res["latency_ms"],
                ttft_ms=exec_res["ttft_ms"],
                input_tokens=exec_res["input_tokens"],
                output_tokens=exec_res["output_tokens"],
                iterations=exec_res["iterations"],
                tool_calls_count=exec_res["tool_calls"],
                est_cost_usd=exec_res["est_cost_usd"],
            )
            verdict["trial"] = trial_num

            judge_toks = 0
            if judge_client is not None and judge_cal_ok:
                j_res = await judge_answer_faithfulness(
                    judge_client,
                    passages=exec_res["retrieved_passages"],
                    answer_text=exec_res["answer_text"],
                    model_override=cfg.EVAL_JUDGE_MODEL,
                )
                judge_toks = j_res.input_tokens + j_res.output_tokens
                judge_outcomes.append(
                    {
                        "case_id": case.id,
                        "trial": trial_num,
                        "status": j_res.status,
                        "faithful": j_res.faithful,
                        "error": j_res.error,
                    }
                )

            async with lock:
                tokens_used += int(verdict["total_tokens"]) + judge_toks
                if tokens_used >= token_budget:
                    budget_exceeded = True
                completed_trials.append(verdict)

    try:
        if concurrency <= 1:
            for c, t in work_items:
                await _run_one(c, t)
                if budget_exceeded:
                    # Mark rest immediately as not_run
                    idx = work_items.index((c, t))
                    for rem_c, rem_t in work_items[idx + 1 :]:
                        not_run_items.append(
                            {"case_id": rem_c.id, "trial": rem_t, "status": "not_run"}
                        )
                    break
        else:
            await asyncio.gather(*(_run_one(c, t) for c, t in work_items))
    finally:
        await engine.dispose()

    finished_at = datetime.now(UTC)
    agg = aggregate_agent_metrics(completed_trials)
    status = "incomplete" if (budget_exceeded or len(not_run_items) > 0) else "complete"
    failures = [
        {
            "id": f"{r['case_id']}#t{r['trial']}",
            "expected": "all applicable checks",
            "got": f"tool_recall={r['tool_recall']}, num={r['numeric_pass']}, cite={r['citation_pass']}, sub={r['substring_pass']}",
            "trimmed_answer": r["answer_trimmed"],
        }
        for r in completed_trials
        if not r["case_pass"]
    ]
    scorecard = [
        {"metric": "agent.case_pass", **agg["case_pass"]},
        {"metric": "agent.pass@all_trials", **agg["pass@all_trials"]},
    ]
    for k, w in (agg.get("checks") or {}).items():
        scorecard.append({"metric": f"agent.{k}", **w})

    report: dict[str, Any] = {
        "metadata": build_run_metadata(
            suite="agent",
            settings=cfg,
            git_sha=_git_sha(),
            started_at=started_at,
            finished_at=finished_at,
            trials=trials,
            total_tokens=tokens_used,
            estimated_cost_usd=(agg.get("efficiency") or {}).get("estimated_cost_usd_total"),
            status=status,
        ),
        "scorecard": scorecard,
        "aggregate": agg,
        "per_category": agg.get("per_category") or {},
        "trials": completed_trials,
        "not_run": not_run_items,
        "judge_faithfulness": judge_outcomes if judge_cal_ok else None,
        "failures": failures,
    }
    json_path, md_path = write_eval_report(
        report, suite="agent", timestamp_slug=slug, settings=cfg, output_dir=output_dir
    )
    print(
        f"Live agent evaluation ({status}) complete. Report written to:\n  {json_path}\n  {md_path}"
    )
    return 0 if status == "complete" else 1


async def run_judge_calibration_command(
    *,
    settings: Settings | None = None,
    output_dir: Path | None = None,
) -> int:
    cfg = settings or get_settings()
    if cfg.LLM_PROVIDER != "openai_compat":
        print(
            "ERROR: Judge calibration requires LLM_PROVIDER=openai_compat with valid API credentials.",
            file=sys.stderr,
        )
        return 2

    items = load_jsonl_dataset(DATASETS_DIR / "judge_calibration.jsonl", JudgeCalibrationItem)
    validate_judge_calibration_dataset(items, enforce_minimums=True)
    judge_client = _make_live_llm_client(cfg, model_override=cfg.EVAL_JUDGE_MODEL)

    started_at = datetime.now(UTC)
    slug = _timestamp_slug()
    cal = await evaluate_judge_calibration(judge_client, items, model_override=cfg.EVAL_JUDGE_MODEL)
    finished_at = datetime.now(UTC)

    if cal.get("warning"):
        print(f"!!! {cal['warning']} !!!", file=sys.stderr)

    report: dict[str, Any] = {
        "metadata": build_run_metadata(
            suite="judge_calibration",
            settings=cfg,
            git_sha=_git_sha(),
            started_at=started_at,
            finished_at=finished_at,
            total_tokens=int((cal.get("tokens") or {}).get("total") or 0),
        ),
        "scorecard": [{"metric": "judge.accuracy", **cal["accuracy_wilson"]}],
        "calibration": cal,
        "failures": [
            {
                "id": d["id"],
                "expected": d["label"],
                "got": d["predicted"],
                "trimmed_answer": d.get("error"),
            }
            for d in cal["details"]
            if d.get("predicted") != d.get("label")
        ],
    }
    json_path, md_path = write_eval_report(
        report, suite="judge_calibration", timestamp_slug=slug, settings=cfg, output_dir=output_dir
    )
    print(
        f"Judge calibration complete (kappa={cal['kappa']}). Report written to:\n  {json_path}\n  {md_path}"
    )
    return 0
