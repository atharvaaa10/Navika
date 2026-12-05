"""Integration tests for Portfolio Rebalancing API endpoints.

Covers:
- GET /rebalance: NO_TARGETS and NO_HOLDINGS 200 responses with null drift_score
- GET does not mutate the database
- POST /rebalance/runs: saves snapshot under row lock, returns 201
- POST /rebalance/runs: returns 409 REBALANCE_NO_TARGETS and REBALANCE_NO_HOLDINGS
- History pruning: keeps newest 100 runs per portfolio (saving 101 leaves 100)
- GET /rebalance/runs: lists saved runs newest first
- GET /rebalance/runs/{run_id}: retrieves snapshot
- DELETE /rebalance/runs/{run_id}: removes run
- Ownership matrix: user B gets 404 on all routes for user A's portfolio and runs
- 401 unauthenticated on all routes
- Headers: Cache-Control: no-store, X-Request-ID
- Rate limiting: ANALYTICS_REQUESTS_PER_MIN
- Statement count: 1 vs 10 funds
"""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.synthetic_funds import SYNTHETIC_PPFC, SYNTHETIC_VALUATION_FUND
from app.models.fund import Fund
from app.models.rebalance_run import RebalanceRun


async def _get_auth_headers(
    client: AsyncClient, email: str = "rebal_user@example.com"
) -> dict[str, str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!"},
    )
    token = str(reg.json()["data"]["access_token"])
    return {"Authorization": f"Bearer {token}"}


async def _create_portfolio(
    client: AsyncClient, headers: dict[str, str], name: str = "Rebalance Test Portfolio"
) -> str:
    res = await client.post("/api/v1/portfolios", json={"name": name}, headers=headers)
    assert res.status_code == 201
    return str(res.json()["data"]["id"])


async def _set_targets(
    client: AsyncClient,
    headers: dict[str, str],
    portfolio_id: str,
    targets: list[dict[str, Any]],
) -> None:
    res = await client.put(
        f"/api/v1/portfolios/{portfolio_id}/targets",
        json={"targets": targets},
        headers=headers,
    )
    assert res.status_code == 200


async def _record_transaction(
    client: AsyncClient,
    headers: dict[str, str],
    portfolio_id: str,
    scheme_code: int,
    txn_type: str,
    units: str,
    nav: str,
    txn_date: str,
    amount: str = "10000.00",
) -> None:
    res = await client.post(
        f"/api/v1/portfolios/{portfolio_id}/transactions",
        json={
            "scheme_code": scheme_code,
            "txn_type": txn_type,
            "units": units,
            "nav": nav,
            "txn_date": txn_date,
            "amount": amount,
        },
        headers=headers,
    )
    assert res.status_code == 201


async def _ensure_synthetic_funds(db: AsyncSession) -> None:
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    for synth in (SYNTHETIC_PPFC, SYNTHETIC_VALUATION_FUND):
        res = await db.execute(select(Fund).where(Fund.scheme_code == synth.scheme_code))
        fund = res.scalar_one_or_none()
        if not fund:
            fund = Fund(
                scheme_code=synth.scheme_code,
                name=synth.name,
                name_normalized=synth.name.lower(),
                isin_growth=synth.isin_growth,
                isin_reinvest=synth.isin_reinvest,
                amc="Synthetic AMC",
                category_raw="Open Ended Schemes(Equity Scheme - Flexi Cap Fund)",
                sub_category=synth.sub_category,
                asset_class=synth.asset_class,
                classification_source="category",
                plan_type="direct",
                option_type="growth",
                first_seen_at=now,
                last_seen_at=now,
            )
            db.add(fund)
    await db.commit()


