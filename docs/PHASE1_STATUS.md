# Phase 1 status

Levels: **implemented** (code exists) · **unit tested** (mock/synthetic) · **integration tested** (real Docker/Git/harness) · **live verified** (real external service) · **pending**.

| Item | Level | Evidence / note |
|---|---|---|
| Package, `patchproof` CLI, ruff | integration tested | editable install; `ruff check` clean |
| Config + secret redaction | unit tested | 84 unit tests pass |
| Public registry (3 cases) | unit + integration tested | real manifests validate; private fields rejected |
| SIE client (retry, validation, capabilities) | unit tested **(mock transport only)** | |
| **SIE live auth / embed / rerank** | **BLOCKED – not live verified** | no `SIE_API_KEY` is available in this environment (none in env or `.env`). Earlier 401 "Invalid API key" remains unresolved. 3 live tests SKIPPED as BLOCKED. |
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

* unit: 84 passed · security: 72 passed · integration: 8 passed, 3 skipped (all BLOCKED live-SIE) · ruff clean

## External blockers

1. **SIE API key** — required for criteria 6 and 7. Obtain from console.superlinked.com, US region; set `SIE_API_KEY` in `.env`; run `patchproof doctor --live-sie`. Docs note a new key may 503 `KEY_STATE_UNAVAILABLE` for a few seconds.
2. **Private evaluator directory** still physically at `PatchProof/evaluator_private` (git-ignored, un-staged). Config expects `../PatchProof-Evaluator/evaluator_private`. User should move it (not done: contents must not be touched by the agent).
3. LLM credentials unset (not needed in Phase 1).

## Limitations

See THREAT_MODEL.md. Also: `apply_patch` unit/security-tested only on synthetic workspaces; sandbox image is Python 3.9 only; sandbox tests of other SymPy versions untested; held-out candidate grading never exercised; coverage 79% overall (CLI/harness runtime paths lightly covered).

## Not claimed

No benchmark performance, no novelty, no hackathon readiness. Requirements 7–10 of the hackathon list are not yet satisfied.
