# Phase 8.4 — Retrieval Integration and Successor Runtime (`patchproof-next-0.5`)

DEVELOPMENT-ONLY. Scripted models and a SCRIPTED SIE transport only (never labelled live). No paid inference, grading, commits or pushes. Evidence: `results/phase8_4/run_*/` (fresh directory per run; earlier runs kept: `run_20261207T140837Z` is an empty directory from a failed first compare attempt, `run_20261207T141018Z` is a superseded integrated run made before a defect correction).

## Existing capabilities reused (unchanged)
Chunker/AST index, BM25, symbol localisation (`SymbolIndex`: definitions, class hierarchy), SIE embedding with cache, SIE rerank, `select_evidence` fusion with provenance groups, `build_evidence_pool`, `extract_constraints`, `RepairAgent`, Docker backend, action policy, audit chain, ECV successor 0.3, repair-next-0.4.

## New (retrieval_next)
Bounded depth-1 static structural expansion (`expand.py`): from definition seeds (<=4) add callers, tests, imports and docs found by Python `ast`/word match in indexed chunks; limits depth 1, <=24 additional, <=4 per seed. Dynamic references (`getattr(mod, "name")`) and unparseable chunks are reported as unresolved, never added as edges. Priors/order are HEURISTIC constants. Expansion enters the candidate pool, so expanded chunks still pass SIE scoring/rerank and the unchanged final budget (`StructuralRetriever`). No complete call-graph claim.

## Retrieval comparison (fixed synthetic fixture, relevance set predeclared, scripted SIE; mechanism only)
Denominator: 4 relevant items (definition, caller, test, doc); 2 of them structural.

| retriever | mode | final_k | recall | structural | distractors | tokens | ms |
|---|---|---|---|---|---|---|---|
| R | lexical | 4 | 0.75 | 1/2 | 0 | 99 | 1.0 |
| Structural | lexical | 4 | 0.75 | 1/2 | 0 | 99 | 1.0 |
| R | lexical | 6 | 1.00 | 2/2 | 1 | 169 | 0.7 |
| Structural | lexical | 6 | 1.00 | 2/2 | 1 | 169 | 1.0 |
| R | sie | 4 | 0.75 | 1/2 | 1 | 130 | 7.1 |
| Structural | sie | 4 | 0.75 | 1/2 | 1 | 130 | 4.8 |
| R | sie | 6 | 1.00 | 2/2 | 2 | 188 | 3.2 |
| Structural | sie | 6 | 1.00 | 2/2 | 2 | 188 | 3.0 |

**Result: no improvement on this fixture.** Existing symbol localisation + lexical retrieval already surfaced the same items; all 4 expansion edges were already in the pool (`new_candidates` 0). Incremental value of structural expansion is therefore UNPROVEN here. The fixture was not changed after observing this. The only unresolved-reference case (`getattr` through a wrapper) was not detected, which is a known limitation.

## Evidence-to-ECV integration
`product_next/runtime.prepare_from_retrieval`: real retriever -> `build_evidence_pool` -> `extract_constraints` (scripted model reading the real prompt) -> ECV prepared/frozen before any candidate. Spans use the ecv-spec-2 code-point convention against the retrieved chunk text; evidence digests are re-checked against the frozen manifest before every verification (`EvidenceBoundController`). Agent and verifier retrieve separately (overlap allowed, roles separate; verifier never sees candidates).

## Runtime selector
`product_next/selector.py`: `stable` (product-protocol-1.0, default) and `successor` (patchproof-next-0.5). Unknown values rejected, no fallback; selection persisted write-once with the implementation digest before execution; a bound job cannot be rebound; jobs without a record keep the stable interpretation. Stable remains default until a live smoke run passes.

## Correction to repair-next-0.4
A revision edit rejected before producing a candidate was misread as a duplicate (false NO_PROGRESS). Corrected in `product_next/agent.py` (`SuccessorRepairAgent`, id `rejected-revision-not-duplicate-0.5`); the 0.4 module is untouched.

## API / website status
NOT integrated this phase. Successor path is script/CLI-level only (`scripts/run_integrated_next.py`); API manifests through 1.3 untouched. Existing `HardenedPreparer` ingestion and job directories were not exercised by the successor. Website integration pending.

## Integrated synthetic workflow (real index, structural expansion, scripted SIE/models, real RepairAgent, Docker)
I1: constraints from retrieval, suite frozen, defective candidate passes public tests, ECV REJECT (BUG_NOT_FIXED), bounded feedback, revised candidate, same frozen digest, mutation 4 eligible: public 0 / combined 4 / ECV-only 4 (constructed mechanism fixture), ACCEPT; independent check passed; audit chain valid; 0 verifier generation after freeze. I2 snapshot tamper -> ABSTAIN INTEGRITY_FAILURE; I3 suite tamper -> ABSTAIN INTEGRITY_FAILURE; I4 revision escape edit rejected, REJECT retained; I5 duplicate -> NO_PROGRESS; I6 budget -> 3 candidates, REJECT retained; I7 no constraints -> NOT_RUN. Scripted, not live autonomous repair; ACCEPT after feedback is adaptive to the frozen suite.

## Unified accounting (`budget_report.json`)
Reported: retrieval embed/rerank requests (scripted), extraction requests, verifier generation requests (cap 2), repair generation requests, agent tool calls, candidate attempts, ECV+mutation sandbox executions (not split), wall-clock. Unavailable (null, not zero): repair sandbox executions, input/output tokens, provider credits.

## Remaining limitations
No live SIE/provider evidence; structural expansion unproven; narrow rule registry; API/website and product ingestion not wired; safety-policy violation under the agent exercised only via out-of-workspace edit; presentation mapping is a function (`present`), not yet surfaced in a UI.

## Live smoke prerequisites
See `docs/PHASE8_4_LIVE_SMOKE_PLAN.md`: publish the frozen fixture, verify URL/commit, separate authorization.
