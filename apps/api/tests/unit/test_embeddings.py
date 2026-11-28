"""Unit tests for FakeEmbedder and OpenAICompatEmbedder with MockTransport."""

import json
import math

import httpx
import pytest

from app.ai.embeddings import (
    FAKE_EMBEDDING_DIMS,
    EmbeddingError,
    FakeEmbedder,
    OpenAICompatEmbedder,
)


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


@pytest.mark.asyncio
async def test_fake_embedder_deterministic_normalized_and_semantically_coherent() -> None:
    embedder = FakeEmbedder(doc_prefix="doc: ", query_prefix="query: ")
    res = await embedder.embed(
        [
            "Exit load is 1% if redeemed within 12 months",
            "Macaulay duration is 6.2 years for gilt securities",
        ],
        kind="document",
    )
    assert len(res.vectors) == 2
    assert len(res.vectors[0]) == FAKE_EMBEDDING_DIMS
    norm = math.sqrt(sum(v * v for v in res.vectors[0]))
    assert abs(norm - 1.0) < 1e-6

    q_res = await embedder.embed(["exit load 12 months"], kind="query")
    sim_exit = _cosine(q_res.vectors[0], res.vectors[0])
    sim_duration = _cosine(q_res.vectors[0], res.vectors[1])
    assert sim_exit > sim_duration

    empty_res = await embedder.embed([])
    assert empty_res.vectors == []
    assert empty_res.usage_tokens == 0


@pytest.mark.asyncio
async def test_openai_compat_embedder_batching_retries_and_index_ordering() -> None:
    seen_payloads: list[dict[str, object]] = []
    seen_headers: list[str | None] = []
    sleeps: list[float] = []
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        seen_headers.append(request.headers.get("authorization"))
        payload = json.loads(request.content.decode("utf-8"))
        seen_payloads.append(payload)

        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "1"})

        inputs = payload["input"]
        # Return reverse index order to assert sorting by index
        data = [
            {"index": i, "embedding": [float(i + 1), 0.0, 0.0]}
            for i in reversed(range(len(inputs)))
        ]
        return httpx.Response(200, json={"data": data, "usage": {"total_tokens": 15}})

    async def fake_sleep(sec: float) -> None:
        sleeps.append(sec)

    embedder = OpenAICompatEmbedder(
        base_url="http://localhost:11434/v1/",
        model="nomic-embed-text",
        api_key="test-key",
        dimensions=3,
        doc_prefix="search_document: ",
        query_prefix="search_query: ",
        batch_size=2,
        max_retries=2,
        transport=httpx.MockTransport(handler),
        sleep_fn=fake_sleep,
    )

    result = await embedder.embed(["alpha", "beta", "gamma"], kind="document")
    assert result.model == "nomic-embed-text"
    assert len(result.vectors) == 3
    assert result.vectors[0] == [1.0, 0.0, 0.0]
    assert result.vectors[1] == [2.0, 0.0, 0.0]
    assert result.usage_tokens == 30
    assert sleeps == [1.0]
    assert seen_headers[0] == "Bearer test-key"
    assert seen_payloads[1]["input"] == ["search_document: alpha", "search_document: beta"]


@pytest.mark.asyncio
async def test_openai_compat_embedder_raises_on_400_and_dimension_mismatch() -> None:
    def bad_status(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "bad model"})

    embedder_bad = OpenAICompatEmbedder(
        base_url="http://localhost:11434/v1",
        model="bad",
        transport=httpx.MockTransport(bad_status),
    )
    with pytest.raises(EmbeddingError):
        await embedder_bad.embed(["hello"])

    batch_calls = 0

    def mismatched_dims(req: httpx.Request) -> httpx.Response:
        nonlocal batch_calls
        batch_calls += 1
        vec = [1.0, 2.0] if batch_calls == 1 else [1.0, 2.0, 3.0]
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": vec}]})

    embedder_dim = OpenAICompatEmbedder(
        base_url="http://localhost:11434/v1",
        model="m",
        batch_size=1,
        transport=httpx.MockTransport(mismatched_dims),
    )
    with pytest.raises(EmbeddingError):
        await embedder_dim.embed(["one", "two"])
