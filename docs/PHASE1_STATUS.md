# Phase 1 status

> Superseded for current counts/status by [PHASE2_STATUS.md](PHASE2_STATUS.md). Phase 1 results below were not changed; all Phase 1 tests still pass inside the Phase 2 totals (281 passed, 1 skipped).

Levels: **implemented** (code exists) · **unit tested** (mock/synthetic) · **integration tested** (real Docker/Git/harness) · **live verified** (real external service) · **pending**.

| Item | Level | Evidence / note |
|---|---|---|
| Package, `patchproof` CLI, ruff | integration tested | editable install; `ruff check` clean |
| Config + secret redaction | unit tested | 84 unit tests pass |
| Public registry (3 cases) | unit + integration tested | real manifests validate; private fields rejected |
| SIE client (retry, validation, capabilities) | unit tested (mock) + live verified (happy path only) | retry/429/503 paths exercised by mock only, not live |
| **SIE live auth / embed / rerank** | **live verified** | real HTTPS to `api.superlinked.com`; 55 models discovered; embed `BAAI/bge-m3` (1024 dims); rerank `Qwen/Qwen3-Reranker-0.6B`. 3 live tests passed in two separate runs. See smoke-test latencies below |
| Historical source prep (3 cases) | integration tested | commit, tree id and snapshot checksum verified; no `.git` |
| Line count (measured, `.py` physical lines) | integration tested | 20590: 701,423 total / 487,723 non-test; 12419: 452,602 / 311,121; 18199: 661,327 / 466,058. All ≥ 50,000 by this method |
| Policy, executor, Docker backend | unit + integration tested | 72 security tests incl. real-container no-network, non-root, ro mount, timeout kill, bounded output |
| Restricted approved command | integration tested | `pytest sympy/core/tests/test_symbol.py` ran in sandbox on 20590 snapshot, exit 0 |
| Blocked unsafe action | integration tested | `patchproof security demo`: 5 simulated actions blocked, backend invoked 0 times |
| Approval binding | unit tested | invalid after patch change / expiry; external actions disabled |
| Audit JSONL | unit tested | hash chain = tamper-evident only |
| SWE-bench adapter | integration tested | pinned 3.0.17, 1 worker, `--namespace ''` |
| **Gold-patch infrastructure validation** | **integration tested (official harness: resolved)** | 20590 resolved (237 s), 12419 resolved (158 s), 18199 resolved (282 s). Infra validation only, not agent results |
| Candidate evaluation interface | implemented, unit tested (command/report parsing); never run | no candidate patches exist yet |
| Evidence scaffolding | unit tested | no ECV logic |
| Repair agent, ECV, counterexamples, mutation testing, LLM use | pending (Phase 2+) | |

## Test results (last run)

* unit: 84 passed · security: 72 passed · integration: 11 passed, 0 skipped (incl. 3 live SIE) · **total 167 passed, 0 failed, 0 skipped** · ruff check + format clean · `pip check` clean · coverage 89%

## Preliminary SIE smoke-test latencies (NOT a benchmark)

Two live runs, one request each, single client, unspecified network and cold/warm state; n=2, so no
statistical meaning. Do not cite as performance.

| Operation | Model | Run 1 | Run 2 |
|---|---|---|---|
| Embedding (1 text) | `BAAI/bge-m3`, 1024 dims | 452.81 ms | 466.44 ms |
| Reranking | `Qwen/Qwen3-Reranker-0.6B` | 423.02 ms | 521.90 ms |

## Gold-patch infrastructure validation vs autonomous repair

* **Gold validation (done)**: the official harness resolved all three instances using the *reference*
  patches. This proves Docker, images and the evaluation environment work. It is **not** a PatchProof
  result.
* **Autonomous repair (not started)**: PatchProof has generated no patch, run no repair loop and has
  no held-out grading result. Any repair success rate is currently undefined.

## External blockers

1. **LLM credentials** unset; not needed until Phase 2.
2. Resolved since the first Phase 1 report: SIE key supplied and live verified; private evaluator
   directory relocated outside the repository (`../PatchProof-Evaluator/`); `.env` ignored/untracked.

## Limitations

See THREAT_MODEL.md. Also: `apply_patch` unit/security-tested only on synthetic workspaces; sandbox image is Python 3.9 only; sandbox tests of other SymPy versions untested; held-out candidate grading never exercised; coverage 79% overall (CLI/harness runtime paths lightly covered).

## Not claimed

No benchmark performance, no novelty, no hackathon readiness. Hackathon requirements still unmet: three end-to-end repair cases, a measured quantitative comparison, and a demonstrated justified abstention (a blocked unsafe action *is* demonstrated).
