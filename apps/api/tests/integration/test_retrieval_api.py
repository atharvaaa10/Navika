"""Integration tests for hybrid & keyword retrieval, expected.json fixtures, authz, and degradation."""

import json
from pathlib import Path
from typing import cast
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingError, EmbeddingResult, FakeEmbedder
from app.api.deps import get_embedding_client
from app.api.v1.documents import get_task_dispatcher
from app.core.constants import BROWSER_EMBEDDING_DIMENSIONS, BROWSER_EMBEDDING_MODEL
from app.core.synthetic_funds import SYNTHETIC_DEBT_FUND, SYNTHETIC_VALUATION_FUND
from app.services.ingest_service import IngestService

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "docs"


class _NoopDispatcher:
    def dispatch_process(self, document_id: str) -> None:
        pass

    def dispatch_embed(self, document_id: str) -> None:
        pass


class _FailingEmbedder:
    @property
    def model_name(self) -> str:
        return "failing-model"

    async def embed(self, texts: list[str], *, kind: str = "document") -> EmbeddingResult:
        raise EmbeddingError("Simulated embedding provider outage")


async def _reg(client: AsyncClient, email: str) -> dict[str, str]:
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!"},
    )
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


@pytest.mark.asyncio
async def test_retrieval_expected_questions_keyword_hybrid_degradation_and_isolation(
    client: AsyncClient, test_session: AsyncSession, seed_synthetic_funds: object
) -> None:
    expected = json.loads((FIXTURES_DIR / "expected.json").read_text(encoding="utf-8"))

    user1_headers = await _reg(client, "ret_u1@example.com")
    user2_headers = await _reg(client, "ret_u2@example.com")

    test_app = cast(FastAPI, client._transport.app)  # type: ignore[attr-defined]
    prev_disp = test_app.dependency_overrides.get(get_task_dispatcher)
    prev_emb = test_app.dependency_overrides.get(get_embedding_client)
    test_app.dependency_overrides[get_task_dispatcher] = lambda: _NoopDispatcher()
    try:
        growth_bytes = (FIXTURES_DIR / "synthetic-growth-factsheet.pdf").read_bytes()
        debt_bytes = (FIXTURES_DIR / "synthetic-debt-factsheet.pdf").read_bytes()

        rg = await client.post(
            "/api/v1/documents",
            headers=user1_headers,
            files={"file": ("synthetic-growth-factsheet.pdf", growth_bytes, "application/pdf")},
            data={
                "title": "Synthetic Growth Factsheet",
                "scheme_code": str(SYNTHETIC_VALUATION_FUND.scheme_code),
                "as_of_date": "2026-10-31",
            },
        )
        rd = await client.post(
            "/api/v1/documents",
            headers=user1_headers,
            files={"file": ("synthetic-debt-factsheet.pdf", debt_bytes, "application/pdf")},
            data={
                "title": "Synthetic Debt Factsheet",
                "scheme_code": str(SYNTHETIC_DEBT_FUND.scheme_code),
                "as_of_date": "2026-10-31",
            },
        )
        doc_g_id = rg.json()["data"]["id"]
        doc_d_id = rd.json()["data"]["id"]

        embedder = FakeEmbedder()
        for did in (doc_g_id, doc_d_id):
            await IngestService.process_document(test_session, UUID(did))
            await IngestService.embed_document_chunks(test_session, UUID(did), embedder)

        # Evaluate expected.json in BOTH modes: keyword-only and hybrid
        for mode_name, dep_fn in (
            ("keyword_only", lambda: None),
            ("hybrid", lambda: embedder),
        ):
            test_app.dependency_overrides[get_embedding_client] = dep_fn
            for q in expected["questions"]:
                active_headers = user2_headers if q.get("no_documents") else user1_headers
                payload: dict[str, object] = {"query": q["query"]}
                if q.get("scheme_code") is not None:
                    payload["scheme_code"] = q["scheme_code"]

                resp = await client.post(
                    "/api/v1/documents/search",
                    headers=active_headers,
                    json=payload,
                )
                assert resp.status_code == 200, q["id"]
                data = resp.json()["data"]
                assert data["reason"] == q["expected_reason"], f"{mode_name} {q['id']}"

                passages = data["passages"]
                if q.get("expected_passages_count") == 0:
                    assert passages == [], f"{mode_name} {q['id']}"
                else:
                    assert len(passages) > 0, f"{mode_name} {q['id']}"
                    top_texts = "\n".join(p["text"] for p in passages)
                    if "expected_substring" in q:
                        assert q["expected_substring"] in top_texts, f"{mode_name} {q['id']}"
                    if "expected_all_substrings" in q:
                        for sub in q["expected_all_substrings"]:
                            assert sub in top_texts, f"{mode_name} {q['id']}: missing {sub}"
                    if "expected_page" in q:
                        assert any(p["page"] == q["expected_page"] for p in passages)
                    if "expected_chunk_type" in q:
                        assert any(p["chunk_type"] == q["expected_chunk_type"] for p in passages)
                    if "excluded_fixture" in q:
                        for p in passages:
                            assert p["scheme_code"] == q["scheme_code"]

        # Embedding provider failure degrades gracefully to keyword_only
        test_app.dependency_overrides[get_embedding_client] = lambda: _FailingEmbedder()
        deg = await client.post(
            "/api/v1/documents/search",
            headers=user1_headers,
            json={"query": "exit load Synthetic Growth"},
        )
        assert deg.status_code == 200
        assert deg.json()["data"]["retrieval_mode"] == "keyword_only"
        assert deg.json()["data"]["flags"]["embedding_unavailable"] is True
        assert len(deg.json()["data"]["passages"]) > 0

        # Hostile SQL/operator query handled safely
        hostile_res = await client.post(
            "/api/v1/documents/search",
            headers=user1_headers,
            json={"query": "exit' OR 1=1; -- (load) & !"},
        )
        assert hostile_res.status_code == 200

        # Cross-user 404 isolation across every single document route
        for method, path in (
            ("GET", f"/api/v1/documents/{doc_g_id}"),
            ("DELETE", f"/api/v1/documents/{doc_g_id}"),
            ("GET", f"/api/v1/documents/{doc_g_id}/chunks"),
            ("POST", f"/api/v1/documents/{doc_g_id}/embed"),
        ):
            r_iso = await client.request(method, path, headers=user2_headers)
            assert r_iso.status_code == 404, f"{method} {path}"
            assert r_iso.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"

        # 401 unauthenticated
        r_unauth = await client.get("/api/v1/documents")
        assert r_unauth.status_code == 401
    finally:
        for dep, prev in ((get_task_dispatcher, prev_disp), (get_embedding_client, prev_emb)):
            if prev is None:
                test_app.dependency_overrides.pop(dep, None)
            else:
                test_app.dependency_overrides[dep] = prev


