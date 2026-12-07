"""Matched-budget comparison: existing Retriever vs StructuralRetriever on the fixed synthetic fixture (local index, SCRIPTED SIE transport). Mechanism evidence only."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

from patchproof.prepare import snapshot_checksum
from patchproof.retrieval.pipeline import Retriever
from patchproof.retrieval_next import fixture as F
from patchproof.retrieval_next.retriever import StructuralRetriever
from patchproof.retrieval_next.scripted_sie import ScriptedSIE

OUT = Path("results/phase8_4") / ("run_" + F.stamp())


def measure(cls, mode, root, final_k, budget):
    snap, case = F.materialise(root / f"{cls.__name__}_{mode}")
    sie = ScriptedSIE() if mode == "sie" else None
    r = cls(case=case, snapshot_dir=snap, snapshot_sha256=snapshot_checksum(snap)[0], index_dir=root / f"idx_{cls.__name__}_{mode}", sie=sie, cache_path=root / f"emb_{cls.__name__}_{mode}.sqlite" if sie else None, final_k=final_k, token_budget=budget)
    r.build_index()
    t = time.monotonic()
    out = r.retrieve(F.ISSUE, mode)
    sel = out.selection.selected
    paths = [(e.item.source.path, e.item.source.symbol) for e in sel]
    hit_rel = {k for k in F.RELEVANT if any(F.is_relevant(e.item.source) and e.item.source.path == k[0] and (k[1] is None or (e.item.source.symbol or "").split(".")[-1] == k[1]) for e in sel)}
    return {"class": cls.__name__, "mode": mode, "final_k": final_k, "token_budget": budget, "selected": paths, "relevant_found": sorted([list(map(str, k)) for k in hit_rel]), "relevant_recall": len(hit_rel) / len(F.RELEVANT),
            "structural_recovered": len(hit_rel & F.STRUCTURAL), "structural_total": len(F.STRUCTURAL), "distractors": sum(1 for e in sel if not F.is_relevant(e.item.source)), "evidence_tokens": out.selection.tokens_used,
            "provenance_groups": len(out.selection.groups), "unique_sources": out.selection.unique_files, "latency_ms": round((time.monotonic() - t) * 1000, 1), "sie_calls": dict(sie.calls) if sie else None,
            "expansion": getattr(r, "last", None) or None, "metrics_subset": {k: out.metrics.get(k) for k in ("candidate_pool_size", "retrieved_chunks", "sie_transport", "cache_hits", "cache_misses")}, "_unused": 0}  # fmt: skip


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=False)
    tmp = Path(tempfile.mkdtemp(prefix="pp84_"))
    rows = []
    for mode in ("lexical", "sie"):
        for k in (4, 6):
            for cls in (Retriever, StructuralRetriever):
                rows.append(measure(cls, mode, tmp, k, 12000))
    for r in rows:
        r.pop("_unused", None)
    (OUT / "retrieval_comparison.json").write_text(json.dumps({"label": "SYNTHETIC_FIXED_FIXTURE_SCRIPTED_SIE_MECHANISM_ONLY", "relevance_set_predeclared": sorted(map(list, F.RELEVANT)), "denominator": len(F.RELEVANT), "rows": rows}, indent=1, sort_keys=True, default=str))
    for r in rows:
        print(r["class"][:10], r["mode"], "k", r["final_k"], "recall", r["relevant_recall"], "struct", r["structural_recovered"], "/", r["structural_total"], "distractors", r["distractors"], "tok", r["evidence_tokens"])
    print(json.dumps(rows[1]["expansion"], default=str)[:600])
    return 0


if __name__ == "__main__":
    sys.exit(main())
