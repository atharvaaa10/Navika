"""Document management service (upload validation, CRUD, chunks, embed retry, status)."""

import hashlib
import time
import uuid
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import redis.asyncio as redis_async
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingClient
from app.core.config import Settings, get_settings
from app.core.constants import (
    BROWSER_EMBEDDING_MODEL,
    DOCUMENT_MAX_BYTES,
    DOCUMENT_MAX_CHUNKS,
    DOCUMENT_MAX_PAGES,
    DOCUMENT_TITLE_MAX,
    DOCUMENT_UPLOADS_PER_HOUR,
    MAX_CHUNKS_PER_USER,
    MAX_DOCUMENTS_PER_USER,
)
from app.core.errors import (
    DocumentDuplicateError,
    DocumentLimitReachedError,
    DocumentNotFoundError,
    DocumentNotReadyError,
    EmbeddingsNotConfiguredError,
    FundNotFoundError,
    RateLimitedError,
    ValidationError,
)
from app.core.logging import get_logger
from app.models.document import Document, DocumentChunk
from app.repositories.documents import DocumentRepository
from app.repositories.funds import FundRepository
from app.services.doc_pdf import validate_pdf_bytes
from app.services.doc_text import sanitize_filename
from app.services.ingest_service import IngestService
from app.services.rate_limit import check_rate_limit

logger = get_logger("services.documents")
KOLKATA_TZ = ZoneInfo("Asia/Kolkata")
ALLOWED_DOC_TYPES = frozenset({"factsheet", "scheme_document", "other"})


