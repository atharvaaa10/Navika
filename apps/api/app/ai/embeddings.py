"""Embedding client protocol, deterministic FakeEmbedder, and OpenAI-compatible client."""

import asyncio
import hashlib
import math
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx

from app.core.logging import get_logger

logger = get_logger("ai.embeddings")

FAKE_EMBEDDING_DIMS = 64
_EMBED_TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


class EmbeddingError(Exception):
    """Raised when embedding generation fails or returns malformed output."""


@dataclass(frozen=True)
class EmbeddingResult:
    """Result returned by an EmbeddingClient call."""

    vectors: list[list[float]]
    model: str
    usage_tokens: int | None = None


class EmbeddingClient(Protocol):
    """Provider-neutral async embedding client protocol."""

    @property
    def model_name(self) -> str: ...

    async def embed(
        self,
        texts: list[str],
        *,
        kind: Literal["document", "query"] = "document",
    ) -> EmbeddingResult: ...


class FakeEmbedder:
    """Deterministic local token-hashing embedder (64 dimensions, L2-normalized, zero network)."""

    def __init__(
        self,
        *,
        model: str = "fake-hash-64",
        dimensions: int = FAKE_EMBEDDING_DIMS,
        doc_prefix: str | None = None,
        query_prefix: str | None = None,
        input_max_chars: int = 8000,
    ) -> None:
        self._model = model
        self._dimensions = dimensions
        self._doc_prefix = doc_prefix or ""
        self._query_prefix = query_prefix or ""
        self._input_max_chars = input_max_chars

    @property
    def model_name(self) -> str:
        return self._model

    def _embed_single(self, text: str) -> list[float]:
        vec = [0.0] * self._dimensions
        tokens = _EMBED_TOKEN_RE.findall(text.lower())
        for tok in tokens:
            digest = hashlib.sha256(tok.encode("utf-8")).digest()
            # Map token to 2 hashed buckets with +/- sign to preserve similarity with low collision bias
            idx1 = int.from_bytes(digest[0:4], "big") % self._dimensions
            sign1 = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx1] += sign1

            idx2 = int.from_bytes(digest[5:9], "big") % self._dimensions
            sign2 = 1.0 if (digest[9] & 1) == 0 else -1.0
            vec[idx2] += 0.5 * sign2

        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            vec[0] = 1.0
            return vec
        return [v / norm for v in vec]

    async def embed(
        self,
        texts: list[str],
        *,
        kind: Literal["document", "query"] = "document",
    ) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult(vectors=[], model=self._model, usage_tokens=0)

        prefix = self._query_prefix if kind == "query" else self._doc_prefix
        vectors: list[list[float]] = []
        usage = 0
        for raw in texts:
            prepared = f"{prefix}{raw}"[: self._input_max_chars]
            usage += max(1, len(prepared.split()))
            vectors.append(self._embed_single(prepared))

        return EmbeddingResult(vectors=vectors, model=self._model, usage_tokens=usage)