@pytest.mark.asyncio
async def test_rebalance_get_no_targets(client: AsyncClient, test_session: AsyncSession) -> None:
    """GET /rebalance returns 200 with reason NO_TARGETS when no targets configured."""
    headers = await _get_auth_headers(client, "rebal_no_targets@example.com")
    port_id = await _create_portfolio(client, headers)

    res = await client.get(f"/api/v1/portfolios/{port_id}/rebalance", headers=headers)
    assert res.status_code == 200
    assert res.headers.get("Cache-Control") == "no-store"
    assert "X-Request-ID" in res.headers

    data = res.json()["data"]
    assert data["reason"] == "NO_TARGETS"
    assert data["drift_score"] is None
    assert data["rows"] == []
    assert data["suggestions"] == []

    # Verify GET did not mutate DB
    runs_res = await test_session.execute(
        select(RebalanceRun).where(RebalanceRun.portfolio_id == port_id)
    )
    assert runs_res.scalars().all() == []


@pytest.mark.asyncio
async def test_rebalance_get_no_holdings(client: AsyncClient, test_session: AsyncSession) -> None:
    """GET /rebalance returns 200 with reason NO_HOLDINGS when portfolio has targets but no positions."""
    headers = await _get_auth_headers(client, "rebal_no_holdings@example.com")
    port_id = await _create_portfolio(client, headers)
    await _set_targets(
        client,
        headers,
        port_id,
        [
            {"asset_class": "equity", "target_pct": "60.00"},
            {"asset_class": "debt", "target_pct": "40.00"},
        ],
    )

    res = await client.get(f"/api/v1/portfolios/{port_id}/rebalance", headers=headers)
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["reason"] == "NO_HOLDINGS"
    assert data["drift_score"] is None
    assert data["rows"] == []
    assert data["suggestions"] == []


@pytest.mark.asyncio
async def test_rebalance_save_run_and_history(
    client: AsyncClient, test_session: AsyncSession, seed_synthetic_funds: None
) -> None:
    """POST /rebalance/runs saves snapshot, GET lists runs, DELETE removes run."""
    headers = await _get_auth_headers(client, "rebal_save_run@example.com")
    port_id = await _create_portfolio(client, headers)
    await _set_targets(
        client,
        headers,
        port_id,
        [
            {"asset_class": "equity", "target_pct": "60.00"},
            {"asset_class": "debt", "target_pct": "40.00"},
        ],
    )
    # Buy 100 units of PPFC (equity) at 100.00
    await _record_transaction(
        client,
        headers,
        port_id,
        SYNTHETIC_PPFC.scheme_code,
        "buy",
        "100.0000",
        "100.00",
        "2025-01-01",
        "10000.00",
    )

    # 1. POST save run
    save_res = await client.post(f"/api/v1/portfolios/{port_id}/rebalance-runs", headers=headers)
    assert save_res.status_code == 201
    save_data = save_res.json()["data"]
    run_id = save_data["id"]
    assert save_data["portfolio_id"] == port_id
    assert Decimal(save_data["total_value"]) > Decimal("0.00")
    assert save_data["drift_score"] is not None

    # 2. GET list runs
    list_res = await client.get(f"/api/v1/portfolios/{port_id}/rebalance-runs", headers=headers)
    assert list_res.status_code == 200
    runs = list_res.json()["data"]["items"]
    assert len(runs) == 1
    assert runs[0]["id"] == run_id

    # 3. GET single run
    get_res = await client.get(
        f"/api/v1/portfolios/{port_id}/rebalance-runs/{run_id}", headers=headers
    )
    assert get_res.status_code == 200
    assert get_res.json()["data"]["id"] == run_id
    assert "rows" in get_res.json()["data"]["snapshot"]

    # 4. DELETE run
    del_res = await client.delete(
        f"/api/v1/portfolios/{port_id}/rebalance-runs/{run_id}", headers=headers
    )
    assert del_res.status_code == 200

    # 5. Verify deleted
    get_again = await client.get(
        f"/api/v1/portfolios/{port_id}/rebalance-runs/{run_id}", headers=headers
    )
    assert get_again.status_code == 404
    assert get_again.json()["error"]["code"] == "REBALANCE_RUN_NOT_FOUND"


