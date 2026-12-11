"""Phase 9.3 corpus: the PRODUCTION chunker applied to one immutable public snapshot, restricted to predeclared path prefixes. The stable retrieval implementation is not modified."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from patchproof.prepare import snapshot_checksum
from patchproof.retrieval.chunker import Chunk, chunk_repository

REPO = Path(__file__).resolve().parents[2]
SNAPSHOT = REPO / "workspaces/prospective_0_9/sympy__sympy-24562/snapshot"
CASE_ID = "sympy__sympy-24562"
BASE_COMMIT = "b1cb676cf92dd1a48365b731979833375b188bf2"
SNAPSHOT_SHA256 = "6d3b189ce1a746de019970eb4b854a0b14eb177b1a124af3041f8fccf04ff035"
PREFIXES = ("sympy/ntheory/", "sympy/combinatorics/")
# Why scoped: the production pool embeds up to 200 BM25 candidates per query (>= 7 embedding requests per query if cold); the authorized 60 logical embedding requests cannot cover a 37k-chunk corpus.
# With a ~1.3k-chunk corpus the union of candidate texts is bounded by the corpus, so embeddings are reused through the production cache.


def build() -> tuple[list[Chunk], dict]:
    digest, nfiles = snapshot_checksum(SNAPSHOT)
    if digest != SNAPSHOT_SHA256:
        raise SystemExit(f"snapshot digest mismatch {digest}")
    allc, stats = chunk_repository(SNAPSHOT, case_id=CASE_ID, base_commit=BASE_COMMIT)
    corpus = [c for c in allc if c.path.startswith(PREFIXES)]
    types: dict[str, int] = {}
    for c in corpus:
        types[c.chunk_type] = types.get(c.chunk_type, 0) + 1
    manifest = {"snapshot_id": CASE_ID, "snapshot_sha256": digest, "snapshot_files": nfiles, "base_commit": BASE_COMMIT, "repository": "sympy/sympy", "repository_version": "1.12.dev (SWE-bench sympy__sympy-24562 base commit)",
                "chunker": "patchproof.retrieval.chunker.chunk_repository (production; AST + text windows; max 80 lines; dedupe identical content)", "chunker_stats_full_snapshot": stats, "full_snapshot_chunks": len(allc),
                "corpus_prefixes": list(PREFIXES), "corpus_chunks": len(corpus), "corpus_files": len({c.path for c in corpus}), "corpus_chunk_types": dict(sorted(types.items())),
                "corpus_digest_sha256": hashlib.sha256("\n".join(f"{c.chunk_id}:{c.content_sha256}" for c in corpus).encode()).hexdigest()}
    return corpus, manifest


def write_index(corpus: list[Chunk], manifest: dict, index_dir: Path) -> None:
    d = index_dir / CASE_ID
    d.mkdir(parents=True, exist_ok=True)
    (d / "chunks.jsonl").write_text("\n".join(c.to_json() for c in corpus) + "\n")
    (d / "index_manifest.json").write_text(json.dumps({"case_id": CASE_ID, "base_commit": BASE_COMMIT, "snapshot_sha256": SNAPSHOT_SHA256, "chunks": len(corpus), "source": "phase 9.3 scoped corpus (production chunker output filtered by path prefix)",
                                                      "corpus_digest_sha256": manifest["corpus_digest_sha256"]}, indent=1, sort_keys=True))
