"""Database repository for user documents, chunks, staging uploads, and retrieval queries."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer, selectinload

from app.core.constants import (
    BROWSER_EMBEDDING_BATCH_SIZE,
    BROWSER_EMBEDDING_MODEL,
    RETRIEVAL_CANDIDATES,
)
from app.models.document import Document, DocumentBrowserPassage, DocumentChunk, DocumentUpload
from app.models.fund import Fund
from app.services.doc_chunker import DocumentChunkData
from app.services.retrieval_rank import CandidateChunk


class DocumentRepository:
    """Thin database query layer for Document RAG tables."""

    @staticmethod
    async def create_with_upload(
        session: AsyncSession,
        *,
        user_id: uuid.UUID,
        fund_id: uuid.UUID | None,
        title: str,
        doc_type: str,
        as_of_date: Any,
        filename: str,
        file_sha256: str,
        file_size: int,
        page_count: int,
        raw_bytes: bytes,
        embedding_status: str,
    ) -> Document:
        """Create Document row and temporary DocumentUpload staging row."""
        doc = Document(
            user_id=user_id,
            fund_id=fund_id,
            title=title,
            doc_type=doc_type,
            as_of_date=as_of_date,
            filename=filename,
            file_sha256=file_sha256,
            file_size=file_size,
            page_count=page_count,
            status="queued",
            chunk_count=0,
            embedding_status=embedding_status,
        )
        session.add(doc)
        await session.flush()

        staging = DocumentUpload(document_id=doc.id, content=raw_bytes)
        session.add(staging)
        await session.flush()
        await session.refresh(doc)
        return doc

    @staticmethod
    async def get_by_id(
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Document | None:
        """Fetch user-owned document."""
        stmt = (
            select(Document)
            .options(selectinload(Document.fund))
            .where(Document.id == document_id, Document.user_id == user_id)
        )
        if for_update:
            stmt = stmt.with_for_update()
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_by_id_unscoped(
        session: AsyncSession,
        document_id: uuid.UUID,
    ) -> Document | None:
        """Fetch document by ID for background worker processing."""
        stmt = (
            select(Document).options(selectinload(Document.fund)).where(Document.id == document_id)
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_by_user_sha256(
        session: AsyncSession,
        user_id: uuid.UUID,
        file_sha256: str,
    ) -> Document | None:
        """Look up existing document with identical SHA-256 for duplicate rejection."""
        stmt = select(Document).where(
            Document.user_id == user_id,
            Document.file_sha256 == file_sha256,
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def count_by_user(session: AsyncSession, user_id: uuid.UUID) -> int:
        """Count total documents owned by user."""
        stmt = select(func.count(Document.id)).where(Document.user_id == user_id)
        res = await session.execute(stmt)
        return int(res.scalar_one() or 0)

    @staticmethod
    async def sum_chunks_by_user(session: AsyncSession, user_id: uuid.UUID) -> int:
        """Return total chunks stored across all documents for this user."""
        stmt = select(func.coalesce(func.sum(Document.chunk_count), 0)).where(
            Document.user_id == user_id
        )
        res = await session.execute(stmt)
        return int(res.scalar_one() or 0)

    @staticmethod
    async def list_by_user(
        session: AsyncSession,
        user_id: uuid.UUID,
        *,
        status_filter: str | None = None,
        scheme_code: int | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Document], bool]:
        """List user documents newest first with single-query fund preloading."""
        stmt = (
            select(Document).options(selectinload(Document.fund)).where(Document.user_id == user_id)
        )
        if status_filter is not None:
            stmt = stmt.where(Document.status == status_filter)
        if scheme_code is not None:
            stmt = stmt.join(Fund, Document.fund_id == Fund.id).where(
                Fund.scheme_code == scheme_code
            )

        stmt = (
            stmt.order_by(Document.created_at.desc(), Document.id.desc())
            .offset(offset)
            .limit(limit + 1)
        )
        res = await session.execute(stmt)
        items = list(res.scalars().all())
        has_more = len(items) > limit
        return items[:limit], has_more

    @staticmethod
    async def delete_document(
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        """Delete user-owned document (cascades chunks and staging upload row)."""
        stmt = delete(Document).where(Document.id == document_id, Document.user_id == user_id)
        res = await session.execute(stmt)
        return int(getattr(res, "rowcount", 0) or 0) > 0

    @staticmethod
    async def list_factsheet_tables(
        session: AsyncSession, user_id: uuid.UUID, scheme_codes: list[int]
    ) -> list[tuple[int, uuid.UUID, str, date | None, str, int | None, str | None]]:
        """Read own factsheets and their table chunks, newest dated source first."""
        if not scheme_codes:
            return []
        stmt = (
            select(
                Fund.scheme_code,
                Document.id,
                Document.title,
                Document.as_of_date,
                Document.status,
                DocumentChunk.page_number,
                DocumentChunk.content,
            )
            .join(Fund, Document.fund_id == Fund.id)
            .outerjoin(
                DocumentChunk,
                and_(
                    DocumentChunk.document_id == Document.id,
                    DocumentChunk.user_id == user_id,
                    DocumentChunk.chunk_type == "table",
                    Document.status == "ready",
                ),
            )
            .where(
                Document.user_id == user_id,
                Document.doc_type == "factsheet",
                Fund.scheme_code.in_(scheme_codes),
            )
            .order_by(
                Fund.scheme_code,
                Document.as_of_date.desc().nulls_last(),
                Document.created_at.desc(),
                Document.id,
                DocumentChunk.chunk_index,
            )
        )
        return [
            (code, document_id, title, as_of, status, page, content)
            for code, document_id, title, as_of, status, page, content in await session.execute(
                stmt
            )
        ]

    @staticmethod
    async def get_upload_bytes(session: AsyncSession, document_id: uuid.UUID) -> bytes | None:
        """Load staged raw bytes for background extraction."""
        stmt = select(DocumentUpload.content).where(DocumentUpload.document_id == document_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def delete_upload_row(session: AsyncSession, document_id: uuid.UUID) -> None:
        """Delete staging bytea row once parsing succeeds or fails."""
        await session.execute(
            delete(DocumentUpload).where(DocumentUpload.document_id == document_id)
        )

    @staticmethod
    async def replace_chunks_atomic(
        session: AsyncSession,
        *,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        chunks: list[DocumentChunkData],
        page_count: int,
        embedding_status: str,
    ) -> None:
        """Idempotently replace chunks for a document, mark ready, and delete staging row."""
        await session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        if chunks:
            chunk_models = [
                DocumentChunk(
                    document_id=document_id,
                    user_id=user_id,
                    chunk_index=c.chunk_index,
                    page_number=c.page_number,
                    chunk_type=c.chunk_type,
                    section=c.section,
                    content=c.content,
                    char_count=c.char_count,
                )
                for c in chunks
            ]
            session.add_all(chunk_models)

        await session.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(
                status="ready",
                failure_code=None,
                page_count=page_count,
                chunk_count=len(chunks),
                embedding_status=embedding_status,
                updated_at=func.now(),
            )
        )
        await DocumentRepository.delete_upload_row(session, document_id)
        await session.flush()

    @staticmethod
    async def mark_failed(
        session: AsyncSession,
        document_id: uuid.UUID,
        failure_code: str,
        *,
        delete_staging: bool = True,
    ) -> None:
        """Mark document as failed with canonical failure_code."""
        await session.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(
                status="failed",
                failure_code=failure_code,
                updated_at=func.now(),
            )
        )
        if delete_staging:
            await DocumentRepository.delete_upload_row(session, document_id)
        await session.flush()

    @staticmethod
    async def list_chunks(
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        page: int | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[DocumentChunk], bool]:
        """List chunks for a user-owned document ordered by chunk_index."""
        stmt = select(DocumentChunk).where(
            DocumentChunk.document_id == document_id,
            DocumentChunk.user_id == user_id,
        )
        if page is not None:
            stmt = stmt.where(DocumentChunk.page_number == page)
        stmt = stmt.order_by(DocumentChunk.chunk_index.asc()).offset(offset).limit(limit + 1)
        res = await session.execute(stmt)
        rows = list(res.scalars().all())
        has_more = len(rows) > limit
        return rows[:limit], has_more

    @staticmethod
    async def get_existing_embedding_models(session: AsyncSession) -> list[str]:
        """Return distinct non-null embedding_model names across all embedded chunks."""
        stmt = select(func.distinct(DocumentChunk.embedding_model)).where(
            DocumentChunk.embedding_model.is_not(None)
        )
        res = await session.execute(stmt)
        return [str(val) for val in res.scalars().all() if val is not None]

    @staticmethod
    async def get_unembedded_chunks_for_document(
        session: AsyncSession, document_id: uuid.UUID
    ) -> list[DocumentChunk]:
        """Fetch chunks for a single document that do not have an embedding yet."""
        stmt = (
            select(DocumentChunk)
            .where(
                DocumentChunk.document_id == document_id,
                DocumentChunk.embedding.is_(None),
            )
            .order_by(DocumentChunk.chunk_index.asc())
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def get_all_unembedded_chunks(session: AsyncSession) -> list[DocumentChunk]:
        """Fetch all chunks for ready documents missing embeddings."""
        stmt = (
            select(DocumentChunk)
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(
                Document.status == "ready",
                DocumentChunk.embedding.is_(None),
            )
            .order_by(DocumentChunk.document_id.asc(), DocumentChunk.chunk_index.asc())
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def update_chunk_embeddings(
        session: AsyncSession,
        chunk_vectors: list[tuple[uuid.UUID, list[float]]],
        model_name: str,
    ) -> None:
        """Persist computed embedding vectors and model name on chunks."""
        for chunk_id, vec in chunk_vectors:
            await session.execute(
                update(DocumentChunk)
                .where(DocumentChunk.id == chunk_id)
                .values(embedding=vec, embedding_model=model_name)
            )
        await session.flush()

    @staticmethod
    async def clear_all_embeddings(session: AsyncSession) -> int:
        """Set all chunk embeddings & models to NULL and mark ready docs pending in one txn."""
        res = await session.execute(
            update(DocumentChunk).values(embedding=None, embedding_model=None)
        )
        await session.execute(
            update(Document)
            .where(Document.status == "ready")
            .values(embedding_status="pending", embedding_model=None, updated_at=func.now())
        )
        await session.execute(
            update(Document)
            .where(Document.status != "ready")
            .values(embedding_status="none", embedding_model=None, updated_at=func.now())
        )
        await session.flush()
        return int(getattr(res, "rowcount", 0) or 0)

    @staticmethod
    async def count_user_ready_docs(
        session: AsyncSession,
        user_id: uuid.UUID,
        *,
        scheme_code: int | None = None,
        document_id: uuid.UUID | None = None,
        doc_type: str | None = None,
    ) -> int:
        """Count ready documents owned by user (optionally filtered)."""
        stmt = select(func.count(Document.id)).where(
            Document.user_id == user_id,
            Document.status == "ready",
        )
        if scheme_code is not None:
            stmt = stmt.join(Fund, Document.fund_id == Fund.id).where(
                Fund.scheme_code == scheme_code
            )
        if document_id is not None:
            stmt = stmt.where(Document.id == document_id)
        if doc_type is not None:
            stmt = stmt.where(Document.doc_type == doc_type)
        res = await session.execute(stmt)
        return int(res.scalar_one() or 0)

    @staticmethod
    async def has_embedded_chunks(
        session: AsyncSession,
        user_id: uuid.UUID,
        *,
        scheme_code: int | None = None,
        document_id: uuid.UUID | None = None,
        doc_type: str | None = None,
        browser_model: str | None = None,
    ) -> bool:
        """Return True if at least one embedded chunk exists in user's filtered scope."""
        embedding = DocumentChunk.browser_embedding if browser_model else DocumentChunk.embedding
        stmt = (
            select(DocumentChunk.id)
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(
                DocumentChunk.user_id == user_id,
                Document.user_id == user_id,
                Document.status == "ready",
                embedding.is_not(None),
            )
        )
        if browser_model is not None:
            stmt = stmt.where(DocumentChunk.browser_embedding_model == browser_model)
        if scheme_code is not None:
            stmt = stmt.join(Fund, Document.fund_id == Fund.id).where(
                Fund.scheme_code == scheme_code
            )
        if document_id is not None:
            stmt = stmt.where(Document.id == document_id)
        if doc_type is not None:
            stmt = stmt.where(Document.doc_type == doc_type)
        stmt = stmt.limit(1)
        res = await session.execute(stmt)
        return res.scalar_one_or_none() is not None

    @staticmethod
    async def search_keyword_candidates(
        session: AsyncSession,
        *,
        user_id: uuid.UUID,
        tsquery_str: str,
        scheme_code: int | None = None,
        document_id: uuid.UUID | None = None,
        doc_type: str | None = None,
        limit: int = RETRIEVAL_CANDIDATES,
    ) -> list[CandidateChunk]:
        """Run Postgres `simple` FTS ranking scoped to user's ready documents."""
        tsq = func.to_tsquery("simple", tsquery_str)
        section_tsv = func.to_tsvector("simple", func.coalesce(DocumentChunk.section, ""))
        title_tsv = func.to_tsvector("simple", Document.title + " " + func.coalesce(Fund.name, ""))
        combined_tsv = DocumentChunk.content_tsv.op("||")(section_tsv).op("||")(title_tsv)
        rank_expr = func.ts_rank_cd(combined_tsv, tsq)

        stmt = (
            select(DocumentChunk, Document, Fund, rank_expr.label("rank_score"))
            .join(Document, DocumentChunk.document_id == Document.id)
            .outerjoin(Fund, Document.fund_id == Fund.id)
            .where(
                DocumentChunk.user_id == user_id,
                Document.user_id == user_id,
                Document.status == "ready",
                or_(
                    DocumentChunk.content_tsv.op("@@")(tsq),
                    section_tsv.op("@@")(tsq),
                    title_tsv.op("@@")(tsq),
                ),
            )
        )
        if scheme_code is not None:
            stmt = stmt.where(Fund.scheme_code == scheme_code)
        if document_id is not None:
            stmt = stmt.where(Document.id == document_id)
        if doc_type is not None:
            stmt = stmt.where(Document.doc_type == doc_type)

        stmt = stmt.order_by(rank_expr.desc(), DocumentChunk.chunk_index.asc()).limit(limit)
        res = await session.execute(stmt)

        candidates: list[CandidateChunk] = []
        for idx, (chunk, doc, fund, _score) in enumerate(res.all(), start=1):
            candidates.append(
                CandidateChunk(
                    chunk_id=chunk.id,
                    document_id=doc.id,
                    title=doc.title,
                    doc_type=doc.doc_type,
                    scheme_code=fund.scheme_code if fund else None,
                    fund_name=fund.name if fund else None,
                    as_of_date=doc.as_of_date,
                    page_number=chunk.page_number,
                    chunk_index=chunk.chunk_index,
                    chunk_type=chunk.chunk_type,
                    section=chunk.section,
                    content=chunk.content,
                    keyword_rank=idx,
                )
            )
        return candidates

    @staticmethod
    async def search_vector_candidates(
        session: AsyncSession,
        *,
        user_id: uuid.UUID,
        query_vector: list[float],
        scheme_code: int | None = None,
        document_id: uuid.UUID | None = None,
        doc_type: str | None = None,
        browser_model: str | None = None,
        limit: int = RETRIEVAL_CANDIDATES,
    ) -> list[CandidateChunk]:
        """Run pgvector exact cosine distance search scoped to user's ready documents."""
        embedding = DocumentChunk.browser_embedding if browser_model else DocumentChunk.embedding
        dist_expr = embedding.cosine_distance(query_vector)
        if browser_model is not None:
            focused_distance = (
                select(func.min(DocumentBrowserPassage.embedding.cosine_distance(query_vector)))
                .where(DocumentBrowserPassage.chunk_id == DocumentChunk.id)
                .correlate(DocumentChunk)
                .scalar_subquery()
            )
            dist_expr = func.least(dist_expr, func.coalesce(focused_distance, dist_expr))
        stmt = (
            select(DocumentChunk, Document, Fund, dist_expr.label("cosine_dist"))
            .options(defer(DocumentChunk.embedding), defer(DocumentChunk.browser_embedding))
            .join(Document, DocumentChunk.document_id == Document.id)
            .outerjoin(Fund, Document.fund_id == Fund.id)
            .where(
                DocumentChunk.user_id == user_id,
                Document.user_id == user_id,
                Document.status == "ready",
                embedding.is_not(None),
            )
        )
        if browser_model is not None:
            stmt = stmt.where(DocumentChunk.browser_embedding_model == browser_model)
        if scheme_code is not None:
            stmt = stmt.where(Fund.scheme_code == scheme_code)
        if document_id is not None:
            stmt = stmt.where(Document.id == document_id)
        if doc_type is not None:
            stmt = stmt.where(Document.doc_type == doc_type)

        stmt = stmt.order_by(dist_expr.asc(), DocumentChunk.chunk_index.asc()).limit(limit)
        res = await session.execute(stmt)

        candidates: list[CandidateChunk] = []
        for idx, (chunk, doc, fund, dist) in enumerate(res.all(), start=1):
            similarity = max(-1.0, min(1.0, 1.0 - float(dist)))
            candidates.append(
                CandidateChunk(
                    chunk_id=chunk.id,
                    document_id=doc.id,
                    title=doc.title,
                    doc_type=doc.doc_type,
                    scheme_code=fund.scheme_code if fund else None,
                    fund_name=fund.name if fund else None,
                    as_of_date=doc.as_of_date,
                    page_number=chunk.page_number,
                    chunk_index=chunk.chunk_index,
                    chunk_type=chunk.chunk_type,
                    section=chunk.section,
                    content=chunk.content,
                    vector_rank=idx,
                    cosine_similarity=similarity,
                )
            )
        return candidates

    @staticmethod
    async def get_status_counts(
        session: AsyncSession, user_id: uuid.UUID
    ) -> tuple[int, int, int, int]:
        """Count ready documents, all chunks, server vectors, and current browser vectors."""
        docs_res = await session.execute(
            select(func.count(Document.id)).where(
                Document.user_id == user_id, Document.status == "ready"
            )
        )
        docs_ready = int(docs_res.scalar_one() or 0)

        chunks_res = await session.execute(
            select(
                func.count(DocumentChunk.id),
                func.count(DocumentChunk.embedding),
                func.count(DocumentChunk.browser_embedding).filter(
                    DocumentChunk.browser_embedding_model == BROWSER_EMBEDDING_MODEL
                ),
            )
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(
                DocumentChunk.user_id == user_id,
                Document.status == "ready",
            )
        )
        row = chunks_res.one()
        return docs_ready, int(row[0]), int(row[1]), int(row[2])

    @staticmethod
    async def browser_embedding_counts(
        session: AsyncSession, user_id: uuid.UUID, document_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, int]:
        if not document_ids:
            return {}
        stmt = (
            select(DocumentChunk.document_id, func.count(DocumentChunk.browser_embedding))
            .where(
                DocumentChunk.user_id == user_id,
                DocumentChunk.document_id.in_(document_ids),
                DocumentChunk.browser_embedding_model == BROWSER_EMBEDDING_MODEL,
            )
            .group_by(DocumentChunk.document_id)
        )
        return {document_id: count for document_id, count in (await session.execute(stmt)).all()}

    @staticmethod
    async def pending_browser_chunks(
        session: AsyncSession, user_id: uuid.UUID, document_id: uuid.UUID
    ) -> list[DocumentChunk]:
        stmt = (
            select(DocumentChunk)
            .where(
                DocumentChunk.user_id == user_id,
                DocumentChunk.document_id == document_id,
                or_(
                    DocumentChunk.browser_embedding.is_(None),
                    DocumentChunk.browser_embedding_model.is_distinct_from(BROWSER_EMBEDDING_MODEL),
                ),
            )
            .order_by(DocumentChunk.chunk_index)
            .limit(BROWSER_EMBEDDING_BATCH_SIZE)
        )
        return list((await session.scalars(stmt)).all())

    @staticmethod
    async def save_browser_embeddings(
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
        vectors: dict[uuid.UUID, tuple[list[float], list[list[float]]]],
    ) -> bool:
        stmt = select(DocumentChunk).where(
            DocumentChunk.user_id == user_id,
            DocumentChunk.document_id == document_id,
            DocumentChunk.id.in_(vectors),
        )
        chunks = list((await session.scalars(stmt)).all())
        if len(chunks) != len(vectors):
            return False
        changed = [
            chunk
            for chunk in chunks
            if chunk.browser_embedding is None
            or chunk.browser_embedding_model != BROWSER_EMBEDDING_MODEL
        ]
        if not changed:
            return True
        await session.execute(
            delete(DocumentBrowserPassage).where(
                DocumentBrowserPassage.chunk_id.in_([chunk.id for chunk in changed])
            )
        )
        for chunk in changed:
            whole_vector, passages = vectors[chunk.id]
            chunk.browser_embedding = whole_vector
            chunk.browser_embedding_model = BROWSER_EMBEDDING_MODEL
            session.add_all(
                DocumentBrowserPassage(chunk_id=chunk.id, position=position, embedding=vector)
                for position, vector in enumerate(passages)
            )
        await session.flush()
        return True

    @staticmethod
    async def purge_stale_uploads_and_timeouts(
        session: AsyncSession,
        *,
        stale_before: datetime,
        timeout_before: datetime,
    ) -> tuple[int, int]:
        """Delete stale staging bytea rows and mark stuck queued/processing docs timed out."""
        del_res = await session.execute(
            delete(DocumentUpload).where(DocumentUpload.created_at < stale_before)
        )
        purged_uploads = int(getattr(del_res, "rowcount", 0) or 0)

        upd_res = await session.execute(
            update(Document)
            .where(
                Document.status.in_(["queued", "processing"]),
                Document.updated_at < timeout_before,
            )
            .values(
                status="failed",
                failure_code="DOCUMENT_PROCESSING_TIMEOUT",
                updated_at=func.now(),
            )
        )
        timed_out_docs = int(getattr(upd_res, "rowcount", 0) or 0)
        await session.flush()
        return purged_uploads, timed_out_docs
