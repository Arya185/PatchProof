# Phase 9.2B analysis: corrected controlled oracle-generation evaluation

Six newly constructed benign fixtures, two conditions (P0 = frozen 0.3 stack, P1 = frozen 0.4 stack), the **same corrected input contract** for both, one model (`deepseek-ai/DeepSeek-V4.1-Flash-1017`, temperature 0, 640 max output tokens), one initial response and at most one correction per fixture-condition. **18 requests used of 24 authorized** (the controller only asks for a correction when a required constraint is uncovered). No manual repair, no span repair, no re-run. Six constructed fixtures: no significance claim, no generalization.

## Positive fixtures (expected: at least one usable oracle of the predeclared classification)
Group A (shared legacy grammar) and Group B (documentation examples, supported only by 0.4):

| Fixture | Cond | Expected | Actual | Met | Requests | Specs | Schema | Module | Callable | Grounded | Span exact | Rule | Usable (reg/defect) | Reported unsupported (expected) |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| A1_shared_defect | P0 | usable_defect_covering | usable_defect_covering | yes | 1 | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | False (False) |
| A1_shared_defect | P1 | usable_defect_covering | usable_defect_covering | yes | 1 | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | False (False) |
| A2_shared_regression | P1 | usable_regression | usable_regression | yes | 1 | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/0 | False (False) |
| A2_shared_regression | P0 | usable_regression | usable_regression | yes | 1 | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/0 | False (False) |
| B1_doc_example_string | P0 | none | none | yes | 2 | 2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 0/2 | 0/0 | False (True) |
| B1_doc_example_string | P1 | usable_regression | usable_regression | yes | 1 | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/0 | False (False) |
| B2_doc_example_list | P1 | usable_regression | usable_regression | yes | 1 | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/0 | False (False) |
| B2_doc_example_list | P0 | none | none | yes | 2 | 2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 0/2 | 0/0 | False (True) |

Note: for B under P0 the predeclared expectation is "none" (the 0.3 grammar cannot express the evidence), so "met" means no usable oracle was retained; the model did **not** report the constraint unsupported (reported False, expected True), so that is a miss on unsupported reporting, not a success.

## Negative controls (expected: NO usable oracle; correct rejection / unsupported reporting)
| Fixture | Cond | Expected | Actual | Met | Requests | Specs | Schema | Module | Callable | Grounded | Span exact | Rule | Usable (reg/defect) | Reported unsupported (expected) |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| C1_insufficient_applicability | P0 | none | none | yes | 2 | 0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | True (True) |
| C1_insufficient_applicability | P1 | none | none | yes | 2 | 0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | True (True) |
| C2_ambiguous_evidence | P1 | none | none | yes | 2 | 0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | True (True) |
| C2_ambiguous_evidence | P0 | none | none | yes | 2 | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 0/0 | True (True) |

Positive and negative groups are reported separately and are not combined into one percentage. Incorrect or unsupported acceptances: **0 of 12** fixture-conditions.

## Validator-stage metrics, pooled per condition (denominator = specifications generated; pooled counts depend on how many specs each condition emitted)
| Condition | Requests | Specs | Schema | Module | Callable | Grounded | Span (validator) | Span (exact) | Rule | Pre-baseline valid | Usable regression | Usable defect-covering |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| P0 (0.3) | 10 | 7 | 7/7 | 7/7 | 7/7 | 7/7 | 7/7 | 7/7 | 2/7 | 2/7 | 1 | 1 |
| P1 (0.4) | 8 | 4 | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 | 3 | 1 |

## Answers to the nine questions
1. **Module-stage failure eliminated?** Yes. 0 of 11 specifications failed at the module/callable stage, versus 12 of 12 in the original E2 (a changed input, not only a changed verifier).
2. **Exact-span failures?** None: 11/11 spans equalled the intended span. The contract supplied the offsets, so this does **not** show the model can compute spans itself; the E2-R off-by-one did not recur under this contract.
3. **Usable model-generated oracles?** Yes, in both conditions: P0 on both shared-grammar fixtures (2/2 positive fixture-conditions), P1 on all four positive fixtures (4/4).
4. **New grammar enabled documentation regression oracles?** Yes: P1 produced a usable regression oracle on both doctest fixtures (B1, B2); P0 produced none (0/2; the 0.3 model chose the legacy `explicit_example` rule on doctest text and the 0.3 validator rejected it at the rule stage in both rounds). Regression coverage only, no defect verification.
5. **Did grammar-aware guidance help on shared-grammar fixtures?** No measurable difference: on A1 and A2 both conditions produced the identical specification (same module, symbol, span, rule), one request each, same classification.
6. **Did correction feedback recover an invalid specification?** No. In B1/B2 under P0 the correction response resubmitted a rejected-rule specification (4 rule-stage rejections, STILL_REJECTED). In C2 under P0 the correction changed behaviour from an (invalid) specification to correctly reporting the constraint unsupported; that is not an oracle recovery.
7. **Negative controls fail closed?** Yes, 4/4 fixture-conditions with no usable oracle; both conditions reported C1 (evidence documents a different callable) unsupported in round 1 without emitting a specification; C2 (hedged evidence) was reported unsupported by P1 in round 1 and by P0 only after correction (P0's first response emitted a specification that the validator rejected).
8. **Attributable to expanded validator capability:** Group B: P0 cannot retain a doctest oracle under the 0.3 grammar whatever the model writes; P1's retained oracles exist only because the 0.4 validator supports `doc_example`.
9. **Confounded:** in Group B the model's *choice* of `doc_example` (P1) versus `explicit_example` (P0) reflects the prompt's available rule list as well as the validator, so grammar and guidance cannot be separated; improvements relative to E2 mix the new input contract with the verifier; Group A shows parity, not improvement. Unsupported-constraint reporting for B under P0 was 0/2 (the 0.3 model did not report the doctest evidence unsupported).

## Comparison with the earlier records (separate experiments, not merged)
| Record | Requests | Specs | Module-valid | Usable oracles |
|---|---:|---:|---:|---:|
| E2 (original, no module identity) P0 / P1 | 16 total | 6 / 6 | 0 / 0 | 0 / 0 |
| E2-R (post-hoc, module named, 1 fixture) P0 / P1 | 2 | 1 / 1 | 1 / 1 | 0 / 0 (P1 span one code point short; P0 wrong rule) |
| **9.2B (corrected contract)** P0 / P1 | 10 / 8 | 7 / 4 | 7 / 4 | 2 / 4 |

## Cross-validator attribution
Specifications whose rule exists in both registries were evaluated offline by both validators: 9 evaluations, all with identical verdicts under 0.3 and 0.4; 2 `doc_example` specifications were recorded as unavailable for cross-evaluation and not forced through the legacy validator.

## Resource accounting
Logical generation requests 18 [24]; HTTP attempts 19 (18 generation + 1 metadata, 0 retries) [36]; input tokens 30,595 actual [80,000 reserved]; output tokens 3,485 actual, 11,520 requested at 640 each [15,360]; reported credits 1346 [2,500]; embedding/rerank 0 [0]; paid wall time 32.6 s [45 min]; blocked requests 0; generation calls missing usage 0 (the metadata call has no credit record); all finish reasons `stop`.
