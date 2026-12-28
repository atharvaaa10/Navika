"""Pydantic schemas for Document RAG endpoints."""

from datetime import date, datetime
from math import hypot
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, FiniteFloat, field_validator

from app.core.constants import (
    BROWSER_EMBEDDING_BATCH_SIZE,
    BROWSER_EMBEDDING_DIMENSIONS,
    BROWSER_EMBEDDING_MODEL,
    BROWSER_EMBEDDING_PASSAGE_LIMIT,
    RETRIEVAL_RESULT_LIMIT_MAX,
)
from app.services.search_query import DOC_QUERY_MAX_CHARS


class DocumentFundSummary(BaseModel):
    """Linked fund metadata shown on document summaries."""

    scheme_code: int
    name: str


class DocumentSummaryResponse(BaseModel):
    """Metadata summary for an uploaded user document."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    doc_type: str
    fund: DocumentFundSummary | None = None
    as_of_date: date | None = None
    filename: str
    file_size: int
    page_count: int | None = None
    status: str
    failure_code: str | None = None
    chunk_count: int
    embedding_status: str
    embedding_model: str | None = None
    browser_chunks_embedded: int = 0
    created_at: datetime


class DocumentListResponse(BaseModel):
    """Paginated list of user documents."""

    items: list[DocumentSummaryResponse]
    has_more: bool


class DocumentFundUpdate(BaseModel):
    scheme_code: int = Field(gt=0, le=2_147_483_647)


class DocumentChunkResponse(BaseModel):
    """Inspectable chunk row returned by GET /documents/{id}/chunks."""

    chunk_index: int
    page_number: int
    chunk_type: str
    section: str | None = None
    text: str
    char_count: int
    has_embedding: bool


class DocumentChunkListResponse(BaseModel):
    """Paginated chunk list for a ready document."""

    items: list[DocumentChunkResponse]
    has_more: bool


def _normalized_vector(vector: list[float]) -> list[float]:
    if not 0.99 <= hypot(*vector) <= 1.01:
        raise ValueError("Embedding must be a normalized vector")
    return vector


BrowserVector = Annotated[
    list[FiniteFloat],
    Field(min_length=BROWSER_EMBEDDING_DIMENSIONS, max_length=BROWSER_EMBEDDING_DIMENSIONS),
    AfterValidator(_normalized_vector),
]


class BrowserModelRequest(BaseModel):
    model: str = Field(max_length=80)

    @field_validator("model")
    @classmethod
    def validate_model(cls, model: str) -> str:
        if model != BROWSER_EMBEDDING_MODEL:
            raise ValueError("Browser embedding model does not match the supported version")
        return model


class BrowserQueryEmbedding(BrowserModelRequest):
    vector: BrowserVector


class BrowserEmbeddingItem(BaseModel):
    chunk_id: UUID
    vector: BrowserVector
    passages: list[BrowserVector] = Field(
        default_factory=list, max_length=BROWSER_EMBEDDING_PASSAGE_LIMIT
    )


class BrowserEmbeddingsBatch(BrowserModelRequest):
    items: list[BrowserEmbeddingItem] = Field(min_length=1, max_length=BROWSER_EMBEDDING_BATCH_SIZE)


class BrowserIndexChunk(BaseModel):
    id: UUID
    chunk_type: str
    section: str | None = None
    text: str


class BrowserIndexBatch(BaseModel):
    items: list[BrowserIndexChunk]


class BrowserIndexProgress(BaseModel):
    chunks_embedded: int


class DocumentSearchRequest(BaseModel):
    """Search query payload for POST /documents/search."""

    query: str = Field(..., min_length=1, max_length=DOC_QUERY_MAX_CHARS)
    scheme_code: int | None = None
    document_id: UUID | None = None
    doc_type: Literal["factsheet", "scheme_document", "other"] | None = None
    browser_embedding: BrowserQueryEmbedding | None = None
    limit: int = Field(default=4, ge=1, le=RETRIEVAL_RESULT_LIMIT_MAX)


class PassageScoresResponse(BaseModel):
    """String-formatted retrieval scores."""

    rrf: str
    cosine: str | None = None
    keyword_overlap: str


class DocumentSearchPassageResponse(BaseModel):
    """Single retrieved passage from hybrid document search."""

    chunk_id: UUID
    document_id: UUID
    title: str
    doc_type: str
    scheme_code: int | None = None
    fund_name: str | None = None
    as_of_date: date | None = None
    page: int
    section: str | None = None
    chunk_type: str
    text: str
    scores: PassageScoresResponse


class DocumentSearchFlagsResponse(BaseModel):
    """Status flags indicating retrieval degradation when embedding provider failed."""

    embedding_unavailable: bool


class DocumentSearchResponse(BaseModel):
    """Response from POST /documents/search."""

    retrieval_mode: str
    reason: str | None = None
    flags: DocumentSearchFlagsResponse
    passages: list[DocumentSearchPassageResponse]


class DocumentLimitsResponse(BaseModel):
    """Configured file and quota limits for document uploads."""

    max_bytes: int
    max_pages: int
    max_chunks: int
    max_documents_per_user: int
    max_chunks_per_user: int
    uploads_per_hour: int


class BrowserEmbeddingStatus(BaseModel):
    model: str
    chunks_embedded: int


class DocumentStatusResponse(BaseModel):
    """Global embedding config and per-user document/chunk readiness summary."""

    embedding_provider: str
    embedding_model: str | None = None
    retrieval_mode: str
    documents_ready: int
    chunks_total: int
    chunks_embedded: int
    browser_embedding: BrowserEmbeddingStatus
    limits: DocumentLimitsResponse
