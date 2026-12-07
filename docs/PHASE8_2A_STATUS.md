# Phase 8.2A status: ECV diagnostics and prompt-validator consistency

Development line `ecv-next-diagnostics-0.1` (**development-only**, not the final prospective evaluation protocol). Implemented as a successor package `src/patchproof/ecv_next/` that wraps the frozen validators; no frozen file, historical protocol, manifest or artifact was modified, and no inference or grading ran.

## Confirmed defects addressed
1. Rejected specifications left no record (only counts): now every generated spec gets a bounded diagnostic with a stage, rejection kind, reason codes, a sanitized allowlisted excerpt and a digest.
2. Prompt said `precondition_checks` was optional while the validator effectively required it (`semantic_validation.py:78-85,166-169`): the successor guidance states it is **mandatory** when a constraint lists preconditions, generated from the registry; a test checks the guidance against the registry, the schema literal and the validator.
3. A non-empty but unrelated check could pass the frozen validator: the successor additionally applies the existing product precondition-coverage mapping, so an unrelated predicate yields `PRECONDITION_COVERAGE_UNCOVERED` and rejection.
4. No way to see which required constraints lacked usable tests: a deterministic constraint coverage report was added.

## Architecture (`src/patchproof/ecv_next/`)
`analysis.py` (per-spec analysis via the frozen `extract_json`, `CounterexampleSpec`, `validate_spec`, `validate_semantics` and `assess_coverage`; `apply_baseline` folds in the frozen parent's baseline quarantine entries), `diagnostics.py` (schema, sanitization, sink), `coverage.py`, `feedback.py`, `prompt.py` (wraps frozen `build_spec_messages`), `protocol.py`.

## Diagnostic schema (`ecv-next-diag-1`)
spec_id, round, spec_schema_version, constraint_id, evidence_ids, classification (required, advisory or unknown, derived from the constraint, never from the model), stage (invalid_json, schema, capability, duplicate, semantic, oracle, baseline, coverage, accepted), outcome, rejection_kind (invalid_json, schema, semantic, oracle, unsupported_capability, duplicate, baseline_failure, coverage_failure), reason_codes, excerpt, unsupported_capabilities, missing_preconditions, oracle_grounding_failure, schema_ok, semantic_ok, oracle_ok, baseline_ok (null until executed), correction_attempted, correction_outcome, spec_digest, provider_output_sha256. Limits: excerpt 240 characters built only from allowlisted scalar fields, at most 8 reason codes, 16 specs per round, 64 per sink and 64 KiB of JSON; secrets, host paths and environment assignments are redacted. Raw provider responses are not stored; only their SHA-256 (the excerpt is not the response). Model text is treated as untrusted and never re-fed to the model: feedback contains codes and registry-derived alternatives only.

## Constraint coverage semantics
Per constraint: required or advisory, evidence ids, and the lists of generated, schema-valid, semantically valid, oracle-grounded and baseline-executable specs. Classification: **Covered** only with a spec that passed schema, semantic, oracle and a baseline execution and cites only evidence the constraint itself cites; otherwise Uncovered (including "baseline not executed yet"), Unsupported, Invalid generated test or Insufficient evidence. A schema-valid spec is never coverage and an advisory spec never covers another constraint. The frozen decision thresholds are unchanged.

## Correction feedback (`ecv-next-feedback-1`)
At most 8 items, each with spec id, stage, kind, reason codes and supported alternatives from the registry (precondition kinds, relation kinds, evidence ids to quote, "omit and list under `unsupported_constraints`"), plus required constraints still uncovered. No candidate patch content can enter (no patch parameter). Single bounded round, before suite freezing, to be wired in Phase 8.2C.

## Supported and unsupported capabilities
Unchanged runtime: JSON-literal inputs, the registry's relation kinds, post and metamorphic transforms, expected exceptions, five precondition predicate kinds, one `then_member`. Unsupported (listed in every prompt from the registry): symbolic or non-literal inputs, context managers and assumptions, eval or generated code, file or network access, mathematical equality of symbolic expressions, comparison with the function under test. Typed expressions and structured grounding are Phase 8.2B.

## Example sanitized records (hashes shortened)
```json
[
 {
  "spec_id": "t1_x",
  "round": 1,
  "spec_schema_version": "ecv-spec-1",
  "constraint_id": "con_1",
  "evidence_ids": [
   "ev_e2541c993e97bf3c"
  ],
  "classification": "required",
  "stage": "semantic",
  "outcome": "REJECTED",
  "rejection_kind": "semantic",
  "reason_codes": [
   "PRECONDITIONS_UNCHECKED",
   "PRECONDITIONS_UNCHECKED_REQUIRED",
   "PRECONDITION_COVERAGE_UNCOVERED"
  ],
  "excerpt": "{\"approved_symbol\": \"f\", \"constraint_id\": \"con_1\", \"derivation_head\": \"f([2, 1]) returns [1, 2]\", \"n_inputs\": 1, \"n_precondition_checks\": 0, \"oracle_kind\": \"DOCUMENTED_LITERAL\", \"relation_kind\": \"equals\", \"test_category\": \"equality\", \"test_",
  "unsupported_capabilities": [],
  "missing_preconditions": [
   "no precondition_checks supplied"
  ],
  "oracle_grounding_failure": null,
  "schema_ok": true,
  "semantic_ok": false,
  "oracle_ok": true,
  "baseline_ok": null,
  "correction_attempted": false,
  "correction_outcome": null,
  "spec_digest": "f385358903e6d702\u2026",
  "provider_output_sha256": "91aeab47d21de144\u2026"
 },
 {
  "spec_id": "t1_x",
  "round": 1,
  "spec_schema_version": "ecv-spec-1",
  "constraint_id": "con_1",
  "evidence_ids": [
   "ev_e2541c993e97bf3c"
  ],
  "classification": "required",
  "stage": "oracle",
  "outcome": "REJECTED",
  "rejection_kind": "oracle",
  "reason_codes": [
   "DERIVATION_NOT_IN_EVIDENCE"
  ],
  "excerpt": "{\"approved_symbol\": \"f\", \"constraint_id\": \"con_1\", \"derivation_head\": \"f of anything is magically sorted forever\", \"n_inputs\": 1, \"n_precondition_checks\": 0, \"oracle_kind\": \"DOCUMENTED_LITERAL\", \"relation_kind\": \"equals\", \"test_category\": \"",
  "unsupported_capabilities": [],
  "missing_preconditions": [],
  "oracle_grounding_failure": "DERIVATION_NOT_IN_EVIDENCE",
  "schema_ok": true,
  "semantic_ok": false,
  "oracle_ok": false,
  "baseline_ok": null,
  "correction_attempted": false,
  "correction_outcome": null,
  "spec_digest": "95113033b8796a04\u2026",
  "provider_output_sha256": "5c3604ffa9bd0d1e\u2026"
 }
]
```

## Integration points
8.2B: replace `oracle_derivation` text matching with span-based grounding inside `analysis.analyze_round` (oracle stage) and extend the schema with typed expressions (`ecv-spec-2`), reusing `diagnostics` and `coverage`. 8.2C: call `analyze_round` after each generation, build `build_correction_feedback`, run one bounded correction before freezing, then `apply_baseline` using the frozen controller's quarantine output; the product adapter would use this in place of its own coverage assessment.

## Verification
`tests/unit/test_ecv_next.py` (17 tests, scripted responses, synthetic evidence): missing required precondition, unrelated precondition, correctly mapped precondition, unsupported capability, wrong evidence reference, ungrounded derivation, advisory classification, duplicate, required constraint without usable spec (five coverage classes), planted dummy secret and host path removed, bounded size, invalid JSON versus schema, frozen behaviour preserved, prompt/validator/registry consistency, feedback free of model text and patch content, successor manifest. Manifest: `src/patchproof/ecv_next/protocol_manifest_0_1.json` (source hashes, prompt hash, registry digest, diagnostic schema hash, historical parent reference).

## Remaining limitations
Baseline results are not produced by this package (the frozen controller does that); the successor is not yet wired into live preparation; precondition mapping is keyword based; no structured grounding yet; excerpts contain truncated model-provided strings after sanitization.
