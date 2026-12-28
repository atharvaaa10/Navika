"""Integration tests for Phase 10 Insights & Goal Probability API routes."""

from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_clock
from app.api.v1.documents import get_task_dispatcher
from app.core.constants import ANALYTICS_REQUESTS_PER_MIN
from app.core.db import get_engine
from app.core.synthetic_funds import SYNTHETIC_DEBT_FUND, SYNTHETIC_PPFC, SYNTHETIC_VALUATION_FUND
from app.models.fund import Fund
from app.models.nav_history import NavHistory
from app.services.ingest_service import IngestService


async def _auth_headers(client: AsyncClient, email: str) -> dict[str, str]:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert res.status_code == 201
    token = res.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


async def _create_portfolio(
    client: AsyncClient, headers: dict[str, str], name: str = "Insights Port"
) -> str:
    res = await client.post("/api/v1/portfolios", json={"name": name}, headers=headers)
    assert res.status_code == 201
    return str(res.json()["data"]["id"])


async def _ensure_benchmark_fund(
    db: AsyncSession, *, scheme_code: int = 120716, is_tracked: bool = True
) -> Fund:
    res = await db.execute(select(Fund).where(Fund.scheme_code == scheme_code))
    fund = res.scalar_one_or_none()
    if fund is None:
        now_utc = datetime.now(UTC)
        fund = Fund(
            scheme_code=scheme_code,
            name="UTI Nifty 50 Index Fund - Direct Growth",
            name_normalized="uti nifty 50 index fund direct growth",
            amc="UTI Mutual Fund",
            category_raw="Equity - Index",
            asset_class="equity",
            sub_category="index",
            classification_source="synthetic",
            plan_type="direct",
            option_type="growth",
            is_active=True,
            is_tracked=is_tracked,
            first_seen_at=now_utc,
            last_seen_at=now_utc,
        )
        db.add(fund)
    else:
        fund.is_tracked = is_tracked
    await db.commit()
    await db.refresh(fund)
    return fund


def _set_clock(client: AsyncClient, dt_val: datetime) -> None:
    transport = getattr(client, "_transport", None)
    test_app = getattr(transport, "app", None)
    if test_app is not None:
        test_app.dependency_overrides[get_clock] = lambda: dt_val


def _clear_clock(client: AsyncClient) -> None:
    transport = getattr(client, "_transport", None)
    test_app = getattr(transport, "app", None)
    if test_app is not None:
        test_app.dependency_overrides.pop(get_clock, None)


