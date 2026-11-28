"""Unit tests for eval safety gates, secret redaction, metadata, and judge parsing/calibration."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.ai.fake import FakeClient
from app.ai.llm import StopReasonEvent, TextDeltaEvent, UsageEvent
from app.core.config import Settings
from app.evals.db import EvalSafetyError, derive_eval_database_url, validate_eval_gates
from app.evals.judge import (
    evaluate_judge_calibration,
    judge_answer_faithfulness,
    parse_judge_json,
)
from app.evals.report import build_run_metadata, write_eval_report
from app.evals.schemas import JudgeCalibrationItem


def test_db_and_redis_safety_gates_refuse_dev_and_test() -> None:
    ok_settings = Settings(
        DATABASE_URL="postgresql+asyncpg://u:p@localhost:5432/foliopilot",
        TEST_DATABASE_URL="postgresql+asyncpg://u:p@localhost:5432/foliopilot_test",
        EVAL_REDIS_URL="redis://localhost:6379/2",
    )
    db_url, r_url = validate_eval_gates(ok_settings)
    assert db_url.endswith("/foliopilot_eval")
    assert r_url.endswith("/2")
    assert derive_eval_database_url(ok_settings).endswith("/foliopilot_eval")

    bad_db = ok_settings.model_copy(
        update={"EVAL_DATABASE_URL": "postgresql+asyncpg://u:p@localhost:5432/foliopilot"}
    )
    with pytest.raises(EvalSafetyError, match="must end with '_eval'"):
        validate_eval_gates(bad_db)

    bad_test_db = ok_settings.model_copy(
        update={"EVAL_DATABASE_URL": "postgresql+asyncpg://u:p@localhost:5432/foliopilot_test"}
    )
    with pytest.raises(EvalSafetyError, match="must end with '_eval'"):
        validate_eval_gates(bad_test_db)

    bad_redis = ok_settings.model_copy(update={"EVAL_REDIS_URL": "redis://localhost:6379/0"})
    with pytest.raises(EvalSafetyError, match="Redis database index 2"):
        validate_eval_gates(bad_redis)


def test_results_writer_includes_metadata_and_redacts_secrets(tmp_path: Path) -> None:
    sentinel_secret = "sk-ant-SENTINEL-SECRET-KEY-XYZ123"
    sentinel_emb = "emb-SENTINEL-EMBEDDING-KEY-987"
    settings = Settings(
        LLM_PROVIDER="openai_compat",
        LLM_MODEL="test-model",
        LLM_API_KEY=sentinel_secret,
        LLM_BASE_URL="https://user:urlpass123@api.example.com/v1",
        EMBEDDING_API_KEY=sentinel_emb,
        JWT_SECRET="jwt-sentinel-secret-string-at-least-32-chars",
    )
    now = datetime(2027, 1, 1, 12, 0, tzinfo=UTC)
    meta = build_run_metadata(
        suite="retrieval",
        settings=settings,
        git_sha="deadbeef",
        started_at=now,
        finished_at=now,
    )
    for key in (
        "git_sha",
        "dataset_hash",
        "tool_registry_hash",
        "prompt_version",
        "llm_provider",
        "llm_model",
        "embedding_provider",
        "embedding_model",
        "retrieval_thresholds",
        "trials",
        "total_tokens",
        "estimated_cost_usd",
        "started_at",
        "finished_at",
        "status",
    ):
        assert key in meta

    report = {
        "metadata": meta,
        "scorecard": [
            {
                "metric": "tools.pass_rate",
                "passes": 1,
                "n": 1,
                "rate": 1.0,
                "ci_low": 0.2,
                "ci_high": 1.0,
            }
        ],
        "headers": {"Authorization": f"Bearer {sentinel_secret}"},
        "failures": [
            {
                "id": "leak_test",
                "expected": "clean",
                "got": f"Authorization Bearer {sentinel_secret} https://foo:bar@proxy.local {sentinel_emb}",
                "trimmed_answer": f"key={sentinel_secret}",
            }
        ],
    }

    j_path, m_path = write_eval_report(
        report,
        suite="retrieval",
        timestamp_slug="20270101T120000Z",
        settings=settings,
        output_dir=tmp_path,
    )
    j_txt = j_path.read_text(encoding="utf-8")
    m_txt = m_path.read_text(encoding="utf-8")

    assert sentinel_secret not in j_txt
    assert sentinel_secret not in m_txt
    assert sentinel_emb not in j_txt
    assert "urlpass123" not in j_txt
    assert "foo:bar@" not in j_txt
    parsed = json.loads(j_txt)
    assert parsed["headers"] == "[REDACTED]"


@pytest.mark.asyncio
async def test_judge_parsing_retry_and_malformed_error() -> None:
    payload = parse_judge_json(
        '```json\n{"claims": [{"text": "TER is 0.95%", "supported": true}]}\n```'
    )
    assert len(payload.claims) == 1
    assert payload.claims[0].supported is True

    # Retry succeeds on second attempt
    client_retry = FakeClient(
        scripted_turns=[
            [TextDeltaEvent(text="not json"), UsageEvent(10, 5), StopReasonEvent("stop")],
            [
                TextDeltaEvent(text='{"claims": [{"text": "Exit load is 1%", "supported": true}]}'),
                UsageEvent(12, 8),
                StopReasonEvent("stop"),
            ],
        ]
    )
    res_ok = await judge_answer_faithfulness(
        client_retry,
        passages=[{"n": 1, "title": "Doc", "page": 1, "text": "Exit load: 1%"}],
        answer_text="Exit load is 1% [1].",
    )
    assert res_ok.status == "ok"
    assert res_ok.faithful is True

    # Both malformed -> judge_error (never pass!)
    client_bad = FakeClient(
        scripted_turns=[
            [TextDeltaEvent(text="bad1"), UsageEvent(10, 5), StopReasonEvent("stop")],
            [TextDeltaEvent(text='{"claims": []}'), UsageEvent(10, 5), StopReasonEvent("stop")],
        ]
    )
    res_err = await judge_answer_faithfulness(
        client_bad,
        passages=[{"n": 1, "title": "Doc", "page": 1, "text": "Exit load: 1%"}],
        answer_text="Exit load is 1% [1].",
    )
    assert res_err.status == "judge_error"
    assert res_err.faithful is None


@pytest.mark.asyncio
async def test_judge_calibration_kappa_and_unreliable_warning() -> None:
    items = [
        JudgeCalibrationItem(
            id=f"item_{i}",
            category="fully_supported" if i < 2 else "wrong_number",
            passages=[{"n": 1, "title": "Doc", "page": 1, "text": "TER is 0.95%"}],
            answer="TER is 0.95% [1]." if i < 2 else "TER is 2.00% [1].",
            label="supported" if i < 2 else "unsupported",
        )
        for i in range(4)
    ]
    # Wrong judge predicts everything supported -> kappa = 0.0 < 0.70 -> unreliable warning!
    always_true = FakeClient(
        scripted_turns=[
            [
                TextDeltaEvent(text='{"claims": [{"text": "c", "supported": true}]}'),
                UsageEvent(5, 5),
                StopReasonEvent("stop"),
            ]
            for _ in range(4)
        ]
    )
    cal = await evaluate_judge_calibration(always_true, items)
    assert cal["kappa"] == 0.0
    assert cal["unreliable"] is True
    assert cal["warning"] is not None
    assert "MUST NOT be used" in cal["warning"]
