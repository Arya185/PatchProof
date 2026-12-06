# Phase 2.1 status — autonomous repair stabilisation (controller `phase2.1`)

Result classes are kept separate: *synthetic tests* · *public verification* · *independent held-out grading*.
**No held-out grading has been performed. The pilot candidate is "publicly verified", NOT "SWE-bench resolved".**
Diagnostics that motivated the changes: [PHASE21_DIAGNOSTICS.md](PHASE21_DIAGNOSTICS.md).

## Outcome

| Gate | Result |
|---|---|
| Real historical defect autonomously reproduced | ✅ `sympy__sympy-20590` — baseline `behavioral_failure` (AssertionError, not an import error) |
| Applicable patch autonomously generated | ✅ 1 attempt, 401 B, by `deepseek-ai/DeepSeek-V4.1-Flash-1017` |
| Frozen reproducer passes on the candidate | ✅ (`reproducer_on_candidate: passes`) |
| Required public regression tests pass | ✅ `sympy/core/tests/test_assumptions.py`: 74 passed on baseline and on candidate, 0 new failures |
| Candidate frozen with SHA-256 | ✅ `8acc7e5099037d4c1aea9a12bbd2a2a86a07880efb297a04628c7af68d6e6bcf` |
| Label | **publicly verified** (public checks only) |
| Independent held-out evaluation | ❌ not run (not authorised) |

Pilot: run id `phase21-20590-sie-pilot-001`, mode `sie` (B1), `reasoning_effort=none`, 1 run. Trace:
`INITIALIZE > RETRIEVE > INSPECT > REPRODUCE > PROPOSE_PATCH > POLICY_CHECK > APPLY_PATCH > RUN_PUBLIC_TESTS > FREEZE > COMPLETE`.
The pilot succeeded on its first attempt, so the permitted second pilot and the `sympy__sympy-12419` pilot were
**not run**; `sympy__sympy-18199` was not run.

**What this does and does not show.** One successful run on one case, after the Phase 2 pair of runs on the same case
failed and swapped outcomes between arms, is an anecdote: it demonstrates the pipeline can reach a publicly verified
candidate, not that it does so reliably (no repeat runs, no B0 run under this controller version, no statistics).
Public verification here used 74 tests the *model chose* (`test_assumptions.py`); it is a narrow regression net, not proof
that the patch is correct or complete. Phase 2 runs (`controller_version` absent / `phase2`) and Phase 2.1 runs are different
configurations and are **not** pooled into a controlled comparison.

## What changed (all generic; no case-specific knowledge)

* **Localisation** (`retrieval/symbols.py`, same in B0 and B1): extract symbols/dunders/filenames/exceptions from the public issue →
  look them up in the AST index → compact **class outlines** (bases, docstring line, class-level attributes such as `__slots__`,
  method names) → bounded base-class BFS (depth ≤3, ≤8 classes) → associated tests, callers, docs. Symbol-linked chunks lead the
  lexical ordering (B0) or are force-included in the rerank shortlist (B1) and get a selection prior. Lexical and semantic stay
  distinct (`mode`, `bm25_score` vs `semantic_score`/`rerank_score`; retrieval metrics record `localization="2.1"`).
* **Selector**: `S = 0.4R+0.3T+0.3C−0.3D+0.3P`; coverage is multiplied by a relevance gate; items with R<0.1 and no symbol link are ineligible.
* **Budgets** (controller-enforced): 40 total generations; stages inspect 12 / reproduce 6 / patch 14 / verify 8 (they sum to 40, so patching is reserved);
  5 repair attempts; 60 tool calls (was 30 — raised deliberately because `inspect_batch` does up to 4 lookups per model turn);
  20-min wall clock, per-test timeout, output and resource limits unchanged; **15,000-credit hard cap per run** (`limit:credit_budget`).
  The last turn of a stage is restricted to its exit actions. Distinct termination reasons: `limit:inspection_budget`, `limit:reproduction_budget`,
  `limit:patch_budget`, `limit:verification_budget`, `limit:generation_limit`, `limit:tool_call_limit`, `limit:wall_clock_exceeded`, `limit:credit_budget`,
  `attempts_exhausted_*`, `infrastructure_failure:provider_*`.
  Stage attribution is by state: the turn that *emits* `create_reproducer` is an `inspect` turn; `reproduce` counts turns after a reproducer failed.
* **Context**: `agent/context.py` ledger — deduplicated line ranges (EOF-aware), search digest, symbol lookups, 36k-char cap with oldest-first eviction;
  evidence full for 2 turns then compact (with explicit truncation markers); issue, frozen reproducer, current patch and latest verification are never evicted.
  Added `symbol_lookup` and `inspect_batch` actions; duplicate reads cost no tool call.
