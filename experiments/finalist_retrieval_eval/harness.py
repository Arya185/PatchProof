"""Phase 9.3 harness: B0 (production lexical), B1 (shared pool + SIE embedding ranking), B2 (production SIE mode = embeddings + reranking + production evidence selector).
Uses the production Retriever/semantic_rerank/select_evidence/passthrough_selection unmodified; a harness-level wrapper only OBSERVES the semantic stage output.
Usage: harness.py estimate|pilot|main [--n N] OUT.json     (pilot/main spend SIE credits; both require a verified frozen protocol)"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import corpus as C  # noqa: E402
import metrics as M  # noqa: E402

import patchproof.retrieval.pipeline as pl  # noqa: E402
from patchproof.budget_next.controller import BudgetBlocked, BudgetController, Limits  # noqa: E402
from patchproof.budget_next.transport import RoleScopedSIE, guard_client  # noqa: E402
from patchproof.config import Settings  # noqa: E402
from patchproof.evidence.selector import passthrough_selection  # noqa: E402
from patchproof.registry import CaseRecord  # noqa: E402
from patchproof.retrieval.cache import input_hash  # noqa: E402
from patchproof.retrieval.pipeline import Retriever  # noqa: E402
from patchproof.retrieval.semantic import embed_text_for  # noqa: E402
from patchproof.sie.client import client_from_settings  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "evidence" / "finalist" / "phase9_3"
CACHE_DIR = Path(tempfile.gettempdir()) / "pp93_cache"  # persistent across pilot and main within this session; not evidence
LIMITS = dict(logical_generation=0, http_attempts=200, input_tokens=1, output_tokens=64, wall_s=3600.0, max_retries_per_request=1, credit_soft_target=5000.0, embed_max_items=32, embed_max_chars_item=4000,
              embed_max_chars_request=140_000, embed_cum_chars=6_000_000, rerank_max_docs=64, rerank_max_chars_doc=1600, rerank_max_chars_request=150_000, rerank_cum_chars=3_000_000)
LOGICAL_CAPS = {"embedding": 60, "rerank": 60}


class Ctl(BudgetController):
    """Adds the per-kind logical-request caps required by Phase 9.3 on top of the shared controller (no gate is weakened)."""

    def begin_logical(self, kind: str, role: str) -> int:
        cap = LOGICAL_CAPS.get(kind)
        if cap is not None and self.s.logical_by_kind[kind] >= cap:
            self._block(f"logical_{kind}_limit", role=role, kind=kind)
        return super().begin_logical(kind, role)


def case_record() -> CaseRecord:
    return CaseRecord(instance_id=C.CASE_ID, repo="sympy/sympy", base_commit=C.BASE_COMMIT, version="1.12", problem_statement="phase 9.3 retrieval evaluation (no issue text)", datasets=["verified"])


def make_retriever(work: Path, sie: Any, cache_path: Path) -> tuple[Retriever, dict]:  # noqa: ANN401
    chunks, manifest = C.build()
    C.write_index(chunks, manifest, work / "index")
    s = Settings()
    r = Retriever(case=case_record(), snapshot_dir=C.SNAPSHOT, snapshot_sha256=C.SNAPSHOT_SHA256, index_dir=work / "index", evaluator_dir=None, sie=sie, cache_path=cache_path, embed_model=s.sie_embed_model,
                  rerank_model=s.sie_rerank_model, bm25_candidates=s.bm25_candidates, semantic_top_k=s.semantic_top_k, final_k=s.final_evidence_k, token_budget=s.evidence_token_budget, batch_size=s.embed_batch_size)
    r.load()
    return r, manifest


def offline_pool(r: Retriever, query: str) -> list[Any]:
    """The production first stage (BM25 + generic symbol localisation), reproduced step for step from Retriever.retrieve; no network."""
    hits = r._bm25.search(query, r.bm25_candidates)  # noqa: SLF001
    pool = [pl.RetrievedChunk(h.chunk, bm25_score=h.score, bm25_rank=h.rank) for h in hits]
    pool, info = r._merge_symbols(query, pool)  # noqa: SLF001
    return pool, info  # type: ignore[return-value]


def cached_hashes(path: Path) -> set[str]:
    if not path.exists():
        return set()
    db = sqlite3.connect(path)
    try:
        return {x[0] for x in db.execute("select content_sha256 from embeddings")}
    finally:
        db.close()


def estimate(queries: list[dict], r: Retriever, cache_path: Path) -> dict[str, Any]:
    """Exact request-structure estimate from the deterministic pools (no linear extrapolation); simulates the production cache and the 32-item batches."""
    have = cached_hashes(cache_path)
    rows, emb_req, emb_chars = [], 0, 0
    for q in queries:
        pool, info = offline_pool(r, q["query"])
        texts = [q["query"][:4000]] + [embed_text_for(x.chunk) for x in pool]
        miss = [t for t in texts if input_hash(t) not in have]
        n_req = -(-len(miss) // 32) if miss else 0
        forced = sum(1 for x in pool if x.symbol_kind is not None)
        rows.append({"qid": q["qid"], "pool": len(pool), "misses": len(miss), "embed_requests": n_req, "embed_chars": sum(len(t) for t in miss), "forced_symbol_items": forced, "rerank_docs_max": 30 + forced,
                     "rerank_would_exceed_64": 30 + forced > 64, "target_in_pool": q["relevant_chunk_ids"][0] in {x.chunk.chunk_id for x in pool}})
        emb_req += n_req
        emb_chars += rows[-1]["embed_chars"]
        have |= {input_hash(t) for t in miss}
    return {"queries": len(queries), "embedding_requests": emb_req, "embedding_chars": emb_chars, "rerank_requests": len(queries), "rows": rows}


class Observer:
    """Records the production semantic stage output without altering it."""

    def __init__(self) -> None:
        self.orig = pl.semantic_rerank
        self.last: dict[str, Any] = {}

    def __enter__(self) -> Observer:
        def wrapper(client: Any, cache: Any, query: str, candidates: list, **kw: Any) -> Any:  # noqa: ANN401
            res = self.orig(client, cache, query, candidates, **kw)
            self.last = {"candidates": list(candidates), "result": res}
            return res

        pl.semantic_rerank = wrapper
        return self

    def __exit__(self, *a: Any) -> None:
        pl.semantic_rerank = self.orig


def sel_ids(sel: Any) -> list[str]:  # noqa: ANN401
    return [x.chunk_id for x in sel.selected]


def run_queries(queries: list[dict], work: Path, out_path: Path, label: str) -> int:
    import protocol

    v = protocol.verify()
    if not v["ok"]:
        print("REFUSED: frozen protocol does not verify", v)
        return 3
    s = Settings()
    limits, caps = dict(LIMITS), dict(LOGICAL_CAPS)
    if label == "main":  # the authorization is cumulative over pilot + main: apply the REMAINING budget (amendment 1, frozen before the main run)
        pb = json.loads((OUT / "pilot_results.json").read_text())["budget"]
        limits.update(http_attempts=LIMITS["http_attempts"] - pb["http_attempts"], credit_soft_target=LIMITS["credit_soft_target"] - (pb["credits_reported"] or 0.0), embed_cum_chars=LIMITS["embed_cum_chars"] - pb["embed_chars"],
                      rerank_cum_chars=LIMITS["rerank_cum_chars"] - pb["rerank_chars"], wall_s=LIMITS["wall_s"] - 49.0)
        caps = {"embedding": LOGICAL_CAPS["embedding"] - pb["logical_by_kind"]["embedding"], "rerank": LOGICAL_CAPS["rerank"] - pb["logical_by_kind"]["rerank"]}
    LOGICAL_CAPS.update(caps)
    ctl = Ctl(Limits(**limits), job_dir=OUT / f"budget_{label}")
    sie = client_from_settings(s)
    guard_client(sie, ctl)
    scoped = RoleScopedSIE(sie, ctl)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CACHE_DIR / "embeddings.sqlite"
    ret, manifest = make_retriever(work, scoped, cache_path)
    records: list[dict[str, Any]] = []
    stop = None
    t_start = time.monotonic()
    prev = {"credits": 0.0, "embedding": 0, "rerank": 0, "http": 0}
    for q in queries:
        rel = set(q["relevant_chunk_ids"])
        pool, info = offline_pool(ret, q["query"])
        pool_ids = [x.chunk.chunk_id for x in pool]
        rec: dict[str, Any] = {"qid": q["qid"], "category": q["category"], "target": q["target_symbol"], "target_in_corpus": True, "target_in_candidate_pool": bool(rel & set(pool_ids)), "candidate_pool_size": len(pool_ids),
                               "target_bm25_pool_rank": next((i + 1 for i, c in enumerate(pool_ids) if c in rel), None), "symbol_lead_items": info.get("symbol_lead_items"), "conditions": {}, "failure": None}
        t0 = time.monotonic()
        o0 = ret.retrieve(q["query"], "lexical")
        ids0 = sel_ids(o0.selection)
        rec["conditions"]["B0"] = {"ranked": ids0, **M.query_metrics(ids0, rel), "context_tokens": o0.selection.tokens_used, "context_chars": sum(len(x.chunk_text) for x in o0.selection.selected), "latency_ms": o0.metrics["retrieval_latency_ms"],
                                   "lexical_ms": o0.metrics["lexical_latency_ms"]}
        try:
            with Observer() as ob:
                o2 = ret.retrieve(q["query"], "sie")
            cands = ob.last["candidates"]
            rec["pool_identical_across_conditions"] = [x.chunk.chunk_id for x in cands] == pool_ids
            order1 = sorted(cands, key=lambda x: (x.semantic_rank if x.semantic_rank is not None else 10**9))
            sel1 = passthrough_selection(order1, max_items=ret.final_k, token_budget=ret.token_budget)
            ids1, ids2 = sel_ids(sel1), sel_ids(o2.selection)
            m2 = o2.metrics
            rec["conditions"]["B1"] = {"ranked": ids1, **M.query_metrics(ids1, rel), "context_tokens": sel1.tokens_used, "context_chars": sum(len(x.chunk_text) for x in sel1.selected), "latency_ms": round(m2["lexical_latency_ms"] + m2["embed_latency_ms"], 2),
                                       "provider_embed_latency_ms": m2["embed_latency_ms"], "semantic_ranking_of_full_pool": True, "full_pool_semantic_rank_of_target": next((x.semantic_rank + 1 for x in cands if x.chunk.chunk_id in rel), None)}
            rec["conditions"]["B2"] = {"ranked": ids2, **M.query_metrics(ids2, rel), "context_tokens": o2.selection.tokens_used, "context_chars": sum(len(x.chunk_text) for x in o2.selection.selected), "latency_ms": m2["retrieval_latency_ms"],
                                       "provider_embed_latency_ms": m2["embed_latency_ms"], "provider_rerank_latency_ms": m2["rerank_latency_ms"], "reranked_subset_size": m2["after_semantic"], "target_in_reranked_subset": any(x.chunk.chunk_id in rel for x in ob.last["result"].items)}
            rec["sie_stage"] = {k: m2[k] for k in ("cache_hits", "cache_misses", "cache_api_calls", "embedded_items", "sie_request_count", "after_semantic", "candidate_pool_size") if k in m2}
        except BudgetBlocked as e:
            rec["failure"] = {"type": "BudgetBlocked", "reason": getattr(e, "reason", str(e))}
            stop = "budget_blocked"
        except Exception as e:  # noqa: BLE001  (infrastructure failure: recorded, denominator preserved)
            rec["failure"] = {"type": type(e).__name__, "detail": str(e)[:200]}
        sn = ctl.snapshot()
        rec["usage_delta"] = {"credits": round((sn["credits_reported"] or 0.0) - prev["credits"], 3), "embedding_requests": sn["logical_by_kind"]["embedding"] - prev["embedding"], "rerank_requests": sn["logical_by_kind"]["rerank"] - prev["rerank"],
                              "http_attempts": sn["http_attempts"] - prev["http"], "wall_s": round(time.monotonic() - t0, 2)}
        prev = {"credits": sn["credits_reported"] or 0.0, "embedding": sn["logical_by_kind"]["embedding"], "rerank": sn["logical_by_kind"]["rerank"], "http": sn["http_attempts"]}
        records.append(rec)
        print(q["qid"], rec["failure"], rec["usage_delta"], flush=True)
        if stop or ctl.s.halted:
            break
    ctl._persist()  # noqa: SLF001
    snap = ctl.snapshot()
    out_path.write_text(json.dumps({"label": label, "queries_attempted": len(records), "queries_planned": len(queries), "stopped": stop or ctl.s.halted, "paid_wall_seconds": round(time.monotonic() - t_start, 1), "limits": limits,
                                    "logical_caps": dict(caps), "records": records, "budget": snap, "corpus_digest": manifest["corpus_digest_sha256"], "cache_path_is_session_local": True}, indent=1, default=str))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["estimate", "pilot", "main"])
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("out")
    a = ap.parse_args()
    qd = json.loads((OUT / "queries.json").read_text())
    qs = qd["pilot"] if a.mode == "pilot" else qd["main"][: a.n] if a.mode == "main" else qd["pilot"] + qd["main"]
    work = Path(tempfile.mkdtemp(prefix="pp93_"))
    try:
        if a.mode == "estimate":
            ret, _ = make_retriever(work, None, CACHE_DIR / "embeddings.sqlite")
            Path(a.out).write_text(json.dumps(estimate(qs, ret, CACHE_DIR / "embeddings.sqlite"), indent=1))
            return 0
        return run_queries(qs, work, Path(a.out), a.mode)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
