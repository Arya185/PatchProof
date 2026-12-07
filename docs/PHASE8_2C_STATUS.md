# Phase 8.2C — Integrated ECV Successor Controller (`ecv-next-controller-0.3`)

DEVELOPMENT-ONLY. Explicitly selectable; historical ECV 1.2.1, product protocol 1.0 and API protocols are untouched. No paid inference, no official grading, no live model output: all 17 fixtures use a **scripted** model ("SCRIPTED_SYNTHETIC_NOT_LIVE") and the real restricted Docker backend.

## Pipeline (`src/patchproof/ecv_next3/controller3.py`)
prompt generated from typed schema + rule registry (`prompt3.py`) → ecv-spec-2 analysis (ecv_next2) → baseline run twice in Docker, classified (bug_reproducer / regression_preservation / invalid / uncertain / infrastructure) → at most one correction round (structured sanitized feedback; max 2 generation requests) → quarantine of non-baseline-executable specs → constraint coverage (a regression test never covers a defect constraint) → freeze (canonical manifest, read-only file, digest over snapshot/evidence/constraints/specs/trusted expected values/rule registry/typed runner/policy/budget/protocol) → candidate verification with no generator calls → real isolated mutant workspaces (public vs combined, same eligible denominator) → deterministic decision (`decision3.py`, frozen thresholds min 2 eligible, score 0.67). NOT_RUN is separate from ABSTAIN.

## Fixture results (`results/phase8_2c/`)
Counts: {'ABSTAIN': 6, 'ACCEPT': 6, 'NOT_RUN': 2, 'REJECT': 3}; 17/17 matched expectation.

| id | scenario | decision | reason | |
|---|---|---|---|---|
| F01 | valid reproducer+regression, correct fix | ACCEPT | ALL_CHECKS_PASSED | pass |
| F02 | candidate leaves bug unfixed | REJECT | BUG_NOT_FIXED | pass |
| F03 | fix breaks odd-length behaviour | REJECT | INVARIANT_VIOLATED | pass |
| F04 | fix passes frozen suite but breaks a public test | REJECT | PUBLIC_REGRESSION | pass |
| F05 | only unrelated regression generated; defect constraint uncovered | ABSTAIN | REQUIRED_CONSTRAINT_UNVERIFIED | pass |
| F06 | no usable specification after correction | NOT_RUN | NO_FROZEN_SUITE | pass |
| F07 | invalid grounding corrected in the single allowed round | ACCEPT | ALL_CHECKS_PASSED | pass |
| F08 | correction round also invalid | NOT_RUN | NO_FROZEN_SUITE | pass |
| F09 | baseline-invalid advisory test quarantined, rest retained | ACCEPT | ALL_CHECKS_PASSED | pass |
| F10 | laundered model-supplied expected value rejected | ABSTAIN | REQUIRED_CONSTRAINT_UNVERIFIED | pass |
| F11 | candidate patch hash mismatch | ABSTAIN | CANDIDATE_HASH_MISMATCH | pass |
| F12 | frozen manifest tampered after freeze | ABSTAIN | INTEGRITY_FAILURE | pass |
| F13 | generation after freeze is blocked | ACCEPT | ALL_CHECKS_PASSED | pass |
| F14 | generation request budget enforced | ACCEPT | ALL_CHECKS_PASSED | pass |
| F15 | mutation evidence missing prevents ACCEPT | ABSTAIN | MUTATION_EVIDENCE_MISSING | pass |
| F16 | candidate raises on frozen test: inconclusive | ABSTAIN | FROZEN_SUITE_NOT_EXECUTED | pass |
| F17 | prompt-injection and secret in evidence ignored | ACCEPT | ALL_CHECKS_PASSED | pass |

## Limits (honest)
- Scripted synthetic fixtures prove controller mechanics, not live-model quality or real-benchmark false-acceptance behaviour.
- In ACCEPT fixtures public tests alone killed all 4 mutants (0 ECV-only kills); mutation value of the frozen suite is not shown here.
- Behavioural rules remain narrow (median/mean/member/length/explicit example); other constraints are reported unsupported.
- Public-test runner in fixtures is a tiny synthetic check, not a repository test suite.
- Tests: `tests/unit/test_ecv_next3.py` (7). 8.2A/8.2B suites also pass (54 total with 8.2C).

## Phase 8.3 readiness
Controller is fail-closed and integrated. Phase 8.3 may wire `feedback_for_repair` into the repair loop under a new protocol; run one bounded live smoke before any benchmark claims.
