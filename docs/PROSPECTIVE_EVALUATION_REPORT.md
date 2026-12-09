# Prospective evaluation report

Descriptive report of the prospective campaign (`prospective-eval-0.9`, execution manifest chain through `prospective-exec-0.9.4`). Three cases, four executions, one model configuration. These results are anecdotal: no statistical, causal or general repair-accuracy claim is made. The curated public derivatives are in [`evidence/prospective/`](../evidence/README.md); the Research Lab tab **Prospective Evaluation** renders them from static data.

> Green tests don't always mean correct code. In this campaign one candidate was independently resolved and one was not; the verifier never produced a usable oracle, so ECV never evaluated a candidate.

## 1. What this evaluation is (and is not)

- **Prospective:** the case registry, protocol and baseline snapshots were frozen before any repair or verification ran. Cases were selected from public metadata only. Evaluator-private records (reference patches, held-out tests) were stored outside the repository and never read by the repair or verification systems.
- **Matched-candidate design:** one stable repair run per case (retrieval through Superlinked SIE, no verifier access), then ECV evaluation of the *identical* candidate hash. The verification suite is frozen before any candidate exists. ECV may not modify the candidate, and no revision loop is used.
- **Not a benchmark and not a controlled ablation:** three cases, one run each, one model, one temperature.
- **Evidence classes are never pooled.** This report covers only the original prospective attempts, one exploratory rerun and independent grading. Historical benchmark, scripted verification experiments, the live product demonstration and the live successor experiments are separate (see the README and [FINAL_BENCHMARK_REPORT](FINAL_BENCHMARK_REPORT.md)).

## 2. Cases, attempts and classification

| Case | Run | Classification | Why it exists |
|---|---|---|---|
| `sympy__sympy-16886` | `p16886-r1` | ORIGINAL_PROSPECTIVE | first prospective attempt; ran before the infrastructure amendment |
| `sympy__sympy-24562` | `p24562-r1` | ORIGINAL_PROSPECTIVE | first attempt under the amended infrastructure |
| `sympy__sympy-15809` | `p15809-r1` | ORIGINAL_PROSPECTIVE | first attempt under the amended infrastructure |
| `sympy__sympy-16886` | `p16886-r2` | EXPLORATORY_POST_INFRASTRUCTURE_FIX_RERUN | rerun after the infrastructure fix, with its own run id |

Three distinct cases; four executions; the executions are **not** four independent cases, and the two 16886 attempts are not independent of each other.

## 3. Infrastructure amendments (disclosed)

1. **Original pytest compatibility failure.** On `p16886-r1` the repository's test runner was incompatible with the pinned pytest, so matched public verification was unavailable (an infrastructure failure, not a candidate result).
2. **Frozen native SymPy runner.** A repository-aware runner profile (pytest, or native `bin/test -C`) is selected once from the immutable baseline, frozen before repair generation, hash-bound to the entry points, identical for baseline, candidate and ECV, and never switched after a failure. Parsers fail closed.
3. **Diagnostic persistence.** The verifier funnel and public-test execution persist as sanitized, allowlisted, write-once artifacts. `p16886-r1` predates this, so its verifier funnel is unavailable.
4. **Execution manifest amendment.** `prospective-exec-0.9.3` and `0.9.4` were frozen before any later run (0.9.4 is active: `765193a8…7206e`). The protocol, registry and snapshots did not change. Drafts discarded before any use are disclosed: an earlier 0.9.2 draft referenced a nonexistent attribute, and an earlier 0.9.4 draft embedded test counts before the tests existed.
5. **Exploratory rerun classification.** `p16886-r2` is an exploratory rerun; `p16886-r1` remains the original attempt.

A latent integration bug (ECV working directory outside the permitted mount roots) and a Phase 8.7 edit that broke an unrelated protocol manifest were found by offline end-to-end tests and fixed before any live run that depended on them.

## 4. Results by attempt

| Run | Candidate | Matched public tests | Frozen suite | ECV | Independent grade |
|---|---|---|---|---|---|
| `p16886-r1` | yes (`c4105fe0…a83c`) | not available (runner incompatible: infrastructure failure) | ABSTAIN | NOT_RUN | **RESOLVED** (via the identical patch, graded once) |
| `p24562-r1` | yes (`5d13efad…858b`) | candidate 104/106 passed, 2 new failures (baseline 106/106) | ABSTAIN | NOT_RUN | **UNRESOLVED** |
| `p15809-r1` | none (agent abstained) | NOT_RUN | ABSTAIN | NOT_RUN | NOT_APPLICABLE_NO_CANDIDATE |
| `p16886-r2` (exploratory) | yes, byte-identical to `p16886-r1` | verified: 44/44 passed, baseline 44/44 | ABSTAIN | NOT_RUN | same patch as above; not graded again |

