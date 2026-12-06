# Phase 3 status — ECV implemented; one live historical smoke case

Result classes are kept separate: **synthetic** · **gold-patch infrastructure validation** (Phase 1) · **public verification** · **ECV decision** · **official held-out grading (NOT RUN)**.
Nothing here is a claim of repair success, novelty, or statistical significance.

## What was built and verified
* Provenance-aware evidence + constraint extraction (live SIE generation), independent verifier context, declarative counterexample specs compiled by a fixed trusted runner, baseline classification, freeze manifest with
  digest integrity, sandboxed execution, AST mutation adequacy, deterministic decisions, B0/B1/ECV comparison, metrics, CLI, audit events.
* **Baseline** (reproduced before changes): 318 passed, 1 skipped (matches the reported Phase 2.1 numbers; its coverage read 85% only because new untested modules appeared mid-run — re-measured below).
* **Now**: **458 passed, 1 skipped, 0 failed**; coverage **89%** (6026 statements, 683 missed) via `pytest --cov=patchproof --cov-report=term -q`; `ruff check`, `ruff format --check`, `pip check` clean.
  Unit 252 · security 150 · integration 56 (+1 skipped: paid opt-in test, BLOCKED). New in Phase 3: ≈140 tests (89 unit, 33 security, 18 integration).

## Synthetic results (scripted verifier = MOCK; sandbox, freeze, mutation, decisions = REAL) — `patchproof ecv synthetic`
All 10 scenarios match expectations (`results/phase3/synthetic/synthetic_results.json`):
| Scenario | Decision |
|---|---|
| correct candidate | **ACCEPT** (5/5 mutants killed; 1 killed only by an ECV test) |
| defective candidate (passes public tests + the issue example, wrong on `[1,1,2]`) | **REJECT `BUG_NOT_FIXED`** — public tests green, frozen invariant fails |
| regression-causing candidate | REJECT `PUBLIC_REGRESSION` |
| module-level fix (no eligible mutants) | ABSTAIN `ADEQUACY_UNAVAILABLE` (not 0, not 100%) |
| surviving mutant, score < 0.95 | ABSTAIN `INSUFFICIENT_ADEQUACY` |
| conflicting evidence | ABSTAIN `EVIDENCE_CONFLICT` |
| tampered frozen suite | ABSTAIN `SUITE_INTEGRITY_FAILURE` |
| patch touching tests | REJECT `SECURITY_POLICY_VIOLATION` (blocked before execution) |
| provider outage during prepare | ABSTAIN `PROVIDER_FAILURE` (nothing frozen) |
| execution budget exhausted | ABSTAIN `BUDGET_EXHAUSTED` |
Also unit/integration-tested: fabricated evidence refs, duplicate provenance, unsupported (advisory) constraint cannot reject, invalid/timeout/error/equivalent mutants excluded from the denominator.

## Live results (real SIE; `sympy__sympy-20590`)
| Item | Result |
|---|---|
| Live retrieval | SIE embeddings (`BAAI/bge-m3`, 1024-d, cache 209 hits/0 misses on the frozen run) + rerank (`Qwen/Qwen3-Reranker-0.6B`); symbol localisation resolved `Symbol` + 4 base classes; 13 evidence items, 13 provenance groups |
| Live extraction (SIE generation `deepseek-ai/DeepSeek-V4.1-Flash-1017`, separate handle) | 8 constraints, 0 rejected, all cite retrieved ids; corroboration counted by distinct provenance groups |
| Live spec generation (separate handle) | prompt v1 (`ecv-20590-001`): **ABSTAIN `NO_VALID_COUNTEREXAMPLE`**; (`-002`): 1 weak advisory test (7 specs rejected on schema errors). After adding an explicit schema + one validator-feedback correction round (**v2**, motivated by those *public* schema errors): `-003` froze **5 valid tests** (3 bug-reproducing, 2 regression-preserving; 3 definitive) after dropping 2 for baseline errors |
| Suite freeze | `ecv-20590-003`, digest `81751913dd4bc714…`, frozen 2026-12-06T15:58:42Z — **before** the B0/B1 candidates were generated (prospective) |
| Candidates (Phase 2.1 controller, fresh runs) | B1 `phase3-20590-b1-001`: frozen **unverified** (tool-call cap), sha `93f2ec2c…`; B0 `phase3-20590-b0-001`: publicly verified by its own loop, sha `8acc7e50…` (byte-identical to the Phase 2.1 pilot patch) |
| **ECV on the identical B1 candidate** | **REJECT `BUG_NOT_FIXED`**: `t1_symbol_no_dict` fails (`Symbol` still exposes `__dict__`) although the 227 existing public tests pass. B1's own loop had also marked it unverified (its reproducer failed), so ECV *agrees* with, rather than uniquely adds to, that outcome here |
| ECV on the B0 candidate | **ABSTAIN `ADVISORY_INVARIANT_FAILED`**: all 3 definitive tests pass; one *advisory* generated test (`t3b_symbol_name_roundtrip`) fails — the test is itself flawed (it compares a `Symbol` object to the string `'s'`, which is also why it "failed" on the base). Mutation adequacy is also **unavailable**: the patch adds a class attribute, so no function region/mutants exist. I kept the pre-set conservative policy rather than relaxing it after seeing this result |
| Mutation adequacy (historical) | unavailable for both (B1: skipped because a definitive failure already decided REJECT; B0: no eligible mutants) |
| Official grading | **NOT RUN** (needs explicit authorisation). `accepted & resolved`, false-acceptance rate etc. are therefore unavailable (denominator 0) |
No historical candidate was ACCEPTED by ECV. This is one case, two candidates, and says nothing about ECV's general benefit.

