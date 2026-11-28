"""Evaluation report writer (.json and .md), secret redaction, and run comparison."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from app.ai.prompts import PROMPT_VERSION
from app.ai.tools import default_tool_registry
from app.ai.tools.registry import ToolRegistry
from app.core.config import Settings
from app.core.constants import RETRIEVAL_MIN_KEYWORD_OVERLAP
from app.evals.db import EVALS_DIR
from app.evals.metrics import WILSON_Z
from app.evals.seed import compute_dataset_and_fixture_hash

RESULTS_DIR = EVALS_DIR / "results"

_URL_CREDS_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)([^:@/\s]+):([^@/\s]+)@")
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_HEADER_SECRET_KEYS: frozenset[str] = frozenset(
    {
        "authorization",
        "x-api-key",
        "api_key",
        "apikey",
        "llm_api_key",
        "embedding_api_key",
        "jwt_secret",
        "password",
        "token",
        "headers",
        "request_body",
        "response_body",
    }
)


def compute_tool_registry_hash(registry: ToolRegistry | None = None) -> str:
    """Compute SHA-256 hash over tool names and sorted OpenAI JSON schemas."""
    reg = registry or default_tool_registry
    schemas = sorted(reg.list_schemas(), key=lambda s: str(s.get("name", "")))
    payload = json.dumps(schemas, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def collect_secret_values(settings: Settings | None) -> list[str]:
    """Gather non-empty secret strings from Settings so redaction strips them if echoed."""
    if settings is None:
        return []
    candidates = [
        settings.LLM_API_KEY,
        settings.EMBEDDING_API_KEY,
        settings.JWT_SECRET,
    ]
    out: list[str] = []
    for c in candidates:
        if c and len(c.strip()) >= 4:
            out.append(c.strip())
    return out


def redact_secrets(value: Any, secrets_to_mask: list[str] | None = None) -> Any:
    """Recursively scrub API keys, URL credentials, Bearer tokens, and disallowed keys."""
    masks = secrets_to_mask or []
    if isinstance(value, str):
        sanitized = _URL_CREDS_RE.sub(r"\1[REDACTED]:[REDACTED]@", value)
        sanitized = _BEARER_RE.sub(r"\1[REDACTED]", sanitized)
        for sec in masks:
            if sec in sanitized:
                sanitized = sanitized.replace(sec, "[REDACTED]")
        return sanitized
    if isinstance(value, list):
        return [redact_secrets(item, masks) for item in value]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).lower() in _HEADER_SECRET_KEYS:
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_secrets(v, masks)
        return cleaned
    return value


def build_run_metadata(
    *,
    suite: str,
    settings: Settings,
    git_sha: str,
    started_at: datetime,
    finished_at: datetime,
    trials: int = 1,
    total_tokens: int = 0,
    estimated_cost_usd: float | None = None,
    status: str = "complete",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct complete Decision #7 metadata block (free of secrets/URLs with creds)."""
    meta: dict[str, Any] = {
        "suite": suite,
        "git_sha": git_sha or "unknown",
        "dataset_hash": compute_dataset_and_fixture_hash(),
        "tool_registry_hash": compute_tool_registry_hash(),
        "prompt_version": PROMPT_VERSION,
        "llm_provider": settings.LLM_PROVIDER,
        "llm_model": settings.llm_model if settings.LLM_PROVIDER != "fake" else "fake",
        "embedding_provider": settings.EMBEDDING_PROVIDER,
        "embedding_model": settings.EMBEDDING_MODEL
        or ("fake-hash-64" if settings.EMBEDDING_PROVIDER == "fake" else None),
        "retrieval_thresholds": {
            "min_keyword_overlap": RETRIEVAL_MIN_KEYWORD_OVERLAP,
            "min_cosine": settings.RETRIEVAL_MIN_COSINE,
        },
        "trials": trials,
        "total_tokens": total_tokens,
        "estimated_cost_usd": estimated_cost_usd,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "status": status,
    }
    if extra:
        meta.update(extra)
    return meta


