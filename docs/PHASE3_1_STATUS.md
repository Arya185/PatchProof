# Phase 3.1 status — verification reliability and adequacy refinement

Synthetic validation only. No historical re-run, no new live API usage, **no official grading**, no commit/push. See `ECV_PROTOCOL_V1_1.md` for the rules.

## Experimental integrity statement
Exploratory refinement informed by the public Phase 3 pilot; not preregistered. The original Phase 3 artefacts were **not modified** (60 public files re-hashed against a start-of-session snapshot: `patchproof ecv protocol originals` → UNCHANGED). Original decisions stand: `ecv-20590-003` — B1 REJECT `BUG_NOT_FIXED`, B0 ABSTAIN `ADVISORY_INVARIANT_FAILED`. No threshold or policy was tuned to obtain an ACCEPT on the observed case; nothing was run on it.

## Original artefacts (verified from public files)
| Item | Value |
|---|---|
| Suite | `ecv-20590-003`, digest `81751913dd4bc71479af12a6259f3132305902544054f5f38025bbe055808fe0` (recomputes) |
| B0 | run `phase3-20590-b0-001`, sha256 `8acc7e5099037d4c1aea9a12bbd2a2a86a07880efb297a04628c7af68d6e6bcf` (bytes match `frozen.json`) |
| B1 | run `phase3-20590-b1-001`, sha256 `93f2ec2c8986fd576d1efb4977e4c1840fa9536afe93d74926e6e7269c3c3016` (bytes match `frozen.json`) |
| Duplicate | `phase21-20590-sie-pilot-001` has the same bytes as B0: graded once, as B0 |

## What was implemented
* `verification/semantic_validation.py`, `oracle_validation.py` (VALID/INVALID/UNCERTAIN, structured results).
* Oracle fields on specs; quarantine recorded in the hashed manifest; `policy` block (classes, materiality, required constraints) frozen at freeze.
* `decide_v11` + exact-ratio adequacy; legacy `decide` untouched; per-manifest policy dispatch.
* Declarative mutation operators + changed-statement regions + paired mutation scores; deduplication; AST spans.
* Trusted runner reports observed operand **category** (no values); spec prompt v3 (oracle fields) for v1.1 only.
* Protocol freeze/verify, original-artefact verification, grading plan, reports, CLI: `ecv v11-report`, `ecv protocol freeze|verify|originals`.

## Results (SYNTHETIC; scripted mock verifier, real sandbox/freeze/mutation/decision) — `results/phase3_1/`
| Report | Outcome |
|---|---|
| `semantic_validation_results.json` | 17/17 scenarios as expected (valid equality; legitimate cross-type via transform VALID; operand-mismatch INVALID; valid/malformed exception; violated precondition INVALID; fabricated evidence INVALID; valid id + unsupported value UNCERTAIN; circular / implementation-derived INVALID; supported metamorphic VALID, self-comparison INVALID; implementation-only evidence UNCERTAIN; baseline: valid bug-reproducing failure, cross-type failure and unexpected exception quarantined, unstable) |
| `oracle_validation_results.json` | oracle status + independence per scenario |
| `synthetic_mutation_results.json` | generic declarative `__slots__`-style patch: v1.1 → **3 attempted, 2 eligible, 2 killed, 1 INVALID** (empty slot name breaks class creation; excluded); public score 0.5, combined 1.0, **additional ECV-only kills 1** (`class_attr_omission`); same patch with legacy operators → 0 eligible (ADEQUACY_UNAVAILABLE) |
| `policy_regression_results.json` | v1.1 declarative patch ACCEPT; v1.0 same patch ABSTAIN `ADEQUACY_UNAVAILABLE`; v1.1 defective patch REJECT `BUG_NOT_FIXED`; invalid spec excluded ⇒ required constraint uncovered ⇒ ABSTAIN `REQUIRED_CONSTRAINT_UNVERIFIED`; v1.0 suite under a v1.1-configured controller keeps v1.0 semantics |
The mutation numbers are from one tiny fixture and show only that the operators produce eligible mutants for a declarative patch; they are **not** evidence about historical cases.

## Tests (command `pytest --cov=patchproof --cov-report=term -q`)
Baseline before this phase: 458 passed, 1 skipped. **Now 493 passed, 1 skipped (paid opt-in test, BLOCKED), 0 failed; coverage 87% (6766 stmts, 868 missed)**. Unit 277 · security 150 · integration 66 (+1 skipped). `ruff check`, `ruff format --check`, `pip check` clean.
New tests cover all 25 requested fixture themes (equality, cross-type, exceptions, preconditions, fabricated/unsupported evidence, circular oracle, metamorphic, unstable baseline, valid baseline failure, invalid-spec exclusion, uncovered required constraint, material advisory ABSTAIN, preclassified non-material warning, post-freeze reclassification, class-attribute/collection/literal mutants, invalid-mutant exclusion, candidate unchanged, v1.0 semantics retained, v1.1 manifest tamper, private-data sentinel). Declarative mutation ran in the real sandbox.

## Frozen protocol
`ecv-protocol-1.1` · policy `ecv-v1.1` · sha256 `b8b03a5a641818474cfb950a3e95fd7477ea8bd1b860c2e7fd0b51389ed6ee41` · verify with `patchproof ecv protocol verify`. Source tree was **dirty** at freeze (uncommitted changes; HEAD recorded, source digests are the identity).

## Unfinished / limitations
* Optional operator F (changed-node reversal) not implemented. Containerised patch application **not implemented** (host-side hardened `git apply` into disposable workspaces remains).
* Textual (substring) support is not entailment; oracle validity relies on the model quoting real evidence. Free-text preconditions are only warnings.
* v1.1 spec generation (prompt v3) was **not exercised live** (zero API use); its behaviour with the real provider is unknown until Phase 4.
* One synthetic family; no historical re-run; no official labels; no significance claims.
