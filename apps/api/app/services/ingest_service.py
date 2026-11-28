"""Document ingestion (PDF -> text cleanup -> chunking -> atomic store) and embedding workers."""

import time
import uuid
from typing import Any

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingClient, EmbeddingError
from app.core.config import Settings, get_settings
from app.core.constants import MAX_CHUNKS_PER_USER
from app.core.errors import EmbeddingModelChangedError
from app.core.logging import get_logger
from app.core.redis_lock import acquire_lock, release_lock
from app.models.document import Document, DocumentChunk
from app.repositories.documents import DocumentRepository
from app.services.doc_chunker import ChunkPageInput, chunk_document_pages
from app.services.doc_pdf import DocumentExtractionError, extract_pdf_pages
from app.services.doc_text import clean_page_text, strip_repeated_headers_footers

logger = get_logger("services.ingest")


class IngestService:
    """Orchestrates idempotent PDF parsing, chunk storage, and batched embedding writes."""

    @staticmethod
    async def process_document(
        session: AsyncSession,
        document_id: uuid.UUID,
        *,
        redis_client: Any = None,
        settings: Settings | None = None,
    ) -> dict[str, Any]:
        """Parse staged PDF bytes, chunk pages, store chunks atomically, and delete staging."""
        active_settings = settings or get_settings()
        lock_key = f"lock:doc_ingest:{document_id}"
        owner_token: str | None = None

        if redis_client is not None:
            owner_token = await acquire_lock(redis_client, lock_key, timeout_seconds=300)
            if owner_token is None:
                logger.info("doc_ingest_skipped_lock_held", document_id=str(document_id))
                return {"status": "skipped", "reason": "lock_held"}

        t0 = time.perf_counter()
        try:
            doc = await DocumentRepository.get_by_id_unscoped(session, document_id)
            if doc is None:
                return {"status": "not_found"}

            # Idempotent re-delivery guard: if already ready and staging row gone, skip
            raw_bytes = await DocumentRepository.get_upload_bytes(session, document_id)
            if doc.status == "ready" and raw_bytes is None:
                return {
                    "status": "ready",
                    "chunk_count": doc.chunk_count,
                    "page_count": doc.page_count,
                    "idempotent_skip": True,
                }

            if raw_bytes is None:
                await DocumentRepository.mark_failed(
                    session, document_id, "DOCUMENT_PARSE_FAILED", delete_staging=True
                )
                await session.commit()
                return {"status": "failed", "failure_code": "DOCUMENT_PARSE_FAILED"}

            # Mark processing
            await session.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(status="processing", updated_at=func.now())
            )
            await session.flush()

            try:
                extracted_pages = extract_pdf_pages(raw_bytes)
                cleaned_prose_list = strip_repeated_headers_footers(
                    [clean_page_text(p.prose_text) for p in extracted_pages]
                )

                chunk_inputs: list[ChunkPageInput] = []
                for ext_page, clean_prose in zip(extracted_pages, cleaned_prose_list, strict=True):
                    cleaned_tables = [
                        [[clean_page_text(cell) for cell in row] for row in tbl]
                        for tbl in ext_page.tables
                    ]
                    chunk_inputs.append(
                        ChunkPageInput(
                            page_number=ext_page.page_number,
                            prose_text=clean_prose,
                            tables=cleaned_tables,
                        )
                    )

                chunks = chunk_document_pages(chunk_inputs)
                if not chunks:
                    raise DocumentExtractionError(
                        "DOCUMENT_NO_TEXT",
                        "No usable text or table chunks remained after cleaning",
                    )

                # Enforce per-user cumulative chunk cap (excluding this document's previous count)
                existing_user_chunks = await DocumentRepository.sum_chunks_by_user(
                    session, doc.user_id
                )
                if (existing_user_chunks - doc.chunk_count + len(chunks)) > MAX_CHUNKS_PER_USER:
                    raise DocumentExtractionError(
                        "TOO_MANY_CHUNKS",
                        f"Adding {len(chunks)} chunks would exceed per-user limit of {MAX_CHUNKS_PER_USER}",
                    )

                emb_provider = (active_settings.EMBEDDING_PROVIDER or "none").strip().lower()
                emb_status = "none" if emb_provider == "none" else "pending"

                await DocumentRepository.replace_chunks_atomic(
                    session,
                    document_id=document_id,
                    user_id=doc.user_id,
                    chunks=chunks,
                    page_count=len(extracted_pages),
                    embedding_status=emb_status,
                )
                await session.commit()

                elapsed_ms = int((time.perf_counter() - t0) * 1000)
                logger.info(
                    "document_ingested",
                    document_id=str(document_id),
                    user_id=str(doc.user_id),
                    sha256_prefix=doc.file_sha256[:12],
                    file_size=doc.file_size,
                    page_count=len(extracted_pages),
                    chunk_count=len(chunks),
                    duration_ms=elapsed_ms,
                )
                return {
                    "status": "ready",
                    "page_count": len(extracted_pages),
                    "chunk_count": len(chunks),
                    "embedding_status": emb_status,
                }

            except DocumentExtractionError as exc:
                await DocumentRepository.mark_failed(
                    session, document_id, exc.failure_code, delete_staging=True
                )
                await session.commit()
                logger.warning(
                    "document_extraction_failed",
                    document_id=str(document_id),
                    failure_code=exc.failure_code,
                    duration_ms=int((time.perf_counter() - t0) * 1000),
                )
                return {"status": "failed", "failure_code": exc.failure_code}
            except Exception as exc:
                await DocumentRepository.mark_failed(
                    session, document_id, "DOCUMENT_PARSE_FAILED", delete_staging=True
                )
                await session.commit()
                logger.error(
                    "document_unexpected_ingest_error",
                    document_id=str(document_id),
                    error_type=type(exc).__name__,
                )
                return {"status": "failed", "failure_code": "DOCUMENT_PARSE_FAILED"}
        finally:
            if owner_token is not None and redis_client is not None:
                await release_lock(redis_client, lock_key, owner_token)

    @staticmethod
    async def assert_compatible_embedding_model(
        session: AsyncSession,
        target_model: str,
    ) -> None:
        """Enforce one embedding model at a time across all chunks."""
        existing_models = await DocumentRepository.get_existing_embedding_models(session)
        for m in existing_models:
            if m != target_model:
                raise EmbeddingModelChangedError(
                    f"Existing chunks use model '{m}', which differs from configured "
                    f"model '{target_model}'. Run 'make reembed' to switch models.",
                    details={"existing_model": m, "configured_model": target_model},
                )

    @staticmethod
    async def _embed_chunk_list(
        session: AsyncSession,
        chunks: list[DocumentChunk],
        embedder: EmbeddingClient,
        batch_size: int,
    ) -> int:
        embedded_count = 0
        for start in range(0, len(chunks), max(1, batch_size)):
            batch = chunks[start : start + max(1, batch_size)]
            texts = [c.content for c in batch]
            res = await embedder.embed(texts, kind="document")
            if len(res.vectors) != len(batch):
                raise EmbeddingError("Embedder vector count mismatch")
            pairs = [(c.id, vec) for c, vec in zip(batch, res.vectors, strict=True)]
            await DocumentRepository.update_chunk_embeddings(session, pairs, res.model)
            embedded_count += len(pairs)
        return embedded_count

    @staticmethod
    async def embed_document_chunks(
        session: AsyncSession,
        document_id: uuid.UUID,
        embedder: EmbeddingClient,
        *,
        batch_size: int = 32,
    ) -> dict[str, Any]:
        """Compute and persist embeddings for a single ready document.

        On embedding provider error, sets embedding_status='failed' while keeping the
        document status='ready' so keyword search continues to work.
        """
        doc = await DocumentRepository.get_by_id_unscoped(session, document_id)
        if doc is None:
            return {"status": "not_found"}
        if doc.status != "ready":
            return {"status": "not_ready", "document_status": doc.status}

        await IngestService.assert_compatible_embedding_model(session, embedder.model_name)

        chunks = await DocumentRepository.get_unembedded_chunks_for_document(session, document_id)
        try:
            embedded = await IngestService._embed_chunk_list(
                session, chunks, embedder, batch_size=batch_size
            )
            await session.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(
                    embedding_status="done",
                    embedding_model=embedder.model_name,
                    updated_at=func.now(),
                )
            )
            await session.commit()
            return {
                "status": "done",
                "embedded_chunks": embedded,
                "model": embedder.model_name,
            }
        except EmbeddingModelChangedError:
            raise
        except Exception as exc:
            await session.rollback()
            await session.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(embedding_status="failed", updated_at=func.now())
            )
            await session.commit()
            logger.warning(
                "document_embed_failed",
                document_id=str(document_id),
                error_type=type(exc).__name__,
            )
            return {"status": "failed", "error_type": type(exc).__name__}

    @staticmethod
    async def embed_pending_all(
        session: AsyncSession,
        embedder: EmbeddingClient,
        *,
        batch_size: int = 32,
    ) -> dict[str, Any]:
        """Embed all unembedded chunks across all ready documents without clearing existing ones."""
        await IngestService.assert_compatible_embedding_model(session, embedder.model_name)
        chunks = await DocumentRepository.get_all_unembedded_chunks(session)
        if not chunks:
            return {"embedded_chunks": 0, "documents_updated": 0}

        # Group by document_id so document embedding_status updates accurately
        by_doc: dict[uuid.UUID, list[DocumentChunk]] = {}
        for c in chunks:
            by_doc.setdefault(c.document_id, []).append(c)

        total_embedded = 0
        docs_done = 0
        for doc_id, doc_chunks in by_doc.items():
            try:
                cnt = await IngestService._embed_chunk_list(
                    session, doc_chunks, embedder, batch_size=batch_size
                )
                await session.execute(
                    update(Document)
                    .where(Document.id == doc_id)
                    .values(
                        embedding_status="done",
                        embedding_model=embedder.model_name,
                        updated_at=func.now(),
                    )
                )
                await session.commit()
                total_embedded += cnt
                docs_done += 1
            except Exception as exc:
                await session.rollback()
                await session.execute(
                    update(Document)
                    .where(Document.id == doc_id)
                    .values(embedding_status="failed", updated_at=func.now())
                )
                await session.commit()
                logger.warning(
                    "embed_pending_doc_failed",
                    document_id=str(doc_id),
                    error_type=type(exc).__name__,
                )

        return {"embedded_chunks": total_embedded, "documents_updated": docs_done}

    @staticmethod
    async def reembed_all(
        session: AsyncSession,
        embedder: EmbeddingClient,
        *,
        batch_size: int = 32,
    ) -> dict[str, Any]:
        """Clear all existing embeddings atomically in one transaction, then re-embed in batches."""
        cleared = await DocumentRepository.clear_all_embeddings(session)
        await session.commit()

        result = await IngestService.embed_pending_all(session, embedder, batch_size=batch_size)
        return {
            "cleared_chunks": cleared,
            "embedded_chunks": result["embedded_chunks"],
            "documents_updated": result["documents_updated"],
            "model": embedder.model_name,
        }