* **Patch revision**: unchanged exact-match + deterministic diff + rebuilt-from-snapshot candidate; mismatch feedback now includes a numbered ±6-line excerpt of the
  snapshot file. Path/protected-file/test-file rules untouched.
* **Outcome taxonomy** (`candidate_status`): `no_applicable_patch | applicable_unverified | reproducer_failure | public_regression_failure | infrastructure_failure | agent_abstention | publicly_verified`.
  Verified requires reproducer `passes` **and** a valid test execution (≥1 passed, no new failures vs baseline, baseline executed).
* **Provider resilience** (generation policy per SIE's retry guidance): retry 429/503 only with `Retry-After` and no `X-SIE-Fallback-Error`; ≤120 s per wait; 600 s deadline;
  per-attempt timeout 240 s; never retry 401/402/403/timeouts. Logical requests (`llm_requests`) vs HTTP attempts (`llm_http_attempts`) recorded separately.
* **Versioning**: `config.json`, `metrics.json`, `frozen.json` carry `controller_version=phase2.1` and the full limits/model/retrieval configuration. Run ids are never overwritten.
* **Not done**: containerised patch application (still hardened host-side `git apply`; documented limitation).

## Tests (command: `pytest --cov=patchproof --cov-report=term -q`)

| Suite | Result |
|---|---|
| Unit | 163 passed |
| Security | 117 passed |
| Integration | 38 passed, 1 skipped (BLOCKED: paid opt-in test) |
| **Total** | **318 passed, 1 skipped, 0 failed** |
| Coverage | **90%** (4141 statements, 419 missed) |
| `ruff check`, `ruff format --check`, `pip check` | clean |

Mock/scripted-LLM tests prove controller/policy/sandbox behaviour only. Live checks this session: `doctor --live-sie` (55 models; embeddings 1024-d, ~378 ms; rerank ~438 ms)
and `llm doctor --live` PASS; live SIE retrieval with symbol-forced shortlisting ran (208-item pool, 37 reranked, cache 201 hits / 8 misses).

Security regressions added for every controller change: `inspect_batch` cannot bypass path/evaluator policy, cannot smuggle `create_reproducer`/`propose_patch`/nesting or exceed 4 items;
`symbol_lookup` is data-only; edit-failure excerpts never read outside the snapshot; invalid/blocked replies still consume stage budget; stage budgets cannot skip the verification gate;
credit cap is a hard stop; no test weakening, no run overwrite. All Phase 1/2 security tests still pass.

## Metrics for the pilot (`runs/phase21-20590-sie-pilot-001/metrics.json`)

| Stage | Requests | HTTP attempts | Input tokens | Output tokens | Credits |
|---|---|---|---|---|---|
| inspect (includes the turn that created the reproducer) | 12 | 12 | 127,405 | 1,264 | 3,980 |
| reproduce (retry turns) | 0 | 0 | 0 | 0 | 0 |
| patch | 1 | 1 | 15,926 | 222 | 505 |
| verify | 0 | 0 | 0 | 0 | 0 |
| **Total** | **13** (of 40) | **13** | **143,331** | **1,486** | **4,485** |

Tool calls 42/60, duplicates answered from context 6, blocked 0, invalid 0, peak ledger 33.7k chars, wall time 39 s.
**Provider credits consumed by the pilot: 4,485** (provider-reported). At SIE's *documented* rate (1 credit = $0.00001) that is ≈ $0.045; the rate is documented, not verified billing,
and the account balance can only be read in the console. Phase 2.1 development also spent small amounts on probes and live checks (not itemised).

## Limitations / blockers
* Single run, single case, single arm; no repeat runs → no reliability claim. Held-out grading pending authorisation.
* Public verification relied on a model-chosen test file; broader regression coverage is Phase 3 work.
* Host-side `git apply` remains; Docker VM trusted; temperature 0 is non-deterministic on this provider.
* 12419 and 18199 untouched under the new controller.

## Exact commands

```bash
cd PatchProof && source .venv/bin/activate
pytest --cov=patchproof --cov-report=term -q      # 318 passed, 1 skipped, 90% coverage
ruff check src tests && pip check
patchproof llm doctor --live
patchproof index build --case sympy__sympy-20590
patchproof repair --case sympy__sympy-20590 --mode sie --run-id MY-RUN     # new id each time; ≤15k credits
patchproof run inspect --run-id phase21-20590-sie-pilot-001
patchproof metrics compare --runs phase21-20590-sie-pilot-001
# Held-out grading only with explicit authorisation, once per frozen candidate:
patchproof evaluate candidate --case sympy__sympy-20590 --run-id phase21-20590-sie-pilot-001 --confirm-final
```
