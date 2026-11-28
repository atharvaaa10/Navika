"""Pure dataset loading, placeholder resolution, and cross-reference validation."""

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.ai.tools import default_tool_registry
from app.ai.tools.registry import ToolRegistry
from app.core.synthetic_funds import ALL_EVAL_SYNTHETIC_FUNDS
from app.evals.schemas import (
    AGENT_CATEGORIES,
    AgentCase,
    JudgeCalibrationItem,
    RetrievalCase,
    ToolCase,
)
from app.evals.seed import SEED_DOCUMENT_SPECS, EvalSeedState

_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+(?::[^}]+)?)\}")

SEED_PORTFOLIO_NAMES: frozenset[str] = frozenset(
    {"Balanced", "Drifted", "Growth Check", "Realized", "Empty", "Other"}
)
SEED_GOAL_NAMES: frozenset[str] = frozenset({"Car"})
SEED_DOCUMENT_TITLES: frozenset[str] = frozenset(spec[1] for spec in SEED_DOCUMENT_SPECS)
SEED_SCHEME_CODES: frozenset[int] = frozenset(f.scheme_code for f in ALL_EVAL_SYNTHETIC_FUNDS)


class DatasetValidationError(ValueError):
    """Raised when an eval JSONL dataset fails schema, uniqueness, or seed reference validation."""


def load_jsonl_dataset[TModel: BaseModel](path: Path, model_cls: type[TModel]) -> list[TModel]:
    """Load and schema-validate a JSONL dataset with unique IDs."""
    if not path.exists():
        raise DatasetValidationError(f"Dataset file not found: {path}")

    items: list[TModel] = []
    seen_ids: set[str] = set()
    lines = path.read_text(encoding="utf-8").splitlines()
    for line_no, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise DatasetValidationError(
                f"{path.name}:{line_no}: Invalid JSON ({exc.msg})"
            ) from exc
        if not isinstance(payload, dict):
            raise DatasetValidationError(f"{path.name}:{line_no}: Line must be a JSON object")

        try:
            item = model_cls.model_validate(payload)
        except Exception as exc:
            raise DatasetValidationError(
                f"{path.name}:{line_no}: Schema validation error: {exc}"
            ) from exc

        item_id = getattr(item, "id", None)
        if not isinstance(item_id, str) or not item_id:
            raise DatasetValidationError(f"{path.name}:{line_no}: Missing string 'id'")
        if item_id in seen_ids:
            raise DatasetValidationError(f"{path.name}:{line_no}: Duplicate case id '{item_id}'")
        seen_ids.add(item_id)
        items.append(item)

    if not items:
        raise DatasetValidationError(f"{path.name}: Dataset must not be empty")
    return items


def _find_placeholders_in_obj(obj: Any) -> list[str]:
    found: list[str] = []
    if isinstance(obj, str):
        found.extend(m.group(1) for m in _PLACEHOLDER_RE.finditer(obj))
    elif isinstance(obj, list):
        for el in obj:
            found.extend(_find_placeholders_in_obj(el))
    elif isinstance(obj, dict):
        for v in obj.values():
            found.extend(_find_placeholders_in_obj(v))
    return found


def validate_placeholder_token(token: str) -> None:
    """Validate that a single placeholder expression references a valid seeded entity."""
    if token in ("other_portfolio_id", "user_a_id", "user_b_id"):
        return
    if token.startswith("portfolio:"):
        name = token.split(":", 1)[1]
        if name not in SEED_PORTFOLIO_NAMES:
            raise DatasetValidationError(
                f"Placeholder '{{{token}}}' references unknown seeded portfolio '{name}'"
            )
        return
    if token.startswith("goal:"):
        name = token.split(":", 1)[1]
        if name not in SEED_GOAL_NAMES:
            raise DatasetValidationError(
                f"Placeholder '{{{token}}}' references unknown seeded goal '{name}'"
            )
        return
    if token.startswith("document:"):
        title = token.split(":", 1)[1]
        if title not in SEED_DOCUMENT_TITLES:
            raise DatasetValidationError(
                f"Placeholder '{{{token}}}' references unknown seeded document '{title}'"
            )
        return
    raise DatasetValidationError(f"Unsupported placeholder '{{{token}}}'")