class OpenAICompatEmbedder:
    """Async httpx client for OpenAI-compatible POST /embeddings endpoints."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        dimensions: int | None = None,
        doc_prefix: str | None = None,
        query_prefix: str | None = None,
        batch_size: int = 32,
        input_max_chars: int = 8000,
        timeout_s: float = 30.0,
        max_retries: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        clean_url = base_url.strip().rstrip("/")
        if not (
            clean_url.lower().startswith("http://") or clean_url.lower().startswith("https://")
        ):
            raise ValueError("base_url must use http or https scheme")
        self._base_url = clean_url
        self._model = model
        self._api_key = api_key
        self._dimensions = dimensions
        self._doc_prefix = doc_prefix or ""
        self._query_prefix = query_prefix or ""
        self._batch_size = max(1, batch_size)
        self._input_max_chars = max(1, input_max_chars)
        self._timeout_s = timeout_s
        self._max_retries = max(0, max_retries)
        self._transport = transport
        self._sleep = sleep_fn or asyncio.sleep

    @property
    def model_name(self) -> str:
        return self._model

    async def _post_batch(
        self, client: httpx.AsyncClient, batch: list[str]
    ) -> tuple[list[list[float]], int]:
        url = f"{self._base_url}/embeddings"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload: dict[str, Any] = {
            "model": self._model,
            "input": batch,
        }
        if self._dimensions is not None:
            payload["dimensions"] = self._dimensions

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            t0 = time.perf_counter()
            try:
                resp = await client.post(url, json=payload, headers=headers)
                elapsed_ms = int((time.perf_counter() - t0) * 1000)

                if resp.status_code == 429 or 500 <= resp.status_code < 600:
                    logger.warning(
                        "embedding_upstream_retryable_status",
                        status_code=resp.status_code,
                        attempt=attempt + 1,
                        batch_size=len(batch),
                        latency_ms=elapsed_ms,
                    )
                    if attempt < self._max_retries:
                        retry_after_raw = resp.headers.get("Retry-After")
                        delay = 0.5 * (2**attempt)
                        if retry_after_raw:
                            try:
                                delay = min(float(retry_after_raw), 10.0)
                            except ValueError:
                                pass
                        await self._sleep(max(0.0, delay))
                        continue
                    raise EmbeddingError(
                        f"Embedding provider failed after retries with HTTP {resp.status_code}"
                    )

                if resp.status_code >= 400:
                    logger.error(
                        "embedding_upstream_client_error",
                        status_code=resp.status_code,
                        batch_size=len(batch),
                        latency_ms=elapsed_ms,
                    )
                    raise EmbeddingError(f"Embedding provider returned HTTP {resp.status_code}")

                body = resp.json()
                data = body.get("data")
                if not isinstance(data, list) or len(data) != len(batch):
                    raise EmbeddingError(
                        f"Expected {len(batch)} embedding vectors, got "
                        f"{len(data) if isinstance(data, list) else type(data).__name__}"
                    )

                # Sort by index if present
                if all(isinstance(item, dict) and "index" in item for item in data):
                    data_sorted = sorted(data, key=lambda item: int(item["index"]))
                else:
                    data_sorted = data

                vectors: list[list[float]] = []
                for item in data_sorted:
                    if not isinstance(item, dict) or not isinstance(item.get("embedding"), list):
                        raise EmbeddingError("Malformed embedding entry in provider response")
                    vec = [float(x) for x in item["embedding"]]
                    if not vec:
                        raise EmbeddingError("Provider returned empty embedding vector")
                    vectors.append(vec)

                usage_raw = body.get("usage")
                batch_tokens = 0
                if isinstance(usage_raw, dict):
                    batch_tokens = int(
                        usage_raw.get("total_tokens") or usage_raw.get("prompt_tokens") or 0
                    )

                logger.info(
                    "embedding_batch_ok",
                    batch_size=len(batch),
                    latency_ms=elapsed_ms,
                )
                return vectors, batch_tokens

            except (httpx.RequestError, httpx.TimeoutException) as exc:
                last_exc = exc
                elapsed_ms = int((time.perf_counter() - t0) * 1000)
                logger.warning(
                    "embedding_network_error",
                    error_type=type(exc).__name__,
                    attempt=attempt + 1,
                    batch_size=len(batch),
                    latency_ms=elapsed_ms,
                )
                if attempt < self._max_retries:
                    await self._sleep(min(0.5 * (2**attempt), 10.0))
                    continue
                raise EmbeddingError(
                    f"Embedding provider network error after retries: {type(exc).__name__}"
                ) from exc
            except EmbeddingError:
                raise
            except Exception as exc:
                raise EmbeddingError(f"Unexpected embedding failure: {type(exc).__name__}") from exc

        raise EmbeddingError(f"Embedding failed: {last_exc}")

    async def embed(
        self,
        texts: list[str],
        *,
        kind: Literal["document", "query"] = "document",
    ) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult(vectors=[], model=self._model, usage_tokens=0)

        prefix = self._query_prefix if kind == "query" else self._doc_prefix
        prepared = [f"{prefix}{t}"[: self._input_max_chars] for t in texts]

        all_vectors: list[list[float]] = []
        total_tokens = 0
        expected_dim: int | None = self._dimensions

        client_kwargs: dict[str, Any] = {"timeout": httpx.Timeout(self._timeout_s)}
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        async with httpx.AsyncClient(**client_kwargs) as client:
            for start in range(0, len(prepared), self._batch_size):
                batch = prepared[start : start + self._batch_size]
                batch_vecs, batch_toks = await self._post_batch(client, batch)
                for vec in batch_vecs:
                    if expected_dim is None:
                        expected_dim = len(vec)
                    elif len(vec) != expected_dim:
                        raise EmbeddingError(
                            f"Inconsistent embedding dimension: expected {expected_dim}, got {len(vec)}"
                        )
                all_vectors.extend(batch_vecs)
                total_tokens += batch_toks

        return EmbeddingResult(
            vectors=all_vectors,
            model=self._model,
            usage_tokens=total_tokens if total_tokens > 0 else None,
        )
