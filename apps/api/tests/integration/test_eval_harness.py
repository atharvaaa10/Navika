"""Integration tests for Phase 9 eval harness against dedicated foliopilot_eval DB and Redis db 2."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.fake import FakeClient
from app.ai.llm import StopReasonEvent, TextDeltaEvent, UsageEvent
from app.core.config import get_settings
from app.evals.db import create_eval_engine, create_eval_session_factory, recreate_eval_database
from app.evals.metrics import compare_with_baseline
from app.evals.runners import (
    DATASETS_DIR,
    _run_deterministic_ci_bundle,
    execute_retrieval_cases,
    execute_tools_cases,
    run_live_agent_command,
)
from app.evals.schemas import RetrievalCase, ToolCase
from app.evals.seed import EVAL_CLOCK_UTC, USER_A_EMAIL, seed_eval_data
from app.evals.selftest import run_selftest_suite
from app.evals.validator import load_jsonl_dataset
from app.models.user import User
from app.services.goal_projection import project
from app.services.goal_service import GoalService
from app.services.rebalance import plan_rebalance
from app.services.rebalance_service import RebalanceService
from app.services.risk_service import RiskService
from app.services.transaction_service import TransactionService
from app.services.valuation_service import ValuationService


@pytest.mark.asyncio
async def test_eval_seed_golden_values_and_deterministic_suites(tmp_path: Path) -> None:
    """Verify seeding isolation, golden calculations via real services, repeatability, tools, and selftest."""
    settings = get_settings()
    eval_db_url, _ = await recreate_eval_database(settings)
    engine = create_eval_engine(eval_db_url, settings)
    session_factory = create_eval_session_factory(engine)

    try:
        async with engine.connect() as conn:
            current_db = (await conn.execute(text("SELECT current_database()"))).scalar_one()
            assert current_db == "foliopilot_eval"

        seed_state = await seed_eval_data(session_factory, settings=settings)

        async with session_factory() as session:
            # 1. Balanced
            bal_val = await ValuationService.get_portfolio_valuation(
                session,
                seed_state.portfolios["Balanced"],
                user_id=seed_state.user_a_id,
                clock=EVAL_CLOCK_UTC,
            )
            assert bal_val.totals.current_value == "100000.00"
            assert bal_val.totals.cost_basis == "100000.00"
            assert bal_val.totals.unrealized_gain == "0.00"

            reb_svc = RebalanceService(session, clock=lambda: EVAL_CLOCK_UTC)
            bal_reb, _ = await reb_svc.get_rebalance_plan(
                seed_state.portfolios["Balanced"], seed_state.user_a_id
            )
            assert bal_reb.drift_score == Decimal("0.0000")
            assert bal_reb.suggestions == []

            risk_svc = RiskService(session, clock=lambda: EVAL_CLOCK_UTC)
            bal_risk, _ = await risk_svc.get_portfolio_risk(
                seed_state.portfolios["Balanced"], seed_state.user_a_id
            )
            assert bal_risk.score == 48
            assert bal_risk.label == "Moderate"
            bal_factors = {f.key: f.score for f in bal_risk.factors}
            assert bal_factors["equity"] == Decimal("24.00")
            assert bal_factors["small_cap"] == Decimal("5.00")
            assert bal_factors["concentration"] == Decimal("13")
            assert bal_factors["volatility"] == Decimal("5.90")

            # 2. Drifted + What-if
            drift_reb, _ = await reb_svc.get_rebalance_plan(
                seed_state.portfolios["Drifted"], seed_state.user_a_id
            )
            assert drift_reb.drift_score == Decimal("10.0000")
            drift_sugg = [(s.asset_class, s.action, s.amount) for s in drift_reb.suggestions]
            assert ("equity", "sell", Decimal("10000.00")) in drift_sugg
            assert ("debt", "buy", Decimal("10000.00")) in drift_sugg

            drift_risk, _ = await risk_svc.get_portfolio_risk(
                seed_state.portfolios["Drifted"], seed_state.user_a_id
            )
            assert drift_risk.score == 52
            assert drift_risk.label == "Moderate"
            drift_factors = {f.key: f.score for f in drift_risk.factors}
            assert drift_factors["equity"] == Decimal("28.00")
            assert drift_factors["small_cap"] == Decimal("0.00")
            assert drift_factors["concentration"] == Decimal("20")
            assert drift_factors["volatility"] == Decimal("4.20")

            drift_val = await ValuationService.get_portfolio_valuation(
                session,
                seed_state.portfolios["Drifted"],
                user_id=seed_state.user_a_id,
                clock=EVAL_CLOCK_UTC,
            )
            class_vals: dict[str, Decimal] = {}
            for item in drift_val.items:
                ac = item.fund.asset_class.lower()
                class_vals[ac] = class_vals.get(ac, Decimal("0.00")) + Decimal(item.current_value)
            class_vals["debt"] = class_vals.get("debt", Decimal("0.00")) + Decimal("10000.00")
            wif = plan_rebalance(
                allocation=class_vals,
                targets={
                    "equity": Decimal("60.00"),
                    "debt": Decimal("30.00"),
                    "gold": Decimal("10.00"),
                },
            )
            assert wif.drift_score == Decimal("3.6364")
            assert [(s.asset_class, s.action, s.amount) for s in wif.suggestions] == [
                ("equity", "sell", Decimal("4000.00")),
                ("debt", "buy", Decimal("3000.00")),
            ]

            # 3. Growth Check
            gr_val = await ValuationService.get_portfolio_valuation(
                session,
                seed_state.portfolios["Growth Check"],
                user_id=seed_state.user_a_id,
                clock=EVAL_CLOCK_UTC,
            )
            assert gr_val.totals.current_value == "2310.00"
            assert gr_val.totals.cost_basis == "2000.00"
            assert gr_val.totals.unrealized_gain == "310.00"
            assert gr_val.totals.xirr is not None
            assert gr_val.totals.xirr.rate == "0.100000"

            # 4. Realized
            rl_h = await TransactionService.get_holdings(
                session, seed_state.portfolios["Realized"], seed_state.user_a_id
            )
            assert rl_h.items[0].units == Decimal("120.0000")
            assert rl_h.items[0].cost_basis == Decimal("6400.00")
            rl_val = await ValuationService.get_portfolio_valuation(
                session,
                seed_state.portfolios["Realized"],
                user_id=seed_state.user_a_id,
                clock=EVAL_CLOCK_UTC,
            )
            assert rl_val.totals.realized_gain == "500.00"
            assert rl_val.totals.current_value == "9600.00"
            assert rl_val.totals.unrealized_gain == "3200.00"
            assert rl_val.totals.total_gain == "3700.00"

            # 5. All portfolios User A
            all_val = await ValuationService.get_valuation_summary(
                session, seed_state.user_a_id, clock=EVAL_CLOCK_UTC
            )
            assert all_val.totals.current_value == "211910.00"
            assert all_val.totals.cost_basis == "208400.00"
            assert all_val.totals.unrealized_gain == "3510.00"
            assert all_val.totals.realized_gain == "500.00"
            assert all_val.totals.total_gain == "4010.00"

            # 6. Goal Car
            goal_svc = GoalService(session, clock=lambda: EVAL_CLOCK_UTC)
            car = await goal_svc.get_goal(seed_state.goals["Car"], seed_state.user_a_id)
            assert car["status"] == "off_track"
            assert car["projection"]["projected_value"] == "240775.78"
            assert car["projection"]["shortfall"] == "9224.22"
            assert car["projection"]["required_sip"] == "10720.12"
            assert car["projection"]["additional_monthly_needed"] == "720.12"
            assert car["projection"]["progress_pct"] == "40.00"

            proj = project(
                current_value=Decimal("100000.00"),
                monthly_sip=Decimal("10000.00"),
                target_amount=Decimal("250000.00"),
                months=12,
            )
            assert proj.projected_value == Decimal("240775.78")

        # 7. Tools suite passes completely
        tool_cases = load_jsonl_dataset(DATASETS_DIR / "tools.jsonl", ToolCase)
        t_res = await execute_tools_cases(
            session_factory, seed_state, tool_cases, settings=settings
        )
        assert t_res["all_passed"] is True, f"Tool failures: {t_res['failures']}"

        # 8. Deterministic keyword_only retrieval repeatability (no rate assertion!)
        ret_cases = load_jsonl_dataset(DATASETS_DIR / "retrieval.jsonl", RetrievalCase)
        r1 = await execute_retrieval_cases(
            session_factory, seed_state, ret_cases, mode="keyword_only", settings=settings
        )
        r2 = await execute_retrieval_cases(
            session_factory, seed_state, ret_cases, mode="keyword_only", settings=settings
        )
        assert r1["hit@1"] == r2["hit@1"]
        assert r1["hit@3"] == r2["hit@3"]
        assert r1["mrr"] == r2["mrr"]
        assert r1["refusal"] == r2["refusal"]
        assert len(r1["per_category"]) >= 5

        # 9. Selftest proves all 10 scripted behaviors match exact expectations
        s_res = await run_selftest_suite(session_factory, seed_state, settings)
        assert s_res["all_passed"] is True, f"Selftest failures: {s_res['failures']}"
    finally:
        await engine.dispose()

    # 10. CI baseline pass and injected regression failure check
    suites, _, _ = await _run_deterministic_ci_bundle(settings)
    base_doc = {"metadata": {"dataset_hash": "samehash"}, "suites": suites}
    cur_doc = {"metadata": {"dataset_hash": "samehash"}, "suites": suites}
    assert compare_with_baseline(cur_doc, base_doc)["passed"] is True

    # Inject regression in tools pass_rate
    bad_base = json.loads(json.dumps(base_doc))
    bad_cur = json.loads(json.dumps(cur_doc))
    bad_cur["suites"]["tools"]["pass_rate"]["rate"] = 0.50
    assert compare_with_baseline(bad_cur, bad_base)["passed"] is False


@pytest.mark.asyncio
async def test_eval_does_not_seed_test_db(test_session: AsyncSession) -> None:
    """Confirm eval seeding stays isolated in _eval and never touches _test database."""
    res = (
        await test_session.execute(select(User).where(User.email == USER_A_EMAIL))
    ).scalar_one_or_none()
    assert res is None


@pytest.mark.asyncio
async def test_live_agent_token_cap_abort_and_fake_refusal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify fake provider refusal and clean EVAL_MAX_TOTAL_TOKENS abort without network."""
    settings = get_settings()
    fake_cfg = settings.model_copy(update={"LLM_PROVIDER": "fake"})
    code = await run_live_agent_command(settings=fake_cfg, output_dir=tmp_path)
    assert code == 2

    # Script large token usage via monkeypatched FakeClient -> aborts at token cap cleanly
    huge_client = FakeClient(
        scripted_turns=[
            [
                TextDeltaEvent(text="Answer 1."),
                UsageEvent(input_tokens=600, output_tokens=500),
                StopReasonEvent("stop"),
            ],
            [
                TextDeltaEvent(text="Answer 2."),
                UsageEvent(input_tokens=600, output_tokens=500),
                StopReasonEvent("stop"),
            ],
        ]
    )
    monkeypatch.setattr("app.evals.runners._make_live_llm_client", lambda *a, **kw: huge_client)
    cap_cfg = settings.model_copy(
        update={
            "LLM_PROVIDER": "openai_compat",
            "LLM_BASE_URL": "https://api.example.com/v1",
            "LLM_MODEL": "fake-live-model",
            "EVAL_MAX_TOTAL_TOKENS": 800,
        }
    )
    ret_code = await run_live_agent_command(
        trials=1,
        case_ids=["ag_val_001", "ag_val_002", "ag_val_003"],
        settings=cap_cfg,
        output_dir=tmp_path,
    )
    assert ret_code == 1
    json_reports = list(tmp_path.glob("*_agent.json"))
    assert len(json_reports) == 1
    rep = json.loads(json_reports[0].read_text(encoding="utf-8"))
    assert rep["metadata"]["status"] == "incomplete"
    assert rep["metadata"]["total_tokens"] >= 800
    assert len(rep["not_run"]) == 2
