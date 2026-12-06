"""Lexical-prefiltered semantic retrieval (NOT exhaustive vector search).

BM25 -> up to `bm25_candidates` -> SIE embeddings (cached) + NumPy cosine -> top `semantic_top_k`
-> SIE reranking -> ranked candidates for the evidence selector. Nothing is mocked or substituted:
SIE failures propagate.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from patchproof.errors import SIEError
from patchproof.retrieval.cache import EmbeddingCache
from patchproof.retrieval.chunker import Chunk
from patchproof.sie.client import SIEClient

EMBED_CHAR_LIMIT = 2000
RERANK_CHAR_LIMIT = 1500
QUERY_CHAR_LIMIT = 4000


def embed_text_for(c: Chunk) -> str:
    return f"{c.path}\n{c.symbol}\n{c.content}"[:EMBED_CHAR_LIMIT]


def cosine_similarities(query: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """Normalised cosine similarity. Rejects wrong shapes, non-finite values, zero-norm vectors."""
    q = np.asarray(query, dtype=np.float64)
    m = np.asarray(matrix, dtype=np.float64)
    if q.ndim != 1 or m.ndim != 2 or m.shape[1] != q.shape[0]:
        raise SIEError(
            f"embedding dimension mismatch: query {q.shape}, matrix {m.shape}",
            kind="malformed_response",
        )
    if not (np.isfinite(q).all() and np.isfinite(m).all()):
        raise SIEError("non-finite embedding values", kind="malformed_response")
    qn, mn = np.linalg.norm(q), np.linalg.norm(m, axis=1)
    if qn == 0 or (mn == 0).any():
        raise SIEError("zero-norm embedding vector", kind="malformed_response")
    return (m @ q) / (mn * qn)


@dataclass
class RetrievedChunk:
    chunk: Chunk
    bm25_score: float | None = None
    bm25_rank: int | None = None
    semantic_score: float | None = None
    semantic_rank: int | None = None
    rerank_score: float | None = None
    rerank_rank: int | None = None
    symbol_kind: str | None = None  # definition | base_class | test | caller | doc | file
    symbol_prior: float = 0.0
    symbol_via: str | None = None


@dataclass
class SemanticResult:
    items: list[RetrievedChunk]
    candidate_pool: int
    after_semantic: int
    embed_latency_ms: float = 0.0
    rerank_latency_ms: float = 0.0
    sie_requests: int = 0
    request_ids: list[str] = field(default_factory=list)
    embedding_dim: int | None = None
    design_note: str = "lexical-prefiltered semantic retrieval: BM25 candidates only are embedded; not exhaustive vector search"


def embed_with_cache(
    client: SIEClient, cache: EmbeddingCache, texts: list[str], model: str, batch_size: int
) -> tuple[list[list[float]], float, int, list[str]]:
    """Return vectors aligned to `texts`. Only cache misses hit the API. Batch size halves if the
    provider rejects a batch as too large."""
    vecs: list[list[float] | None] = [cache.get(t) for t in texts]
    miss = [i for i, v in enumerate(vecs) if v is None]
    latency, reqs, rids = 0.0, 0, []
    bs = batch_size
    pos = 0
    while pos < len(miss):
        idx = miss[pos : pos + bs]
        batch = [texts[i] for i in idx]
        try:
            res = client.embed(batch, model, check_capability=(pos == 0))
        except SIEError as exc:
            if exc.status in (400, 413, 422) and bs > 1:
                bs = max(1, bs // 2)
                continue
            raise
        reqs += 1
        latency += res.meta.latency_ms
        if res.meta.request_id:
            rids.append(res.meta.request_id)
        cache.stats.api_calls += 1
        cache.stats.batch_sizes.append(len(batch))
        cache.stats.embedded_items += len(batch)
        cache.stats.embed_latency_ms += res.meta.latency_ms
        cache.put_many(list(zip(batch, res.vectors, strict=True)))
        for i, v in zip(idx, res.vectors, strict=True):
            vecs[i] = v
        pos += len(idx)
    out = [v for v in vecs if v is not None]
    if len(out) != len(texts):
        raise SIEError("embedding alignment failure", kind="malformed_response")
    dims = {len(v) for v in out}
    if len(dims) != 1:
        raise SIEError(
            f"inconsistent embedding dimensions {sorted(dims)}", kind="malformed_response"
        )
    return out, latency, reqs, rids


def semantic_rerank(
    client: SIEClient,
    cache: EmbeddingCache,
    query: str,
    candidates: list[RetrievedChunk],
    *,
    embed_model: str,
    rerank_model: str,
    semantic_top_k: int,
    batch_size: int,
    expected_dim: int | None = 1024,
    forced: bool = True,
) -> SemanticResult:
    if not candidates:
        return SemanticResult([], 0, 0)
    q_text = query[:QUERY_CHAR_LIMIT]
    texts = [embed_text_for(r.chunk) for r in candidates]
    vecs, lat, reqs, rids = embed_with_cache(
        client, cache, [q_text, *texts], embed_model, batch_size
    )
    dim = len(vecs[0])
    if expected_dim is not None and dim != expected_dim:
        raise SIEError(f"embedding dim {dim} != expected {expected_dim}", kind="malformed_response")
    sims = cosine_similarities(np.array(vecs[0]), np.array(vecs[1:]))
    order = sorted(range(len(candidates)), key=lambda i: (-sims[i], candidates[i].chunk.chunk_id))
    top = order[:semantic_top_k]
    for rank, i in enumerate(order):
        candidates[i].semantic_score = float(sims[i])
        candidates[i].semantic_rank = rank
    keep = set(top)
    if forced:  # symbol-localised items always reach the reranker (they still get scored/ranked)
        keep |= {i for i, r in enumerate(candidates) if r.symbol_kind is not None}
    shortlist = [candidates[i] for i in sorted(keep, key=lambda i: order.index(i))]
    rr = client.rerank(
        q_text,
        [r.chunk.content[:RERANK_CHAR_LIMIT] for r in shortlist],
        rerank_model,
        check_capability=True,
    )
    reqs += 1
    if rr.meta.request_id:
        rids.append(rr.meta.request_id)
    for ranked in rr.ranking:
        item = shortlist[ranked.index]
        item.rerank_score, item.rerank_rank = ranked.score, ranked.rank
    final = sorted(shortlist, key=lambda r: r.rerank_rank if r.rerank_rank is not None else 10**9)
    return SemanticResult(
        items=final,
        candidate_pool=len(candidates),
        after_semantic=len(shortlist),
        embed_latency_ms=lat,
        rerank_latency_ms=rr.meta.latency_ms,
        sie_requests=reqs,
        request_ids=rids,
        embedding_dim=dim,
    )


class Timer:
    def __init__(self) -> None:
        self.t0 = time.perf_counter()

    def ms(self) -> float:
        return round((time.perf_counter() - self.t0) * 1000, 2)
