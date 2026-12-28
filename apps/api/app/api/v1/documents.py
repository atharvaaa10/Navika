"""REST API routes for private user-uploaded fund documents, chunk inspection, and hybrid search."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

import redis.asyncio as redis_async
from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingClient
from app.api.deps import (
    CurrentUser,
    get_clock,
    get_db_session,
    get_embedding_client,
    get_redis_client,
)
from app.core.constants import DOCUMENT_SEARCH_PER_MIN
from app.core.errors import RateLimitedError, ValidationError
from app.core.logging import get_logger
from app.models.document import Document
from app.repositories.documents import DocumentRepository
from app.schemas.documents import (
    BrowserEmbeddingsBatch,
    BrowserEmbeddingStatus,
    BrowserIndexBatch,
    BrowserIndexChunk,
    BrowserIndexProgress,
    DocumentChunkListResponse,
    DocumentChunkResponse,
    DocumentFundSummary,
    DocumentFundUpdate,
    DocumentLimitsResponse,
    DocumentListResponse,
    DocumentSearchFlagsResponse,
    DocumentSearchPassageResponse,
    DocumentSearchRequest,
    DocumentSearchResponse,
    DocumentStatusResponse,
    DocumentSummaryResponse,
    PassageScoresResponse,
)
from app.schemas.envelope import SuccessEnvelope
from app.services.document_service import DocumentService
from app.services.rate_limit import check_rate_limit
from app.services.retrieval import RetrievalService
from app.workers.tasks import embed_document, process_document

router = APIRouter(prefix="/documents", tags=["documents"])
logger = get_logger("api.documents")


def _serialize_document(doc: Document, browser_chunks_embedded: int = 0) -> DocumentSummaryResponse:
    fund_summary = None
    if doc.fund is not None:
        fund_summary = DocumentFundSummary(scheme_code=doc.fund.scheme_code, name=doc.fund.name)
    return DocumentSummaryResponse(
        id=doc.id,
        title=doc.title,
        doc_type=doc.doc_type,
        fund=fund_summary,
        as_of_date=doc.as_of_date,
        filename=doc.filename,
        file_size=doc.file_size,
        page_count=doc.page_count,
        status=doc.status,
        failure_code=doc.failure_code,
        chunk_count=doc.chunk_count,
        embedding_status=doc.embedding_status,
        embedding_model=doc.embedding_model,
        browser_chunks_embedded=browser_chunks_embedded,
        created_at=doc.created_at,
    )


class _DefaultDispatcher:
    def dispatch_process(self, document_id: str) -> None:
        try:
            process_document.delay(document_id)
        except Exception as exc:
            logger.warning(
                "document_process_enqueue_failed",
                document_id=document_id,
                error_type=type(exc).__name__,
            )

    def dispatch_embed(self, document_id: str) -> None:
        try:
            embed_document.delay(document_id)
        except Exception as exc:
            logger.warning(
                "document_embed_enqueue_failed",
                document_id=document_id,
                error_type=type(exc).__name__,
            )


def get_task_dispatcher() -> _DefaultDispatcher:
    """Dependency returning document Celery task dispatcher (overridable in tests)."""
    return _DefaultDispatcher()


@router.get(
    "/status",
    response_model=SuccessEnvelope[DocumentStatusResponse],
    summary="Get document RAG status, embedding configuration, and limits",
)
async def get_documents_status(
    current_user: CurrentUser,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SuccessEnvelope[DocumentStatusResponse]:
    """Return server embedding status, active retrieval mode, and user document/chunk counts."""
    response.headers["Cache-Control"] = "no-store"
    raw = await DocumentService.get_status(session, current_user.id)
    return SuccessEnvelope(
        data=DocumentStatusResponse(
            embedding_provider=raw["embedding_provider"],
            embedding_model=raw["embedding_model"],
            retrieval_mode=raw["retrieval_mode"],
            documents_ready=raw["documents_ready"],
            chunks_total=raw["chunks_total"],
            chunks_embedded=raw["chunks_embedded"],
            browser_embedding=BrowserEmbeddingStatus(**raw["browser_embedding"]),
            limits=DocumentLimitsResponse(**raw["limits"]),
        )
    )


@router.post(
    "/search",
    response_model=SuccessEnvelope[DocumentSearchResponse],
    summary="Hybrid search over the user's ready fund documents",
)
async def search_documents(
    payload: DocumentSearchRequest,
    current_user: CurrentUser,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    embedder: Annotated[EmbeddingClient | None, Depends(get_embedding_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[DocumentSearchResponse]:
    """Search user documents via Postgres FTS + pgvector RRF fusion without invoking the LLM."""
    response.headers["Cache-Control"] = "no-store"
    rl_res = await check_rate_limit(
        redis_client,
        prefix="doc_search",
        identifier=str(current_user.id),
        limit=DOCUMENT_SEARCH_PER_MIN,
        window_seconds=60,
        now_timestamp=int(clock.timestamp()),
    )
    if not rl_res.allowed:
        raise RateLimitedError(
            "Document search rate limit exceeded. Please wait.",
            retry_after=rl_res.retry_after,
        )

    outcome = await RetrievalService.search(
        session,
        user_id=current_user.id,
        query=payload.query,
        scheme_code=payload.scheme_code,
        document_id=payload.document_id,
        doc_type=payload.doc_type,
        limit=payload.limit,
        embedder=embedder,
        browser_embedding=payload.browser_embedding,
    )
    return SuccessEnvelope(
        data=DocumentSearchResponse(
            retrieval_mode=outcome.retrieval_mode,
            reason=outcome.reason,
            flags=DocumentSearchFlagsResponse(embedding_unavailable=outcome.embedding_unavailable),
            passages=[
                DocumentSearchPassageResponse(
                    chunk_id=p.chunk_id,
                    document_id=p.document_id,
                    title=p.title,
                    doc_type=p.doc_type,
                    scheme_code=p.scheme_code,
                    fund_name=p.fund_name,
                    as_of_date=p.as_of_date,
                    page=p.page,
                    section=p.section,
                    chunk_type=p.chunk_type,
                    text=p.text,
                    scores=PassageScoresResponse(
                        rrf=p.rrf_score,
                        cosine=p.cosine_score,
                        keyword_overlap=p.keyword_overlap,
                    ),
                )
                for p in outcome.passages
            ],
        )
    )


@router.post(
    "",
    response_model=SuccessEnvelope[DocumentSummaryResponse],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload a PDF fund document for background parsing and indexing",
)
async def upload_document(
    response: Response,
    current_user: CurrentUser,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
    dispatcher: Annotated[_DefaultDispatcher, Depends(get_task_dispatcher)],
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    doc_type: str = Form(default="factsheet"),
    scheme_code: int | None = Form(default=None),
    as_of_date: date | None = Form(default=None),
) -> SuccessEnvelope[DocumentSummaryResponse]:
    """Validate uploaded PDF bytes, stage in Postgres, and enqueue background ingestion."""
    response.headers["Cache-Control"] = "no-store"
    raw_bytes = await file.read()
    doc = await DocumentService.upload_document(
        session,
        redis_client,
        user_id=current_user.id,
        file_bytes=raw_bytes,
        filename=file.filename,
        title=title,
        doc_type=doc_type,
        scheme_code=scheme_code,
        as_of_date=as_of_date,
        clock=clock,
    )
    dispatcher.dispatch_process(str(doc.id))
    return SuccessEnvelope(data=_serialize_document(doc))


@router.get(
    "",
    response_model=SuccessEnvelope[DocumentListResponse],
    summary="List user-owned documents newest first",
)
async def list_documents(
    current_user: CurrentUser,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status_filter: str | None = Query(default=None, alias="status"),
    scheme_code: int | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> SuccessEnvelope[DocumentListResponse]:
    """List uploaded documents belonging to the authenticated user."""
    response.headers["Cache-Control"] = "no-store"
    docs, has_more = await DocumentService.list_documents(
        session,
        current_user.id,
        status_filter=status_filter,
        scheme_code=scheme_code,
        limit=limit,
        offset=offset,
    )
    counts = await DocumentRepository.browser_embedding_counts(
        session, current_user.id, [doc.id for doc in docs]
    )
    return SuccessEnvelope(
        data=DocumentListResponse(
            items=[_serialize_document(d, counts.get(d.id, 0)) for d in docs],
            has_more=has_more,
        )
    )


@router.get(
    "/{document_id}",
    response_model=SuccessEnvelope[DocumentSummaryResponse],
    summary="Get document status and metadata",
)
async def get_document(
    document_id: UUID,
    current_user: CurrentUser,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SuccessEnvelope[DocumentSummaryResponse]:
    """Fetch metadata for a single user-owned document (404 otherwise)."""
    response.headers["Cache-Control"] = "no-store"
    doc = await DocumentService.get_document(session, document_id, current_user.id)
    counts = await DocumentRepository.browser_embedding_counts(session, current_user.id, [doc.id])
    return SuccessEnvelope(data=_serialize_document(doc, counts.get(doc.id, 0)))


@router.patch("/{document_id}/fund", response_model=SuccessEnvelope[DocumentSummaryResponse])
async def link_factsheet_fund(
    document_id: UUID,
    payload: DocumentFundUpdate,
    current_user: CurrentUser,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SuccessEnvelope[DocumentSummaryResponse]:
    response.headers["Cache-Control"] = "no-store"
    doc = await DocumentService.link_factsheet_fund(
        session, document_id, current_user.id, payload.scheme_code
    )
    counts = await DocumentRepository.browser_embedding_counts(session, current_user.id, [doc.id])
    result = _serialize_document(doc, counts.get(doc.id, 0))
    await session.commit()
    return SuccessEnvelope(data=result)


@router.delete(
    "/{document_id}",
    response_model=SuccessEnvelope[dict[str, bool]],
    summary="Delete a user document and all extracted chunks",
)
async def delete_document(
    document_id: UUID,
    current_user: CurrentUser,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SuccessEnvelope[dict[str, bool]]:
    """Delete user-owned document, cascading chunks and staging bytes."""
    response.headers["Cache-Control"] = "no-store"
    await DocumentService.delete_document(session, document_id, current_user.id)
    return SuccessEnvelope(data={"deleted": True})


@router.get(
    "/{document_id}/chunks",
    response_model=SuccessEnvelope[DocumentChunkListResponse],
    summary="Inspect extracted chunks for a ready document",
)
async def list_document_chunks(
    document_id: UUID,
    current_user: CurrentUser,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> SuccessEnvelope[DocumentChunkListResponse]:
    """Return ordered extracted chunks for a ready document."""
    response.headers["Cache-Control"] = "no-store"
    chunks, has_more = await DocumentService.list_chunks(
        session,
        document_id,
        current_user.id,
        page=page,
        limit=limit,
        offset=offset,
    )
    return SuccessEnvelope(
        data=DocumentChunkListResponse(
            items=[
                DocumentChunkResponse(
                    chunk_index=c.chunk_index,
                    page_number=c.page_number,
                    chunk_type=c.chunk_type,
                    section=c.section,
                    text=c.content,
                    char_count=c.char_count,
                    has_embedding=c.embedding is not None or c.browser_embedding is not None,
                )
                for c in chunks
            ],
            has_more=has_more,
        )
    )


@router.get("/{document_id}/browser-embeddings", response_model=SuccessEnvelope[BrowserIndexBatch])
async def get_browser_index_batch(
    document_id: UUID,
    current_user: CurrentUser,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SuccessEnvelope[BrowserIndexBatch]:
    """Return up to one batch of own document chunks needing browser embeddings."""
    response.headers["Cache-Control"] = "no-store"
    await DocumentService.get_browser_index_document(session, document_id, current_user.id)
    chunks = await DocumentRepository.pending_browser_chunks(session, current_user.id, document_id)
    return SuccessEnvelope(
        data=BrowserIndexBatch(
            items=[
                BrowserIndexChunk(
                    id=c.id, chunk_type=c.chunk_type, section=c.section, text=c.content
                )
                for c in chunks
            ]
        )
    )


@router.put(
    "/{document_id}/browser-embeddings", response_model=SuccessEnvelope[BrowserIndexProgress]
)
async def save_browser_index_batch(
    document_id: UUID,
    payload: BrowserEmbeddingsBatch,
    current_user: CurrentUser,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[redis_async.Redis, Depends(get_redis_client)],
    clock: Annotated[datetime, Depends(get_clock)],
) -> SuccessEnvelope[BrowserIndexProgress]:
    """Save validated browser vectors for one owned document atomically."""
    response.headers["Cache-Control"] = "no-store"
    rate = await check_rate_limit(
        redis_client,
        prefix="doc_browser_index",
        identifier=str(current_user.id),
        limit=180,
        window_seconds=60,
        now_timestamp=int(clock.timestamp()),
    )
    if not rate.allowed:
        raise RateLimitedError(
            "Document indexing is busy. Please wait.", retry_after=rate.retry_after
        )

    vectors = {item.chunk_id: (item.vector, item.passages) for item in payload.items}
    if len(vectors) != len(payload.items):
        raise ValidationError("Each chunk can only occur once per batch")
    await DocumentService.get_browser_index_document(
        session, document_id, current_user.id, for_update=True
    )
    saved = await DocumentRepository.save_browser_embeddings(
        session, current_user.id, document_id, vectors
    )
    if not saved:
        raise ValidationError("The chunks in this batch do not belong to this document")
    counts = await DocumentRepository.browser_embedding_counts(
        session, current_user.id, [document_id]
    )
    await session.commit()
    return SuccessEnvelope(data=BrowserIndexProgress(chunks_embedded=counts.get(document_id, 0)))


@router.post(
    "/{document_id}/embed",
    response_model=SuccessEnvelope[DocumentSummaryResponse],
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start or retry embedding generation for one document",
)
async def trigger_embed_document(
    document_id: UUID,
    current_user: CurrentUser,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    embedder: Annotated[EmbeddingClient | None, Depends(get_embedding_client)],
    dispatcher: Annotated[_DefaultDispatcher, Depends(get_task_dispatcher)],
) -> SuccessEnvelope[DocumentSummaryResponse]:
    """Validate readiness and embedding configuration, then enqueue embedding worker task."""
    response.headers["Cache-Control"] = "no-store"
    doc = await DocumentService.prepare_embed_document(
        session, document_id, current_user.id, embedder
    )
    dispatcher.dispatch_embed(str(doc.id))
    return SuccessEnvelope(data=_serialize_document(doc))
