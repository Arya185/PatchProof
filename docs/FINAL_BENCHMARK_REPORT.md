# Final benchmark report

Descriptive report of recorded results. Three historical cases, one run per arm: results are anecdotal, with no statistical or causal claim. Official outcomes come only from `results/phase4_3/official_outcomes_recovered.json` (digest `618ee82a0bc3e3c2fd80e80c44f4fb9a5e41979409293c487254230af7c93c12`, recovered from existing records, no regrading).

## Research question
Does verifying an apparently successful repair against candidate-independent, evidence-grounded counterexamples give information that passing public tests does not? The study could not answer this; it documents what a first end-to-end attempt produced.

## ECV methodology
Evidence-Guided Counterexample Verification:
1. Retrieve behavioral evidence from the immutable snapshot (lexical prefilter, semantic retrieval, rerank), grouped by provenance.
2. Extract behavioral constraints with SIE generation; a separate verifier call turns them into structured, declarative counterexample specs (JSON-literal inputs, fixed trusted runner).
3. Validate specs statically and semantically (oracle derivation must quote evidence), execute them on the baseline, quarantine invalid ones, and freeze the suite with a SHA-256 digest.
4. Only then run a candidate: public tests, frozen counterexamples, mutation adequacy.
5. Decide deterministically: ACCEPT, REJECT or ABSTAIN. ABSTAIN means "not enough trustworthy evidence".

## Experimental conditions
- **B0:** lexical retrieval. **B1:** SIE embeddings, reranking and provenance-aware selection (several components change together; this is not a controlled retrieval ablation).
- Same agent, model (`deepseek-ai/DeepSeek-V4.1-Flash-1017`, `reasoning_effort=none`) and budgets per arm. One run per arm.
- Cases: `sympy__sympy-20590`, `sympy__sympy-12419`, `sympy__sympy-18199` (SWE-bench Verified ∩ Lite), harness pinned at `swebench==3.0.17`.

## Candidate-independent suite freezing
Suites are prepared and hashed before any candidate is seen. 20590 (policy v1.0): suite `ecv-20590-003`, SHA-256 `81751913dd4bc71479af12a6259f3132305902544054f5f38025bbe055808fe0`. For 12419 and 18199 preparation abstained (`NO_VALID_COUNTEREXAMPLE`), so no suite was frozen. Failed-preparation diagnostics are preserved, never overwritten.

## Evidence provenance
Each constraint cites evidence IDs and provenance groups; each counterexample must quote its oracle from cited evidence (`oracle_derivation`). Recorded 12419 exploratory preparation: 25,021 indexed chunks, 228 lexical candidates, 58 semantic, 12 reranked source chunks (11 files), 13 evidence items, 8 constraints; no precision or recall was measured.

## Official correctness outcomes (4 unique graded candidates)
| Experiment | Case | Arm | Candidate SHA-256 (prefix) | Official | ECV |
|---|---|---|---|---|---|
| Phase 3 pilot (policy v1.0) | 20590 | B0 | `8acc7e50…` | RESOLVED | ABSTAIN `ADVISORY_INVARIANT_FAILED` |
| Phase 3 pilot (policy v1.0) | 20590 | B1 | `93f2ec2c…` | UNRESOLVED | REJECT `BUG_NOT_FIXED` |
| Phase 4 original | 12419 | B0 | `f57d125f…` | UNRESOLVED | NOT RUN |
| Phase 4 original | 12419 | B1 | `cabb2de6…` | UNRESOLVED | NOT RUN |

1 resolved, 3 unresolved. Both 20590 candidates passed the same 227 public tests; the original repair loop left B1 unverified.

## Phase-separated results
| Phase | Repair runs | Candidates | Resolved | Conservative yield |
|---|---|---|---|---|
| Phase 3 pilot | 2 | 2 | 1 | 50% |
| Phase 4 original | 4 | 2 | 0 | 0% |
| Phase 4.2 post-pilot exploratory | 2 | 0 | 0 | 0% |

Phase 4 original includes the two 18199 runs (NO_CANDIDATE, `abstain:cannot_reproduce`). Phase 4.2 reran 18199 under a stricter reproduction rule (protocol `ecv-protocol-1.2.1`, informed by public diagnostics, so not a fresh prospective experiment): ECV preparation again abstained (7 specs generated, all schema-valid, 0 passed semantic/oracle validation) and both repair arms again produced no candidate. NO_CANDIDATE is not an unresolved patch; NOT RUN is not a rejection.

## Coverage and yield (descriptive, across phases)
8 repair runs, 4 candidates (50% generation coverage), 4 graded (100% grading coverage of candidates), 1 resolved: 25% resolution among graded, 12.5% conservative repair yield (resolved / all repair runs). Policy v1.0 and v1.1 are not pooled for inference.

