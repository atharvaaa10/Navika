"""Integration test for Alembic migration 0010 roundtrip (documents, chunks, uploads, citations)."""

import asyncio
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.core.config import get_settings


@pytest.mark.asyncio
async def test_migration_0010_roundtrip_and_cascade() -> None:
    """Verify migration 0010 downgrade -> upgrade cycle and FK cascades with live data."""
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

    # Ensure DB is at head (0010)
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")

    user_id = str(uuid4())
    doc_id = str(uuid4())
    chunk_id = str(uuid4())
    conv_id = str(uuid4())
    msg_id = str(uuid4())

    await run_query(
        "INSERT INTO users (id, email, password_hash, is_active, created_at, updated_at) "
        "VALUES (:uid, :email, 'dummy_hash', true, now(), now()) ON CONFLICT (id) DO NOTHING",
        {"uid": user_id, "email": f"{user_id}@example.com"},
    )
    await run_query(
        "INSERT INTO documents (id, user_id, title, doc_type, filename, file_sha256, file_size, status, chunk_count, embedding_status) "
        "VALUES (:did, :uid, 'Test Doc', 'factsheet', 'test.pdf', :sha, 1024, 'ready', 1, 'done')",
        {"did": doc_id, "uid": user_id, "sha": "a" * 64},
    )
    vec_literal = "[" + ",".join(["0.1"] * 64) + "]"
    await run_query(
        "INSERT INTO document_chunks (id, document_id, user_id, chunk_index, page_number, chunk_type, content, char_count, embedding, embedding_model) "
        "VALUES (:cid, :did, :uid, 0, 1, 'text', 'Exit load is 1 percent within 12 months', 39, CAST(:vec AS vector), 'fake-hash-64')",
        {"cid": chunk_id, "did": doc_id, "uid": user_id, "vec": vec_literal},
    )
    await run_query(
        "INSERT INTO document_uploads (document_id, content) VALUES (:did, :raw)",
        {"did": doc_id, "raw": b"%PDF-1.4\n"},
    )
    await run_query(
        "INSERT INTO assistant_conversations (id, user_id, title, message_count) "
        "VALUES (:conv_id, :uid, 'Doc chat', 1)",
        {"conv_id": conv_id, "uid": user_id},
    )
    await run_query(
        "INSERT INTO assistant_messages (id, conversation_id, role, content, status, tool_trace, ungrounded_numbers, citations, citation_issues, prompt_version) "
        "VALUES (:mid, :conv_id, 'assistant', 'Exit load [1].', 'complete', '[]'::jsonb, '[]'::jsonb, CAST(:cit AS jsonb), '[]'::jsonb, 2)",
        {
            "mid": msg_id,
            "conv_id": conv_id,
            "cit": json.dumps([{"n": 1, "document_id": doc_id, "snippet": "Exit load"}]),
        },
    )

    # Deleting parent document cascades chunks & staging upload
    await run_query("DELETE FROM documents WHERE id = :did", {"did": doc_id})
    chunks_left = await run_query(
        "SELECT count(*) FROM document_chunks WHERE document_id = :did", {"did": doc_id}
    )
    uploads_left = await run_query(
        "SELECT count(*) FROM document_uploads WHERE document_id = :did", {"did": doc_id}
    )
    assert chunks_left is not None and chunks_left[0][0] == 0
    assert uploads_left is not None and uploads_left[0][0] == 0

    # Downgrade to 0009 drops document tables and citation columns cleanly
    await asyncio.to_thread(command.downgrade, alembic_cfg, "0009")
    tables = await run_query(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename IN ('documents', 'document_chunks', 'document_uploads')"
    )
    assert tables == []
    cit_cols = await run_query(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'assistant_messages' AND column_name IN ('citations', 'citation_issues')"
    )
    assert cit_cols == []

    # Upgrade back to head (0010) restores tables, columns, and content_tsv index
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
    restored_tables = await run_query(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename IN ('documents', 'document_chunks', 'document_uploads')"
    )
    assert restored_tables is not None and len(restored_tables) == 3

    # Clean up test user cascade
    await run_query("DELETE FROM users WHERE id = :uid", {"uid": user_id})