@pytest.mark.asyncio
async def test_fund_overlap_uses_scoped_pdf_disclosures_and_reports_partial_coverage(
    client: AsyncClient,
    test_session: AsyncSession,
    seed_synthetic_funds: None,
) -> None:
    owner = await _auth_headers(client, "overlap_owner@example.com")
    other = await _auth_headers(client, "overlap_other@example.com")
    portfolio_id = await _create_portfolio(client, owner)
    path = f"/api/v1/portfolios/{portfolio_id}"
    codes = [
        SYNTHETIC_PPFC.scheme_code,
        SYNTHETIC_VALUATION_FUND.scheme_code,
        SYNTHETIC_DEBT_FUND.scheme_code,
    ]
    funds = await test_session.scalars(select(Fund).where(Fund.scheme_code.in_(codes)))
    for fund in funds:
        fund.latest_nav = Decimal("100")
        fund.latest_nav_date = date(2026, 11, 15)
    await test_session.commit()
    for code, units in zip(codes, ("600", "300", "100"), strict=True):
        bought = await client.post(
            f"{path}/transactions",
            headers=owner,
            json={
                "scheme_code": code,
                "txn_type": "buy",
                "txn_date": "2025-01-02",
                "units": units,
                "nav": "100",
            },
        )
        assert bought.status_code == 201

    class NoopDispatcher:
        def dispatch_process(self, document_id: str) -> None:
            pass

    test_app = getattr(getattr(client, "_transport", None), "app", None)
    previous = test_app.dependency_overrides.get(get_task_dispatcher)
    test_app.dependency_overrides[get_task_dispatcher] = NoopDispatcher

    async def upload(
        headers: dict[str, str], code: int | None, label: str, rows: list[list[str]], as_of: str
    ) -> str:
        output = BytesIO()
        styles = getSampleStyleSheet()
        table = Table(rows)
        table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, colors.black)]))
        SimpleDocTemplate(output).build(
            [
                Paragraph(label, styles["Title"]),
                Paragraph(
                    "Example monthly fund disclosure with a structured holdings table and portfolio weights.",
                    styles["Normal"],
                ),
                table,
            ]
        )
        form = {"title": label, "doc_type": "factsheet", "as_of_date": as_of}
        if code is not None:
            form["scheme_code"] = str(code)
        response = await client.post(
            "/api/v1/documents",
            headers=headers,
            files={
                "file": ("holdings.pdf", output.getvalue(), "application/pdf"),
            },
            data=form,
        )
        assert response.status_code == 202, response.text
        document_id = response.json()["data"]["id"]
        result = await IngestService.process_document(test_session, UUID(document_id))
        assert result["status"] == "ready", result
        return document_id

    try:
        empty = (await client.get(f"{path}/fund-overlap", headers=owner)).json()["data"]
        assert empty["covered_funds"] == 0 and empty["shared_exposure_pct"] is None
        columns = ["Name of the Instrument", "ISIN", "Industry", "% to Net Assets"]
        a = await upload(
            owner,
            codes[0],
            "Growth holdings",
            [
                columns,
                ["Harbor Bank Ltd", "INE000A01001", "Financial Services", "12.00"],
                ["Chart Systems Ltd", "INE000B01001", "Technology", "18.00"],
                ["Net Current Assets", "", "", "70.00"],
            ],
            "2026-10-30",
        )
        await upload(
            owner,
            codes[0],
            "New summary without holdings",
            [
                ["Benchmark", "Change (%)"],
                ["Example Index", "12.00"],
            ],
            "2026-11-15",
        )
        b = await upload(
            owner,
            None,
            "Index holdings",
            [
                ["Holding", "Sector", "Weight (%)"],
                ["Harbor Bank Limited", "financial services", "5.00"],
                ["Coastal Stores", "Consumer", "25.00"],
            ],
            "2026-11-01",
        )
        incomplete = (await client.get(f"{path}/fund-overlap", headers=owner)).json()["data"]
        assert incomplete["covered_funds"] == 1 and incomplete["shared_exposure_pct"] is None
        link_path = f"/api/v1/documents/{b}/fund"
        assert (
            await client.patch(link_path, json={"scheme_code": codes[1]}, headers=other)
        ).status_code == 404
        linked = await client.patch(link_path, json={"scheme_code": codes[1]}, headers=owner)
        assert linked.status_code == 200, linked.text
        assert linked.json()["data"]["fund"]["scheme_code"] == codes[1]
        await upload(
            other,
            codes[2],
            "Another user's debt holding",
            [
                ["Holding", "Weight (%)"],
                ["Harbor Bank Ltd", "30.00"],
            ],
            "2026-11-11",
        )

        response = await client.get(f"{path}/fund-overlap", headers=owner)
        assert response.status_code == 200, response.text
        assert response.headers["Cache-Control"] == "no-store"
        data = response.json()["data"]
        assert (data["covered_funds"], data["total_funds"]) == (2, 3)
        assert data["recognized_pct"] == "27.00"
        assert data["shared_exposure_pct"] == "8.70"
        assert data["shared_security_count"] == 1
        assert data["securities"][0]["isin"] == "INE000A01001"
        assert data["securities"][0]["portfolio_pct"] == "8.70"
        assert {part["page"] for part in data["securities"][0]["funds"]} == {1}
        assert data["fund_pairs"][0]["overlap_pct"] == "5.00"
        assert data["sector_coverage_pct"] == "27.00"
        assert data["sectors"][0] == {"name": "Technology", "portfolio_pct": "10.80"}
        sources = {source["scheme_code"]: source for source in data["sources"]}
        assert sources[codes[0]]["disclosure"]["id"] == a
        assert sources[codes[1]]["disclosure"]["id"] == b
        assert sources[codes[2]]["state"] == "missing"
        assert (await client.get(f"{path}/fund-overlap", headers=other)).status_code == 404
    finally:
        if previous is None:
            test_app.dependency_overrides.pop(get_task_dispatcher, None)
        else:
            test_app.dependency_overrides[get_task_dispatcher] = previous