- A "FINALIZED" runner status is runner completion, **not** repair correctness.
- `p15809-r1` ended `FAILED_candidate_generated`: after three reproducer attempts the frozen classifier labelled the reproducer's own `ValueError` as `other_error` (not a behavioural failure), so the case counted as not reproduced and the agent abstained. It was **not** finalized or relabelled. Whether the classifier caused the abstention is a hypothesis, not a finding.

## 5. Independent grading

Held-out grading used the official SWE-bench Verified harness (`swebench` 3.0.17), once per unique frozen candidate, with no retries, outside every repair and verification path. Only allowlisted aggregates are published.

| Case | Outcome | Patch applied | FAIL_TO_PASS (pass/fail) | PASS_TO_PASS (pass/fail) | Duration |
|---|---|---|---|---|---|
| 16886 | RESOLVED | yes | 1 / 0 | 42 / 0 | 118.7 s |
| 24562 | UNRESOLVED | yes | 0 / 1 | 103 / 2 | 126.4 s |
| 15809 | not applicable (no candidate) | n/a | n/a | n/a | n/a |

- **Deduplication:** the 16886 patches of `p16886-r1` and `p16886-r2` are byte-identical (same SHA-256, base commit, snapshot and evaluation configuration). The patch was graded once and the result is associated with both attempts; it counts as **one** unique candidate.
- **Grading infrastructure failures:** 0/2.
- **Driver deviation:** the standard campaign grading script requires all three cases to be finalized and would have modified original run directories. A separate driver used the same `SWEBenchAdapter` and settings to grade the two eligible candidates while preserving the original artifacts. Its code is a temporary script and is not published.
- **Isolation:** held-out test names, official patches and detailed harness output stay in a separate evaluator directory. A grading-input manifest was frozen (write-once) before grading and the preserved trees were re-hashed afterwards: no mismatch.

## 6. Metrics with denominators

| Metric | Value |
|---|---|
| Distinct cases | 3 |
| Original prospective attempts / exploratory attempts / total executions | 3 / 1 / 4 |
| Candidate generation coverage (original attempts) | 2/3 |
| Unique candidates independently graded | 2 |
| Independently resolved / unresolved / no-candidate cases | 1 / 1 / 1 |
| Resolution among graded unique candidates | 1/2 (descriptive; not general repair accuracy) |
| Conservative resolution yield (original cases, 15809 counted as not resolved) | 1/3 |
| Grading infrastructure failures | 0/2 |
| Matched public-test availability (original attempts) | 1/3 |
| Matched public-test availability (all attempts) | 2/4 |
| Frozen-suite coverage (all attempts) | 0/4 |
| Prospective ECV evaluation coverage (all attempts) | 0/4 |
| ECV effectiveness, sensitivity, specificity, false-acceptance rate, mutation improvement | **NOT_ESTIMABLE** |

## 7. Verifier and oracle diagnostics

Three runs have persisted funnels (`p16886-r2`, `p24562-r1`, `p15809-r1`; 21 specifications). `p16886-r1` has none, and its abstention is **not** assumed to share the cause observed in the rerun.

| Stage | Count |
|---|---|
| Specifications generated | 21 |
| Schema-valid | 21 |
| Evidence and span grounded | 20 |
| Semantically valid | 0 |
| Baseline-executable | 0 (never reached) |
| Usable oracles | 0 |
| Required-constraint coverage | 0/18 |
| Defect-constraint coverage | 0/7 |
| `RULE_NOT_SUPPORTED_BY_EVIDENCE` | 20 |
| `IMPLEMENTATION_ONLY_EVIDENCE` | 1 |

**Evidence grounding is not oracle derivation.** Nearly every specification cited real evidence with a valid span (20/21); none could be turned into a trusted oracle because the evidence did not support a rule the trusted derivation can express. The funnel's coarse `grounding_failure` class label lumps these oracle-stage rejections together and must not be read as span-grounding failure; the per-specification rejection codes are authoritative.

## 8. Resource consumption (provider-reported, not verified billing)

| Run | HTTP attempts | Logical generations | Input tokens | Output tokens | Credits | Unknown-credit calls | Live inference (s) |
|---|---|---|---|---|---|---|---|
| `p16886-r1` | 19 | 8 | 33,419 | 5,622 | 1,914 | 2 | 88.5 |
| `p24562-r1` | 22 | 11 | 61,794 | 4,867 | 2,933 | 2 | 114.2 |
| `p15809-r1` | 21 | 9 | 64,054 | 2,895 | 2,661 | 2 | 97.1 |
| `p16886-r2` | 17 | 6 | 25,466 | 4,667 | 1,562 | 2 | 77.9 |
| **Total** | **79** | **34** | **184,733** | **18,051** | **9,070** | **8** | 377.7 |

