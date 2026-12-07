# Phase 8.3 — ECV-Guided Repair Revision (`repair-next-0.4`)

DEVELOPMENT-ONLY, scripted models only (SCRIPTED_SYNTHETIC_NOT_LIVE), real RepairAgent, real restricted Docker backend, real ECV successor 0.3. No paid inference, grading, commits or pushes. Evidence: `results/phase8_3/run_20261207T135044Z/` (fresh run directories; earlier runs in results/phase8_3/ are preserved).

## Architecture
`src/patchproof/repair_next/`: `orchestrator.GuidedRepairAgent` subclasses the real `RepairAgent` and overrides only `_attempt`. Flow: ECV suite prepared and frozen **before** the agent runs → agent proposes candidate → agent's own public tests + reproducer → if publicly verified, candidate verified against the exact frozen suite (digest, snapshot and runner integrity re-checked inside `ecv.verify`), mutation adequacy, decision → deterministic revision policy → bounded feedback is placed in the agent's existing feedback channel and the agent enters its normal REVISE state. Execution status (agent state), repair outcome (agent `candidate_status`, public-test based; the label `publicly_verified` means public tests only) and verification decision (ECV) are separate fields. If ECV preparation yields no frozen suite, candidates get decision NOT_RUN.

## Revision policy (`policy.py`, `repair-revision-policy-0.4`)
Allowed: decision REJECT with BUG_NOT_FIXED (grounded bug reproducer still fails) or INVARIANT_VIOLATED (grounded regression fails), and attempts remain. Prohibited (never a trigger): REQUIRED_CONSTRAINT_UNVERIFIED, MUTATION_EVIDENCE_MISSING, ADEQUACY_UNAVAILABLE, INSUFFICIENT_ADEQUACY, INTEGRITY_FAILURE, CANDIDATE_HASH_MISMATCH, SECURITY_POLICY_VIOLATION, FROZEN_SUITE_NOT_EXECUTED, NO_FROZEN_SUITE, PUBLIC_TESTS_NOT_EXECUTED, ALL_CHECKS_PASSED, PUBLIC_REGRESSION (owned by the agent's own public loop). ABSTAIN/ACCEPT never trigger. A prohibited code present alongside an allowed one blocks revision.

## Feedback visibility (`feedback.py`, schema `repair-feedback-0.4`)
Visible: decision, repairable reason codes, failed constraint ids, sanitized documented requirement text, per failure the input and documented expected value, public-test status, remaining attempts. Hidden: frozen manifest/specs, mutation results, other tests, held-out tests, gold patches, evaluator outcomes, raw verifier/model output, host paths, credentials. Text is sanitized and rendered as untrusted data. The shared 8.2A sanitizer missed hyphenated keys such as `sk-test-…` (found by the planted-secret test); the successor adds its own redaction layer without touching the manifest-covered module.

## Limits and isolation
Global cap: 3 candidates (1 initial + 2 revisions) enforced through the agent's own `Limits.max_attempts` (clamped, never loosened); no per-revision reset; ECV generation ≤ 2 requests, none after freeze (0 observed in every scenario). A duplicate candidate hash stops the run (NO_PROGRESS) and is not appended to lineage nor silently replaced by an earlier candidate. Every attempt resets from the baseline snapshot; lineage records candidate/parent hashes, suite/snapshot digests, trigger, decision, mutation and budget.

## Results (scripted synthetic; see results/phase8_3/run_20261207T135044Z/summary.json)
| scenario | initial → final decision | candidates | notes |
|---|---|---|---|
| S1 revise-to-accept | REJECT → ACCEPT | 2 | defective candidate passed public tests + weak reproducer; ECV REJECT BUG_NOT_FIXED; feedback; revised candidate ACCEPT on the same suite digest; independent correctness passed; snapshot unchanged |
| S2 persistent defect | REJECT → REJECT | 3 | budget exhausted; REJECT retained (not turned into ABSTAIN); agent label says `verified` = public only |
| S3 regression in revision | REJECT → REJECT | 2 | INVARIANT_VIOLATED after revision; agent then abstained (script exhausted) |
| S4 duplicate candidate | REJECT → REJECT | 1 | NO_PROGRESS |
| S5 missing coverage | ABSTAIN → ABSTAIN | 1 | no revision (prohibited trigger) |
| S6/S7 protected test / out-of-workspace edit | ACCEPT | 1 | edits rejected by the agent's policy before becoming candidates |

Policy table, planted-secret redaction: pass (`negative_policy_feedback.json`). Not exercised end-to-end with the agent (covered by 8.2C fixtures or unit/policy level only): frozen-suite tampering, hash mismatch, safety violation, missing mutation evidence, required-constraint downgrade (constraints digest unchanged in every scenario; agent has no access path).

## Mutation comparison (constructed mechanism demonstration; fixture fixed in advance)
Final accepted candidate, 4 eligible mutants, same set for both: public-only kills 0, combined 4, ECV-only 4, surviving 0 (identities in `mutation_comparison.json`). This shows the mechanism works on a fixture designed so that public tests cover only odd lengths; it is not evidence about real repositories.

## Overfitting limitations
Feedback makes repair adaptive to the frozen suite, so ECV acceptance after revision is not an independent held-out evaluation; the independent correctness script is separate. Scripted fixtures do not support general repair-improvement claims or any false-acceptance rate. ECV evidence/constraints are supplied separately from the agent's retrieval (integration deferred).

## Remaining limitations
Only two repairable codes; narrow grounding rules; public tests inside ECV are run by a Docker pytest wrapper, not the agent's executor; ECV candidate check runs only after public verification; sandbox counts cover the ECV backend only.

## Phase 8.4 integration points
Retrieval-derived evidence/constraints feeding the ECV preparation; wiring into the product runtime behind an explicit protocol selector; the live smoke run (`docs/PHASE8_3_LIVE_SMOKE_PLAN.md`, not executed).