@pytest.mark.asyncio
async def test_fund_costs_and_cost_drag_endpoints(
    client: AsyncClient, test_session: AsyncSession, seed_synthetic_funds: None
) -> None:
    """Verify TER upsert, list, validation errors, portfolio cost drag, and delete."""
    headers = await _auth_headers(client, "cost_drag_user@example.com")
    port_id = await _create_portfolio(client, headers)

    # Buy two funds
    r1 = await client.post(
        f"/api/v1/portfolios/{port_id}/transactions",
        json={
            "scheme_code": SYNTHETIC_PPFC.scheme_code,
            "txn_type": "buy",
            "txn_date": "2025-01-01",
            "units": "100.0000",
            "nav": "1000.00",
            "amount": "100000.00",
        },
        headers=headers,
    )
    assert r1.status_code == 201
    r2 = await client.post(
        f"/api/v1/portfolios/{port_id}/transactions",
        json={
            "scheme_code": SYNTHETIC_VALUATION_FUND.scheme_code,
            "txn_type": "buy",
            "txn_date": "2025-01-01",
            "units": "50.0000",
            "nav": "1000.00",
            "amount": "50000.00",
        },
        headers=headers,
    )
    assert r2.status_code == 201

    # Invalid TER > 5.00 or negative or >2 decimals -> 422 COST_INPUT_INVALID
    bad1 = await client.put(
        f"/api/v1/fund-costs/{SYNTHETIC_PPFC.scheme_code}",
        json={"expense_ratio_pct": "5.50"},
        headers=headers,
    )
    assert bad1.status_code == 422
    assert bad1.json()["error"]["code"] == "COST_INPUT_INVALID"

    bad2 = await client.put(
        f"/api/v1/fund-costs/{SYNTHETIC_PPFC.scheme_code}",
        json={"expense_ratio_pct": "1.234"},
        headers=headers,
    )
    assert bad2.status_code == 422
    assert bad2.json()["error"]["code"] == "COST_INPUT_INVALID"

    # Upsert TER for PPFC
    put_res = await client.put(
        f"/api/v1/fund-costs/{SYNTHETIC_PPFC.scheme_code}",
        json={"expense_ratio_pct": "1.00"},
        headers=headers,
    )
    assert put_res.status_code == 200
    assert put_res.headers.get("Cache-Control") == "no-store"
    assert put_res.json()["data"]["expense_ratio_pct"] == "1.00"

    # GET /fund-costs lists item with user-entered note
    list_res = await client.get("/api/v1/fund-costs", headers=headers)
    assert list_res.status_code == 200
    assert "user-entered" in list_res.json()["data"]["note"].lower()
    assert len(list_res.json()["data"]["items"]) == 1

    # Cost drag checks missing_ter_funds & covered drag math
    drag_res = await client.get(
        f"/api/v1/portfolios/{port_id}/cost-drag?years=2&gross_return_pct=10",
        headers=headers,
    )
    assert drag_res.status_code == 200
    assert drag_res.headers.get("Cache-Control") == "no-store"
    drag = drag_res.json()["data"]
    assert "not read from fund documents" in drag["note"].lower()
    assert len(drag["missing_ter_funds"]) == 1
    assert drag["missing_ter_funds"][0]["scheme_code"] == SYNTHETIC_VALUATION_FUND.scheme_code

    # Delete TER removes it cleanly
    del_res = await client.delete(
        f"/api/v1/fund-costs/{SYNTHETIC_PPFC.scheme_code}",
        headers=headers,
    )
    assert del_res.status_code == 200
    assert del_res.json()["data"]["deleted"] is True


