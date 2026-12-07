# Reliability Refinement (Phase 4.1)

Post-pilot refinement informed by PUBLIC failure diagnostics of the Phase 4 runs. Official correctness outcomes were not used (none exist). Historical reruns were NOT executed and are exploratory by construction. Synthetic improvements do not establish historical effectiveness. No formal correctness proof is claimed; mutation adequacy remains a limited empirical measure.

## Diagnosis (see results/phase4_1/diagnostic_analysis.md)
- **Confirmed:** per-spec rejection reasons were never persisted in failed-prepare diagnostics (only counts), so the 12419/18199 failures could not be attributed to a stage. 18199 cannot_reproduce (both arms): the reproducer ran, reached the function and an uncaught non-assertion exception propagated from inside the repository at the asserted call; `classify()` demanded an AssertionError.
- **Plausible, not confirmed:** 12419 constraints need symbolic-object construction and an assumptions context, which JSON-literal spec inputs cannot express.
- **Unknown:** the specific reason codes of the 5 (12419) and 8 (18199) quarantined specs; why the 12419 candidates failed their own reproducer; whether the 18199 exception is the reported defect.
- SyntaxWarnings are not a cause.

## Changes
1. `verification/capabilities.py`: registry derived from the pydantic schema and the trusted runner tables; cross-check raises on drift; rendered into the ecv-v1.1 generation prompt (`ecv-spec-v3` -> `ecv-spec-v4`) with an explicit UNSUPPORTED list and generic examples. Correction round also points to it. Request limits unchanged.
2. `failure_funnel` + quarantine reason codes persisted in prepare diagnostics.
3. Reproducer (CORRECTED in ecv-protocol-1.2.1; protocol 1.2.0 recorded the earlier, riskier rule): an exception raised inside the repository never confirms a reproduction. It is reported as `EXCEPTION_IN_REPOSITORY_UNCONFIRMED:<T>` (a traceback cannot distinguish the reported defect from the documented rejection of invalid input, and the claimed-versus-executed input and preconditions are not checked by any trusted mechanism). Setup errors (`SETUP_ERROR:<T>`), import errors, timeouts and passes stay non-reproductions; only the reproducer's own AssertionError confirms. Same rule for B0 and B1. The diagnostic detail is fed back through the existing bounded correction mechanism; attempt limits are unchanged.
4. No new mathematical template: the diagnosed gap cannot be closed without arbitrary setup code. Decision policy, thresholds, mutation, validators, sandbox, repair prompt and budgets are unchanged.

## Validation
- Tests: 516 passed, 1 skipped (paid opt-in), 0 failed (12 new); security tests 150 passed; ruff and pip check clean; coverage 86%.
- Live paired smoke, generic fixture, n=1 per arm (no significance): old prompt 0/3 usable (ABSTAIN NO_VALID_COUNTEREXAMPLE, correction round used); new prompt 1/2 usable (FROZEN). 3 requests, 1,245 output tokens, 256 credits. One usable spec = limited readiness, not general reliability.

## Protocol
`ecv-protocol-1.2.0` sha256 `af01b737fe312d7bef420ecbe5d56c1c4ccfeae7b3de42a7c918199d8d17750f` (historical, superseded); active: `ecv-protocol-1.2.1` in `results/phase4_1_1/`. Verify: `patchproof ecv protocol verify` ; historical: `patchproof ecv protocol verify --out results/phase4_prereq_1_1_2 --historical`; originals: `patchproof ecv protocol originals`.

## Exploratory demonstration (not executed)
See `results/phase4_1/exploratory_plan.json` (label POST_PILOT_EXPLORATORY_REFINEMENT).
