# Phase 9.3 status: controlled Superlinked retrieval contribution evaluation

Fri 2026-12-11 IST. Branch `phase9/finalist` @ 215a82c, tags preserved, nothing committed/pushed/deployed, servers not restarted. Evidence: `evidence/finalist/phase9_3/` (manifest `MANIFEST.json`; parents: Phase 9.1 and 9.2 manifests, unchanged). Protocol: `experiments/finalist_retrieval_eval/protocol_manifest.json` (frozen before the pilot; amendment 1 frozen before the main run; original preserved).

## Result in one paragraph
Production BM25 (B0), production SIE embedding ranking over the same 200-candidate pool (B1) and the full production SIE pipeline with reranker and evidence selector (B2) were compared on 24 masked-documentation, exact-target queries over a scoped 1,269-chunk SymPy corpus (3-query pilot kept separate). No query failed. Target in pool 24/24. Recall@5 0.875 / 1.000 / 0.917, MRR 0.823 / 0.882 / 0.803, nDCG@10 0.865 / 0.912 / 0.841 (B0 / B1 / B2). **SIE embeddings were modestly better than BM25; the full production reranking pipeline was not better than BM25 on MRR/nDCG and was worse than embeddings alone.** Win/loss counts are small (MRR B1 vs B0: 5 better, 14 same, 5 worse); BM25 was already at rank 1 for 18/24 queries (ceiling effect). Not a significance claim and not a repair-relevance claim.

## Resources (pilot + main; authorized in brackets)
Embedding requests 52 [60]; rerank 27 [60]; generation 0 [0]; HTTP attempts 81 incl. 2 metadata, 0 retries [200]; reported credits 1,866 [5,000]; embedding chars 1,153,054 [6,000,000]; rerank chars 806,253 [3,000,000]; paid wall time 169.6 s [60 min]; blocked requests 0; missing usage: 2 metadata calls only. Enforced by the guarded transport plus per-kind logical caps; main run applied the remaining cumulative budget.

## Deviations
1. Corpus scoped to `sympy/ntheory` + `sympy/combinatorics` (budget arithmetic).
2. 24 main queries instead of 40 (predeclared resource rule; category B had only 9 main queries).
3. Amendment 1 (cumulative budget carry-over), frozen before the main run; no design change.
4. Analysis script written after the main run, implementing frozen definitions (tested).

## Targeted validation (all exit 0; commands in `evidence/finalist/phase9_3/commands_and_exit_codes.log`)
- `ruff check` (retrieval-eval harness, two new test files): passed
- `python -m pytest tests/unit/test_phase9_3_metrics.py tests/unit/test_phase9_3_eval.py -p no:cacheprovider -q`: 13 passed
- `python -m pytest tests/unit/test_phase9_2_protocol.py tests/unit/test_ecv_next4*.py -p no:cacheprovider -q`: 129 passed
- protocol 9.3 / 9.2 / amendment verify; `verify-manifest`; protocol 0.2/0.3/0.4; all nine manifest digests; 33 protected hashes; Phase 9.1 and 9.2 manifests; original `evidence/MANIFEST.json`; stable retrieval file hashes: unchanged.
- Not run: full research-tree suite.

## Recommendation
Phase 9.5 (presentation/demo preparation) can use claim wording from `analysis_summary.md`. Phase 9.2B (corrected E2) remains a separate authorization. Optional follow-up needing authorization: a retrieval comparison with weaker lexical overlap (e.g. issue-style queries), which is the setting where SIE could matter more.
