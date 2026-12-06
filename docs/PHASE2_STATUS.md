# Phase 2 status (retrieval, evidence and autonomous repair foundations)

Evidence levels used below: **implemented** · **unit tested** (mock/synthetic) · **integration tested**
(real Docker/Git/sandbox, scripted-mock LLM) · **live verified** (real SIE) · **pending**.
Result classes are kept strictly apart: *synthetic*, *gold-patch infrastructure validation*,
*public verification*, *independent held-out*.

## Verdict

* Phase 2 **infrastructure** is implemented and tested; live SIE retrieval and live generation work.
* A real autonomous repair attempt on `sympy__sympy-20590` was run in both configurations.
  **Neither produced a publicly verified candidate. No independent held-out grading has been run, so there
  is no repair success to report. Do not read any "resolved" claim into this document.**

## Confirmed generation provider

| Item | Value |
|---|---|
| Provider | Superlinked SIE Serverless, OpenAI-compatible `POST /v1/chat/completions` (documented) |
| Model | `deepseek-ai/DeepSeek-V4.1-Flash-1017` — discovery lists `outputs=['tokens']`, `tools=true`, `grammar=['json_schema']`, 1,000,000 ctx |
| Auth | existing `SIE_API_KEY` reused internally (never printed/stored); no separate provider configured |
| Protocol | strict JSON action protocol validated by Pydantic. Native tool calling is advertised but **not used**: one uniform path, easier to validate |
| Other generation-capable models seen in discovery (not used) | `Qwen/Qwen3.8-27B-FP8` (8,192 ctx — too small for a 12k-token evidence context), `zai-org/GLM-5.4` (returned empty content under a 32-token cap in a smoke probe; not investigated further), `Qwen/Qwen3.5-4B`, `google/gemma-4-31B-it:*` |
| Embedding/rerank models rejected for generation | explicit `unsupported_capability` error (live-tested for `BAAI/bge-m3`) |
| **Observed quirk** | with `reasoning_effort="medium"` the deployment returned **empty message content** for the JSON protocol (runs `-001/-002`); `"none"` returns valid JSON. Default is now `none`. A short optional `thought` JSON field provides in-band reasoning |
| Cost | provider-reported `credits_charged` only (≈3,000–3,450 per 15-request run). **No money conversion**: pricing is unverified |

## Live API results (this session; single machine; n is tiny)

| Measurement | Result |
|---|---|
| `patchproof llm doctor --live` | PASS; 1.2 s; request id captured; 35/10 in/out tokens; 3 credits |
| Live embeddings `BAAI/bge-m3` | 1024 dims; 201 texts embedded in 7 requests, 18.6 s total (cold, uncached) |
| Live reranking `Qwen/Qwen3-Reranker-0.6B` | 30 candidates; 0.84–1.19 s |
| Embedding cache (live) | 2nd identical retrieval: 201 hits / 0 misses / 0 API calls; retrieval 1.1 s vs 20.9 s |
| Live tests | `test_live_end_to_end_sie_retrieval_with_cache`, `test_live_generation_roundtrip`, `test_live_embedding_model_is_not_accepted_for_generation` — pass |

## Retrieval statistics (`sympy__sympy-20590`, snapshot `cffd4e0f86fe…`)

| Stat | Value |
|---|---|
| Chunks | 42,657 (41,730 AST, 927 text; 1,112 duplicate chunks folded; 1 file skipped; 0 line-fallback files) |
| Index build | ≈10 s (reproducible: two independent builds are byte-identical — tested) |
| Lexical retrieval | 139–435 ms (BM25 over 42.7k chunks, in-process) |
| SIE retrieval | BM25 200 → embed → cosine → 30 → rerank → 12 items; 10 unique files; 12 evidence groups; mean redundancy 0.106; ≈3.9k evidence tokens |
| Design caveat | lexical-prefiltered semantic retrieval, **not** exhaustive vector search: only ≈0.5% of chunks are embedded per query |

No retrieval-quality (Recall@K/MRR) number is reported for the real repository: independent labels do not
exist and none may be derived from private data. The metric functions are unit-tested on synthetic labels only.

