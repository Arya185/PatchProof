# Phase 8.4 — Fresh live smoke plan (PREPARED, NOT EXECUTED). Supersedes docs/PHASE8_3_LIVE_SMOKE_PLAN.md (left unchanged).

Requires separate explicit authorization. Not confirmatory evidence; do not tune after the run and relabel it confirmatory.

## Frozen fixture (local, not published)
Directory `<local checkout>/PatchProof-SmokeFixture/tallylib` (outside PatchProof benchmark directories), generic pure-Python, no dependencies, 6 files: `tallylib/__init__.py`, `tallylib/core.py`, `tests/__init__.py`, `tests/test_core.py`, `docs/USAGE.md`, `README.md`.
- Snapshot digest (PatchProof `snapshot_checksum`): `66ece89f894e8dfa09f1d4eb4245fb5d98bc88be76fd233ed22826d90ba99b89` (6 files).
- Defect: `average(values)` divides by `max(len(values)-1, 1)`; public issue text (README) states `average([2, 4, 6])` returns 6.0 instead of 4.0.
- Behaviour documentation: docs/USAGE.md "returns the arithmetic mean of all the values" (typed rule `mean_all`).
- Public tests pass but are incomplete (single value, two zeros).
- Independent correctness check: `PatchProof-SmokeFixture/tallylib-correctness/check_average.py`, sha256 `aa705fc55d094bc4bca71fd45f0a44da98f58647beb43b8fa40bd9fe16e21662`; stored outside the repo; baseline verified to FAIL it, public tests verified to PASS. No solution or gold patch exists in the repository.
- Not created: GitHub repository, commit, push. The public URL and exact 40-char commit must be created with separate authorization and verified to match the digest above before any live run.

## Run configuration
Selector `successor` (protocol patchproof-next-0.5, digest in `src/patchproof/product_next/protocol_manifest_0_5.sha256`). Models: SIE BAAI/bge-m3 + Qwen/Qwen3-Reranker-0.6B; generation deepseek-ai/DeepSeek-V4.1-Flash-1017 (existing runtime config). Budget: <=3 candidates, <=2 verifier generation requests (none after freeze), <=2 extraction attempts, <=40 agent generation requests, <=15,000 credits, <=20 min wall clock, mutation attempts <=4. Artifacts: fresh `results/phase8_4_live_smoke/<run_id>/`.
Stop conditions: integrity/safety failure, provider error, budget exhaustion, NO_PROGRESS, no frozen suite (record NOT_RUN). No official grading, no automatic apply/commit/push.
