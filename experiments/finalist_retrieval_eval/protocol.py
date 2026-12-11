"""Phase 9.3 predeclared protocol: build/freeze/verify. harness.py refuses paid execution unless verify() is OK."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = REPO / "evidence/finalist/phase9_3"
MANIFEST = HERE / "protocol_manifest.json"
EXP_FILES = ("corpus.py", "queries.py", "metrics.py", "build_artifacts.py", "harness.py")
ARTIFACTS = ("corpus_manifest.json", "queries.json", "relevance_labels.json", "corpus_chunks.json")
PROD = ("retrieval/chunker.py", "retrieval/lexical.py", "retrieval/pipeline.py", "retrieval/semantic.py", "retrieval/cache.py", "retrieval/symbols.py", "evidence/selector.py", "sie/client.py", "budget_next/controller.py", "budget_next/transport.py", "config.py")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _f(rel: str) -> str | None:
    p = REPO / rel
    return _sha(p.read_bytes()) if p.exists() else None


def build() -> dict:
    from patchproof.config import Settings

    s = Settings()
    qd = json.loads((OUT / "queries.json").read_text())
    return {
        "protocol": "phase9_3-retrieval-eval-1", "objective": "Quantify the contribution of SIE embeddings (B1) and SIE reranking (B2) over production BM25 retrieval (B0) on a small proxy task: exact-target retrieval of public function definitions from masked documentation sentences. Reports gains, ties and losses.",
        "not_claimed": ["retrieving a public function definition is not equivalent to retrieving all evidence needed for a successful repair", "no statistical significance", "no generalization beyond this scoped corpus and query construction", "no production latency claim"],
        "snapshot": {"id": "sympy__sympy-24562 public snapshot", "sha256": "6d3b189ce1a746de019970eb4b854a0b14eb177b1a124af3041f8fccf04ff035", "base_commit": "b1cb676cf92dd1a48365b731979833375b188bf2", "version": "sympy 1.12.dev"},
        "corpus": {"selection_criteria": "production chunker output over the full snapshot, restricted to paths under sympy/ntheory/ and sympy/combinatorics/ (including their test files); scoped because the production pool (up to 200 BM25 candidates, 32 per embedding request) would need >=7 embedding requests per query on a 37k-chunk corpus and the authorization allows 60 logical embedding requests in total", "files_chunks": "see corpus_manifest.json"},
        "retrieval_configuration": {"B0": "production Retriever.retrieve(mode='lexical'): BM25 (k1=1.5,b=0.75, code-aware tokenizer) top bm25_candidates + production generic symbol localisation, passthrough selection to final_k within the token budget",
                                    "B1": "same pool; ranked by cosine similarity of production SIE embeddings (production semantic_rerank, semantic_rank over the full pool); top final_k via production passthrough_selection under the same token budget",
                                    "B2": "production Retriever.retrieve(mode='sie'): semantic_top_k shortlist (+ forced symbol items) reranked by the SIE reranker, then the production evidence selector (final_k, token budget)",
                                    "B1_B2_sharing": "one production semantic call per query yields B1 and B2; embedding requests are shared, B2 adds one rerank request", "bm25_candidates": s.bm25_candidates, "semantic_top_k": s.semantic_top_k, "final_k": s.final_evidence_k,
                                    "token_budget": s.evidence_token_budget, "embed_batch_size": s.embed_batch_size, "embed_model": s.sie_embed_model, "rerank_model": s.sie_rerank_model, "embed_char_limit": 2000, "rerank_char_limit": 1500, "symbol_localization": "production default (ON, shared by all conditions)",
                                    "B3_structural_expansion": "omitted", "cache_policy": "production EmbeddingCache (SQLite, keyed by input hash), cold start, shared across pilot and main within the session; cache hits/misses recorded per query; no cold/warm latency comparison is claimed"},
        "queries": {"seed": qd["seed"], "method": "deterministic extraction from public docstrings (no model generation, no repair patches, no outcomes); category A = summary sentence, category B = first non-summary behaviour/contract sentence; identifiers (exact function name, qualified symbol, file/module path) masked", "exclusion_rules": qd["exclusion_rules"],
                    "pilot_queries": [x["qid"] for x in qd["pilot"]], "main_order": [x["qid"] for x in qd["main"]], "main_nested_subsets": [8, 16, 24, 40], "eligible_counts": qd["eligible_counts"]},
        "relevance_labels": "exact-target only: the definition chunk whose docstring sentence produced the query; frozen before the pilot; never changed after observing rankings; precision@5 and recall@k are limited to these labels (with one label per query recall@k equals target hit rate at k)",
        "metrics": {"ranked_list": "top final_k=12 chunk ids in the condition's own order", "recall@5/10": "hit rate of the target within the top k", "precision@5": "hits/5 under exact-target labels", "mrr": "1/first relevant rank within the list (0 if absent)", "ndcg@10": "binary relevance",
                    "candidate_pool": "target availability in the initial pool (BM25 + symbol localisation); conditional metrics when present; overall metrics over all eligible queries; first-stage failure separated from ranking failure",
                    "denominators": "all attempted queries; failed queries stay in the denominator (conservative all-query metrics) and completed-pair metrics are reported separately", "context": "tokens/chars of the selected chunks", "paired": "improved/unchanged/worsened with eps 1e-12 on mrr, recall@5, ndcg@10 for B1-B0, B2-B1, B2-B0"},
        "budgets": {"credits_reported_threshold": 5000, "http_attempts": 200, "logical_embedding_requests": 60, "logical_rerank_requests": 60, "generation_requests": 0, "retries_per_request": 1, "embed_items_per_request": 32, "embed_chars_per_item": 4000, "embed_chars_per_request": 140000,
                    "embed_chars_cumulative": 6000000, "rerank_docs_per_request": 64, "rerank_chars_per_doc": 1600, "rerank_chars_per_request": 150000, "rerank_chars_cumulative": 3000000, "paid_wall_minutes": 60, "enforcement": "shared guarded transport (BudgetController) + per-kind logical caps in harness.Ctl; blocked before dispatch; credits are an operational threshold, not a spending cap"},
        "pilot": {"queries": 3, "go_criteria": ["all three conditions evaluated correctly for all 3 pilot queries", "candidate pool and labels identical across conditions (pool_identical_across_conditions true)", "embedding and reranking responses integral (no malformed-response failures), ranking alignment holds", "request accounting works (ledger rows, credits reported for embedding and rerank calls)", "projected main run fits the authorization", "no protected artifact modified", "no methodological defect observed"],
                  "main_subset_rule": "after the pilot, compute with the harness estimator (exact request structure: deterministic BM25 pools, production 32-item batches, real cache state) the cumulative logical embedding requests, embedding chars, rerank requests and (pilot-measured credits per request) for the nested subsets 40, 24, 16, 8; choose the largest subset whose pilot-actual + projected main totals are <= 57 logical embedding requests, <= 57 rerank requests, <= 4000 credits and <= 170 HTTP attempts; selection uses only resource estimates, never pilot rankings; freeze the choice in main_plan.json before the main run; if even 8 do not fit, stop and report"},
        "amendment_1": "frozen after the pilot and before the main run: the harness applies the REMAINING cumulative budget (authorization minus pilot actuals: HTTP, logical embedding/rerank caps, cumulative characters, credits threshold, wall time) instead of a fresh full budget; the original frozen manifest is preserved as protocol_manifest_original.json. No design, query, label or metric change.",
        "main": "executed exactly once; no rerun to improve results; infrastructure failures recorded and kept in denominators",
        "analysis_plan": "aggregate table B0/B1/B2; paired comparisons B1-B0, B2-B1, B2-B0; per-category results; candidate-pool analysis; representative actual examples only (improvement, regression, pool miss); resource accounting separating shared corpus-embedding cost from per-query cost; no significance tests",
        "restrictions": ["zero generation requests", "no repair agents/candidates/grading", "no evaluator-private material, held-out tests or official patches", "stable retrieval implementation unmodified (hashes below)", "no server restart; no commit/push/deploy; no dashboard change; no Phase 9.2B/9.4"],
        "digests": {"experiment_files_sha256": {n: _sha((HERE / n).read_bytes()) for n in EXP_FILES}, "artifacts_sha256": {n: _sha((OUT / n).read_bytes()) for n in ARTIFACTS}, "production_files_sha256": {n: _f(f"src/patchproof/{n}") for n in PROD},
                    "parents": {"phase9_1_manifest_sha256": _f("evidence/finalist/MANIFEST.sha256"), "phase9_2_manifest_sha256": _f("evidence/finalist/phase9_2/MANIFEST.sha256"), "phase9_2_protocol_sha256": _f("experiments/finalist_oracle_eval/protocol_manifest.sha256"),
                                "phase9_2_amendment_sha256": _f("experiments/finalist_oracle_eval/protocol_amendment_1.sha256"), "ecv_next4_manifest_sha256": _f("src/patchproof/ecv_next4/protocol_manifest_0_4.sha256"), "original_evidence_manifest_sha256": _f("evidence/MANIFEST.json")}},
    }


def freeze() -> str:
    body = json.dumps(build(), indent=1, sort_keys=True)
    MANIFEST.write_text(body)
    MANIFEST.with_suffix(".sha256").write_text(_sha(body.encode()) + "\n")
    return _sha(body.encode())


def verify() -> dict:
    if not MANIFEST.exists():
        return {"ok": False, "why": "not frozen"}
    body = MANIFEST.read_text()
    return {"ok": json.loads(body) == json.loads(json.dumps(build(), sort_keys=True)) and _sha(body.encode()) == MANIFEST.with_suffix(".sha256").read_text().strip(), "digest": _sha(body.encode())}


if __name__ == "__main__":
    print(freeze() if "--freeze" in sys.argv else json.dumps(verify()))