## Tests

| Suite | Result |
|---|---|
| Unit | 142 passed |
| Security | 111 passed (72 Phase 1 + 39 Phase 2) |
| Integration | 28 passed, 1 skipped (BLOCKED: paid opt-in test) |
| **Total** | **281 passed, 1 skipped, 0 failed**; coverage 89%; `ruff` clean; `pip check` clean |
| Opt-in paid live test (`PATCHPROOF_RUN_PAID=1`) | 1 passed: the real LLM autonomously fixed a *trivial synthetic* bug and verified it publicly. Shows plumbing works with a real model; says nothing about SymPy difficulty |

Mock/scripted-LLM tests (`tests/agent_fixture.py`, `test_agent_synthetic.py`) exercise the controller, policy,
Docker sandbox and verification for real, but the model is a script; they are not evidence of model quality.

## First real historical repair attempts — `sympy__sympy-20590`

Same snapshot, issue text, model, budgets (3 attempts / 30 tool calls / 15 generations / 20 min) and policy
in both arms. Held-out grading was **not** run. Runs `-001…-003` were pipeline-debugging runs, reported for
completeness; `-004` ran before two generic harness fixes (below), `-005` is the final-code pair.

| Run | Arm | Outcome | Reproduced | Attempts | Gens | Public verified | Notes |
|---|---|---|---|---|---|---|---|
| sie-001 | B1 | FAILED `too_many_invalid_actions` | – | 0 | 7 | – | `reasoning_effort=medium` ⇒ empty replies (3,451 credits) |
| sie-002 | B1 | FAILED `too_many_invalid_actions` | – | 0 | 4 | – | my config change had not applied (still `medium`) |
| sie-003 | B1 | FAILED `generation_limit` | – | 0 | 15 | – | model looped on identical searches; never reproduced |
| sie-004 | B1 | COMPLETE (frozen **unverified**) | yes | 2 | 15 | **no** | patch (298 B) did not stop the reproducer failing |
| lex-004 | B0 | FAILED `generation_limit` | yes | 1 | 15 | – | its only patch was rejected (`old_text` not found) |
| **sie-005** | B1 | FAILED `generation_limit` | yes | 1 | 15 | – | 7 blocked/duplicate actions; no applicable patch |
| **lexical-005** | B0 | COMPLETE (frozen **unverified**) | yes | 1 | 15 | **no** | patch (251 B) did not fix the reproducer |

Reading the table:
* The reproduction step works on real history: in all four runs that reached it, the model wrote a reproducer
  that the sandbox classified as a genuine `behavioral_failure` on the baseline (assertion failure, not an import error).
* The roles of B0/B1 **flipped between the 004 and 005 pairs**. One run per arm cannot rank the arms; this is
  run-to-run model variance. B1 also differs from B0 in embeddings, reranking *and* provenance-aware selection at
  once, so it would not isolate reranking even with more runs.
* The binding constraint was the 15-generation budget: ≈8–9 generations went to inspection, 1 to the reproducer,
  leaving 1–2 for patching. Raising the budget is a Phase 3 experiment decision, not changed here.
* The frozen candidates are **unverified** (the frozen reproducer still fails on them). They were not graded and,
  given the reproducer result, almost certainly would not resolve the issue.

Generic harness fixes made *because of* these runs (no case-specific hints were added): duplicate-action
detection with stale-read invalidation after a patch is applied; explicit "no matches" results; an inspection
budget that forces a reproducer-or-abstain choice; closest-line hints when `old_text` fails to match.

## Public reproduction / verification semantics
* Reproducer: AST-validated (no `os/subprocess/socket/pathlib`, no `open/eval/exec`), stored outside the
  source tree, read-only mounted at `/repro`, run only in the network-less sandbox on the baseline.
  Statuses: `behavioral_failure | passes | import_error | malformed | timeout | other_error`. A nonzero exit alone is never
  "reproduced". Once reproduced it is frozen (SHA-256 recorded, `chmod 444`, re-hashed before each use).
