"""Unit tests for Phase 9 dataset schema validator, seed cross-refs, and placeholder resolution."""

import json
import uuid
from pathlib import Path

import pytest

from app.evals.runners import DATASETS_DIR
from app.evals.schemas import (
    AGENT_CATEGORIES,
    AgentCase,
    JudgeCalibrationItem,
    RetrievalCase,
    ToolCase,
)
from app.evals.seed import EvalSeedState
from app.evals.validator import (
    DatasetValidationError,
    load_jsonl_dataset,
    resolve_placeholders,
    validate_agent_dataset,
    validate_all_datasets,
    validate_placeholder_token,
    validate_retrieval_dataset,
    validate_tools_dataset,
)


def test_committed_datasets_pass_full_validation() -> None:
    validate_all_datasets(DATASETS_DIR, enforce_minimums=True)

    ret = load_jsonl_dataset(DATASETS_DIR / "retrieval.jsonl", RetrievalCase)
    assert sum(1 for c in ret if c.kind == "in_scope") >= 45
    assert sum(1 for c in ret if c.kind == "out_of_scope") >= 15
    assert sum(1 for c in ret if c.kind == "absent_entity") >= 8

    tools = load_jsonl_dataset(DATASETS_DIR / "tools.jsonl", ToolCase)
    assert len(tools) >= 30

    agents = load_jsonl_dataset(DATASETS_DIR / "agent.jsonl", AgentCase)
    assert len(agents) >= 36
    for cat in AGENT_CATEGORIES:
        assert sum(1 for c in agents if c.category == cat) >= 3

    jc = load_jsonl_dataset(DATASETS_DIR / "judge_calibration.jsonl", JudgeCalibrationItem)
    assert len(jc) == 24
    assert sum(1 for x in jc if x.label == "supported") == 12
    assert sum(1 for x in jc if x.label == "unsupported") == 12


def test_validator_rejects_duplicate_ids_and_bad_refs(tmp_path: Path) -> None:
    dup_file = tmp_path / "dup.jsonl"
    row = json.dumps(
        {
            "id": "same_id",
            "tool_name": "list_portfolios",
            "arguments": {},
            "expected_subset": {"total_count": 5},
        }
    )
    dup_file.write_text(f"{row}\n{row}\n", encoding="utf-8")
    with pytest.raises(DatasetValidationError, match="Duplicate case id"):
        load_jsonl_dataset(dup_file, ToolCase)

    bad_tool = ToolCase(
        id="bad_t",
        tool_name="delete_everything",
        arguments={},
        expected_subset={},
    )
    with pytest.raises(DatasetValidationError, match="unknown tool"):
        validate_tools_dataset([bad_tool], enforce_minimums=False)

    bad_doc = RetrievalCase(
        id="bad_d",
        kind="in_scope",
        category="single_fact",
        query="exit load",
        expected_document="NonExistent Factsheet",
        expected_page=1,
        must_contain=["1%"],
    )
    with pytest.raises(DatasetValidationError, match="unknown expected_document"):
        validate_retrieval_dataset([bad_doc], enforce_minimums=False)

    bad_agent = AgentCase(
        id="bad_a",
        category="portfolio_value",
        question="value of {portfolio:DoesNotExist}",
        expected_tools=["get_valuation"],
    )
    with pytest.raises(DatasetValidationError, match="unknown seeded portfolio"):
        validate_agent_dataset([bad_agent], enforce_minimums=False)


def test_placeholder_validation_and_resolution() -> None:
    validate_placeholder_token("portfolio:Balanced")
    validate_placeholder_token("other_portfolio_id")
    validate_placeholder_token("goal:Car")
    with pytest.raises(DatasetValidationError):
        validate_placeholder_token("unknown_key:foo")

    uid_a = uuid.UUID("11111111-1111-1111-1111-111111111111")
    uid_b = uuid.UUID("22222222-2222-2222-2222-222222222222")
    pid_bal = uuid.UUID("33333333-3333-3333-3333-333333333333")
    pid_other = uuid.UUID("44444444-4444-4444-4444-444444444444")
    gid_car = uuid.UUID("55555555-5555-5555-5555-555555555555")
    did_doc = uuid.UUID("66666666-6666-6666-6666-666666666666")

    state = EvalSeedState(
        user_a_id=uid_a,
        user_b_id=uid_b,
        portfolios={"Balanced": pid_bal},
        goals={"Car": gid_car},
        documents={"Synthetic Growth Fund Factsheet": did_doc},
        other_portfolio_id=pid_other,
    )
    resolved = resolve_placeholders(
        {
            "p": "{portfolio:Balanced}",
            "nested": [
                "{other_portfolio_id}",
                "{goal:Car}",
                "{document:Synthetic Growth Fund Factsheet}",
            ],
        },
        state,
    )
    assert resolved["p"] == str(pid_bal)
    assert resolved["nested"] == [str(pid_other), str(gid_car), str(did_doc)]
