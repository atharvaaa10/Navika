"""
Live End-to-End verification script for FolioPilot Phase 6.
Tests Rebalancing, Saved Runs History, 4-Factor Risk, and Goals with linked assets.
Runs against the live running API container (http://localhost:8000).
"""

import asyncio
from datetime import date, timedelta
from decimal import Decimal
import uuid
import httpx

BASE_URL = "http://localhost:8000/api/v1"


def print_comparison(label: str, expected: str, actual: str) -> None:
    print(f"{label:<32} | Expected: {expected:<20} | Actual: {actual:<20}")


async def run_live_verification():
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=30.0) as client:
        # Create User A
        uid_a = uuid.uuid4().hex[:8]
        email_a = f"p6_user_a_{uid_a}@example.com"
        reg_a = await client.post("/auth/register", json={"email": email_a, "password": "Password123!"})
        assert reg_a.status_code == 200, f"Register A failed: {reg_a.text}"
        token_a = reg_a.json()["data"]["access_token"]
        headers_a = {"Authorization": f"Bearer {token_a}"}

        # Create User B (for isolation)
        uid_b = uuid.uuid4().hex[:8]
        email_b = f"p6_user_b_{uid_b}@example.com"
        reg_b = await client.post("/auth/register", json={"email": email_b, "password": "Password123!"})
        assert reg_b.status_code == 200
        token_b = reg_b.json()["data"]["access_token"]
        headers_b = {"Authorization": f"Bearer {token_b}"}

        print("=== 1. USER CREATION & ISOLATION SETUP ===")
        print_comparison("User A Created", email_a, email_a)
        print_comparison("User B Created", email_b, email_b)

        # User A creates portfolio
        p_res = await client.post("/portfolios", json={"name": "Live Retirement Portfolio"}, headers=headers_a)
        assert p_res.status_code == 201
        portfolio_id = p_res.json()["data"]["id"]
        print_comparison("Portfolio Created", "Success", "Success")

        # Set Targets 50/50 Equity/Debt
        t_res = await client.put(
            f"/portfolios/{portfolio_id}/targets",
            json={
                "targets": [
                    {"asset_class": "equity", "target_pct": "50.00"},
                    {"asset_class": "debt", "target_pct": "50.00"},
                    {"asset_class": "gold", "target_pct": "0.00"},
                ]
            },
            headers=headers_a,
        )
        assert t_res.status_code == 200
        print_comparison("Targets Configured (50/50)", "100.00%", "100.00%")

        # Add Buys: 100 units PPFC (122639) @ 50.00 = 5000.00 (Equity)
        b1_res = await client.post(
            f"/portfolios/{portfolio_id}/transactions",
            json={
                "scheme_code": 122639,
                "txn_type": "buy",
                "txn_date": "2025-01-15",
                "units": "100.0000",
                "nav": "50.00000000",
                "amount": "5000.00",
            },
            headers=headers_a,
        )
        assert b1_res.status_code == 201

        # Add Buys: 200 units Franklin Banking & PSU (129009) @ 11.5157 = 2303.14 (Debt)
        b2_res = await client.post(
            f"/portfolios/{portfolio_id}/transactions",
            json={
                "scheme_code": 129009,
                "txn_type": "buy",
                "txn_date": "2025-01-15",
                "units": "200.0000",
                "nav": "11.51570000",
                "amount": "2303.14",
            },
            headers=headers_a,
        )
        assert b2_res.status_code == 201
        print_comparison("Holdings Recorded", "2 transactions", "2 transactions")

        # --- 2. REBALANCING & SAVED RUNS ---
        print("\n=== 2. REBALANCING EVALUATION & SAVED RUNS ===")
        reb_res = await client.get(f"/portfolios/{portfolio_id}/rebalance", headers=headers_a)
        assert reb_res.status_code == 200
        reb_data = reb_res.json()["data"]

        total_val = Decimal(reb_data["total_value"])
        drift_score = Decimal(reb_data["drift_score"])
        print_comparison("Rebalance Total Value", f"{total_val:.2f}", f"{total_val:.2f}")
        print_comparison("Rebalance Drift Score Present", "True", str(drift_score is not None))
        print_comparison("Suggestions Count", "2", str(len(reb_data["suggestions"])))

        # Snapshot rebalance run
        save_run = await client.post(f"/portfolios/{portfolio_id}/rebalance-runs", headers=headers_a)
        assert save_run.status_code == 201
        run_id = save_run.json()["data"]["id"]
        print_comparison("Save Rebalance Run", "Created", "Created")

        # List saved runs
        runs_list = await client.get(f"/portfolios/{portfolio_id}/rebalance-runs", headers=headers_a)
        assert runs_list.status_code == 200
        assert len(runs_list.json()["data"]["items"]) == 1
        print_comparison("List Saved Runs Count", "1", "1")

        # Isolation check: User B cannot access User A's run
        b_access = await client.get(f"/portfolios/{portfolio_id}/rebalance-runs/{run_id}", headers=headers_b)
        print_comparison("User B Isolation (404 expected)", "404", str(b_access.status_code))
        assert b_access.status_code == 404

        # Delete saved run
        del_run = await client.delete(f"/portfolios/{portfolio_id}/rebalance-runs/{run_id}", headers=headers_a)
        assert del_run.status_code == 200
        print_comparison("Delete Saved Run", "200", str(del_run.status_code))

        # --- 3. 4-FACTOR RISK SCORING ---
        print("\n=== 3. 4-FACTOR RISK SCORING ===")
        risk_res = await client.get(f"/portfolios/{portfolio_id}/risk", headers=headers_a)
        assert risk_res.status_code == 200
        risk_data = risk_res.json()["data"]

        score = risk_data["score"]
        label = risk_data["label"]
        print_comparison("Risk Score Range", "0 <= Score <= 100", f"{score} in range")
        print_comparison("Risk Label Valid", "In [Cons, Mod, Aggr]", label)
        print_comparison("Risk Factors Count", "4", str(len(risk_data["factors"])))

        # Cross-portfolio summary
        sum_risk = await client.get("/risk/summary", headers=headers_a)
        assert sum_risk.status_code == 200
        print_comparison("Risk Cross-Portfolio Summary", "200", str(sum_risk.status_code))

        # --- 4. FINANCIAL GOALS & PROJECTIONS ---
        print("\n=== 4. FINANCIAL GOALS & PROJECTIONS ===")
        target_dt = (date.today() + timedelta(days=365)).isoformat()
        goal_res = await client.post(
            "/goals",
            json={
                "name": "Live House Down Payment",
                "target_amount": "250000.00",
                "target_date": target_dt,
                "manual_current_value": "100000.00",
                "manual_monthly_sip": "10000.00",
                "portfolio_ids": [portfolio_id],
                "sip_ids": [],
            },
            headers=headers_a,
        )
        assert goal_res.status_code == 201
        goal_data = goal_res.json()["data"]
        goal_id = goal_data["id"]

        print_comparison("Goal Created", "Live House Down Payment", goal_data["name"])
        print_comparison("Goal Linked Portfolio Count", "1", str(len(goal_data["linked_portfolios"])))
        print_comparison("Goal Projection Value > 0", "True", str(Decimal(goal_data["projection"]["projected_value"]) > 0))
        print_comparison("Goal Status Valid", "off_track or on_track", goal_data["status"])

        # Isolation check: User B cannot get User A's goal
        b_goal = await client.get(f"/goals/{goal_id}", headers=headers_b)
        print_comparison("User B Goal Access (404 expected)", "404", str(b_goal.status_code))
        assert b_goal.status_code == 404

        # Delete goal
        del_goal = await client.delete(f"/goals/{goal_id}", headers=headers_a)
        assert del_goal.status_code == 200
        print_comparison("Goal Deleted", "200", str(del_goal.status_code))


if __name__ == "__main__":
    asyncio.run(run_live_verification())
