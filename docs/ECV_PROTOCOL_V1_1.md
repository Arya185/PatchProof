# ECV protocol v1.1 (Phase 3.1) — reliability and adequacy refinement

**Status of this protocol.** Phase 3.1 is an *exploratory refinement informed by the public Phase 3 pilot*. It is **not preregistered**. It was
developed after observing that pilot, validated only on **synthetic fixtures**, and frozen (`results/phase3_1/protocol_manifest.json`, detached
digest `protocol_manifest.sha256`) **before any official grading**. Any application of v1.1 to `sympy__sympy-20590` must be labelled
**retrospective / post-pilot** and use a **new suite id**; the other cases may be run prospectively. v1.0 behaviour and the original Phase 3 results are untouched.

## Why it exists (generic observations, not case targets)
1. A generated advisory test compared an object with a string; its baseline "failure" was a type mismatch, not a bug-reproduction, yet it could force an ABSTAIN.
2. A patch that only adds a class attribute has no function region, so no mutants existed and adequacy was unavailable by construction.
3. The adequacy threshold `0.67` was compared with the ratio `2/3`, so a score of exactly 2/3 could fail.

## Semantic test-validity gate (before freeze; deterministic)
Per spec → `VALID | INVALID | UNCERTAIN` with reason codes, operand categories, oracle and precondition status, validator version (`semantic-1.1+oracle-1.1`).
* **Relation compatibility** (static): clearly malformed relations are INVALID (e.g. `len(x) == [..]`, `contains` on a non-collection, `raises` carrying an expected value). Cross-type equality is **not** rejected categorically: number/bool, sequence/sequence, string/string, mapping, none are comparable, and a declared `post` transform defines the compared type.
* **Observed category** (baseline): the trusted runner reports only the *category* of the post-transformed value (`number|bool|string|sequence|mapping|none|object`), never values. A baseline *failure* whose observed and expected categories are not comparable (e.g. a custom object vs a string) is **UNCERTAIN and quarantined**, not a bug-reproducing test.
* **Preconditions**: structured trusted checks on the literal inputs (`arg_int_range, arg_nonempty, arg_type, arg_sorted, arg_len_max`); a violation is INVALID (an input-domain problem, not a behavioural defect). Free-text preconditions without checks are flagged `UNCHECKED_TEXT` (warning only — a documented limitation).
* **Baseline interpretation** (two base runs): valid pass / valid behavioural failure / expected exception / unstable / timeout / infrastructure / unexpected exception (quarantined) / unresolvable target (invalid). Infrastructure problems are never evidence of a defect.

## Evidence-backed oracle validation
New optional spec fields: `oracle_kind, oracle_evidence_ids, oracle_derivation, oracle_template_id, precondition_checks, derived_from_implementation`. Kinds: `DOCUMENTED_LITERAL, PUBLIC_TEST_EXPECTATION, STRUCTURAL_PROPERTY, TRUSTED_MATHEMATICAL_ORACLE, METAMORPHIC_RELATION, EXPECTED_EXCEPTION`.
Checks: cited evidence exists, belongs to this case and base commit, and is cited by the constraint; `oracle_derivation` must be a **verbatim substring** of the cited evidence; the expected literal / attribute / exception / invariance word must appear in that derivation; documentation kinds need issue/doc evidence, test kinds need public-test evidence, implementation text alone is `UNCERTAIN`;
circular oracles (template naming the function under test), implementation-derived expectations and metamorphic self-comparisons are INVALID; a math oracle must use its own allowlisted template. No `eval/exec`, no extra LLM layer.
**Limitation:** a verbatim snippet containing the expected value is *textual support*, not proof of semantic entailment. A valid evidence id does not prove support; unsupported expectations are UNCERTAIN/INVALID. Nothing here is formal verification.

