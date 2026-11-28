"""Integration tests for background ingest/embed tasks, idempotency, purge, and reembed."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from celery.schedules import crontab
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingError, EmbeddingResult, FakeEmbedder
from app.api.v1.documents import get_task_dispatcher
from app.core.constants import (
    DOCUMENT_PURGE_BEAT_HOUR_UTC,
    DOCUMENT_PURGE_BEAT_MINUTE_UTC,
)
from app.core.errors import EmbeddingModelChangedError
from app.models.document import Document, DocumentChunk, DocumentUpload
from app.repositories.documents import DocumentRepository
from app.services.ingest_service import IngestService
from app.services.retrieval import RetrievalService
from app.workers.beat_schedule import CELERY_BEAT_SCHEDULE

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "docs"


class _NoopDispatcher:
    def dispatch_process(self, document_id: str) -> None:
        pass

    def dispatch_embed(self, document_id: str) -> None:
        pass


class _FailingEmbedder:
    @property
    def model_name(self) -> str:
        return "broken-model"

    async def embed(self, texts: list[str], *, kind: str = "document") -> EmbeddingResult:
        raise EmbeddingError("Upstream 503")


@pytest.mark.asyncio
async def test_ingest_idempotency_embed_failure_model_mismatch_reembed_and_purge(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "task_user@example.com", "password": "Password123!"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['data']['access_token']}"}
    me = await client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    user_id = UUID(me.json()["data"]["id"])

    from typing import cast

    from fastapi import FastAPI

    test_app = cast(FastAPI, client._transport.app)  # type: ignore[attr-defined]
    prev_disp = test_app.dependency_overrides.get(get_task_dispatcher)
    test_app.dependency_overrides[get_task_dispatcher] = lambda: _NoopDispatcher()
    try:
        pdf_bytes = (FIXTURES_DIR / "synthetic-growth-factsheet.pdf").read_bytes()
        up = await client.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": ("growth.pdf", pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 202
        doc_id = UUID(up.json()["data"]["id"])

        # 1. Process once, then repeat -> idempotent skip without duplicate chunks
        r1 = await IngestService.process_document(test_session, doc_id)
        assert r1["status"] == "ready"
        r2 = await IngestService.process_document(test_session, doc_id)
        assert r2["status"] == "ready"
        assert r2.get("idempotent_skip") is True

        chunks = (
            (
                await test_session.execute(
                    select(DocumentChunk).where(DocumentChunk.document_id == doc_id)
                )
            )
            .scalars()
            .all()
        )
        assert len(chunks) == r1["chunk_count"]

        # 2. Embedding failure keeps document ready so keyword search keeps working
        emb_fail = await IngestService.embed_document_chunks(
            test_session, doc_id, _FailingEmbedder()
        )
        assert emb_fail["status"] == "failed"
        doc_row = (
            await test_session.execute(select(Document).where(Document.id == doc_id))
        ).scalar_one()
        assert doc_row.status == "ready"
        assert doc_row.embedding_status == "failed"

        kw_out = await RetrievalService.search(
            test_session, user_id=user_id, query="exit load 365 days"
        )
        assert kw_out.retrieval_mode == "keyword_only"
        assert len(kw_out.passages) > 0

        # 3. Retry with FakeEmbedder(model="model-a") -> succeeds; model-b triggers EmbeddingModelChangedError
        emb_a = FakeEmbedder(model="model-a")
        emb_ok = await IngestService.embed_document_chunks(test_session, doc_id, emb_a)
        assert emb_ok["status"] == "done"

        emb_b = FakeEmbedder(model="model-b")
        with pytest.raises(EmbeddingModelChangedError):
            await IngestService.embed_document_chunks(test_session, doc_id, emb_b)

        # 4. clear_all_embeddings resets vectors & marks ready docs pending while keeping keyword search working
        cleared = await DocumentRepository.clear_all_embeddings(test_session)
        await test_session.commit()
        assert cleared == len(chunks)

        kw_mid_reembed = await RetrievalService.search(
            test_session, user_id=user_id, query="exit load", embedder=emb_b
        )
        assert kw_mid_reembed.retrieval_mode == "keyword_only"
        assert len(kw_mid_reembed.passages) > 0

        # Now model-b embeds cleanly after clear
        emb_b_ok = await IngestService.embed_document_chunks(test_session, doc_id, emb_b)
        assert emb_b_ok["status"] == "done"

        # 5. Stale staging upload + timed-out processing purge
        debt_bytes = (FIXTURES_DIR / "synthetic-debt-factsheet.pdf").read_bytes()
        up2 = await client.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": ("debt.pdf", debt_bytes, "application/pdf")},
        )
        doc2_id = UUID(up2.json()["data"]["id"])
        old_ts = datetime(2026, 11, 20, tzinfo=UTC)
        await test_session.execute(
            update(Document)
            .where(Document.id == doc2_id)
            .values(status="processing", updated_at=old_ts)
        )
        await test_session.execute(
            update(DocumentUpload)
            .where(DocumentUpload.document_id == doc2_id)
            .values(created_at=old_ts - timedelta(hours=25))
        )
        await test_session.commit()

        now = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
        deleted_uploads, timed_out_docs = await DocumentRepository.purge_stale_uploads_and_timeouts(
            test_session,
            stale_before=now - timedelta(hours=24),
            timeout_before=now - timedelta(hours=1),
        )
        await test_session.commit()
        assert deleted_uploads >= 1
        assert timed_out_docs >= 1

        doc2 = (
            await test_session.execute(select(Document).where(Document.id == doc2_id))
        ).scalar_one()
        assert doc2.status == "failed"
        assert doc2.failure_code == "DOCUMENT_PROCESSING_TIMEOUT"

        # Beat schedule agrees with constants
        sched = CELERY_BEAT_SCHEDULE["purge-stale-document-uploads-daily"]["schedule"]
        assert isinstance(sched, crontab)
        assert DOCUMENT_PURGE_BEAT_HOUR_UTC in sched.hour
        assert DOCUMENT_PURGE_BEAT_MINUTE_UTC in sched.minute
    finally:
        if prev_disp is None:
            test_app.dependency_overrides.pop(get_task_dispatcher, None)
        else:
            test_app.dependency_overrides[get_task_dispatcher] = prev_disp