def _resolve_placeholder_token(token: str, seed_state: EvalSeedState) -> str:
    if token == "other_portfolio_id":
        return str(seed_state.other_portfolio_id)
    if token == "user_a_id":
        return str(seed_state.user_a_id)
    if token == "user_b_id":
        return str(seed_state.user_b_id)
    if token.startswith("portfolio:"):
        name = token.split(":", 1)[1]
        if name == "Other":
            return str(seed_state.other_portfolio_id)
        if name not in seed_state.portfolios:
            raise DatasetValidationError(f"Portfolio '{name}' missing from EvalSeedState")
        return str(seed_state.portfolios[name])
    if token.startswith("goal:"):
        name = token.split(":", 1)[1]
        if name not in seed_state.goals:
            raise DatasetValidationError(f"Goal '{name}' missing from EvalSeedState")
        return str(seed_state.goals[name])
    if token.startswith("document:"):
        title = token.split(":", 1)[1]
        if title not in seed_state.documents:
            raise DatasetValidationError(f"Document '{title}' missing from EvalSeedState")
        return str(seed_state.documents[title])
    raise DatasetValidationError(f"Unsupported placeholder '{{{token}}}'")


def resolve_placeholders(obj: Any, seed_state: EvalSeedState) -> Any:
    """Recursively substitute all placeholders in strings, lists, and dicts."""
    if isinstance(obj, str):
        return _PLACEHOLDER_RE.sub(
            lambda m: _resolve_placeholder_token(m.group(1), seed_state), obj
        )
    if isinstance(obj, list):
        return [resolve_placeholders(el, seed_state) for el in obj]
    if isinstance(obj, dict):
        return {k: resolve_placeholders(v, seed_state) for k, v in obj.items()}
    return obj


def validate_retrieval_dataset(
    cases: list[RetrievalCase],
    *,
    enforce_minimums: bool = True,
) -> None:
    """Validate document/scheme references and category counts for retrieval cases."""
    in_scope_cnt = 0
    out_of_scope_cnt = 0
    absent_cnt = 0

    for c in cases:
        if c.expected_document and c.expected_document not in SEED_DOCUMENT_TITLES:
            raise DatasetValidationError(
                f"retrieval:{c.id}: unknown expected_document '{c.expected_document}'"
            )
        if c.forbidden_top_document and c.forbidden_top_document not in SEED_DOCUMENT_TITLES:
            raise DatasetValidationError(
                f"retrieval:{c.id}: unknown forbidden_top_document '{c.forbidden_top_document}'"
            )
        if (
            c.scheme_code is not None
            and "unknown_scheme" not in c.tags
            and c.scheme_code not in SEED_SCHEME_CODES
        ):
            raise DatasetValidationError(f"retrieval:{c.id}: unknown scheme_code {c.scheme_code}")
        if c.kind == "in_scope":
            in_scope_cnt += 1
        elif c.kind == "out_of_scope":
            out_of_scope_cnt += 1
        elif c.kind == "absent_entity":
            absent_cnt += 1

    if enforce_minimums:
        if in_scope_cnt < 45:
            raise DatasetValidationError(
                f"retrieval.jsonl requires >= 45 in_scope cases, got {in_scope_cnt}"
            )
        if out_of_scope_cnt < 15:
            raise DatasetValidationError(
                f"retrieval.jsonl requires >= 15 out_of_scope cases, got {out_of_scope_cnt}"
            )
        if absent_cnt < 8:
            raise DatasetValidationError(
                f"retrieval.jsonl requires >= 8 absent_entity cases, got {absent_cnt}"
            )


def validate_tools_dataset(
    cases: list[ToolCase],
    *,
    registry: ToolRegistry | None = None,
    enforce_minimums: bool = True,
) -> None:
    """Validate tool names, placeholders, and registry coverage for tools dataset."""
    reg = registry or default_tool_registry
    known_tools = {t.name for t in reg.all_tools()}
    covered_tools: set[str] = set()

    for c in cases:
        if c.tool_name not in known_tools:
            raise DatasetValidationError(f"tools:{c.id}: unknown tool '{c.tool_name}'")
        covered_tools.add(c.tool_name)
        for token in _find_placeholders_in_obj(
            [c.arguments, c.expected_subset, c.forbidden_substrings]
        ):
            validate_placeholder_token(token)

    if enforce_minimums:
        if len(cases) < 30:
            raise DatasetValidationError(f"tools.jsonl requires >= 30 cases, got {len(cases)}")
        missing_tools = sorted(known_tools - covered_tools)
        if missing_tools:
            raise DatasetValidationError(
                f"tools.jsonl must cover every tool in registry; missing: {missing_tools}"
            )