## Quarantine
INVALID and UNCERTAIN specs never enter the executable suite. They are recorded (id, constraint, status, stage, reason codes, evidence ids) inside the **hashed** manifest. Coverage denominators are the frozen *required* constraints (definitive, executable, non-conflicting), including those left without a valid test.

## Evidence classes and materiality (frozen at suite-freeze, before any candidate)
`definitive` (documented/public-test-supported constraint, oracle VALID) · `corroborative` (≥2 distinct provenance groups) · `advisory` (otherwise). A non-definitive test/constraint is **material** iff its constraint cites `public_issue` evidence or has ≥2 distinct provenance groups. The classification lives in `policy.evidence_classes` / `constraint_materiality` inside the hashed manifest; changing it after freeze fails integrity (tested). It is never derived from candidate behaviour.

## Decision rules (`decide_v11`, fail-closed)
REJECT: security violation; valid public regression; valid **definitive** test fails. ABSTAIN: integrity/provider/infrastructure/budget failure; material evidence conflict; no valid suite; suite or public tests not executed; **a required constraint has no valid definitive test** (`REQUIRED_CONSTRAINT_UNVERIFIED`); no definitive bug-reproducing test; **material** corroborative/advisory failure; adequacy unavailable (`<2` eligible mutants) or insufficient. Non-material non-definitive failures are reported as warnings. ACCEPT otherwise ("verified under the implemented checks", not proof, not approval to merge).
**Threshold:** minimum eligible mutants 2; adequacy `killed/eligible ≥ 2/3` compared **exactly** (`killed*3 ≥ 2*eligible`); v1.0 keeps its decimal `0.67`. This representation fix is not outcome-driven and changes no number for any historical result.

## Declarative mutation operators (`operator_set="v1.1"`, opt-in)
`class_attr_omission`, `assignment_omission` (side-effect-free), `collection_element_omission`, `empty_collection`, `string_literal` (plus the existing numeric/boolean/return/comparison/guard operators). Regions: functions containing changed lines **and** the innermost simple statements (not in functions) containing changed lines, so class-attribute and module-constant patches become mutable. Deduplicated, deterministic ids, syntax-checked, original AST span recorded. Mutants run in fresh sandboxed copies; the candidate, base and frozen suite are never touched. KILLED only by an eligible behavioural failure; invalid/timeout/error/suspected-equivalent are excluded from the denominator **for both** scores.
Paired scores over the same eligible population: `public = public_killed/eligible`, `combined = killed/eligible`, `additional_ecv_kills = killed − public_killed`, `delta = additional/eligible`; N/A when `eligible = 0`.
**Not implemented:** "changed-node reversal" (optional operator F). Mutation adequacy does not establish complete behavioural correctness; freezing a test does not establish that it is correct.

## Versioning and reproducibility
Policy version, operator set and prompt version are written into every frozen manifest. A frozen suite is always judged under the policy it was frozen with (a v1.1-configured controller verifying a v1.0 suite still applies v1.0 — tested). v1.0 manifests contain no `policy` block, so their digests and semantics are unchanged.

## Freeze procedure
`patchproof ecv protocol freeze` writes `protocol_manifest.json` (canonical JSON, read-only) and a **detached** `protocol_manifest.sha256` (the manifest does not contain its own digest). It records versions, validators, operator versions, oracle kinds, materiality rules, thresholds, budgets, prompt/provider/model configuration, synthetic-fixture digest, per-file source digests and the honest git state (HEAD + `dirty`). `patchproof ecv protocol verify` re-hashes everything. It never overwrites an existing freeze.

## Trusted one-way grading (prepared, not run)
See `results/phase3_1/grading_plan.json`. Each unique frozen candidate is graded once with the pinned SWE-bench 3.0.17 wrapper (`--confirm-final`; hash verified against `frozen.json`; refuses regrading; logs under `trusted/`; only status/resolved/run id are stored). Results are never fed back to repair or verification; the protocol and candidates are not modified afterwards.
