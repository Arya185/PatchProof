"""SCRIPTED SIE transport for tests: deterministic hashed bag-of-words embeddings (1024-d) and token-overlap rerank. Never labelled live; counts its calls."""

from __future__ import annotations

import hashlib
import re

import numpy as np

from patchproof.sie.client import CallMeta, EmbeddingResult, ModelInfo, RankedItem, RerankResult

DIM = 1024


def _toks(t: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9_]+", t.lower()) if len(w) > 2]


class ScriptedSIE:
    is_real_transport = False
    scripted = True

    def __init__(self, embed_model: str = "BAAI/bge-m3", rerank_model: str = "Qwen/Qwen3-Reranker-0.6B") -> None:
        self.embed_model, self.rerank_model = embed_model, rerank_model
        self.calls = {"embed": 0, "rerank": 0, "list_models": 0}

    def list_models(self, *, refresh: bool = False) -> list[ModelInfo]:
        self.calls["list_models"] += 1
        return [ModelInfo(name=self.embed_model, inputs=["text"], outputs=["dense"], revision="scripted"), ModelInfo(name=self.rerank_model, inputs=["text"], outputs=["score"], revision="scripted")]

    def require_capability(self, model: str, capability: str) -> ModelInfo:
        return next(m for m in self.list_models() if m.name == model)

    def embed(self, texts: list[str], model: str, *, instruction: str | None = None, check_capability: bool = True) -> EmbeddingResult:
        self.calls["embed"] += 1
        vecs = []
        for t in texts:
            v = np.zeros(DIM)
            for w in _toks(t):
                v[int(hashlib.sha256(w.encode()).hexdigest(), 16) % DIM] += 1.0
            n = np.linalg.norm(v) or 1.0
            vecs.append((v / n).tolist())
        return EmbeddingResult(model=model, vectors=vecs, dims=DIM, meta=CallMeta(1.0, 1, "scripted-embed", 200))

    def rerank(self, query: str, documents: list[str], model: str, *, check_capability: bool = True) -> RerankResult:
        self.calls["rerank"] += 1
        q = set(_toks(query))
        scores = [len(q & set(_toks(d))) / (len(q) or 1) for d in documents]
        order = sorted(range(len(documents)), key=lambda i: (-scores[i], i))
        ranking = [RankedItem(index=i, score=scores[i], rank=r) for r, i in enumerate(order)]
        return RerankResult(model=model, ranking=ranking, meta=CallMeta(1.0, 1, "scripted-rerank", 200))