class DocumentService:
    """Handles authenticated user document uploads, listing, inspection, and embedding triggers."""

    @staticmethod
    async def upload_document(
        session: AsyncSession,
        redis_client: redis_async.Redis,
        *,
        user_id: uuid.UUID,
        file_bytes: bytes,
        filename: str | None,
        title: str | None,
        doc_type: str,
        scheme_code: int | None,
        as_of_date: date | None,
        clock: datetime,
        settings: Settings | None = None,
    ) -> Document:
        """Validate uploaded PDF bytes, create staging record, and return document summary."""
        active_settings = settings or get_settings()
        t0 = time.perf_counter()

        # 1. Rate limit: uploads per hour per user
        rl_res = await check_rate_limit(
            redis_client,
            prefix="doc_upload",
            identifier=str(user_id),
            limit=DOCUMENT_UPLOADS_PER_HOUR,
            window_seconds=3600,
            now_timestamp=int(clock.timestamp()),
        )
        if not rl_res.allowed:
            raise RateLimitedError(
                f"Document upload limit ({DOCUMENT_UPLOADS_PER_HOUR}/hour) exceeded.",
                retry_after=rl_res.retry_after,
            )

        # 2. Validate metadata inputs
        clean_doc_type = doc_type.strip().lower()
        if clean_doc_type not in ALLOWED_DOC_TYPES:
            raise ValidationError(
                f"Invalid doc_type {doc_type!r}. Must be one of: {', '.join(sorted(ALLOWED_DOC_TYPES))}"
            )

        if as_of_date is not None:
            today_ist = clock.astimezone(KOLKATA_TZ).date()
            if as_of_date > today_ist:
                raise ValidationError(
                    "as_of_date cannot be in the future (Asia/Kolkata)",
                    details={"as_of_date": as_of_date.isoformat(), "today": today_ist.isoformat()},
                )

        fund_id: uuid.UUID | None = None
        if scheme_code is not None:
            fund = await FundRepository.get_by_scheme_code(session, scheme_code)
            if fund is None:
                raise FundNotFoundError(
                    f"Fund with scheme_code={scheme_code} not found",
                    details={"scheme_code": scheme_code},
                )
            fund_id = fund.id

        # 3. Check user quotas (max docs and max chunks)
        doc_count = await DocumentRepository.count_by_user(session, user_id)
        if doc_count >= MAX_DOCUMENTS_PER_USER:
            raise DocumentLimitReachedError(
                f"Maximum document limit ({MAX_DOCUMENTS_PER_USER}) reached",
                details={"limit": MAX_DOCUMENTS_PER_USER},
            )
        chunk_total = await DocumentRepository.sum_chunks_by_user(session, user_id)
        if chunk_total >= MAX_CHUNKS_PER_USER:
            raise DocumentLimitReachedError(
                f"Maximum chunk limit ({MAX_CHUNKS_PER_USER}) reached",
                details={"limit": MAX_CHUNKS_PER_USER},
            )

        # 4. File safety & PDF limit verification before persistence
        page_count = validate_pdf_bytes(file_bytes)
        file_sha256 = hashlib.sha256(file_bytes).hexdigest()

        # 5. Per-user duplicate content check
        existing = await DocumentRepository.get_by_user_sha256(session, user_id, file_sha256)
        if existing is not None:
            raise DocumentDuplicateError(
                "An identical PDF has already been uploaded",
                details={"existing_document_id": str(existing.id)},
            )

        # 6. Sanitize filename & derive default title
        safe_filename = sanitize_filename(filename)
        if title and title.strip():
            clean_title = title.strip()[:DOCUMENT_TITLE_MAX]
        else:
            stem = safe_filename
            if stem.lower().endswith(".pdf"):
                stem = stem[:-4]
            clean_title = (stem.strip() or "Untitled Document")[:DOCUMENT_TITLE_MAX]

        emb_provider = (active_settings.EMBEDDING_PROVIDER or "none").strip().lower()
        emb_status = "none" if emb_provider == "none" else "pending"

        doc = await DocumentRepository.create_with_upload(
            session,
            user_id=user_id,
            fund_id=fund_id,
            title=clean_title,
            doc_type=clean_doc_type,
            as_of_date=as_of_date,
            filename=safe_filename,
            file_sha256=file_sha256,
            file_size=len(file_bytes),
            page_count=page_count,
            raw_bytes=file_bytes,
            embedding_status=emb_status,
        )
        await session.commit()

        # Reload with fund relation if linked
        loaded = await DocumentRepository.get_by_id(session, doc.id, user_id)
        assert loaded is not None

        duration_ms = int((time.perf_counter() - t0) * 1000)
        logger.info(
            "document_uploaded_staged",
            document_id=str(loaded.id),
            user_id=str(user_id),
            sha256_prefix=file_sha256[:12],
            file_size=len(file_bytes),
            page_count=page_count,
            duration_ms=duration_ms,
        )
        return loaded

    @staticmethod
    async def list_documents(
        session: AsyncSession,
        user_id: uuid.UUID,
        *,
        status_filter: str | None = None,
        scheme_code: int | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Document], bool]:
        """List user documents newest first."""
        return await DocumentRepository.list_by_user(
            session,
            user_id,
            status_filter=status_filter,
            scheme_code=scheme_code,
            limit=limit,
            offset=offset,
        )

    @staticmethod
    async def get_document(
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Document:
        """Fetch user-owned document or raise DocumentNotFoundError (404)."""
        doc = await DocumentRepository.get_by_id(session, document_id, user_id)
        if doc is None:
            raise DocumentNotFoundError("Document not found")
        return doc

    @staticmethod
    async def get_browser_index_document(
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Document:
        doc = await DocumentRepository.get_by_id(
            session, document_id, user_id, for_update=for_update
        )
        if doc is None:
            raise DocumentNotFoundError("Document not found")
        if doc.status != "ready":
            raise DocumentNotReadyError("Document needs to finish text extraction before indexing")
        return doc

    @staticmethod
    async def link_factsheet_fund(
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        scheme_code: int,
    ) -> Document:
        """Associate an owned factsheet with a scheme while preserving its indexed text."""
        doc = await DocumentRepository.get_by_id(session, document_id, user_id, for_update=True)
        if doc is None:
            raise DocumentNotFoundError("Document not found")
        if doc.doc_type != "factsheet":
            raise ValidationError("Only factsheets can be linked for fund overlap")
        fund = await FundRepository.get_by_scheme_code(session, scheme_code)
        if fund is None:
            raise FundNotFoundError("Fund scheme not found")
        doc.fund = fund
        await session.flush()
        return doc

    @staticmethod
    async def delete_document(
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        """Delete user-owned document or raise DocumentNotFoundError (404)."""
        deleted = await DocumentRepository.delete_document(session, document_id, user_id)
        if not deleted:
            raise DocumentNotFoundError("Document not found")
        await session.commit()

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
        """List chunks for a ready user document; rejects non-ready documents with 409."""
        doc = await DocumentService.get_document(session, document_id, user_id)
        if doc.status != "ready":
            raise DocumentNotReadyError(
                f"Document is in '{doc.status}' state and chunks are not available yet",
                details={"status": doc.status},
            )
        return await DocumentRepository.list_chunks(
            session, document_id, user_id, page=page, limit=limit, offset=offset
        )

    @staticmethod
    async def prepare_embed_document(
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        embedder: EmbeddingClient | None,
    ) -> Document:
        """Validate ownership, provider configuration, ready status, and model compatibility."""
        if embedder is None:
            raise EmbeddingsNotConfiguredError("No embedding provider configured on this server.")
        doc = await DocumentService.get_document(session, document_id, user_id)
        if doc.status != "ready":
            raise DocumentNotReadyError(
                f"Document is '{doc.status}' and must be 'ready' before embedding",
                details={"status": doc.status},
            )
        await IngestService.assert_compatible_embedding_model(session, embedder.model_name)
        return doc

    @staticmethod
    async def get_status(
        session: AsyncSession,
        user_id: uuid.UUID,
        settings: Settings | None = None,
    ) -> dict[str, Any]:
        """Return embedding configuration, retrieval mode, counts, and limits for user."""
        active_settings = settings or get_settings()
        provider = (active_settings.EMBEDDING_PROVIDER or "none").strip().lower()
        model = active_settings.EMBEDDING_MODEL
        if provider == "fake" and not model:
            model = "fake-hash-64"

        (
            docs_ready,
            chunks_total,
            chunks_embedded,
            browser_count,
        ) = await DocumentRepository.get_status_counts(session, user_id)
        retrieval_mode = (
            "hybrid" if (provider != "none" and chunks_embedded > 0) else "keyword_only"
        )

        return {
            "embedding_provider": provider,
            "embedding_model": model,
            "retrieval_mode": retrieval_mode,
            "documents_ready": docs_ready,
            "chunks_total": chunks_total,
            "chunks_embedded": chunks_embedded,
            "browser_embedding": {
                "model": BROWSER_EMBEDDING_MODEL,
                "chunks_embedded": browser_count,
            },
            "limits": {
                "max_bytes": DOCUMENT_MAX_BYTES,
                "max_pages": DOCUMENT_MAX_PAGES,
                "max_chunks": DOCUMENT_MAX_CHUNKS,
                "max_documents_per_user": MAX_DOCUMENTS_PER_USER,
                "max_chunks_per_user": MAX_CHUNKS_PER_USER,
                "uploads_per_hour": DOCUMENT_UPLOADS_PER_HOUR,
            },
        }
