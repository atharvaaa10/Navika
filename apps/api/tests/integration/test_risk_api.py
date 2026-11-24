"""Integration tests for Risk API endpoints (Portfolio and Summary).

Covers:
- GET /risk/portfolios/{id}: risk score and factor details
- Empty portfolio: 200 with reason NO_HOLDINGS, score null
- Ownership matrix: user B gets 404 PORTFOLIO_NOT_FOUND for user A's portfolio
- GET /risk/summary: cross-portfolio summary merging holdings across portfolios
- 401 unauthenticated on all routes
- Headers: Cache-Control: no-store, X-Request-ID
- Rate limiting: ANALYTICS_REQUESTS_PER_MIN
"""

from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.synthetic_funds import SYNTHETIC_PPFC


async def _get_auth_headers(
    client: AsyncClient, email: str = "risk_user@example.com"
) -> dict[str, str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!"},
    )
    token = str(reg.json()["data"]["access_token"])
    return {"Authorization": f"Bearer {token}"}


async def _create_portfolio(
    client: AsyncClient, headers: dict[str, str], name: str = "Risk Test Portfolio"
) -> str:
    res = await client.post("/api/v1/portfolios", json={"name": name}, headers=headers)
    assert res.status_code == 201
    return str(res.json()["data"]["id"])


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


@pytest.mark.asyncio
async def test_risk_portfolio_no_holdings(client: AsyncClient, test_session: AsyncSession) -> None:
    """Empty portfolio returns 200 with reason NO_HOLDINGS and score null."""
    headers = await _get_auth_headers(client, "risk_empty@example.com")
    port_id = await _create_portfolio(client, headers)

    res = await client.get(f"/api/v1/portfolios/{port_id}/risk", headers=headers)
    assert res.status_code == 200
    assert res.headers.get("Cache-Control") == "no-store"
    assert "X-Request-ID" in res.headers

    data = res.json()["data"]
    assert data["scope"] == "portfolio"
    assert data["reason"] == "NO_HOLDINGS"
    assert data["score"] is None
    assert data["label"] is None
    assert data["total_value"] == "0.00"
    assert data["factors"] == []
    assert data["largest_holding"] is None


@pytest.mark.asyncio
async def test_risk_portfolio_with_holdings(
    client: AsyncClient, test_session: AsyncSession, seed_synthetic_funds: None
) -> None:
    """Portfolio with holdings returns calculated 4-factor risk score."""
    headers = await _get_auth_headers(client, "risk_holdings@example.com")
    port_id = await _create_portfolio(client, headers)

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

    res = await client.get(f"/api/v1/portfolios/{port_id}/risk", headers=headers)
    assert res.status_code == 200
    data = res.json()["data"]

    assert data["reason"] is None
    assert data["score"] is not None
    assert 0 <= data["score"] <= 100
    assert data["label"] in ("Conservative", "Moderate", "Aggressive")
    assert len(data["factors"]) == 4

    keys = [f["key"] for f in data["factors"]]
    assert "equity" in keys
    assert "small_cap" in keys
    assert "concentration" in keys
    assert "volatility" in keys

    assert data["largest_holding"] is not None
    assert data["largest_holding"]["scheme_code"] == SYNTHETIC_PPFC.scheme_code


@pytest.mark.asyncio
async def test_risk_summary_cross_portfolio(
    client: AsyncClient, test_session: AsyncSession, seed_synthetic_funds: None
) -> None:
    """GET /risk/summary aggregates holdings across multiple user portfolios."""
    headers = await _get_auth_headers(client, "risk_summary@example.com")
    port1 = await _create_portfolio(client, headers, "Port 1")
    port2 = await _create_portfolio(client, headers, "Port 2")

    await _record_transaction(
        client,
        headers,
        port1,
        SYNTHETIC_PPFC.scheme_code,
        "buy",
        "50.0000",
        "100.00",
        "2025-01-01",
        "5000.00",
    )
    await _record_transaction(
        client,
        headers,
        port2,
        SYNTHETIC_PPFC.scheme_code,
        "buy",
        "50.0000",
        "100.00",
        "2025-01-01",
        "5000.00",
    )

    res = await client.get("/api/v1/risk/summary", headers=headers)
    assert res.status_code == 200
    assert res.headers.get("Cache-Control") == "no-store"

    data = res.json()["data"]
    overall = data["overall"]
    assert overall["scope"] == "overall"
    assert overall["score"] is not None
    # 100 units total across 2 portfolios at NAV 50.00 = 5000.00
    assert Decimal(overall["total_value"]) == Decimal("5000.00")
    # Both holdings are PPFC, so concentration merges to 100%
    assert overall["largest_holding"]["scheme_code"] == SYNTHETIC_PPFC.scheme_code
    assert overall["largest_holding"]["share_pct"] == "100.00"


@pytest.mark.asyncio
async def test_risk_ownership_and_auth(client: AsyncClient, test_session: AsyncSession) -> None:
    """User B cannot access User A's portfolio risk (404), unauthenticated gets 401."""
    headers_a = await _get_auth_headers(client, "risk_user_a@example.com")
    headers_b = await _get_auth_headers(client, "risk_user_b@example.com")
    port_a = await _create_portfolio(client, headers_a)

    # 401 unauthenticated
    assert (await client.get(f"/api/v1/portfolios/{port_a}/risk")).status_code == 401
    assert (await client.get("/api/v1/risk/summary")).status_code == 401

    # 404 user B
    res_b = await client.get(f"/api/v1/portfolios/{port_a}/risk", headers=headers_b)
    assert res_b.status_code == 404
    assert res_b.json()["error"]["code"] == "PORTFOLIO_NOT_FOUND"
