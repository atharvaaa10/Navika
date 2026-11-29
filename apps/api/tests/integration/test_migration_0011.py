"""Integration test for Alembic migration 0011 roundtrip (fund_cost_inputs)."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.core.config import get_settings


@pytest.mark.asyncio
async def test_migration_0011_roundtrip_constraints_and_cascade() -> None:
    """Verify migration 0011 downgrade -> upgrade cycle, CHECK/UNIQUE constraints, and cascade."""
    settings = get_settings()
    test_db_url = settings.TEST_DATABASE_URL
    root_dir = Path(__file__).resolve().parent.parent.parent
    alembic_cfg = Config(str(root_dir / "alembic.ini"))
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

    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")

    user_id = str(uuid4())
    fund_id = str(uuid4())
    cost_id = str(uuid4())

    await run_query(
        "INSERT INTO users (id, email, password_hash, is_active, created_at, updated_at) "
        "VALUES (:uid, :email, 'dummy_hash', true, now(), now()) ON CONFLICT (id) DO NOTHING",
        {"uid": user_id, "email": f"{user_id}@example.com"},
    )
    await run_query(
        "INSERT INTO funds (id, scheme_code, name, name_normalized, amc, category_raw, asset_class, classification_source, plan_type, option_type, is_active, is_tracked, first_seen_at, last_seen_at) "
        "VALUES (:fid, 999901, 'Migration Test Fund', 'migration test fund', 'Test AMC', 'Equity', 'equity', 'synthetic', 'direct', 'growth', true, false, now(), now()) "
        "ON CONFLICT (scheme_code) DO NOTHING",
        {"fid": fund_id},
    )
    rows = await run_query("SELECT id FROM funds WHERE scheme_code = 999901")
    assert rows
    actual_fund_id = str(rows[0][0])

    # Valid insert
    await run_query(
        "INSERT INTO fund_cost_inputs (id, user_id, fund_id, expense_ratio_pct) "
        "VALUES (:cid, :uid, :fid, 0.75)",
        {"cid": cost_id, "uid": user_id, "fid": actual_fund_id},
    )

    # CHECK constraint prevents > 5.00
    with pytest.raises(IntegrityError):
        await run_query(
            "INSERT INTO fund_cost_inputs (id, user_id, fund_id, expense_ratio_pct) "
            "VALUES (:cid, :uid, :fid, 5.50)",
            {"cid": str(uuid4()), "uid": user_id, "fid": actual_fund_id},
        )

    # Downgrade to 0010 removes table cleanly
    await asyncio.to_thread(command.downgrade, alembic_cfg, "0010")
    tbl = await run_query(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename = 'fund_cost_inputs'"
    )
    assert tbl == []

    # Re-upgrade to head (0011) restores table
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
    tbl_after = await run_query(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename = 'fund_cost_inputs'"
    )
    assert tbl_after is not None and len(tbl_after) == 1

    # Cascade delete when user deleted
    await run_query(
        "INSERT INTO fund_cost_inputs (id, user_id, fund_id, expense_ratio_pct) "
        "VALUES (:cid, :uid, :fid, 1.25)",
        {"cid": str(uuid4()), "uid": user_id, "fid": actual_fund_id},
    )
    await run_query("DELETE FROM users WHERE id = :uid", {"uid": user_id})
    left = await run_query(
        "SELECT count(*) FROM fund_cost_inputs WHERE user_id = :uid", {"uid": user_id}
    )
    assert left is not None and left[0][0] == 0
    await run_query("DELETE FROM funds WHERE id = :fid", {"fid": actual_fund_id})