* Public regression tests are the repo's existing tests chosen by the model (≤3 files); run on baseline **and**
  candidate; outcomes: `passed | failed | timed_out | environment_error | blocked | not_executed`. Verified requires
  the frozen reproducer to pass on the candidate **and** no new test failures with ≥1 test passing.
* "Publicly verified" means only that. It is not proof of correctness.

## Acceptance checklist

| # | Criterion | Status |
|---|---|---|
| 1 | Phase 1 tests still pass | ✅ (all Phase 1 tests are inside the 281) |
| 2 | Historical repository indexing | ✅ 42,657 chunks |
| 3 | Chunk provenance reproducible | ✅ byte-identical rebuilds (tested) |
| 4 | BM25 retrieval | ✅ |
| 5 | Live SIE embedding retrieval | ✅ |
| 6 | Live SIE reranking | ✅ |
| 7 | Embedding caching | ✅ (live: 201 hits / 0 API calls) |
| 8 | Evidence selection respects budget | ✅ (unit tested) |
| 9 | Runtime LLM generation live-verified | ✅ `deepseek-ai/DeepSeek-V4.1-Flash-1017` via SIE |
| 10 | Structured agent actions validated | ✅ |
| 11 | Unsafe actions blocked before execution | ✅ (security suite) |
| 12 | Agent operates through restricted tools | ✅ |
| 13 | Real historical repair attempt executed | ✅ 7 runs, 2 comparable pairs |
| 14 | Generate+freeze candidate **or** abstain | ✅ candidates frozen (unverified); abstain path tested |
| 15 | Public verification recorded accurately | ✅ |
| 16 | Independent grading isolated | ✅ separate command, not run |
| 17 | Baseline modes reproducible | ✅ commands + run ids; outcomes vary run to run |
| 18 | Metrics exported | ✅ `runs/<id>/metrics.json` |
| 19 | No secrets/private evaluator data exposed | ✅ scans clean |
| 20 | Docs and tests reflect results | ✅ |
| – | **Autonomous repair success (separate gate)** | ❌ **not achieved; not graded** |

## Remaining blockers / limitations
* No repair has been verified; the model/budget combination did not converge in 15 generations.
* Held-out grading deliberately not run (needs your explicit authorization; see commands).
* Only one SymPy case attempted; one run per arm per code version; no statistics.
* `apply_patch` still runs `git apply` on the **host** (hardened: path/symlink/protected-file/binary/mode validation,
  `GIT_CEILING_DIRECTORIES`, scrubbed env, `--check` first, atomic by git, candidate rebuilt from the snapshot every
  attempt). Moving it into a container was not done to avoid destabilising Phase 1.
* Reproducer/test code runs in a Docker sandbox but Docker Desktop's VM and default seccomp are trusted.
* Token counts are provider-reported; evidence tokens are chars/4 estimates.
* Pricing unverified, so no monetary cost is reported.
* `reasoning_effort` other than `none` is unusable with the JSON protocol on this deployment; reasoning-heavy runs untested.

## Exact commands

```bash
cd PatchProof && source .venv/bin/activate
patchproof llm doctor --live
patchproof index build --case sympy__sympy-20590
patchproof retrieve --case sympy__sympy-20590 --query "Symbol __dict__ slots" --mode lexical
patchproof retrieve --case sympy__sympy-20590 --query "Symbol __dict__ slots" --mode sie
patchproof repair --case sympy__sympy-20590 --mode lexical --run-id MY-LEX
patchproof repair --case sympy__sympy-20590 --mode sie     --run-id MY-SIE
patchproof run inspect --run-id MY-SIE
patchproof metrics compare --runs MY-LEX MY-SIE
# Independent held-out grading — ONLY with explicit authorization, once per frozen candidate:
patchproof evaluate candidate --case sympy__sympy-20590 --run-id MY-SIE --confirm-final
pytest -q                                   # 281 passed, 1 skipped
PATCHPROOF_RUN_PAID=1 pytest tests/integration/test_phase2_live.py -k synthetic_autonomous -s   # opt-in
```

> **Update:** superseded for the current controller by [PHASE21_STATUS.md](PHASE21_STATUS.md). The Phase 2 runs above remain valid records of controller `phase2`.
