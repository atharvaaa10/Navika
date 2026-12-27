"""Hybrid retrieval orchestration (keyword FTS + pgvector + RRF fusion + relevance gate)."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingClient
from app.core.config import Settings, get_settings
from app.core.constants import (
    BROWSER_EMBEDDING_MIN_COSINE,
    PASSAGE_MAX_CHARS,
    RETRIEVAL_CANDIDATES,
    RETRIEVAL_MIN_KEYWORD_OVERLAP,
    RETRIEVAL_RESULT_LIMIT_MAX,
    RRF_K,
)
from app.core.errors import ValidationError
from app.core.logging import get_logger
from app.repositories.documents import DocumentRepository
from app.schemas.documents import BrowserQueryEmbedding
from app.services.retrieval_rank import RankedPassage, apply_relevance_gate, fuse_rrf
from app.services.search_query import (
    DOC_QUERY_MAX_CHARS,
    build_simple_tsquery,
    tokenize_retrieval_query,
)

logger = get_logger("services.retrieval")


@dataclass(frozen=True)
class RetrievalOutcome:
    """Result returned by hybrid search service."""

    retrieval_mode: str  # "hybrid" | "keyword_only"
    reason: str | None  # None | "NO_DOCUMENTS" | "NO_RELEVANT_DOCUMENTS"
    embedding_unavailable: bool
    passages: list[RankedPassage]


class RetrievalService:
    """Executes user-scoped hybrid retrieval with automatic keyword-only degradation."""

    @staticmethod
    async def search(
        session: AsyncSession,
        *,
        user_id: uuid.UUID,
        query: str,
        scheme_code: int | None = None,
        document_id: uuid.UUID | None = None,
        doc_type: str | None = None,
        limit: int = 4,
        embedder: EmbeddingClient | None = None,
        browser_embedding: BrowserQueryEmbedding | None = None,
        settings: Settings | None = None,
    ) -> RetrievalOutcome:
        """Search user's ready documents returning ranked gated passages or refusal reason."""
        active_settings = settings or get_settings()

        if limit < 1 or limit > RETRIEVAL_RESULT_LIMIT_MAX:
            raise ValidationError(
                f"limit must be between 1 and {RETRIEVAL_RESULT_LIMIT_MAX}",
                details={"limit": limit},
            )

        trimmed_query = query[:DOC_QUERY_MAX_CHARS]
        query_tokens = tokenize_retrieval_query(trimmed_query, max_chars=DOC_QUERY_MAX_CHARS)
        tsquery_str = build_simple_tsquery(trimmed_query, max_chars=DOC_QUERY_MAX_CHARS)
        if not query_tokens or not tsquery_str:
            raise ValidationError(
                "Query contains no searchable keywords after stopword removal",
                details={"reason": "empty_query_tokens"},
            )

        # 1. Check whether user has any ready documents matching the scope
        ready_count = await DocumentRepository.count_user_ready_docs(
            session,
            user_id,
            scheme_code=scheme_code,
            document_id=document_id,
            doc_type=doc_type,
        )
        if ready_count == 0:
            return RetrievalOutcome(
                retrieval_mode="keyword_only",
                reason="NO_DOCUMENTS",
                embedding_unavailable=False,
                passages=[],
            )

        # 2. Keyword FTS path (always executes)
        keyword_candidates = await DocumentRepository.search_keyword_candidates(
            session,
            user_id=user_id,
            tsquery_str=tsquery_str,
            scheme_code=scheme_code,
            document_id=document_id,
            doc_type=doc_type,
            limit=RETRIEVAL_CANDIDATES,
        )

        # 3. Vector path (only when embedder is configured and embedded chunks exist)
        vector_candidates = []
        retrieval_mode = "keyword_only"
        embedding_unavailable = False

        browser_model = browser_embedding.model if browser_embedding else None
        if browser_embedding is not None or embedder is not None:
            has_vec = await DocumentRepository.has_embedded_chunks(
                session,
                user_id,
                scheme_code=scheme_code,
                document_id=document_id,
                doc_type=doc_type,
                browser_model=browser_model,
            )
            if has_vec:
                try:
                    vectors = []
                    if browser_embedding is not None:
                        vectors = [browser_embedding.vector]
                    elif embedder is not None:
                        vectors = (await embedder.embed([trimmed_query], kind="query")).vectors
                    if vectors:
                        vector_candidates = await DocumentRepository.search_vector_candidates(
                            session,
                            user_id=user_id,
                            query_vector=vectors[0],
                            scheme_code=scheme_code,
                            document_id=document_id,
                            doc_type=doc_type,
                            browser_model=browser_model,
                            limit=RETRIEVAL_CANDIDATES,
                        )
                        retrieval_mode = "hybrid"
                except Exception as exc:
                    embedding_unavailable = True
                    retrieval_mode = "keyword_only"
                    logger.warning(
                        "retrieval_vector_degraded_to_keyword",
                        error_type=type(exc).__name__,
                        user_id=str(user_id),
                    )

        # 4. RRF fusion
        fused = fuse_rrf(keyword_candidates, vector_candidates, rrf_k=RRF_K)

        # 5. Relevance gate & per-page cap
        min_cosine = (
            BROWSER_EMBEDDING_MIN_COSINE if browser_model else active_settings.RETRIEVAL_MIN_COSINE
        )
        passages = apply_relevance_gate(
            fused,
            query_tokens,
            limit=limit,
            min_keyword_overlap=RETRIEVAL_MIN_KEYWORD_OVERLAP,
            min_cosine=min_cosine,
            max_per_page=3,
            passage_max_chars=PASSAGE_MAX_CHARS,
        )

        if not passages:
            return RetrievalOutcome(
                retrieval_mode=retrieval_mode,
                reason="NO_RELEVANT_DOCUMENTS",
                embedding_unavailable=embedding_unavailable,
                passages=[],
            )

        return RetrievalOutcome(
            retrieval_mode=retrieval_mode,
            reason=None,
            embedding_unavailable=embedding_unavailable,
            passages=passages,
        )


def serialize_passage_dict(p: RankedPassage) -> dict[str, Any]:
    """Serialize RankedPassage to canonical dictionary payload."""
    return {
        "chunk_id": str(p.chunk_id),
        "document_id": str(p.document_id),
        "title": p.title,
        "doc_type": p.doc_type,
        "scheme_code": p.scheme_code,
        "fund_name": p.fund_name,
        "as_of_date": p.as_of_date.isoformat() if p.as_of_date else None,
        "page": p.page,
        "section": p.section,
        "chunk_type": p.chunk_type,
        "text": p.text,
        "scores": {
            "rrf": p.rrf_score,
            "cosine": p.cosine_score,
            "keyword_overlap": p.keyword_overlap,
        },
    }
