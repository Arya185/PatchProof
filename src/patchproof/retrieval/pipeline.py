"""Index build + retrieval orchestration (lexical baseline and SIE evidence-guided modes)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from patchproof.errors import PatchProofError
from patchproof.evidence.selector import Selection, Weights, passthrough_selection, select_evidence
from patchproof.registry import CaseRecord
from patchproof.retrieval.cache import EmbeddingCache
from patchproof.retrieval.chunker import Chunk, chunk_repository
from patchproof.retrieval.lexical import BM25Index
from patchproof.retrieval.semantic import RetrievedChunk, Timer, semantic_rerank
from patchproof.retrieval.symbols import LOCALIZATION_VERSION, SymbolIndex
from patchproof.sie.client import SIEClient

MODES = ("lexical", "sie")


class IndexError_(PatchProofError):
    code = "INDEX_ERROR"


@dataclass
class RetrievalOutput:
    mode: str
    query_chars: int
    selection: Selection
    metrics: dict[str, Any] = field(default_factory=dict)


class Retriever:
    def __init__(
        self,
        *,
        case: CaseRecord,
        snapshot_dir: Path,
        snapshot_sha256: str,
        index_dir: Path,
        evaluator_dir: Path | None = None,
        sie: SIEClient | None = None,
        cache_path: Path | None = None,
        embed_model: str = "BAAI/bge-m3",
        rerank_model: str = "Qwen/Qwen3-Reranker-0.6B",
        bm25_candidates: int = 200,
        semantic_top_k: int = 30,
        final_k: int = 12,
        token_budget: int = 12000,
        batch_size: int = 32,
        weights: Weights | None = None,
        symbol_localization: bool = True,
        symbol_slots: int = 10,
    ) -> None:
        self.symbol_localization, self.symbol_slots = symbol_localization, symbol_slots
        self._sym: SymbolIndex | None = None
        self.case, self.snapshot_dir, self.snapshot_sha256 = (
            case,
            Path(snapshot_dir),
            snapshot_sha256,
        )
        self.dir = Path(index_dir) / case.instance_id
        self.evaluator_dir = evaluator_dir
        self.sie, self.cache_path = sie, cache_path
        self.embed_model, self.rerank_model = embed_model, rerank_model
        self.bm25_candidates, self.semantic_top_k, self.final_k = (
            bm25_candidates,
            semantic_top_k,
            final_k,
        )
        self.token_budget, self.batch_size = token_budget, batch_size
        self.weights = weights or Weights()
        self._chunks: list[Chunk] | None = None
        self._bm25: BM25Index | None = None

    # ------------------------------------------------------------------ index
    @property
    def chunks_path(self) -> Path:
        return self.dir / "chunks.jsonl"

    @property
    def manifest_path(self) -> Path:
        return self.dir / "index_manifest.json"

    def build_index(self) -> dict[str, Any]:
        t = Timer()
        chunks, stats = chunk_repository(
            self.snapshot_dir,
            case_id=self.case.instance_id,
            base_commit=self.case.base_commit,
            evaluator_dir=self.evaluator_dir,
        )
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.chunks_path.with_suffix(".tmp")
        tmp.write_text("\n".join(c.to_json() for c in chunks) + "\n")
        tmp.replace(self.chunks_path)
        manifest = {
            "case_id": self.case.instance_id,
            "base_commit": self.case.base_commit,
            "snapshot_sha256": self.snapshot_sha256,
            "chunks": len(chunks),
            "stats": stats,
            "parsers": _count(c.parser for c in chunks),
            "chunk_types": _count(c.chunk_type for c in chunks),
            "build_ms": t.ms(),
            "source": "immutable historical snapshot only (never the candidate workspace)",
        }
        self.manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True))
        self._chunks, self._bm25 = chunks, None
        return manifest

    def load(self) -> None:
        if self._bm25 is not None:
            return
        if not self.manifest_path.exists():
            raise IndexError_("index not built; run `patchproof index build --case ...`")
        m = json.loads(self.manifest_path.read_text())
        if (
            m["base_commit"] != self.case.base_commit
            or m["snapshot_sha256"] != self.snapshot_sha256
        ):
            raise IndexError_("index does not match the trusted snapshot; rebuild it")
        self._chunks = [Chunk.from_json(x) for x in self.chunks_path.read_text().splitlines() if x]
        self._bm25 = BM25Index(self._chunks)
        self._sym = SymbolIndex(self._chunks, self._bm25, self.snapshot_dir)

    def _merge_symbols(
        self, query: str, pool: list[RetrievedChunk]
    ) -> tuple[list[RetrievedChunk], dict[str, Any]]:
        """Generic localisation shared by B0 and B1: symbol-linked chunks join the pool and the
        top `symbol_slots` of them lead the lexical ordering."""
        assert self._sym is not None and self._bm25 is not None
        exp = self._sym.expand(query)
        by_id = {r.chunk.chunk_id: r for r in pool}
        linked: list[RetrievedChunk] = []
        for h in exp.hits:
            r = by_id.get(h.chunk.chunk_id)
            if r is None:
                r = RetrievedChunk(
                    h.chunk, bm25_score=self._bm25.score_text(query, h.chunk.content)
                )
                by_id[h.chunk.chunk_id] = r
                pool.append(r)
            if r.symbol_kind is None or h.prior > r.symbol_prior:
                r.symbol_kind, r.symbol_prior, r.symbol_via = h.kind, h.prior, h.via
            linked.append(r)
        linked = sorted(
            {id(r): r for r in linked}.values(),
            key=lambda r: (-r.symbol_prior, -(r.bm25_score or 0.0), r.chunk.chunk_id),
        )[: self.symbol_slots]
        lead = {id(r) for r in linked}
        rest = [r for r in pool if id(r) not in lead]
        info = {
            "localization": LOCALIZATION_VERSION,
            "issue_symbols_extracted": [s.name for s in exp.symbols],
            "issue_symbols_resolved": exp.resolved,
            "symbol_hits": exp.counts(),
            "symbol_lead_items": len(linked),
        }
        return linked + rest, info

    def lookup_symbol(self, name: str) -> list[RetrievedChunk]:
        """Deterministic definition + class-hierarchy lookup (no model request, no SIE call)."""
        self.load()
        assert self._sym is not None
        out: list[RetrievedChunk] = []
        for d in self._sym.definitions(name):
            hit = [(self._sym._materialise(d), "definition", 1.0)]
            if d.chunk_type in ("class", "class_header"):
                hit += [(h.chunk, "base_class", h.prior) for h in self._sym.hierarchy(d, name)]
            for chunk, kind, prior in hit:
                out.append(
                    RetrievedChunk(chunk, symbol_kind=kind, symbol_prior=prior, symbol_via=name)
                )
        return out

    # ------------------------------------------------------------------ retrieval
    def retrieve(self, query: str, mode: str) -> RetrievalOutput:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        self.load()
        assert self._bm25 is not None and self._chunks is not None
        t = Timer()
        hits = self._bm25.search(query, self.bm25_candidates)
        pool = [RetrievedChunk(h.chunk, bm25_score=h.score, bm25_rank=h.rank) for h in hits]
        lexical_ms = t.ms()
        sym_info: dict[str, Any] = {"localization": "off"}
        if self.symbol_localization and self._sym is not None:
            pool, sym_info = self._merge_symbols(query, pool)
        metrics: dict[str, Any] = {
            "mode": mode,
            "total_chunks": len(self._chunks),
            "candidate_pool_size": len(pool),
            "lexical_latency_ms": lexical_ms,
            "design": "lexical-prefiltered semantic retrieval (not exhaustive vector search)"
            if mode == "sie"
            else "BM25 lexical only",
        }
        metrics.update(sym_info)
        if mode == "lexical":
            sel = passthrough_selection(
                pool, max_items=self.final_k, token_budget=self.token_budget
            )
        else:
            if self.sie is None or self.cache_path is None:
                raise IndexError_("SIE mode requires a live SIE client and a cache path")
            version = _model_version(self.sie, self.embed_model)
            cache = EmbeddingCache(
                self.cache_path,
                provider="sie",
                model=self.embed_model,
                model_version=version,
                config="dense|float32|char_limit=2000",
            )
            try:
                sem = semantic_rerank(
                    self.sie,
                    cache,
                    query,
                    pool,
                    embed_model=self.embed_model,
                    rerank_model=self.rerank_model,
                    semantic_top_k=self.semantic_top_k,
                    batch_size=self.batch_size,
                )
                s = cache.stats
                metrics.update(
                    after_semantic=sem.after_semantic,
                    embed_latency_ms=sem.embed_latency_ms,
                    rerank_latency_ms=sem.rerank_latency_ms,
                    sie_request_count=sem.sie_requests,
                    sie_request_ids=sem.request_ids,
                    embedding_dim=sem.embedding_dim,
                    cache_hits=s.hits,
                    cache_misses=s.misses,
                    cache_api_calls=s.api_calls,
                    embedded_items=s.embedded_items,
                    cache_db_recreated=s.db_recreated,
                    corrupt_entries_dropped=s.corrupt_entries_dropped,
                )
            finally:
                cache.close()
            sel = select_evidence(
                sem.items,
                query=query,
                max_items=self.final_k,
                token_budget=self.token_budget,
                weights=self.weights,
            )
        metrics.update(
            retrieved_chunks=len(sel.selected),
            unique_source_files=sel.unique_files,
            evidence_groups=len(sel.groups),
            evidence_redundancy=round(sel.mean_redundancy, 4),
            evidence_tokens=sel.tokens_used,
            retrieval_latency_ms=t.ms(),
        )
        return RetrievalOutput(mode=mode, query_chars=len(query), selection=sel, metrics=metrics)


def _model_version(client: SIEClient, model: str) -> str:
    for m in client.list_models():
        if m.name == model:
            return str((m.model_extra or {}).get("revision") or "unknown")
    return "unknown"


def _count(it) -> dict[str, int]:  # noqa: ANN001
    out: dict[str, int] = {}
    for x in it:
        out[x] = out.get(x, 0) + 1
    return dict(sorted(out.items()))


def retrieval_quality(ranked_ids: list[str], relevant: set[str], k: int) -> dict[str, float]:
    """Recall@K, Precision@K and MRR for a ranked id list vs independently labelled relevant ids."""
    top = ranked_ids[:k]
    hit = [i for i in top if i in relevant]
    rr = next((1.0 / (r + 1) for r, i in enumerate(ranked_ids) if i in relevant), 0.0)
    return {
        "recall@k": len(set(hit)) / len(relevant) if relevant else 0.0,
        "precision@k": len(hit) / k if k else 0.0,
        "mrr": rr,
    }
