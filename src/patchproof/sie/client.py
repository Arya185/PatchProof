"""Client for the Superlinked Inference Engine (SIE Serverless).

Endpoints used (from the official docs, https://superlinked.com/docs/reference/api):
  GET  /v1/models
  POST /v1/encode/{model}   body {"items":[{"id","text"}], "params":{...}}
  POST /v1/score/{model}    body {"query":{"text"}, "items":[{"id","text"}]}
Auth: ``Authorization: Bearer <SIE_API_KEY>``. JSON is selected with ``Accept``.

There is deliberately NO fallback provider. Any failure surfaces as a structured SIEError.
"""

from __future__ import annotations

import math
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import requests
from pydantic import BaseModel, ConfigDict, ValidationError

from patchproof.errors import SIEAccessError, SIEAuthError, SIEError
from patchproof.redact import register_secret

REQUEST_ID_HEADERS = ("X-Request-ID", "X-SIE-Request-ID", "X-Trace-ID")
MAX_RETRY_AFTER_S = 60.0
RETRYABLE_STATUS = frozenset({429, 503})


class ModelInfo(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    inputs: list[str] = []
    outputs: list[str] = []
    dims: dict[str, int] = {}
    state: str | None = None


class _ModelsResponse(BaseModel):
    model_config = ConfigDict(extra="allow")
    models: list[ModelInfo]


@dataclass(frozen=True)
class CallMeta:
    latency_ms: float
    attempts: int
    request_id: str | None
    status: int


@dataclass(frozen=True)
class EmbeddingResult:
    model: str
    vectors: list[list[float]]
    dims: int
    meta: CallMeta


@dataclass(frozen=True)
class RankedItem:
    index: int  # index into the caller's documents list
    score: float
    rank: int


@dataclass(frozen=True)
class RerankResult:
    model: str
    ranking: list[RankedItem]
    meta: CallMeta


@dataclass
class SIEClient:
    api_key: str
    base_url: str = "https://api.superlinked.com"
    timeout_s: float = 60.0
    max_retries: int = 3
    backoff_base_s: float = 1.0
    backoff_cap_s: float = 20.0
    session: Any = field(default_factory=requests.Session)
    sleep: Callable[[float], None] = time.sleep
    generation_policy: bool = False
    deadline_s: float | None = None
    max_retry_after_s: float = MAX_RETRY_AFTER_S
    _models_cache: list[ModelInfo] | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.api_key or not self.api_key.strip():
            raise SIEAuthError("SIE API key missing", kind="missing_key")
        register_secret(self.api_key)
        self.base_url = self.base_url.rstrip("/")

    def __repr__(self) -> str:
        return f"SIEClient(base_url={self.base_url!r}, api_key='[REDACTED]')"

    @property
    def is_real_transport(self) -> bool:
        """True only when a genuine `requests.Session` is used (never a test double)."""
        return type(self.session) is requests.Session

    # ------------------------------------------------------------------ transport
    def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> tuple[Any, CallMeta]:
        """One *logical* request. HTTP attempts (retries) are counted in `CallMeta.attempts`.

        Embedding/rerank policy (default): retry 429/503, timeouts and connection errors, bounded
        by `max_retries`. Generation policy (`generation_policy=True`, per SIE's retry guidance): a
        generation may only be re-sent when SIE refused it before running it, i.e. 429/503 WITH a
        `Retry-After` header and WITHOUT `X-SIE-Fallback-Error`; timeouts/connection errors are not
        retried (the request may have run). `deadline_s` bounds total time spent retrying.
        """
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        t0 = time.perf_counter()
        last: SIEError | None = None
        attempt = 0
        slept: list[float] = []
        while attempt <= self.max_retries:
            attempt += 1
            try:
                resp = self.session.request(
                    method, url, json=body, headers=headers, timeout=self.timeout_s
                )
            except requests.Timeout:
                last = SIEError("request timed out", kind="timeout", retryable=True)
                if self.generation_policy or not self._wait(attempt, None, t0, slept):
                    break
                continue
            except requests.ConnectionError as exc:
                last = SIEError(
                    f"connection error: {type(exc).__name__}", kind="connection", retryable=True
                )
                if self.generation_policy or not self._wait(attempt, None, t0, slept):
                    break
                continue

            rid = next(
                (resp.headers.get(h) for h in REQUEST_ID_HEADERS if resp.headers.get(h)), None
            )
            status = resp.status_code
            if status == 401:
                raise SIEAuthError(
                    "SIE rejected the API key (HTTP 401)", kind="auth", status=401, request_id=rid
                )
            if status == 403:
                raise SIEAccessError(
                    "SIE denied access (HTTP 403)", kind="access", status=403, request_id=rid
                )
            if status == 402:
                raise SIEError(
                    f"SIE refused the request: {self._error_code(resp)} (HTTP 402)",
                    kind="credits_exhausted",
                    status=402,
                    request_id=rid,
                )
            if status in RETRYABLE_STATUS:
                last = SIEError(
                    f"SIE unavailable or rate limited (HTTP {status})",
                    kind="rate_limited" if status == 429 else "unavailable",
                    status=status,
                    request_id=rid,
                    retryable=True,
                )
                retry_after = resp.headers.get("Retry-After")
                if self.generation_policy and (
                    retry_after is None or resp.headers.get("X-SIE-Fallback-Error")
                ):
                    break  # the request may have run upstream, or SIE gave no wait guidance
                if not self._wait(attempt, retry_after, t0, slept):
                    break
                continue
            if status >= 400:
                raise SIEError(
                    f"SIE error HTTP {status}: {self._error_code(resp)}",
                    kind="model_not_found" if status == 404 else "http_error",
                    status=status,
                    request_id=rid,
                )
            try:
                data = resp.json()
            except ValueError:
                raise SIEError(
                    "SIE returned invalid JSON", kind="invalid_json", status=status, request_id=rid
                ) from None
            meta = CallMeta(
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                attempts=attempt,
                request_id=rid,
                status=status,
            )
            return data, meta
        assert last is not None
        raise SIEError(
            f"{last} after {attempt} HTTP attempt(s)",
            kind=last.kind,
            status=last.status,
            request_id=last.request_id,
            attempts=attempt,
        )

    def _wait(self, attempt: int, retry_after: str | None, t0: float, slept: list[float]) -> bool:
        """Sleep before the next attempt. Returns False when retries/deadline are exhausted."""
        if attempt > self.max_retries:
            return False
        if self.generation_policy:
            try:
                delay = float(retry_after) if retry_after is not None else 5.0
            except ValueError:
                delay = 5.0  # documented fallback when Retry-After is not whole seconds
            delay = max(0.0, min(delay, self.max_retry_after_s))
        else:
            delay = min(self.backoff_cap_s, self.backoff_base_s * 2 ** (attempt - 1))
            delay += random.uniform(0, delay * 0.1)  # noqa: S311 - jitter, not security
            if retry_after:
                try:
                    delay = max(delay, min(float(retry_after), self.max_retry_after_s))
                except ValueError:
                    pass
        # max(): real sleeps are already inside wall time; injected (test) sleeps are not.
        elapsed = max(time.perf_counter() - t0, sum(slept))
        if self.deadline_s is not None and elapsed + delay > self.deadline_s:
            return False
        slept.append(delay)
        self.sleep(delay)
        return True

    @staticmethod
    def _error_code(resp: Any) -> str:
        try:
            body = resp.json()
        except ValueError:
            return "non-JSON error body"
        if isinstance(body, dict):
            detail = body.get("detail") or body.get("error")
            if isinstance(detail, dict):
                return str(detail.get("code", "unknown"))[:64]
        return "unknown"

    # ------------------------------------------------------------------ discovery
    def list_models(self, *, refresh: bool = False) -> list[ModelInfo]:
        if self._models_cache is None or refresh:
            data, _ = self._request("GET", "/v1/models")
            try:
                parsed = _ModelsResponse.model_validate(data)
            except ValidationError:
                raise SIEError("malformed /v1/models response", kind="malformed_response") from None
            self._models_cache = parsed.models
        return self._models_cache

    def require_capability(self, model: str, capability: str) -> ModelInfo:
        """capability: 'dense' (embedding) or 'score' (reranking)."""
        for m in self.list_models():
            if m.name == model:
                if capability not in m.outputs:
                    raise SIEError(
                        f"model {model!r} does not advertise output {capability!r} "
                        f"(outputs={m.outputs})",
                        kind="capability_mismatch",
                    )
                if "text" not in m.inputs:
                    raise SIEError(
                        f"model {model!r} does not accept text", kind="capability_mismatch"
                    )
                return m
        raise SIEError(f"model {model!r} not in discovery listing", kind="model_unavailable")

    # ------------------------------------------------------------------ embeddings
    def embed(
        self,
        texts: list[str],
        model: str,
        *,
        instruction: str | None = None,
        check_capability: bool = True,
    ) -> EmbeddingResult:
        if not texts or any(not isinstance(t, str) or not t.strip() for t in texts):
            raise SIEError("texts must be non-empty strings", kind="invalid_input")
        if check_capability:
            self.require_capability(model, "dense")
        body: dict[str, Any] = {"items": [{"id": f"t{i}", "text": t} for i, t in enumerate(texts)]}
        params: dict[str, Any] = {"output_types": ["dense"]}
        if instruction:
            params["instruction"] = instruction
        body["params"] = params
        data, meta = self._request("POST", f"/v1/encode/{quote(model, safe='/')}", body)
        vectors = self._parse_embeddings(data, len(texts), meta)
        return EmbeddingResult(
            model=str(data.get("model", model)), vectors=vectors, dims=len(vectors[0]), meta=meta
        )

    @staticmethod
    def _parse_embeddings(data: Any, expected: int, meta: CallMeta) -> list[list[float]]:
        def bad(msg: str) -> SIEError:
            return SIEError(msg, kind="malformed_response", request_id=meta.request_id)

        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise bad("encode response missing 'items'")
        items = data["items"]
        if len(items) != expected:
            raise bad(f"expected {expected} embeddings, got {len(items)}")
        vectors: list[list[float]] = []
        for it in items:
            dense = it.get("dense") if isinstance(it, dict) else None
            if not isinstance(dense, dict):
                raise bad("item missing 'dense' vector")
            values = dense.get("values")
            if not isinstance(values, list) or not values:
                raise SIEError(
                    "empty embedding returned", kind="empty_embedding", request_id=meta.request_id
                )
            if not all(
                isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)
                for v in values
            ):
                raise bad("embedding contains non-finite or non-numeric values")
            if "dims" in dense and dense["dims"] != len(values):
                raise bad("embedding length does not match declared dims")
            vectors.append([float(v) for v in values])
        if len({len(v) for v in vectors}) != 1:
            raise bad("embeddings have inconsistent dimensionality")
        return vectors

    # ------------------------------------------------------------------ reranking
    def rerank(
        self,
        query: str,
        documents: list[str],
        model: str,
        *,
        check_capability: bool = True,
    ) -> RerankResult:
        if not query.strip() or not documents or any(not d.strip() for d in documents):
            raise SIEError("query and documents must be non-empty", kind="invalid_input")
        if check_capability:
            self.require_capability(model, "score")
        body = {
            "query": {"text": query},
            "items": [{"id": f"d{i}", "text": d} for i, d in enumerate(documents)],
        }
        data, meta = self._request("POST", f"/v1/score/{quote(model, safe='/')}", body)
        ranking = self._parse_scores(data, len(documents), meta)
        return RerankResult(model=str(data.get("model", model)), ranking=ranking, meta=meta)

    @staticmethod
    def _parse_scores(data: Any, n_docs: int, meta: CallMeta) -> list[RankedItem]:
        def bad(msg: str, kind: str = "malformed_response") -> SIEError:
            return SIEError(msg, kind=kind, request_id=meta.request_id)

        if not isinstance(data, dict) or not isinstance(data.get("scores"), list):
            raise bad("score response missing 'scores'")
        out: list[RankedItem] = []
        seen: set[int] = set()
        for entry in data["scores"]:
            if not isinstance(entry, dict):
                raise bad("score entry is not an object")
            item_id = entry.get("item_id")
            score = entry.get("score")
            if not (isinstance(item_id, str) and item_id.startswith("d") and item_id[1:].isdigit()):
                raise bad(f"invalid reranking item id {item_id!r}", "invalid_index")
            idx = int(item_id[1:])
            if idx >= n_docs or idx in seen:
                raise bad(f"reranking index {idx} out of range or duplicated", "invalid_index")
            if (
                not isinstance(score, int | float)
                or isinstance(score, bool)
                or not math.isfinite(score)
            ):
                raise bad("non-finite reranking score")
            seen.add(idx)
            out.append(RankedItem(index=idx, score=float(score), rank=len(out)))
        if len(out) != n_docs:
            raise bad(f"expected {n_docs} scores, got {len(out)}", "invalid_index")
        ordered = sorted(out, key=lambda r: -r.score)
        return [RankedItem(index=r.index, score=r.score, rank=i) for i, r in enumerate(ordered)]


def client_from_settings(settings: Any) -> SIEClient:
    key = settings.require_sie().get_secret_value()
    return SIEClient(
        api_key=key,
        base_url=settings.sie_base_url,
        timeout_s=settings.sie_timeout_s,
        max_retries=settings.sie_max_retries,
    )