Retries 0, blocked requests 0, usage discrepancies 0, no halts. Token counts are committed (provider-reported where available); conservative reservation-based accounting is a different quantity and is not summed here. Eight calls reported no credits (unknown, not zero), so the credit total is a lower bound. Credits are provider-reported usage, not verified financial charges. Grading ran separately (118.7 s + 126.4 s = 245.1 s) and made no model requests.

## 9. Safety and audit

Hash-chained ledger and audit chains verified for all four attempts before and after grading; zero blocked provider requests in every attempt and zero invalid or blocked agent actions in the `p24562-r1` and `p15809-r1` runs; zero evaluator-private markers in public artifacts; sandbox policy unchanged (no network, non-root, read-only root, dropped capabilities). The chains are tamper-evident, not tamper-proof.

## 10. Git history note

During Phase 8.13 the repository HEAD was found to be merge commit `04baaf5` (dated 2026-12-07, before the campaign; its tree equals its first parent's) on branch `feat/prospective-evaluation`, reached by a checkout recorded on 2026-12-09. It changed no frozen implementation, evaluator configuration, candidate artifact or isolation boundary (all frozen artifacts are untracked or digest-verified). An earlier session-start status snapshot showed a different commit than the reflog implies; that discrepancy is unresolved and is not attributed to anyone.

## 11. Limitations

Small sample (three cases, four executions); single model and configuration; infrastructure amendment after the first original attempt; exploratory rerun of 16886 (kept separate); missing original verifier diagnostics for `p16886-r1`; oracle-rule expressivity limitation (no usable oracle in 21 specifications); exception-aware reproduction limitation (15809); incomplete 15809 finalization; no prospective ECV verdicts; incomplete provider credit reporting (8 unknown calls); grading by a separate driver and a single local evaluation per candidate. The full list is `evidence/prospective/limitations.json`.

## 12. Claims audit

| Claim | Status |
|---|---|
| PatchProof produced an independently resolved SWE-bench Verified candidate (1 of 2 unique graded candidates) | supported, descriptive |
| General repair accuracy or success rate | **not claimed** |
| ECV improved repair accuracy or prevented incorrect repairs in the prospective campaign | **not claimed** (no ECV verdicts) |
| ECV sensitivity, specificity, false-acceptance rate, mutation improvement | **NOT_ESTIMABLE** |
| Retrieval superiority | **not claimed** |
| Four attempts as four independent cases | **not claimed** |
| Public-test success implies correctness | **rejected**: 24562 failed public tests and was unresolved, and a candidate that passed matched public tests (16886) was resolved; neither inference is made from tests |
| Mechanics of frozen verification and mutation-informed testing were validated | supported by the separate scripted/controlled experiments, not by this campaign |

## 13. Conclusion

PatchProof demonstrated autonomous repair on real software repositories, including an independently resolved SWE-bench Verified candidate. Its controlled experiments validated the mechanics of frozen counterexample verification and mutation-informed testing. However, prospective evaluation exposed a substantial oracle-derivation coverage limitation: none of the generated specifications became usable verification oracles. Consequently, prospective ECV effectiveness remains unestablished.

## 14. Future research roadmap (documented, not implemented)

Evidence-grounded oracle synthesis; expanded trusted derivation rules; symbolic and metamorphic verification; exception-aware defect reproduction; coverage-soundness calibration; fresh prospective evaluation cases; larger samples and multiple models. Any future implementation must use a **separately frozen protocol**. The graded cases must not be tuned against and then presented as independent evidence; reruns on them would be exploratory, not confirmatory.

## 15. Reproducibility

- Public derivatives: `python scripts/build_prospective_evidence.py` reads the private originals with explicit allowlists, asserts the values stated here and writes `evidence/prospective/*.json`, registers them in `evidence/MANIFEST.json` and merges the `prospective` block into `dashboard/public/data/lab.json`. It runs only where the private originals exist; a fresh clone renders everything from the committed files.
- Run order if everything is rebuilt: `scripts/build_final_evidence.py` first (it preserves an existing `prospective` block), then `scripts/build_prospective_evidence.py`.
- Verification: `pytest tests/unit/test_prospective_evidence.py -q`, `cd dashboard && npm test && npx tsc --noEmit && npm run build:demo`.
- Re-running the live campaign or the grading is **not** supported or authorized: the cases are graded, and a rerun would not be independent evidence. The frozen protocol and manifests must not be edited.
