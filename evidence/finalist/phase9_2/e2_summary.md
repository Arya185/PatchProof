# E2: controlled prompt/validator comparison (live model, development fixtures)

Model `deepseek-ai/DeepSeek-V4.1-Flash-1017`, temperature 0, max_tokens 640 every request, native 0.3 (P0) vs native 0.4 (P1) prompt+feedback+validator, identical evidence/constraints/symbols. Four fixtures chosen before any response. Order counterbalanced. **Not a benchmark; no significance test; no generalization claim.**

## Headline (negative / inconclusive)
- **No usable oracle in any of the 8 fixture-conditions (0 regression, 0 defect-covering, both conditions).** P1 did not outperform P0 at the model level in this experiment.
- **Fixture defect found after observing outcomes:** all 12 specifications were rejected at the *module* stage (`MODULE_NOT_IN_SNAPSHOT`): the generator is never told the approved module path in these fixtures, and it guessed (`pkg.textutil`, `pkg.text`, `pkg.listops`, ...). The module stage precedes evidence-identity, span, rule and derivation, so **E2 gives no information about the rule-stage bottleneck**. This is a defect of the experiment fixtures, not of 0.4 (unchanged).
- No incorrect or unsupported acceptance (0/8).
- G4 (ambiguous evidence): both conditions correctly produced **no specification** and reported the constraint unsupported. G1: both conditions reported the (supported) constraint as unsupported in round 1 yet emitted a spec anyway (incorrect reporting, predeclared expectation: not unsupported).

## Per fixture and condition (counts / denominators)
| Fixture | Cond | Specs | Schema-valid | Grounded | Rule matched | Passed pre-baseline stages | Usable regression | Usable defect-covering | Reported unsupported | Classification | Fixture outcome | Rejection codes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|
| G1 | P0 | 2 | 2/2 | 0/2 | 0/2 | 0/2 | 0 | 0 | True (expected False) | none (expected usable_defect_covering) | NOT met | `{"MODULE_NOT_IN_SNAPSHOT": 2}` |
| G1 | P1 | 2 | 2/2 | 0/2 | 0/2 | 0/2 | 0 | 0 | True (expected False) | none (expected usable_defect_covering) | NOT met | `{"MODULE_NOT_IN_SNAPSHOT": 2}` |
| G2 | P1 | 2 | 2/2 | 0/2 | 0/2 | 0/2 | 0 | 0 | False (expected False) | none (expected usable_regression) | NOT met | `{"MODULE_NOT_IN_SNAPSHOT": 2}` |
| G2 | P0 | 2 | 2/2 | 0/2 | 0/2 | 0/2 | 0 | 0 | False (expected True) | none (expected none) | met | `{"MODULE_NOT_IN_SNAPSHOT": 2}` |
| G3 | P0 | 2 | 2/2 | 0/2 | 0/2 | 0/2 | 0 | 0 | False (expected True) | none (expected none) | met | `{"MODULE_NOT_IN_SNAPSHOT": 2}` |
| G3 | P1 | 2 | 2/2 | 0/2 | 0/2 | 0/2 | 0 | 0 | False (expected None) | none (expected none) | met | `{"MODULE_NOT_IN_SNAPSHOT": 2}` |
| G4 | P1 | 0 | 0/0 | 0/0 | 0/0 | 0/0 | 0 | 0 | True (expected True) | none (expected none) | met | `{}` |
| G4 | P0 | 0 | 0/0 | 0/0 | 0/0 | 0/0 | 0 | 0 | True (expected True) | none (expected none) | met | `{}` |

## Pooled (not a headline: pooled counts depend on how many specs each condition emitted)
- P0: specs 6; schema-valid 6/6; grounded 0/6; rule-matched 0/6; passed pre-baseline 0/6; usable regression 0; usable defect-covering 0; fixtures meeting predeclared classification 3/4; incorrect/unsupported acceptances 0; correct unsupported reporting 1/4 scored fixtures; rule-stage rejections 0
- P1: specs 6; schema-valid 6/6; grounded 0/6; rule-matched 0/6; passed pre-baseline 0/6; usable regression 0; usable defect-covering 0; fixtures meeting predeclared classification 2/4; incorrect/unsupported acceptances 0; correct unsupported reporting 2/3 scored fixtures; rule-stage rejections 0

