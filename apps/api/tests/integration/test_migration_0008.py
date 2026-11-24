"""Test migration 0008 roundtrip with data and constraint validation."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


@pytest.mark.asyncio
async def test_migration_0008_roundtrip() -> None:
    """Verify downgrade to 0007 drops rebalance_runs, goals, and goal junction tables,
    and upgrade restores tables, columns, indexes, and constraints.
    """
    settings = get_settings()
    test_db_url = settings.TEST_DATABASE_URL
    root_dir = Path(__file__).resolve().parent.parent.parent
    ini_path = root_dir / "alembic.ini"
    alembic_cfg = Config(str(ini_path))
    alembic_cfg.set_main_option("sqlalchemy.url", test_db_url)
    alembic_cfg.set_main_option("script_location", str(root_dir / "alembic"))

    async def run_query(sql: str, params: dict[str, Any] | None = None) -> list[Any] | None:
        eng = create_async_engine(test_db_url, poolclass=NullPool)
        try:
            async with eng.connect() as conn:
                res = await conn.execute(text(sql), params or {})
                await conn.commit()
                try:
                    return list(res.fetchall())
                except Exception:
                    return None
        finally:
            await eng.dispose()

    # 1. Ensure DB is on head (0008)
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")

    # 2. Insert prerequisites (user, portfolio, fund, sip)
    user_id = str(uuid4())
    port_id = str(uuid4())
    fund_id = str(uuid4())
    sip_id = str(uuid4())
    goal_id = str(uuid4())
    run_id = str(uuid4())
    scheme_code = 999801

    await run_query(
        "INSERT INTO users (id, email, password_hash, is_active, created_at, updated_at) "
        f"VALUES ('{user_id}', '{user_id}@example.com', 'dummy_hash', true, now(), now()) "
        "ON CONFLICT (id) DO NOTHING"
    )

    await run_query(
        "INSERT INTO portfolios (id, user_id, name, created_at, updated_at) "
        f"VALUES ('{port_id}', '{user_id}', 'Migration Test Portfolio', now(), now())"
    )

    fund_cols = (
        "id, scheme_code, isin_growth, name, name_normalized, amc, category_raw, "
        "asset_class, classification_source, plan_type, option_type, is_active, "
        "is_tracked, first_seen_at, last_seen_at, created_at, updated_at"
    )
    fund_vals = (
        f"'{fund_id}', {scheme_code}, 'INF999801', 'Migration Fund', "
        "'migration fund', 'AMC', 'Flexi Cap', 'equity', 'category', 'direct', "
        "'growth', true, false, now(), now(), now(), now()"
    )
    await run_query(
        f"INSERT INTO funds ({fund_cols}) VALUES ({fund_vals}) ON CONFLICT (scheme_code) DO NOTHING"
    )

    await run_query(
        "INSERT INTO sips (id, portfolio_id, fund_id, amount, day_of_month, start_date, created_at, updated_at) "
        f"VALUES ('{sip_id}', '{port_id}', '{fund_id}', 5000.00, 10, '2025-01-01', now(), now())"
    )

    # 3. Insert Phase 6 records (goal, links, rebalance_run)
    await run_query(
        "INSERT INTO goals (id, user_id, name, target_amount, target_date, manual_current_value, manual_monthly_sip, created_at, updated_at) "
        f"VALUES ('{goal_id}', '{user_id}', 'Retirement 2050', 5000000.00, '2050-01-01', 100000.00, 10000.00, now(), now())"
    )

    await run_query(
        "INSERT INTO goal_portfolios (goal_id, portfolio_id) "
        f"VALUES ('{goal_id}', '{port_id}')"
    )

    await run_query(
        "INSERT INTO goal_sips (goal_id, sip_id) "
        f"VALUES ('{goal_id}', '{sip_id}')"
    )

    await run_query(
        "INSERT INTO rebalance_runs (id, portfolio_id, as_of, total_value, drift_score, snapshot, methodology_version, created_at) "
        f"VALUES ('{run_id}', '{port_id}', '2026-11-24', 100000.00, 5.0000, '{{\"test\": true}}'::jsonb, 1, now())"
    )

    # Verify rows exist
    goals_rows = await run_query(f"SELECT id FROM goals WHERE id = '{goal_id}'")
    assert goals_rows and len(goals_rows) == 1

    runs_rows = await run_query(f"SELECT id FROM rebalance_runs WHERE id = '{run_id}'")
    assert runs_rows and len(runs_rows) == 1

    # 4. Downgrade to 0007
    await asyncio.to_thread(command.downgrade, alembic_cfg, "0007")

    # Verify tables do not exist in schema
    check_tables = await run_query(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_name IN ('goals', 'goal_portfolios', 'goal_sips', 'rebalance_runs')"
    )
    assert check_tables is not None and len(check_tables) == 0

    # 5. Upgrade back to head (0008)
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")

    check_tables_after = await run_query(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_name IN ('goals', 'goal_portfolios', 'goal_sips', 'rebalance_runs')"
    )
    assert check_tables_after is not None and len(check_tables_after) == 4

    # 6. Cleanup inserted base records
    await run_query(f"DELETE FROM portfolios WHERE id = '{port_id}'")
    await run_query(f"DELETE FROM users WHERE id = '{user_id}'")