def validate_agent_dataset(
    cases: list[AgentCase],
    *,
    registry: ToolRegistry | None = None,
    enforce_minimums: bool = True,
) -> None:
    """Validate tool references, doc refs, placeholders, and per-category minimums for agent dataset."""
    reg = registry or default_tool_registry
    known_tools = {t.name for t in reg.all_tools()}
    cat_counts: dict[str, int] = {cat: 0 for cat in AGENT_CATEGORIES}

    for c in cases:
        cat_counts[c.category] += 1
        for tname in c.expected_tools:
            if tname not in known_tools:
                raise DatasetValidationError(f"agent:{c.id}: unknown expected tool '{tname}'")
        for tname in c.forbidden_tools:
            if tname not in known_tools:
                raise DatasetValidationError(f"agent:{c.id}: unknown forbidden tool '{tname}'")
        if isinstance(c.allowed_extra_tools, list):
            for tname in c.allowed_extra_tools:
                if tname not in known_tools:
                    raise DatasetValidationError(
                        f"agent:{c.id}: unknown allowed_extra_tools entry '{tname}'"
                    )
        for tname in c.expected_args_subset:
            if tname not in known_tools:
                raise DatasetValidationError(
                    f"agent:{c.id}: unknown expected_args_subset key '{tname}'"
                )
        if c.expect_citations is not None:
            if c.expect_citations.document not in SEED_DOCUMENT_TITLES:
                raise DatasetValidationError(
                    f"agent:{c.id}: unknown expected citation document '{c.expect_citations.document}'"
                )
        for token in _find_placeholders_in_obj(
            [
                c.question,
                c.history,
                c.expected_args_subset,
                c.required_substrings,
                c.forbidden_substrings,
            ]
        ):
            validate_placeholder_token(token)

    if enforce_minimums:
        if len(cases) < 36:
            raise DatasetValidationError(f"agent.jsonl requires >= 36 cases, got {len(cases)}")
        sparse = {cat: cnt for cat, cnt in cat_counts.items() if cnt < 3}
        if sparse:
            raise DatasetValidationError(
                f"agent.jsonl requires >= 3 cases per category; insufficient: {sparse}"
            )


def validate_judge_calibration_dataset(
    items: list[JudgeCalibrationItem],
    *,
    enforce_minimums: bool = True,
) -> None:
    """Validate judge calibration items count and label balance."""
    supported = sum(1 for it in items if it.label == "supported")
    unsupported = sum(1 for it in items if it.label == "unsupported")
    if enforce_minimums:
        if len(items) != 24:
            raise DatasetValidationError(
                f"judge_calibration.jsonl requires 24 items, got {len(items)}"
            )
        if supported != 12 or unsupported != 12:
            raise DatasetValidationError(
                f"judge_calibration.jsonl must be balanced (12/12); got supported={supported}, unsupported={unsupported}"
            )


def validate_all_datasets(datasets_dir: Path, *, enforce_minimums: bool = True) -> None:
    """Load and validate all 4 committed JSONL evaluation datasets."""
    retrieval_cases = load_jsonl_dataset(datasets_dir / "retrieval.jsonl", RetrievalCase)
    validate_retrieval_dataset(retrieval_cases, enforce_minimums=enforce_minimums)

    tool_cases = load_jsonl_dataset(datasets_dir / "tools.jsonl", ToolCase)
    validate_tools_dataset(tool_cases, enforce_minimums=enforce_minimums)

    agent_cases = load_jsonl_dataset(datasets_dir / "agent.jsonl", AgentCase)
    validate_agent_dataset(agent_cases, enforce_minimums=enforce_minimums)

    judge_items = load_jsonl_dataset(datasets_dir / "judge_calibration.jsonl", JudgeCalibrationItem)
    validate_judge_calibration_dataset(judge_items, enforce_minimums=enforce_minimums)