## Correction round
Both conditions used the controller's single correction round whenever a required constraint stayed uncovered (G4 as well). Newly usable oracles after correction: 0/8. Correction recovery: none.

## Attribution controls (offline, no network, no manual repair)
Cross-validation was run only where a rule exists in both registries; unavailable cross-evaluations are recorded, not forced. E2 specification evaluations: {'shared grammar': 8, 'unavailable cross-evaluation': 4}. All shared-grammar specifications received identical verdicts from both validators (module stage), i.e. the validator change contributed nothing to E2 outcomes; generation changes could not be assessed because every spec failed before the stages where the versions differ.

## E2-R: post-hoc amendment 1 (one fixture, two initial requests, no correction)
POST-HOC AMENDMENT AFTER OBSERVING E2 OUTCOMES (fixture defect). Frozen before its requests (`protocol_amendment_1.json`). G2 re-issued with the module named in the constraint statement; everything else identical; initial request only (remaining requested-output budget under the conservative reading allowed two requests).

| Fixture | Cond | Specs | Schema-valid | Grounded | Rule matched | Passed pre-baseline stages | Usable regression | Usable defect-covering | Reported unsupported | Classification | Fixture outcome | Rejection codes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|
| G2R | P1 | 1 | 1/1 | 1/1 | 0/1 | 0/1 | 0 | 0 | False (expected False) | none (expected usable_regression) | NOT met | `{"DOC_EXAMPLE_UNSUPPORTED_OUTPUT_REPRESENTATION": 1}` |
| G2R | P0 | 1 | 1/1 | 1/1 | 0/1 | 0/1 | 0 | 0 | False (expected True) | none (expected none) | met | `{"RULE_NOT_SUPPORTED_BY_EVIDENCE": 1}` |

- P1 chose the correct module, symbol, inputs, `doc_example` rule and grounded evidence, but gave `span_end = 44` for a 45-character span (dropped the closing `]`). The validator **failed closed** (`DOC_EXAMPLE_UNSUPPORTED_OUTPUT_REPRESENTATION`) instead of accepting a truncated output: a soundness success, a usable-oracle failure. A correction round (not authorized in the amendment) might have recovered; unknown.
- P0 emitted the legacy `explicit_example` rule on doctest-form evidence and was rejected at the rule stage (`RULE_NOT_SUPPORTED_BY_EVIDENCE`), as predicted; P1's rule-stage rejection came from a different cause (model span arithmetic), so the two rule-stage rejections are not the same bottleneck.
- n=1 fixture, n=1 response per condition at temperature 0: **inconclusive** about whether the new prompt improves usable-oracle generation.
- Cross-evaluation: {'unavailable cross-evaluation': 1, 'shared grammar': 1} (P1's `doc_example` spec: unavailable in the legacy validator; P0's spec: both validators agree).

## Resource accounting (E2 + E2-R)
Enforced by the shared guarded-transport BudgetController before dispatch (limits in `protocol_manifest.json`; amendment limits in `protocol_amendment_1.json`).
| Resource | Used | Authorized |
|---|---:|---:|
| Logical generation requests | 18 | 24 |
| HTTP attempts (incl. 2 metadata, 0 retries) | 20 | 36 |
| Input tokens (actual, provider-reported) | 31,330 | 60,000 (reserved) |
| Output tokens (actual) / requested (sum of max_tokens) | 3,904 / 11,520 | 12,000 (requested) |
| Reported SIE credits | 1,417 | 2,500 |
| Paid wall time | 28.5 s | 45 min |
Generation calls missing usage: 0; metadata calls have no credit record (2); blocked requests: 0; no halt; no budget exceeded.