@pytest.mark.asyncio
async def test_browser_embeddings_match_focused_passages_and_stay_account_scoped(
    client: AsyncClient,
    test_session: AsyncSession,
) -> None:
    owner = await _reg(client, "browser_owner@example.com")
    stranger = await _reg(client, "browser_reader@example.com")
    test_app = cast(FastAPI, client._transport.app)  # type: ignore[attr-defined]
    test_app.dependency_overrides[get_task_dispatcher] = lambda: _NoopDispatcher()
    test_app.dependency_overrides[get_embedding_client] = lambda: None

    try:
        pdf = (FIXTURES_DIR / "synthetic-growth-factsheet.pdf").read_bytes()
        uploaded = await client.post(
            "/api/v1/documents",
            headers=owner,
            files={"file": ("growth.pdf", pdf, "application/pdf")},
        )
        assert uploaded.status_code == 202
        document_id = uploaded.json()["data"]["id"]
        await IngestService.process_document(test_session, UUID(document_id))

        index_path = f"/api/v1/documents/{document_id}/browser-embeddings"
        pending = await client.get(index_path, headers=owner)
        assert pending.headers["cache-control"] == "no-store"
        target = next(
            item for item in pending.json()["data"]["items"] if "365 days" in item["text"]
        )
        match = [1.0] + [0.0] * (BROWSER_EMBEDDING_DIMENSIONS - 1)
        different = [0.0, 1.0] + [0.0] * (BROWSER_EMBEDDING_DIMENSIONS - 2)
        index_payload = {
            "model": BROWSER_EMBEDDING_MODEL,
            "items": [{"chunk_id": target["id"], "vector": different, "passages": [match]}],
        }

        assert (await client.get(index_path, headers=stranger)).status_code == 404
        assert (
            await client.put(index_path, headers=stranger, json=index_payload)
        ).status_code == 404
        bad = {**index_payload, "items": [{"chunk_id": target["id"], "vector": [0.0] * len(match)}]}
        assert (await client.put(index_path, headers=owner, json=bad)).status_code == 422
        for _ in range(2):
            saved = await client.put(index_path, headers=owner, json=index_payload)
            assert saved.status_code == 200
            assert saved.json()["data"]["chunks_embedded"] == 1

        query: dict[str, object] = {"query": "premature liquidation charge"}
        keyword = await client.post("/api/v1/documents/search", headers=owner, json=query)
        assert keyword.json()["data"]["reason"] == "NO_RELEVANT_DOCUMENTS"
        query["browser_embedding"] = {"model": BROWSER_EMBEDDING_MODEL, "vector": match}
        hybrid = await client.post("/api/v1/documents/search", headers=owner, json=query)
        result = hybrid.json()["data"]
        assert result["retrieval_mode"] == "hybrid"
        assert result["passages"][0]["page"] == 1
        assert "365 days" in result["passages"][0]["text"]

        for headers, payload in ((stranger, query), (owner, {**query, "doc_type": "other"})):
            hidden = await client.post("/api/v1/documents/search", headers=headers, json=payload)
            assert hidden.json()["data"]["reason"] == "NO_DOCUMENTS"
    finally:
        test_app.dependency_overrides.pop(get_task_dispatcher, None)
        test_app.dependency_overrides.pop(get_embedding_client, None)
