"""StructuralRetriever: the existing Retriever (BM25 + symbol localisation + SIE embedding + SIE rerank + selection) plus bounded structural expansion.
Expansion happens at the candidate-pool stage, so expanded chunks still go through the existing semantic scoring/reranking and the unchanged selection budget."""

from __future__ import annotations

from typing import Any

from patchproof.retrieval.pipeline import RetrievalOutput, Retriever
from patchproof.retrieval.semantic import RetrievedChunk
from patchproof.retrieval_next import expand as ex


class StructuralRetriever(Retriever):
    def __init__(self, *args: Any, expansion: ex.Limits | None = None, **kw: Any) -> None:  # noqa: ANN401
        super().__init__(*args, **kw)
        self.expansion = expansion or ex.Limits()
        self.last: dict[str, Any] = {}

    def _merge_symbols(self, query: str, pool: list[RetrievedChunk]) -> tuple[list[RetrievedChunk], dict[str, Any]]:
        pool, info = super()._merge_symbols(query, pool)
        assert self._chunks is not None and self._bm25 is not None
        lead = info.get("symbol_lead_items", 0)
        seeds = [r.chunk for r in pool[:lead] if r.symbol_kind == "definition"][:4]
        e = ex.expand(self._chunks, seeds, self.expansion)
        by_id = {r.chunk.chunk_id: r for r in pool}
        added: list[RetrievedChunk] = []
        dup = 0
        for chunk, kind, via in e.edges:
            r = by_id.get(chunk.chunk_id)
            if r is not None:
                dup += 1
                if r.symbol_kind is None:
                    r.symbol_kind, r.symbol_prior, r.symbol_via = kind, ex.PRIOR[kind], via
                continue
            r = RetrievedChunk(chunk, bm25_score=self._bm25.score_text(query, chunk.content), symbol_kind=kind, symbol_prior=ex.PRIOR[kind], symbol_via=via)
            by_id[chunk.chunk_id] = r
            added.append(r)
        pool = pool[:lead] + added + pool[lead:]
        self.last = {"version": ex.EXPANSION_VERSION, **e.stats, "new_candidates": len(added), "already_in_pool": dup, "unresolved_references": e.unresolved, "local_structural_operations": e.stats["chunks_scanned"], "ordering": "heuristic (not trained)"}
        info = {**info, "structural_expansion": self.last}
        return pool, info

    def retrieve(self, query: str, mode: str) -> RetrievalOutput:
        out = super().retrieve(query, mode)
        out.metrics["sie_transport"] = ("real" if getattr(self.sie, "is_real_transport", False) else "scripted") if mode == "sie" else "none"
        return out
