"""Integration test for Alembic migration 0012 roundtrip (Phase 11 alerts tables)."""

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

PHASE11_TABLES = (
    "alert_rules",
    "alert_events",
    "notifications",
    "alert_channels",
    "notification_deliveries",
)


@pytest.mark.asyncio
async def test_migration_0012_roundtrip_constraints_and_cascade() -> None:
    """Verify migration 0012 downgrade -> upgrade cycle, CHECK/UNIQUE/partial indexes, and cascade."""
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
    port_id = str(uuid4())
    rule_id = str(uuid4())
    event_id = str(uuid4())
    notif_id = str(uuid4())
    channel_id = str(uuid4())
    delivery_id = str(uuid4())

    await run_query(
        "INSERT INTO users (id, email, password_hash, is_active, created_at, updated_at) "
        "VALUES (:uid, :email, 'dummy_hash', true, now(), now()) ON CONFLICT (id) DO NOTHING",
        {"uid": user_id, "email": f"{user_id}@example.com"},
    )
    await run_query(
        "INSERT INTO portfolios (id, user_id, name, created_at, updated_at) "
        "VALUES (:pid, :uid, 'Mig12 Port', now(), now())",
        {"pid": port_id, "uid": user_id},
    )
    await run_query(
        "INSERT INTO alert_rules (id, user_id, rule_type, portfolio_id, threshold_pct) "
        "VALUES (:rid, :uid, 'DRIFT_ABOVE', :pid, 5.00)",
        {"rid": rule_id, "uid": user_id, "pid": port_id},
    )
    await run_query(
        "INSERT INTO alert_events (id, rule_id, opened_at, last_notified_at, last_value) "
        "VALUES (:eid, :rid, now(), now(), 6.25)",
        {"eid": event_id, "rid": rule_id},
    )
    await run_query(
        "INSERT INTO notifications (id, user_id, event_id, title, body, severity) "
        "VALUES (:nid, :uid, :eid, 'Drift', 'High drift', 'warning')",
        {"nid": notif_id, "uid": user_id, "eid": event_id},
    )
    await run_query(
        "INSERT INTO alert_channels (id, user_id, kind, url) "
        "VALUES (:cid, :uid, 'webhook', 'https://hooks.example.com/a')",
        {"cid": channel_id, "uid": user_id},
    )
    await run_query(
        "INSERT INTO notification_deliveries (id, notification_id, channel_id, status) "
        "VALUES (:did, :nid, :cid, 'pending')",
        {"did": delivery_id, "nid": notif_id, "cid": channel_id},
    )

    # Partial unique index: second open event (resolved_at IS NULL) for same rule fails
    with pytest.raises(IntegrityError):
        await run_query(
            "INSERT INTO alert_events (id, rule_id, opened_at, last_notified_at) "
            "VALUES (:eid, :rid, now(), now())",
            {"eid": str(uuid4()), "rid": rule_id},
        )

    # UNIQUE NULLS NOT DISTINCT prevents duplicate SIP_DELAYED rule on same portfolio (goal_id IS NULL)
    await run_query(
        "INSERT INTO alert_rules (id, user_id, rule_type, portfolio_id) "
        "VALUES (:rid, :uid, 'SIP_DELAYED', :pid)",
        {"rid": str(uuid4()), "uid": user_id, "pid": port_id},
    )
    with pytest.raises(IntegrityError):
        await run_query(
            "INSERT INTO alert_rules (id, user_id, rule_type, portfolio_id) "
            "VALUES (:rid, :uid, 'SIP_DELAYED', :pid)",
            {"rid": str(uuid4()), "uid": user_id, "pid": port_id},
        )

    # Downgrade to 0011 drops all 5 Phase 11 tables cleanly
    await asyncio.to_thread(command.downgrade, alembic_cfg, "0011")
    tbls = await run_query(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY(:names)",
        {"names": list(PHASE11_TABLES)},
    )
    assert tbls == []

    # Upgrade back to head restores all 5 tables
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
    tbls_after = await run_query(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY(:names)",
        {"names": list(PHASE11_TABLES)},
    )
    assert tbls_after is not None and len(tbls_after) == 5

    # CHECK constraint prevents invalid threshold_pct and missing portfolio on DRIFT_ABOVE
    with pytest.raises(IntegrityError):
        await run_query(
            "INSERT INTO alert_rules (id, user_id, rule_type, portfolio_id, threshold_pct) "
            "VALUES (:rid, :uid, 'DRIFT_ABOVE', :pid, 0.50)",
            {"rid": str(uuid4()), "uid": user_id, "pid": port_id},
        )
    with pytest.raises(IntegrityError):
        await run_query(
            "INSERT INTO alert_rules (id, user_id, rule_type) VALUES (:rid, :uid, 'DRIFT_ABOVE')",
            {"rid": str(uuid4()), "uid": user_id},
        )

    # Partial unique index allows at most one email channel per user
    await run_query(
        "INSERT INTO alert_channels (id, user_id, kind) VALUES (:cid, :uid, 'email')",
        {"cid": str(uuid4()), "uid": user_id},
    )
    with pytest.raises(IntegrityError):
        await run_query(
            "INSERT INTO alert_channels (id, user_id, kind) VALUES (:cid, :uid, 'email')",
            {"cid": str(uuid4()), "uid": user_id},
        )

    # Re-insert full chain and test user CASCADE delete
    rid2 = str(uuid4())
    eid2 = str(uuid4())
    nid2 = str(uuid4())
    cid2 = str(uuid4())
    did2 = str(uuid4())
    await run_query(
        "INSERT INTO alert_rules (id, user_id, rule_type, portfolio_id, threshold_pct) "
        "VALUES (:rid, :uid, 'DRIFT_ABOVE', :pid, 5.00)",
        {"rid": rid2, "uid": user_id, "pid": port_id},
    )
    await run_query(
        "INSERT INTO alert_events (id, rule_id, opened_at, last_notified_at) "
        "VALUES (:eid, :rid, now(), now())",
        {"eid": eid2, "rid": rid2},
    )
    await run_query(
        "INSERT INTO notifications (id, user_id, event_id, title, body, severity) "
        "VALUES (:nid, :uid, :eid, 'Drift', 'Body', 'warning')",
        {"nid": nid2, "uid": user_id, "eid": eid2},
    )
    await run_query(
        "INSERT INTO alert_channels (id, user_id, kind, url) "
        "VALUES (:cid, :uid, 'webhook', 'https://hooks.example.com/w')",
        {"cid": cid2, "uid": user_id},
    )
    await run_query(
        "INSERT INTO notification_deliveries (id, notification_id, channel_id, status) "
        "VALUES (:did, :nid, :cid, 'pending')",
        {"did": did2, "nid": nid2, "cid": cid2},
    )

    await run_query("DELETE FROM users WHERE id = :uid", {"uid": user_id})

    for table, col, val in (
        ("alert_rules", "user_id", user_id),
        ("notifications", "user_id", user_id),
        ("alert_channels", "user_id", user_id),
        ("alert_events", "id", eid2),
        ("notification_deliveries", "id", did2),
    ):
        left = await run_query(f"SELECT count(*) FROM {table} WHERE {col} = :val", {"val": val})
        assert left is not None and left[0][0] == 0
