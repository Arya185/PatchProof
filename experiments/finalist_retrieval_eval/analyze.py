"""Phase 9.3 analysis of frozen results (offline, no network). Implements the metric/paired definitions declared in the frozen protocol. Usage: analyze.py"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics as M  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "evidence/finalist/phase9_3"
CONDS = ("B0", "B1", "B2")
KEYS = ("recall@5", "recall@10", "precision@5", "mrr", "ndcg@10")


def aggregate(records: list[dict], conds: tuple[str, ...] = CONDS) -> dict:
    """All-query metrics: a query with no result for a condition (failure) counts as 0 for every metric (conservative); completed-pair metrics use queries completed under ALL conditions."""
    complete = [r for r in records if r["failure"] is None and all(c in r["conditions"] for c in conds)]
    res: dict = {"n_attempted": len(records), "n_completed_all_conditions": len(complete), "n_failed": len(records) - len(complete),
                 "candidate_pool_target_available": sum(1 for r in records if r["target_in_candidate_pool"]), "target_in_corpus": sum(1 for r in records if r["target_in_corpus"])}
    for c in conds:
        row: dict = {}
        for k in KEYS:
            row[k + "_all_query"] = M.mean([r["conditions"][c][k] if c in r["conditions"] else 0.0 for r in records])
            row[k + "_completed_pairs"] = M.mean([r["conditions"][c][k] for r in complete])
        row["median_latency_ms_completed"] = M.median([r["conditions"][c]["latency_ms"] for r in complete])
        row["mean_context_tokens"] = M.mean([r["conditions"][c]["context_tokens"] for r in complete])
        row["mean_context_chars"] = M.mean([r["conditions"][c]["context_chars"] for r in complete])
        row["target_in_top12"] = sum(1 for r in complete if r["conditions"][c]["first_relevant_rank"] is not None)
        res[c] = row
    conditional = [r for r in complete if r["target_in_candidate_pool"]]
    res["conditional_on_target_in_pool"] = {"n": len(conditional), **{c: {k: M.mean([r["conditions"][c][k] for r in conditional]) for k in KEYS} for c in conds}}
    res["paired"] = {}
    for a, b in (("B0", "B1"), ("B1", "B2"), ("B0", "B2")):
        res["paired"][f"{b}-{a}"] = {k: M.paired([r["conditions"][a][k] for r in complete], [r["conditions"][b][k] for r in complete]) for k in ("mrr", "recall@5", "ndcg@10")}
    return res


def examples(records: list[dict]) -> dict:
    complete = [r for r in records if r["failure"] is None and all(c in r["conditions"] for c in CONDS)]

    def best(a: str, b: str, sign: int) -> list[dict]:
        rows = []
        for r in complete:
            d = r["conditions"][b]["mrr"] - r["conditions"][a]["mrr"]
            if sign * d > 1e-12:
                rows.append((sign * d, r))
        rows.sort(key=lambda t: (-t[0], t[1]["qid"]))
        return [{"qid": r["qid"], "category": r["category"], "target": r["target"], "ranks": {c: r["conditions"][c]["first_relevant_rank"] for c in CONDS}, "mrr_change": round(r["conditions"][b]["mrr"] - r["conditions"][a]["mrr"], 4)} for _, r in rows[:3]]

    return {"semantic_ranking_improved(B1>B0)": best("B0", "B1", +1), "semantic_ranking_worsened(B1<B0)": best("B0", "B1", -1), "reranking_improved(B2>B1)": best("B1", "B2", +1), "reranking_worsened(B2<B1)": best("B1", "B2", -1),
            "candidate_pool_misses": [r["qid"] for r in records if not r["target_in_candidate_pool"]]}


def main() -> None:
    pilot = json.loads((OUT / "pilot_results.json").read_text())
    main_ = json.loads((OUT / "main_results.json").read_text())
    recs = main_["records"]
    out = {"main": aggregate(recs), "by_category": {c: aggregate([r for r in recs if r["category"] == c]) for c in "AB"}, "pilot_excluded_from_main": [r["qid"] for r in pilot["records"]], "examples": examples(recs),
           "per_query": [{"qid": r["qid"], "category": r["category"], "target": r["target"], "target_in_candidate_pool": r["target_in_candidate_pool"], "target_bm25_pool_rank": r["target_bm25_pool_rank"], "failure": r["failure"],
                          "cond": {c: {k: r["conditions"][c][k] for k in ("first_relevant_rank", "recall@5", "recall@10", "precision@5", "mrr", "ndcg@10", "context_tokens", "latency_ms")} for c in r["conditions"]},
                          "full_pool_semantic_rank_of_target": r["conditions"].get("B1", {}).get("full_pool_semantic_rank_of_target"), "target_in_reranked_subset": r["conditions"].get("B2", {}).get("target_in_reranked_subset"), "usage": r["usage_delta"],
                          "sie_stage": r.get("sie_stage")} for r in recs]}
    pb, mb = pilot["budget"], main_["budget"]
    recs_sie = [r for r in recs if r.get("sie_stage")]
    out["resources"] = {"pilot": {k: pb[k] for k in ("http_attempts", "http_by_kind", "logical_by_kind", "embed_chars", "rerank_chars", "credits_reported", "credits_unknown_calls")},
                        "main": {k: mb[k] for k in ("http_attempts", "http_by_kind", "logical_by_kind", "embed_chars", "rerank_chars", "credits_reported", "credits_unknown_calls", "blocked_requests", "uncertain_requests")},
                        "total": {"http_attempts": pb["http_attempts"] + mb["http_attempts"], "logical_embedding": pb["logical_by_kind"]["embedding"] + mb["logical_by_kind"]["embedding"], "logical_rerank": pb["logical_by_kind"]["rerank"] + mb["logical_by_kind"]["rerank"],
                                  "metadata_calls": pb["http_by_kind"]["metadata"] + mb["http_by_kind"]["metadata"], "embed_chars": pb["embed_chars"] + mb["embed_chars"], "rerank_chars": pb["rerank_chars"] + mb["rerank_chars"], "credits_reported": pb["credits_reported"] + mb["credits_reported"],
                                  "generation_requests": 0, "paid_wall_seconds": round(pilot["paid_wall_seconds"] + main_["paid_wall_seconds"], 1)},
                        "cache": {"main_hits": sum(r["sie_stage"]["cache_hits"] for r in recs_sie), "main_misses": sum(r["sie_stage"]["cache_misses"] for r in recs_sie), "pilot_hits": sum(r["sie_stage"]["cache_hits"] for r in pilot["records"]), "pilot_misses": sum(r["sie_stage"]["cache_misses"] for r in pilot["records"])},
                        "authorized": {"credits": 5000, "http": 200, "embedding_requests": 60, "rerank_requests": 60, "generation": 0, "embed_chars": 6000000, "rerank_chars": 3000000, "paid_minutes": 60}}
    (OUT / "analysis.json").write_text(json.dumps(out, indent=1, default=str))
    a = out["main"]
    print(json.dumps({k: a[k] for k in ("n_attempted", "n_completed_all_conditions", "n_failed", "candidate_pool_target_available")}))
    for c in CONDS:
        print(c, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in a[c].items() if "completed" in k or k in ("target_in_top12", "mean_context_tokens")})
    print(json.dumps(a["paired"], default=lambda x: round(x, 3)))
    print(json.dumps(out["examples"]))
    print(json.dumps(out["resources"]["total"]), out["resources"]["cache"])
    for cat in "AB":
        s = out["by_category"][cat]
        print(cat, s["n_attempted"], {c: round(s[c]["mrr_completed_pairs"], 3) for c in CONDS}, {c: round(s[c]["recall@5_completed_pairs"], 3) for c in CONDS})


if __name__ == "__main__":
    main()
