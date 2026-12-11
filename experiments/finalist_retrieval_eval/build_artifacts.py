"""Builds the FROZEN query/label/corpus artifacts (deterministic; no network). Usage: build_artifacts.py OUT_DIR"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import corpus  # noqa: E402
import queries  # noqa: E402


def build() -> tuple[dict, dict, dict, list]:
    chunks, manifest = corpus.build()
    q = queries.construct(chunks)
    A, B = q["A"], q["B"]
    pilot = [A[-1], A[-2], B[-1]]
    main_A, main_B = A[:-2], B[:-1]
    order = []
    for i in range(max(len(main_A), len(main_B))):
        for lst in (main_A, main_B):
            if i < len(lst):
                order.append(lst[i])
    main = order[:40]
    for i, x in enumerate(pilot):
        x["qid"] = f"P{i + 1}"
    for i, x in enumerate(main):
        x["qid"] = f"Q{i + 1:02d}"
    chunk_manifest = [{"chunk_id": c.chunk_id, "path": c.path, "lines": [c.start_line, c.end_line], "symbol": c.symbol, "type": c.chunk_type, "content_sha256": c.content_sha256, "est_tokens": c.est_tokens} for c in chunks]
    qd = {"seed": q["seed"], "exclusion_rules": q["exclusion_rules"], "construction_stats": q["stats"], "eligible_counts": {"A": len(A), "B": len(B)},
          "ordering": "main set interleaves category A and B (A,B,A,B,...) in seeded hash order; the first N queries form the nested subsets 8 < 16 < 24 < 40; pilot queries are the last two A and last B in hash order and are excluded from main",
          "pilot": pilot, "main": main}
    labels = [{"qid": x["qid"], "target_symbol": x["target_symbol"], "relevant_file": x["relevant_file"], "relevant_span": x["relevant_span"], "eligible_relevant_chunk_ids": x["relevant_chunk_ids"], "category": x["category"], "justification": x["label_justification"]} for x in pilot + main]
    return manifest, qd, {"labels": labels, "label_scope": "exact-target only (the definition that produced the query sentence); broader semantic relevance is NOT labelled"}, chunk_manifest


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    m, q, lab, cm = build()
    for name, obj in (("corpus_manifest.json", m), ("queries.json", q), ("relevance_labels.json", lab), ("corpus_chunks.json", cm)):
        (out / name).write_text(json.dumps(obj, indent=1, sort_keys=True))
    print(m["corpus_chunks"], len(q["pilot"]), len(q["main"]), hashlib.sha256((out / "queries.json").read_bytes()).hexdigest())