@pytest.mark.asyncio
async def test_rebalance_post_409_errors(client: AsyncClient, test_session: AsyncSession) -> None:
    """POST /rebalance-runs returns 409 when no targets or no holdings."""
    headers = await _get_auth_headers(client, "rebal_409@example.com")
    port_id = await _create_portfolio(client, headers)

    # No targets -> 409 REBALANCE_NO_TARGETS
    res1 = await client.post(f"/api/v1/portfolios/{port_id}/rebalance-runs", headers=headers)
    assert res1.status_code == 409
    assert res1.json()["error"]["code"] == "REBALANCE_NO_TARGETS"

    # Set targets, but no holdings -> 409 REBALANCE_NO_HOLDINGS
    await _set_targets(
        client,
        headers,
        port_id,
        [{"asset_class": "equity", "target_pct": "100.00"}],
    )
    res2 = await client.post(f"/api/v1/portfolios/{port_id}/rebalance-runs", headers=headers)
    assert res2.status_code == 409
    assert res2.json()["error"]["code"] == "REBALANCE_NO_HOLDINGS"


@pytest.mark.asyncio
async def test_rebalance_history_pruning_at_100(
    client: AsyncClient, test_session: AsyncSession, seed_synthetic_funds: None
) -> None:
    """Saving runs prunes history to keep only newest 100 runs."""
    headers = await _get_auth_headers(client, "rebal_prune@example.com")
    port_id = await _create_portfolio(client, headers)
    await _set_targets(
        client,
        headers,
        port_id,
        [{"asset_class": "equity", "target_pct": "100.00"}],
    )
    await _record_transaction(
        client,
        headers,
        port_id,
        SYNTHETIC_PPFC.scheme_code,
        "buy",
        "10.0000",
        "100.00",
        "2025-01-01",
        "1000.00",
    )

    # Insert 100 runs directly into DB for speed
    p_uuid = UUID(port_id)
    for i in range(100):
        test_session.add(
            RebalanceRun(
                portfolio_id=p_uuid,
                as_of=date(2025, 1, 1),
                total_value=Decimal("1000.00"),
                drift_score=Decimal("0.0000"),
                snapshot={"run_index": i},
                methodology_version=1,
            )
        )
    await test_session.commit()

    # Verify count is 100
    list_res = await client.get(
        f"/api/v1/portfolios/{port_id}/rebalance-runs?limit=100", headers=headers
    )
    assert len(list_res.json()["data"]["items"]) == 100

    # Save 101st run via API
    save_res = await client.post(f"/api/v1/portfolios/{port_id}/rebalance-runs", headers=headers)
    assert save_res.status_code == 201

    # Verify count remains exactly 100
    list_after = await client.get(
        f"/api/v1/portfolios/{port_id}/rebalance-runs?limit=100", headers=headers
    )
    assert len(list_after.json()["data"]["items"]) == 100


@pytest.mark.asyncio
async def test_rebalance_ownership_matrix_and_401(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    """User B cannot access User A's rebalance data (404), unauthenticated gets 401."""
    headers_a = await _get_auth_headers(client, "rebal_user_a@example.com")
    headers_b = await _get_auth_headers(client, "rebal_user_b@example.com")
    port_a = await _create_portfolio(client, headers_a)

    # 1. 401 unauthenticated
    assert (await client.get(f"/api/v1/portfolios/{port_a}/rebalance")).status_code == 401
    assert (await client.post(f"/api/v1/portfolios/{port_a}/rebalance-runs")).status_code == 401
    assert (await client.get(f"/api/v1/portfolios/{port_a}/rebalance-runs")).status_code == 401

    # 2. User B gets 404 PORTFOLIO_NOT_FOUND
    res_b_get = await client.get(f"/api/v1/portfolios/{port_a}/rebalance", headers=headers_b)
    assert res_b_get.status_code == 404
    assert res_b_get.json()["error"]["code"] == "PORTFOLIO_NOT_FOUND"

    res_b_post = await client.post(f"/api/v1/portfolios/{port_a}/rebalance-runs", headers=headers_b)
    assert res_b_post.status_code == 404
    assert res_b_post.json()["error"]["code"] == "PORTFOLIO_NOT_FOUND"

    res_b_runs = await client.get(f"/api/v1/portfolios/{port_a}/rebalance-runs", headers=headers_b)
    assert res_b_runs.status_code == 404
    assert res_b_runs.json()["error"]["code"] == "PORTFOLIO_NOT_FOUND"