def render_markdown_summary(report: dict[str, Any]) -> str:
    """Render concise human-readable Markdown summary with metadata, scorecard, breakdown, and failures."""
    meta = report.get("metadata") or {}
    lines: list[str] = [
        f"# FolioPilot Evaluation Report: `{meta.get('suite', 'unknown')}`",
        "",
        "## Run Metadata",
        f"- **Status**: `{meta.get('status', 'unknown')}`",
        f"- **Git SHA**: `{meta.get('git_sha', 'unknown')}`",
        f"- **Dataset Hash**: `{meta.get('dataset_hash', '')[:16]}...`",
        f"- **Tool Registry Hash**: `{meta.get('tool_registry_hash', '')[:16]}...`",
        f"- **Prompt Version**: `{meta.get('prompt_version')}`",
        f"- **LLM**: `{meta.get('llm_provider')}` / `{meta.get('llm_model')}`",
        f"- **Embeddings**: `{meta.get('embedding_provider')}` / `{meta.get('embedding_model')}`",
        f"- **Thresholds**: `{json.dumps(meta.get('retrieval_thresholds', {}))}`",
        f"- **Trials**: `{meta.get('trials')}`",
        f"- **Total Tokens**: `{meta.get('total_tokens')}` | **Est Cost (USD)**: `{meta.get('estimated_cost_usd')}`",
        f"- **Started**: `{meta.get('started_at')}` | **Finished**: `{meta.get('finished_at')}`",
        "",
    ]

    scorecard = report.get("scorecard") or []
    if scorecard:
        lines.extend(
            [
                "## Scorecard (95% Wilson CI, z=1.96)",
                "| Metric | Passes / n | Rate | 95% Wilson CI |",
                "| --- | --- | --- | --- |",
            ]
        )
        for row in scorecard:
            p = row.get("passes")
            n = row.get("n")
            rate = row.get("rate")
            low = row.get("ci_low")
            high = row.get("ci_high")
            rate_str = f"{rate:.4f}" if isinstance(rate, (int, float)) else "null"
            ci_str = (
                f"[{low:.4f}, {high:.4f}]"
                if isinstance(low, (int, float)) and isinstance(high, (int, float))
                else "null"
            )
            lines.append(f"| {row.get('metric')} | {p} / {n} | {rate_str} | {ci_str} |")
        lines.append("")

    per_category = report.get("per_category") or {}
    if per_category:
        lines.extend(["## Per-Category Breakdown", ""])
        lines.append("```json")
        lines.append(json.dumps(per_category, indent=2, sort_keys=True))
        lines.append("```")
        lines.append("")

    failures = report.get("failures") or []
    lines.append(f"## Failing Cases ({len(failures)})")
    if not failures:
        lines.append("None.")
    else:
        for f in failures[:50]:
            lines.append(
                f"- **{f.get('id')}**: expected=`{f.get('expected')}` got=`{f.get('got')}`"
                + (f" answer=`{f.get('trimmed_answer')}`" if f.get("trimmed_answer") else "")
            )
    lines.append("")
    return "\n".join(lines)


def write_eval_report(
    report: dict[str, Any],
    *,
    suite: str,
    timestamp_slug: str,
    settings: Settings | None = None,
    output_dir: Path | None = None,
) -> tuple[Path, Path]:
    """Write sanitized JSON and Markdown reports into results/<timestamp>_<suite>.(json|md)."""
    target_dir = output_dir or RESULTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    secrets_list = collect_secret_values(settings)
    sanitized = redact_secrets(report, secrets_list)

    json_path = target_dir / f"{timestamp_slug}_{suite}.json"
    md_path = target_dir / f"{timestamp_slug}_{suite}.md"

    json_path.write_text(json.dumps(sanitized, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown_summary(sanitized), encoding="utf-8")
    return json_path, md_path


def _intervals_overlap(a: dict[str, Any], b: dict[str, Any]) -> bool:
    al, ah = a.get("ci_low"), a.get("ci_high")
    bl, bh = b.get("ci_low"), b.get("ci_high")
    if (
        not isinstance(al, (int, float))
        or not isinstance(ah, (int, float))
        or not isinstance(bl, (int, float))
        or not isinstance(bh, (int, float))
    ):
        return False
    return not (float(ah) < float(bl) or float(bh) < float(al))


def compare_result_files(path_a: Path, path_b: Path) -> dict[str, Any]:
    """Compare two results JSON files showing metric deltas, intervals, and overlap notes."""
    rep_a = json.loads(path_a.read_text(encoding="utf-8"))
    rep_b = json.loads(path_b.read_text(encoding="utf-8"))

    sc_a = {r["metric"]: r for r in (rep_a.get("scorecard") or []) if "metric" in r}
    sc_b = {r["metric"]: r for r in (rep_b.get("scorecard") or []) if "metric" in r}
    all_metrics = sorted(set(sc_a) | set(sc_b))

    diffs: list[dict[str, Any]] = []
    for name in all_metrics:
        ra = sc_a.get(name) or {}
        rb = sc_b.get(name) or {}
        val_a = ra.get("rate")
        val_b = rb.get("rate")
        delta = (
            round(float(val_b) - float(val_a), 4)
            if isinstance(val_a, (int, float)) and isinstance(val_b, (int, float))
            else None
        )
        overlap = _intervals_overlap(ra, rb)
        note = (
            f"95% Wilson CIs (z={WILSON_Z}) overlap; difference may reflect sampling variance (not statistically significant)."
            if overlap
            else "95% Wilson CIs do not overlap (observational delta only; not a formal hypothesis test)."
        )
        diffs.append(
            {
                "metric": name,
                "a": ra,
                "b": rb,
                "delta_b_minus_a": delta,
                "intervals_overlap": overlap,
                "note": note,
            }
        )

    return {
        "file_a": str(path_a),
        "file_b": str(path_b),
        "suite_a": (rep_a.get("metadata") or {}).get("suite"),
        "suite_b": (rep_b.get("metadata") or {}).get("suite"),
        "comparisons": diffs,
    }
