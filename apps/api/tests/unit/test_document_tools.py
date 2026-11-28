"""Unit tests for RAG assistant tool schemas, per-request numbering, and metadata scoping."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.ai.tools.documents import (
    ListDocumentsArgs,
    SearchDocumentsArgs,
    handle_search_documents,
)
from app.ai.tools.registry import ToolContext
from app.core.config import Settings
from app.services.retrieval import RetrievalOutcome
from app.services.retrieval_rank import RankedPassage


def test_document_tool_args_validation() -> None:
    with pytest.raises(ValidationError):
        SearchDocumentsArgs(query="ter", user_id="forbid-me")  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        SearchDocumentsArgs(query="ter", limit=9)
    with pytest.raises(ValidationError):
        ListDocumentsArgs(limit=50)


@pytest.mark.asyncio
async def test_handle_search_documents_assigns_monotonic_numbers_across_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_search(*_args: object, **_kwargs: object) -> RetrievalOutcome:
        doc_id = uuid4()
        return RetrievalOutcome(
            retrieval_mode="hybrid",
            reason=None,
            embedding_unavailable=False,
            passages=[
                RankedPassage(
                    chunk_id=uuid4(),
                    document_id=doc_id,
                    title="Factsheet A",
                    doc_type="factsheet",
                    scheme_code=999101,
                    fund_name="Growth",
                    as_of_date=None,
                    page=1,
                    chunk_index=0,
                    section="Overview",
                    chunk_type="text",
                    text="Passage content",
                    rrf_score="0.032000",
                    cosine_score="0.8000",
                    keyword_overlap="1.0000",
                    _rrf_raw=0.032,
                    _cosine_raw=0.8,
                )
            ],
        )

    from app.services import retrieval as ret_mod

    monkeypatch.setattr(ret_mod.RetrievalService, "search", fake_search)

    class DummyFactory:
        def __call__(self) -> object:
            class _Ctx:
                async def __aenter__(self) -> SimpleNamespace:
                    return SimpleNamespace()

                async def __aexit__(self, *_exc: object) -> bool:
                    return False

            return _Ctx()

    ctx = ToolContext(
        user_id=uuid4(),
        session_factory=DummyFactory(),  # type: ignore[arg-type]
        clock=datetime(2026, 11, 28, tzinfo=UTC),
        settings=Settings(),
    )

    res1 = await handle_search_documents(SearchDocumentsArgs(query="exit load"), ctx)
    res2 = await handle_search_documents(SearchDocumentsArgs(query="ter"), ctx)

    assert res1["untrusted"] is True
    assert res1["passages"][0]["n"] == 1
    assert res2["passages"][0]["n"] == 2
    assert [p["n"] for p in ctx.collected_passages] == [1, 2]
