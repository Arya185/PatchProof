# Phase 9.1 status: soundness-preserving oracle expressibility

Date: Fri 2026-12-11 IST. Branch `phase9/finalist` (from verified `main` 215a82c). Nothing committed or pushed. Development-only verifier `ecv-next-expressibility-0.4`, explicitly selected, not used in the Phase 8 prospective campaign; its design was informed by Phase 8 diagnostic failures, so reruns on those cases are exploratory.

## Changes
- **A. Prompt and feedback.** Grammar-aware prompt generated from a declarative rule registry (rules, accepted evidence forms, expression grammar, identity/span, preconditions, trusted derivation, regression vs defect coverage, unsupported-constraint reporting, abstention). Structured correction feedback with guidance for every rule-stage code (frozen feedback had none). Diagnostic only; no manufactured outputs; one correction round; no extra model calls.
- **B. Documentation-example rule `doc_example`.** Implemented and validated before the 22:00 gate. Strict static parser, documentation-only evidence, exact span/call identity, literal arguments, one literal output, type-exact comparison in the existing restricted sandbox, baseline classification that can never turn a baseline failure into a defect oracle.
- **C. Census.** Reproducible offline static measurement with explicit units (`evidence/finalist/census_summary.md`, `census_results.json`).
- **D. Tests.** Targeted offline tests only (below).
- **E. Evidence.** `evidence/finalist/` with its own manifest; `evidence/MANIFEST.json` untouched.

## Unchanged protections
No generation after freeze; candidate never visible to the generator; suite/snapshot/runner/patch hashes checked; mutation adequacy required for ACCEPT; NOT_RUN ≠ ABSTAIN; legacy rules validated by the frozen validator; fail closed.

## Unsupported cases
Symbolic objects, setup-dependent or multi-statement examples, keyword args, attribute/method calls, exceptions, tuples/dicts/sets, repr-only outputs, nondeterministic output, non-documentation evidence.

## Census (SymPy 24562 snapshot, static grammar compatibility only)
28,994 complete docstring examples → 3,972 eligible single-call → 621 grammar-compatible → **390 accepted by the parser (1.35%)**; legacy prose rules accept **0** single-line or sentence spans (earlier "43" not reproduced). No example executed. Not a coverage claim.

## Test results (exact commands and exit codes in `evidence/finalist/targeted_validation.log`)
- `ruff check` (new package, tests, script): exit 0.
- `pytest tests/unit/test_ecv_next4.py test_ecv_next4_doc.py test_ecv_next4_census.py`: 124 passed, exit 0 (real Docker sandbox, scripted model).
- `pytest tests/unit/test_ecv_next.py test_ecv_next2.py test_ecv_next3.py test_prospective_diagnostics.py`: 70 passed, exit 0 (frozen predecessors still pass).
- Protocol 0.2, 0.3, 0.4 verify; all nine `protocol_manifest_*` digests match; `run_prospective_case_v2.py verify-manifest`: OK; 33 protected-artifact hashes identical to the pre-9.1 snapshot (evidence tree compared excluding `evidence/finalist`).
- **Not run:** full research-tree suite, any grading test, any live/model/SIE call. No full-suite validation is claimed.

## Time
Started 16:47 IST; B started 16:53 and was fully validated by ≈17:01 (gate 22:00). Whole phase ≈ 20 minutes of wall-clock by the system clock. About 24 h remain to the Saturday 18:00 IST session; experimental hard stop remains Saturday 12:00 IST.

## Incomplete work
None in scope. Nothing was moved aside; no incomplete rule is in the active path.

## Limitations
See `evidence/finalist/LIMITATIONS.md`. Chiefly: no model-in-the-loop evidence that the prompt/feedback reduce rule-stage rejections; doc-example gives regression coverage only; SymPy doctests are mostly symbolic.

## Recommended Phase 9.2 (needs separate authorization)
Controlled, non-graded experiment: replay the **recorded** Phase 8 spec-generation inputs for the three cases against old (0.3) vs new (0.4) prompt/feedback with identical budgets, measuring only validator-stage outcomes (rule-stage rejection rate, unsupported-constraint reporting, correction success), no repair/grading; label exploratory. A small, separately authorized paid-inference budget is required (the Phase 8 diagnostics cannot be replayed without a model); a no-inference variant is the Phase 9.0 retrieval/SIE comparison, which also needs its own authorization. Go/no-go gate 23:30 IST.