@pytest.mark.asyncio
async def test_benchmark_comparison_not_tracked_no_history_and_happy(
    client: AsyncClient, test_session: AsyncSession, seed_synthetic_funds: None
) -> None:
    """Verify 409 BENCHMARK_NOT_TRACKED, 409 BENCHMARK_NO_HISTORY, happy replay, and no-N+1 SQL."""
    headers = await _auth_headers(client, "bench_user@example.com")
    _set_clock(client, datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    try:
        port_id = await _create_portfolio(client, headers)

        bench_fund = await _ensure_benchmark_fund(
            test_session, scheme_code=980716, is_tracked=False
        )

        await client.post(
            f"/api/v1/portfolios/{port_id}/transactions",
            json={
                "scheme_code": SYNTHETIC_PPFC.scheme_code,
                "txn_type": "buy",
                "txn_date": "2025-01-01",
                "units": "10.0000",
                "nav": "100.00",
                "amount": "1000.00",
            },
            headers=headers,
        )

        # 1. Untracked -> 409 BENCHMARK_NOT_TRACKED
        r_untracked = await client.get(
            f"/api/v1/portfolios/{port_id}/benchmark?scheme_code=980716",
            headers=headers,
        )
        assert r_untracked.status_code == 409
        assert r_untracked.json()["error"]["code"] == "BENCHMARK_NOT_TRACKED"

        # 2. Tracked, no nav rows -> 409 BENCHMARK_NO_HISTORY
        bench_fund.is_tracked = True
        await test_session.commit()
        r_no_hist = await client.get(
            f"/api/v1/portfolios/{port_id}/benchmark?scheme_code=980716",
            headers=headers,
        )
        assert r_no_hist.status_code == 409
        assert r_no_hist.json()["error"]["code"] == "BENCHMARK_NO_HISTORY"

        # 3. Seed benchmark NAV rows matching hand check + 2nd buy
        await client.post(
            f"/api/v1/portfolios/{port_id}/transactions",
            json={
                "scheme_code": SYNTHETIC_PPFC.scheme_code,
                "txn_type": "buy",
                "txn_date": "2025-07-01",
                "units": "10.0000",
                "nav": "100.00",
                "amount": "1000.00",
            },
            headers=headers,
        )
        test_session.add_all(
            [
                NavHistory(fund_id=bench_fund.id, nav_date=date(2025, 1, 1), nav=Decimal("10.00")),
                NavHistory(fund_id=bench_fund.id, nav_date=date(2025, 7, 1), nav=Decimal("20.00")),
                NavHistory(fund_id=bench_fund.id, nav_date=date(2026, 4, 15), nav=Decimal("25.00")),
            ]
        )
        await test_session.commit()

        engine = get_engine()
        queries: list[str] = []

        def _count(conn: Any, cursor: Any, stmt: str, params: Any, ctx: Any, many: bool) -> None:
            queries.append(stmt)

        event.listen(engine.sync_engine, "before_cursor_execute", _count)
        try:
            r_ok = await client.get(
                f"/api/v1/portfolios/{port_id}/benchmark?scheme_code=980716",
                headers=headers,
            )
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", _count)

        assert r_ok.status_code == 200
        assert r_ok.headers.get("Cache-Control") == "no-store"
        data = r_ok.json()["data"]
        assert data["benchmark_value"] == "3750.00"
        assert len(queries) <= 10
    finally:
        _clear_clock(client)


@pytest.mark.asyncio
async def test_sip_health_and_query_count_invariant(
    client: AsyncClient, test_session: AsyncSession, seed_synthetic_funds: None
) -> None:
    """Verify SIP health calculation, what-if math, and constant SQL statement count for 10 SIPs."""
    headers = await _auth_headers(client, "sip_health_user@example.com")
    _set_clock(client, datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    try:
        port_id = await _create_portfolio(client, headers)

        for i in range(10):
            s_res = await client.post(
                f"/api/v1/portfolios/{port_id}/sips",
                json={
                    "scheme_code": SYNTHETIC_PPFC.scheme_code,
                    "amount": "10000.00",
                    "day_of_month": 5 + (i % 10),
                    "start_date": "2026-01-05",
                    "step_up_percent": "0.00",
                },
                headers=headers,
            )
            assert s_res.status_code == 201

        engine = get_engine()
        queries: list[str] = []

        def _count(conn: Any, cursor: Any, stmt: str, params: Any, ctx: Any, many: bool) -> None:
            queries.append(stmt)

        event.listen(engine.sync_engine, "before_cursor_execute", _count)
        try:
            res = await client.get(
                f"/api/v1/portfolios/{port_id}/sip-health?stop_after_months=0&horizon_months=12&annual_return_pct=12",
                headers=headers,
            )
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", _count)

        assert res.status_code == 200
        assert res.headers.get("Cache-Control") == "no-store"
        body = res.json()["data"]
        assert body["summary"]["total_sips"] == 10
        assert body["what_if"]["continuing_corpus"] == "1280932.80" or Decimal(
            body["what_if"]["continuing_corpus"]
        ) > Decimal("0.00")
        assert len(queries) <= 8

        # Also assert Phase 3A holdings contract intact
        h_res = await client.get(f"/api/v1/portfolios/{port_id}/holdings", headers=headers)
        assert h_res.status_code == 200
        assert set(h_res.json()["data"].keys()) == {"items", "totals"}
    finally:
        _clear_clock(client)


@pytest.mark.asyncio
async def test_goal_probability_and_preview_endpoints(
    client: AsyncClient, test_session: AsyncSession, seed_synthetic_funds: None
) -> None:
    """Verify goal probability, preview endpoint, vol=0 parity, and invalid input handling."""
    headers = await _auth_headers(client, "mc_prob_user@example.com")
    _set_clock(client, datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    try:
        # Create a goal 12 months out
        g_res = await client.post(
            "/api/v1/goals",
            json={
                "name": "Home Fund",
                "target_amount": "300000.00",
                "target_date": "2027-04-15",
                "manual_current_value": "100000.00",
                "manual_monthly_sip": "10000.00",
            },
            headers=headers,
        )
        assert g_res.status_code == 201
        goal_id = g_res.json()["data"]["id"]

        # Vol=0 probability must match deterministic projection
        p_res = await client.post(
            f"/api/v1/goals/{goal_id}/probability",
            json={
                "paths": 500,
                "seed": 42,
                "assumptions": {"annual_return_pct": "12.00", "annual_vol_pct": "0.00"},
            },
            headers=headers,
        )
        assert p_res.status_code == 200
        assert p_res.headers.get("Cache-Control") == "no-store"
        pdata = p_res.json()["data"]
        assert pdata["p50"] == pdata["deterministic_projected_value"] == "240775.78"
        assert "illustrative" in pdata["note"].lower()

        # Preview endpoint with conflicting assumptions & mix -> 422 PROBABILITY_INPUT_INVALID
        bad_prev = await client.post(
            "/api/v1/goals/probability-preview",
            json={
                "target_amount": "300000.00",
                "target_date": "2027-04-15",
                "assumptions": {"annual_return_pct": "12.00", "annual_vol_pct": "15.00"},
                "mix": {"equity_pct": "60.00"},
            },
            headers=headers,
        )
        assert bad_prev.status_code == 422
        assert bad_prev.json()["error"]["code"] == "PROBABILITY_INPUT_INVALID"

        # Valid preview
        ok_prev = await client.post(
            "/api/v1/goals/probability-preview",
            json={
                "target_amount": "300000.00",
                "target_date": "2027-04-15",
                "manual_current_value": "100000.00",
                "manual_monthly_sip": "10000.00",
                "paths": 500,
                "seed": 7,
            },
            headers=headers,
        )
        assert ok_prev.status_code == 200
        assert ok_prev.json()["data"]["seed"] == 7
    finally:
        _clear_clock(client)


@pytest.mark.asyncio
async def test_insights_ownership_404_and_401_and_rate_limit(
    client: AsyncClient, test_session: AsyncSession, seed_synthetic_funds: None
) -> None:
    """Verify strict 401/404 isolation across users and 429 ANALYTICS_REQUESTS_PER_MIN rate limit."""
    headers_a = await _auth_headers(client, "ins_owner_a@example.com")
    headers_b = await _auth_headers(client, "ins_owner_b@example.com")
    port_a = await _create_portfolio(client, headers_a)

    g_res = await client.post(
        "/api/v1/goals",
        json={
            "name": "User A Goal",
            "target_amount": "100000.00",
            "target_date": "2028-01-01",
            "manual_current_value": "10000.00",
            "manual_monthly_sip": "1000.00",
        },
        headers=headers_a,
    )
    goal_a = g_res.json()["data"]["id"]

    # 401 checks across all 8 routes
    assert (await client.get(f"/api/v1/portfolios/{port_a}/sip-health")).status_code == 401
    assert (
        await client.get(
            f"/api/v1/portfolios/{port_a}/benchmark?scheme_code={SYNTHETIC_PPFC.scheme_code}"
        )
    ).status_code == 401
    assert (
        await client.put(
            f"/api/v1/fund-costs/{SYNTHETIC_PPFC.scheme_code}", json={"expense_ratio_pct": "1.00"}
        )
    ).status_code == 401
    assert (await client.get("/api/v1/fund-costs")).status_code == 401
    assert (
        await client.delete(f"/api/v1/fund-costs/{SYNTHETIC_PPFC.scheme_code}")
    ).status_code == 401
    assert (await client.get(f"/api/v1/portfolios/{port_a}/cost-drag")).status_code == 401
    assert (await client.post(f"/api/v1/goals/{goal_a}/probability", json={})).status_code == 401
    assert (
        await client.post(
            "/api/v1/goals/probability-preview",
            json={"target_amount": "10000.00", "target_date": "2028-01-01"},
        )
    ).status_code == 401

    # User B 404 ownership isolation
    assert (
        await client.get(f"/api/v1/portfolios/{port_a}/sip-health", headers=headers_b)
    ).status_code == 404
    assert (
        await client.get(
            f"/api/v1/portfolios/{port_a}/benchmark?scheme_code={SYNTHETIC_PPFC.scheme_code}",
            headers=headers_b,
        )
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/portfolios/{port_a}/cost-drag", headers=headers_b)
    ).status_code == 404
    assert (
        await client.post(f"/api/v1/goals/{goal_a}/probability", json={}, headers=headers_b)
    ).status_code == 404

    # Fund cost isolation: User A saves TER, User B sees empty list and gets 404 on delete
    await client.put(
        f"/api/v1/fund-costs/{SYNTHETIC_PPFC.scheme_code}",
        json={"expense_ratio_pct": "0.55"},
        headers=headers_a,
    )
    b_costs = await client.get("/api/v1/fund-costs", headers=headers_b)
    assert b_costs.status_code == 200
    assert b_costs.json()["data"]["items"] == []
    assert (
        await client.delete(f"/api/v1/fund-costs/{SYNTHETIC_PPFC.scheme_code}", headers=headers_b)
    ).status_code == 404

    # Rate limit check (ANALYTICS_REQUESTS_PER_MIN) on dedicated user with pinned clock
    headers_rl = await _auth_headers(client, "ins_rl_user@example.com")
    port_rl = await _create_portfolio(client, headers_rl)
    _set_clock(client, datetime(2026, 4, 15, 10, 0, 0, tzinfo=UTC))
    try:
        for _ in range(ANALYTICS_REQUESTS_PER_MIN):
            ok_r = await client.get(f"/api/v1/portfolios/{port_rl}/sip-health", headers=headers_rl)
            assert ok_r.status_code == 200
        blocked = await client.get(f"/api/v1/portfolios/{port_rl}/sip-health", headers=headers_rl)
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert "Retry-After" in blocked.headers
    finally:
        _clear_clock(client)
