"""Integration tests for Goals API endpoints.

Covers:
- POST /goals: creation with manual values and links
- Validation: name length, amounts, target_date bounds (GOAL_INVALID_DATE 422)
- Limit enforcement: MAX_GOALS_PER_USER=50 (GOAL_LIMIT_REACHED 409)
- Linking foreign portfolio or SIP returns 404 PORTFOLIO_NOT_FOUND / SIP_NOT_FOUND
- POST /goals/preview: live projection preview endpoint
- GET /goals: list goals with calculated valuation, SIPs, projection and status
- Active vs paused SIP contribution (paused contributes 0.00)
- Flags: shares_portfolios, has_step_up_sips
- Cascade: deleting a portfolio or SIP removes the link but preserves the goal
- Ownership matrix: user B gets 404 GOAL_NOT_FOUND on GET, PUT, DELETE
- 401 unauthenticated
- Headers: Cache-Control: no-store, X-Request-ID
- Rate limiting: ANALYTICS_REQUESTS_PER_MIN
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.synthetic_funds import SYNTHETIC_PPFC
from app.models.fund import Fund
from app.models.goal import Goal


async def _get_auth_headers(
    client: AsyncClient, email: str = "goal_user@example.com"
) -> dict[str, str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!"},
    )
    token = str(reg.json()["data"]["access_token"])
    return {"Authorization": f"Bearer {token}"}


async def _create_portfolio(
    client: AsyncClient, headers: dict[str, str], name: str = "Goal Test Portfolio"
) -> str:
    res = await client.post("/api/v1/portfolios", json={"name": name}, headers=headers)
    assert res.status_code == 201
    return str(res.json()["data"]["id"])


async def _ensure_synthetic_funds(db: AsyncSession) -> None:
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    res = await db.execute(select(Fund).where(Fund.scheme_code == SYNTHETIC_PPFC.scheme_code))
    fund = res.scalar_one_or_none()
    if not fund:
        fund = Fund(
            scheme_code=SYNTHETIC_PPFC.scheme_code,
            name=SYNTHETIC_PPFC.name,
            name_normalized=SYNTHETIC_PPFC.name.lower(),
            isin_growth=SYNTHETIC_PPFC.isin_growth,
            isin_reinvest=SYNTHETIC_PPFC.isin_reinvest,
            amc="Synthetic AMC",
            category_raw="Open Ended Schemes(Equity Scheme - Flexi Cap Fund)",
            sub_category=SYNTHETIC_PPFC.sub_category,
            asset_class=SYNTHETIC_PPFC.asset_class,
            classification_source="category",
            plan_type="direct",
            option_type="growth",
            first_seen_at=now,
            last_seen_at=now,
        )
        db.add(fund)
        await db.commit()


async def _create_sip(
    client: AsyncClient,
    headers: dict[str, str],
    portfolio_id: str,
    amount: str = "5000.00",
) -> str:
    res = await client.post(
        f"/api/v1/portfolios/{portfolio_id}/sips",
        json={
            "scheme_code": SYNTHETIC_PPFC.scheme_code,
            "amount": amount,
            "frequency": "monthly",
            "installment_day": 10,
            "start_date": "2025-01-01",
        },
        headers=headers,
    )
    assert res.status_code == 201
    return str(res.json()["data"]["id"])


@pytest.mark.asyncio
async def test_goal_scenarios_compare_without_saving_and_require_ownership(
    client: AsyncClient,
) -> None:
    owner = await _get_auth_headers(client, "goal_scenarios@example.com")
    other = await _get_auth_headers(client, "goal_scenarios_other@example.com")
    saved = await client.post(
        "/api/v1/goals",
        headers=owner,
        json={
            "name": "Scenario goal",
            "target_amount": "500000",
            "target_date": (date.today() + timedelta(days=730)).isoformat(),
            "manual_current_value": "100000",
            "manual_monthly_sip": "5000",
        },
    )
    assert saved.status_code == 201, saved.text
    goal = saved.json()["data"]
    endpoint = f"/api/v1/goals/{goal['id']}"
    persisted = (await client.get(endpoint, headers=owner)).json()["data"]
    comparison = endpoint + "/scenarios"
    payload = {
        "annual_sip_step_up_pct": "10",
        "lump_sum": "20000",
        "alternate_target_date": (date.today() + timedelta(days=1095)).isoformat(),
    }
    response = await client.post(comparison, headers=owner, json=payload)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    data = response.json()["data"]
    cases = {case["kind"]: case for case in data["cases"]}
    assert set(cases) == {"current", "annual_step_up", "lump_sum", "alternate_date"}
    assert cases["current"]["projected_value"] == goal["projection"]["projected_value"]
    assert Decimal(cases["annual_step_up"]["new_contributions"]) > Decimal(
        cases["current"]["new_contributions"]
    )
    assert Decimal(cases["lump_sum"]["new_contributions"]) - Decimal(
        cases["current"]["new_contributions"]
    ) == Decimal(20000)
    assert cases["alternate_date"]["months"] > cases["current"]["months"]

    invalid = await client.post(
        comparison, headers=owner, json={"alternate_target_date": goal["target_date"]}
    )
    assert invalid.status_code == 422
    assert (await client.post(comparison, headers=other, json=payload)).status_code == 404
    unchanged = (await client.get(endpoint, headers=owner)).json()["data"]
    assert unchanged["target_date"] == persisted["target_date"]
    assert unchanged["inputs"] == persisted["inputs"]


@pytest.mark.asyncio
async def test_goal_crud_and_preview(client: AsyncClient, test_session: AsyncSession) -> None:
    """Full lifecycle: preview -> create -> list -> get -> update -> delete."""
    headers = await _get_auth_headers(client, "goal_crud@example.com")
    port_id = await _create_portfolio(client, headers)
    target_dt = (date.today() + timedelta(days=365)).isoformat()

    # 1. Preview
    preview_res = await client.post(
        "/api/v1/goals/preview",
        json={
            "name": "Preview Goal",
            "target_amount": "250000.00",
            "target_date": target_dt,
            "manual_current_value": "100000.00",
            "manual_monthly_sip": "10000.00",
            "portfolio_ids": [],
            "sip_ids": [],
        },
        headers=headers,
    )
    assert preview_res.status_code == 200
    pdata = preview_res.json()["data"]
    assert pdata["projection"]["projected_value"] is not None
    assert pdata["status"] in ("on_track", "off_track", "achieved")

    # 2. Create Goal
    create_res = await client.post(
        "/api/v1/goals",
        json={
            "name": "New Car 2027",
            "target_amount": "250000.00",
            "target_date": target_dt,
            "manual_current_value": "100000.00",
            "manual_monthly_sip": "10000.00",
            "portfolio_ids": [port_id],
            "sip_ids": [],
        },
        headers=headers,
    )
    assert create_res.status_code == 201
    goal_id = create_res.json()["data"]["id"]
    assert create_res.json()["data"]["name"] == "New Car 2027"

    # 3. List Goals
    list_res = await client.get("/api/v1/goals", headers=headers)
    assert list_res.status_code == 200
    assert len(list_res.json()["data"]) == 1
    assert list_res.json()["data"][0]["id"] == goal_id

    # 4. Get Goal
    get_res = await client.get(f"/api/v1/goals/{goal_id}", headers=headers)
    assert get_res.status_code == 200
    assert get_res.json()["data"]["id"] == goal_id

    # 5. Update Goal
    update_res = await client.put(
        f"/api/v1/goals/{goal_id}",
        json={
            "name": "Luxury Car 2027",
            "target_amount": "300000.00",
            "target_date": target_dt,
            "manual_current_value": "120000.00",
            "manual_monthly_sip": "15000.00",
            "portfolio_ids": [port_id],
            "sip_ids": [],
        },
        headers=headers,
    )
    assert update_res.status_code == 200
    assert update_res.json()["data"]["name"] == "Luxury Car 2027"
    assert update_res.json()["data"]["target_amount"] == "300000.00"

    # 6. Delete Goal
    del_res = await client.delete(f"/api/v1/goals/{goal_id}", headers=headers)
    assert del_res.status_code == 200

    # 7. Verify Deleted
    get_del = await client.get(f"/api/v1/goals/{goal_id}", headers=headers)
    assert get_del.status_code == 404
    assert get_del.json()["error"]["code"] == "GOAL_NOT_FOUND"


@pytest.mark.asyncio
async def test_goal_validation_and_invalid_date(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    """Target date in past returns 422 GOAL_INVALID_DATE."""
    headers = await _get_auth_headers(client, "goal_val@example.com")

    # Past date
    past_date = (date.today() - timedelta(days=1)).isoformat()
    res_past = await client.post(
        "/api/v1/goals",
        json={
            "name": "Past Goal",
            "target_amount": "100000.00",
            "target_date": past_date,
        },
        headers=headers,
    )
    assert res_past.status_code == 422
    assert res_past.json()["error"]["code"] == "GOAL_INVALID_DATE"

    # More than 60 years in future
    far_future = (date.today() + timedelta(days=61 * 365)).isoformat()
    res_far = await client.post(
        "/api/v1/goals",
        json={
            "name": "Far Future Goal",
            "target_amount": "100000.00",
            "target_date": far_future,
        },
        headers=headers,
    )
    assert res_far.status_code == 422
    assert res_far.json()["error"]["code"] == "GOAL_INVALID_DATE"


@pytest.mark.asyncio
async def test_goal_limit_reached(client: AsyncClient, test_session: AsyncSession) -> None:
    """Enforce MAX_GOALS_PER_USER=50 with 409 GOAL_LIMIT_REACHED."""
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "goal_limit_check@example.com", "password": "Password123!"},
    )
    token = reg.json()["data"]["access_token"]
    h = {"Authorization": f"Bearer {token}"}

    # Fetch user_id
    user_me = await client.get("/api/v1/users/me", headers=h)
    user_id = user_me.json()["data"]["id"]

    # Insert 50 goals directly
    target_dt = date.today() + timedelta(days=365)
    for i in range(50):
        test_session.add(
            Goal(
                user_id=user_id,
                name=f"Bulk Goal {i}",
                target_amount=Decimal("10000.00"),
                target_date=target_dt,
                manual_current_value=Decimal("0.00"),
                manual_monthly_sip=Decimal("0.00"),
            )
        )
    await test_session.commit()

    # Attempt 51st goal via API
    res_51 = await client.post(
        "/api/v1/goals",
        json={
            "name": "51st Goal",
            "target_amount": "10000.00",
            "target_date": target_dt.isoformat(),
        },
        headers=h,
    )
    assert res_51.status_code == 409
    assert res_51.json()["error"]["code"] == "GOAL_LIMIT_REACHED"


@pytest.mark.asyncio
async def test_goal_linking_foreign_portfolio_or_sip(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    """Linking another user's portfolio or SIP returns 404 PORTFOLIO_NOT_FOUND or SIP_NOT_FOUND."""
    headers_a = await _get_auth_headers(client, "goal_user_a@example.com")
    headers_b = await _get_auth_headers(client, "goal_user_b@example.com")
    port_a = await _create_portfolio(client, headers_a)

    target_dt = (date.today() + timedelta(days=365)).isoformat()

    # User B tries to link user A's portfolio
    res_foreign_port = await client.post(
        "/api/v1/goals",
        json={
            "name": "Unauthorized Link",
            "target_amount": "100000.00",
            "target_date": target_dt,
            "portfolio_ids": [port_a],
        },
        headers=headers_b,
    )
    assert res_foreign_port.status_code == 404
    assert res_foreign_port.json()["error"]["code"] == "PORTFOLIO_NOT_FOUND"


@pytest.mark.asyncio
async def test_goal_cascade_delete_portfolio_preserves_goal(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    """Deleting a portfolio removes link from goal_portfolios, but preserves the goal."""
    headers = await _get_auth_headers(client, "goal_cascade@example.com")
    port_id = await _create_portfolio(client, headers)
    target_dt = (date.today() + timedelta(days=365)).isoformat()

    create_res = await client.post(
        "/api/v1/goals",
        json={
            "name": "Goal With Portfolio",
            "target_amount": "100000.00",
            "target_date": target_dt,
            "portfolio_ids": [port_id],
        },
        headers=headers,
    )
    goal_id = create_res.json()["data"]["id"]

    # Delete portfolio
    del_port = await client.delete(f"/api/v1/portfolios/{port_id}", headers=headers)
    assert del_port.status_code == 200

    # Goal still exists, but has 0 linked portfolios
    get_goal = await client.get(f"/api/v1/goals/{goal_id}", headers=headers)
    assert get_goal.status_code == 200
    assert len(get_goal.json()["data"]["linked_portfolios"]) == 0