## ECV decision analysis
Candidate verification decisions: 0 ACCEPT, 1 REJECT (officially unresolved), 1 ABSTAIN (officially resolved). The two 12419 candidates were never verified; preparation abstentions are not candidate decisions. **Historical false-acceptance rate is N/A:** ECV never accepted a historical candidate, so the denominator (accepted candidates) is zero. The REJECT agrees with the official outcome but the loop had already left B1 unverified, so we do **not** claim ECV uniquely prevented a false acceptance or improved resolution. ABSTAIN on the resolved candidate means the correct patch was left uncertified.

## Synthetic mutation result (separate from historical)
Synthetic fixture, scripted verifier, scenario `correct_candidate_accepted`: 5 eligible mutants, 5 killed, 1 killed exclusively by ECV tests. Source: `results/phase3/synthetic/synthetic_results.json`. The artifact stores counters, not per-mutant paired outcomes, so no improvement percentage is derived. This is not historical effectiveness.

## SIE usage (provider-reported credits; 1 credit = $0.00001 is documented, not verified)
| Item | Credits |
|---|---|
| Phase 3 pilot (smoke and runs, recorded total) | about 11.6k (see `PHASE3_STATUS.md`) |
| Phase 4 repair (45 requests) plus ECV preparation (2 cases) | 12,565 + 1,156 = 13,721 |
| Phase 4.1 live smoke (3 requests) | 256 |
| Phase 4.2 | 2,947 |
Embeddings `BAAI/bge-m3` and reranking `Qwen/Qwen3-Reranker-0.6B` run through SIE; extraction and spec generation use SIE generation. Phase 3 credits are listed as recorded and were not summed with the others.

## Threats to validity
Three cases and one run per arm; non-deterministic provider generation; B1 differs from B0 in several components at once; pilot policy v1.0 vs later v1.1/1.2 protocols; Phase 4.2 informed by diagnostics; spec generation produced a usable frozen suite on only one case; synthetic fixtures use scripted verifiers; test/coverage numbers are last-reported; patches are applied by hardened host-side `git apply` in a disposable workspace.

## Deviations
- **Outcome exposure:** during the grading-guard investigation, outcome status values for the four graded candidates were briefly shown in an operator tool session. No evaluator logs, held-out tests or reference patches were read; nothing was regraded.
- **Aggregation timing:** the final aggregation manifest (`results/phase4_2/final_experiment_manifest.json`) was created after the existing grading records. Individual candidate and suite freezes are separate and predate grading.
- Official outcomes were recovered from existing records, so the Phase 4 `official_outcomes.json` placeholder remains unchanged and stale.

## Test results
Final full `pytest` run (backend plus dashboard data tests, 2026-12-07): **535 passed, 0 failed, 1 skipped** (the skipped test is the paid opt-in live test, BLOCKED, not run). This equals the last backend run (518 passed, 1 skipped) plus 17 dashboard data tests. Security tests were last reported separately as 150 passed; coverage 86% was last measured before the dashboard tests and was not re-measured. Protocol checks after the run: originals UNCHANGED (60 files), active protocol ACTIVE_OK, source MATCHES.

## Reproducibility
See [REPRODUCIBILITY](REPRODUCIBILITY.md). Frozen artifacts: candidate hashes above, suite digest, protocol manifest `ecv-protocol-1.2.1` (`768cf77d863d120543a0abc4dacb1d744bf1e21c67d24f16c4332c755777ef71`), final manifest digest `901b39571d4626b18bf220459aa9796066cf056652fffd871101352b1dd5e894`.

## Prospective evaluation (separate from everything above)
The historical results above are not pooled with the later prospective campaign (`prospective-eval-0.9`, three different SymPy cases, 16886 / 24562 / 15809). Summary, descriptive only: 3 distinct cases; 3 original attempts plus 1 exploratory rerun; candidate generation 2/3; 2 unique candidates independently graded (16886 resolved, 24562 unresolved; the identical 16886 rerun patch counted once); resolution among graded unique candidates 1/2; conservative yield 1/3; frozen suites 0/4; prospective ECV verdicts 0/4; 21 specifications generated, 20 evidence-grounded, 0 usable oracles. ECV effectiveness, sensitivity, specificity, false-acceptance rate and mutation improvement are NOT_ESTIMABLE. See [PROSPECTIVE_EVALUATION_REPORT](PROSPECTIVE_EVALUATION_REPORT.md) for amendments, the grading driver deviation, resource accounting, limitations and the claims audit.
