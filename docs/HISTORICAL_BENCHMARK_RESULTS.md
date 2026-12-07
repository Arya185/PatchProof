# Historical Benchmark Results (Phase 4)

Exploratory. Three selected cases only; one run per arm; no statistical significance. Policies are NOT pooled.

## Original pilot (policy ecv-v1.0, not re-run)
`sympy__sympy-20590`, suite `ecv-20590-003` (81751913dd4b...). B0 `8acc7e50...` ABSTAIN `ADVISORY_INVARIANT_FAILED`; B1 `93f2ec2c...` REJECT `BUG_NOT_FIXED`. Artifacts verified UNCHANGED (60 files).

## Prospective cases (policy ecv-v1.1, protocol ecv-protocol-1.1.2 `f9d7fade...`)
Plan digest `ee19838b44368c3d473acaac7d1d14a402ffb8080cc3cc44c47f65569485b7d0`, frozen before any prospective candidate.
Manifest digest `0fcafa8502e903ff88d7dd185fab3ef15c7e316055087f099c2380632b539ff4`.

| Case | ECV prepare | B1 | B0 |
|---|---|---|---|
| 12419 | ABSTAIN NO_VALID_COUNTEREXAMPLE (no suite frozen) | frozen UNVERIFIED `cabb2de6a6e03584adcfacfac958e2fc8162d1dd6c229c431a40244ad104a07c` | frozen UNVERIFIED `f57d125fa893cb9aa0c67f3e7971ded5f7cd4f26d25f14a0ab20a5f24956b1fb` |
| 18199 | ABSTAIN NO_VALID_COUNTEREXAMPLE (no suite frozen) | NO_CANDIDATE (abstain:cannot_reproduce) | NO_CANDIDATE (abstain:cannot_reproduce) |

Both frozen candidates ended `limit:verification_budget:unverified`, `reproducer_failed`; not publicly verified. Neither is accepted by any component.

## ECV
Verification NOT RUN for both cases: ECV never produced a frozen suite, so no ACCEPT/REJECT/ABSTAIN on a candidate, no mutation results, no B1-vs-ECV comparison. This is a completed safe abstention at the preparation stage, not a verified candidate. Cause: live verifier specs did not survive baseline validation (consistent with the prerequisite smoke: 1/3 usable specs).

## Official grading
GRADING_PENDING. Not authorized, not executed. `official_outcomes.json` has no entries. All correctness-based metrics are N/A.

## Usage
Repair 12,565 credits (45 requests); ECV prepare 1,156 credits; total 13,721 credits (~$0.137 if the unverified 1 credit = $0.00001 rate holds). Cap $3. Live schema smoke reused (0 new calls).

## Security demo
`patchproof security demo`: shell, destructive delete, git push, network, path escape all BLOCKED; control read allowed; backend invoked 0 times. See `results/phase4/security_demo.json`.

## Limitations
Only three historical cases. One planned run per arm: exploratory, stochastic provider with no seed support. Original pilot used v1.0. Synthetic results are not historical results. Oracle validation is not formal verification. Mutation adequacy is not proof of correctness. Host-side patch application remains a residual risk. ECV diagnostics for failed prepares are written by the existing CLI under `results/phase3/ecv11-*-failed/` (new directories; existing Phase 3 artifacts untouched).

## Reproduction
`patchproof ecv protocol verify`, then the commands in `results/phase4/experiment_plan.json`, then grading commands in `results/phase4/grading_plan.json` (user-run).