## Usage (provider-reported; no monetary conversion made; documented rate 1 credit = $0.00001 ⇒ well under the $2 target)
| Item | Requests | Credits | Notes |
|---|---|---|---|
| `ecv-20590-002` prepare (v1) | 1 extraction + 1 spec | 515 | |
| `ecv-20590-003` prepare (v2, frozen) | 1 extraction + 2 spec (incl. correction round) | 594 | 10,075 in / 2,423 out tokens; 3 HTTP attempts |
| `ecv-20590-001` prepare (v1) | recorded neither | not recorded | abstained; diagnostics persistence was added afterwards |
| B1 repair run | 22 | 6,086 | 190,001 in / 3,134 out |
| B0 repair run | 13 | 4,372 | 139,867 in / 1,414 out |
| ECV `verify` (all) | **0 model requests** | 0 | deterministic after freeze |
Recorded total ≈ 11.6k credits ≈ $0.12 at the documented rate. SIE/provider credits and tokens are not interchangeable and are reported as received.

## Acceptance criteria
| # | Criterion | Status |
|---|---|---|
| 1 | Existing regression tests pass | PASS (318/1 baseline reproduced; all still pass inside 458/1) |
| 2 | New ECV unit tests pass | PASS |
| 3 | New security tests pass | PASS |
| 4 | Live SIE retrieval **and** constraint extraction demonstrated | PASS (via SIE `/v1/chat/completions`; no native SIE extraction endpoint was used — discovery lists only NER/json models unsuited to behavioural constraints) |
| 5 | Constraints cite valid public evidence | PASS (fabricated ids rejected; 0 rejected live) |
| 6 | Duplicate provenance not independent corroboration | PASS (unit-tested) |
| 7 | Verifier context isolated from repair context | PASS |
| 8 | Counterexamples frozen before candidate exposure | PASS (structural + live timestamps) |
| 9 | Frozen artefacts integrity-checked | PASS (before and after every run; 7 tamper modes tested) |
| 10 | Invariant tests run in the restricted sandbox | PASS |
| 11 | Synthetic defective patch passes public tests but is rejected by ECV | PASS |
| 12 | Valid synthetic candidate can be accepted | PASS |
| 13 | Insufficient evidence/adequacy ⇒ abstention | PASS |
| 14 | Mutation adequacy calculated correctly | PASS (synthetic + unit); historical **unavailable** |
| 15 | Invalid mutants cannot inflate the score | PASS |
| 16 | B0/B1/ECV conditions implemented | PASS |
| 17 | B1 and ECV use identical candidate hashes | PASS (`93f2ec2c8986…`) |
| 18 | ≥1 historical ECV smoke run attempted, outcome reported | PASS (REJECT / ABSTAIN; no ACCEPT) |
| 19 | Historical snapshots unchanged | PASS (3/3 checksums re-verified) |
| 20 | Private evaluator data inaccessible | PASS (never accessed; sentinel tests; no mounts) |
| 21 | Prohibited action demonstrably blocked | PASS |
| 22 | API and execution budgets enforced | PASS |
| 23 | Audit and metric reports generated | PASS (`results/phase3/`) |
| 24 | Ruff and dependency checks | PASS |
| 25 | Documentation with reproducible commands | PASS |
| – | P1: containerised patch application | **NOT DONE** (hardened host-side `git apply` retained; per-verification disposable workspaces added) |
| – | Optional trusted/official grading of frozen candidates | **NOT RUN** |
| – | Optional ECV-triggered revision | NOT RUN |

## Known limitations / unfinished
* Time-box: I did not measure wall-clock against the 165-minute box precisely; P1 containerised patch application and extra operators were dropped, nothing safety-related was.
* Flawed advisory tests can force ABSTAIN on good candidates (observed). A stricter validity check (e.g. rejecting a test whose baseline failure is a type mismatch) is future work; the policy knob exists in code but the default is unchanged.
* Declarative patches (class attributes/module constants) have no mutation sites, so adequacy is unavailable by construction under the default protocol.
* Conflict detection is model-reported. Spec generation needed a correction round (schema compliance); results depend on the provider's model and are non-deterministic.
* One historical case, two candidates, no official grading: no claims about correctness gains, false-acceptance, or significance.

## Exact commands
```bash
cd PatchProof && source .venv/bin/activate
pytest --cov=patchproof --cov-report=term -q        # 458 passed, 1 skipped
ruff check src tests && ruff format --check src tests && pip check
patchproof ecv synthetic --out results/phase3/synthetic
patchproof index build --case sympy__sympy-20590
patchproof ecv prepare --case sympy__sympy-20590 --suite-id ecv-20590-003 --mode sie        # live; freezes the suite
patchproof repair --case sympy__sympy-20590 --mode sie     --run-id phase3-20590-b1-001   # candidates AFTER the freeze
patchproof repair --case sympy__sympy-20590 --mode lexical --run-id phase3-20590-b0-001
patchproof ecv verify --case sympy__sympy-20590 --suite-id ecv-20590-003 --verification-id ecv-20590-003-v2-b1 --run-id phase3-20590-b1-001   # exit 0 ACCEPT / 10 REJECT / 20 ABSTAIN
patchproof ecv verify --case sympy__sympy-20590 --suite-id ecv-20590-003 --verification-id ecv-20590-003-v2-b0 --run-id phase3-20590-b0-001
patchproof ecv compare --case sympy__sympy-20590 --verification-id ecv-20590-003-v2-b1 --b1-run phase3-20590-b1-001 --b0-run phase3-20590-b0-001
patchproof ecv report --id all                       # writes results/phase3/metrics.json + summary.md
# ONLY with explicit authorisation, once per frozen candidate (one-way):
patchproof evaluate candidate --case sympy__sympy-20590 --run-id phase3-20590-b1-001 --confirm-final
```
