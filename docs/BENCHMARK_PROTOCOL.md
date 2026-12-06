# Benchmark protocol and contamination controls

Cases (order of use): `sympy__sympy-20590`, `sympy__sympy-12419`, `sympy__sympy-18199`
(SWE-bench Verified ∩ Lite). No substitution without reporting and approval.

## Separation

* **Public**: `cases/manifest.json`, `cases/<id>/case.json` — id, repo, base commit, version,
  problem statement, dataset membership. The registry **rejects** `patch`, `test_patch`,
  `FAIL_TO_PASS`, `PASS_TO_PASS`, `environment_setup_commit`, `eval_script`, `hints_text`.
* **Private**: reference patches and held-out tests live outside the repository
  (`../PatchProof-Evaluator/evaluator_private`, configurable via `PATCHPROOF_EVALUATOR_DIR`).
  During Phase 1 development this directory was **not read, listed, searched or summarised**.
  Config refuses overlap with workspace/audit dirs; the mount validator and path policy reject it.
* The repair agent only sees an exported snapshot (no `.git`, no remotes, no future history).
  Only the single base commit is fetched (`--depth 1`).
* No internet search for the three bugs, no upstream PR diffs, no cached dataset rows opened.

## Evaluation roles

| Operation | Purpose | Allowed output |
|---|---|---|
| `evaluate gold` | **infrastructure validation**: confirms Docker/harness/env can resolve the instance with the official reference patch | status + run id only |
| public-test execution | repair-agent feedback; runs through the restricted executor against *existing* repo tests | test output (untrusted) |
| `SWEBenchAdapter.evaluate_candidate` | **held-out grading** of a finished candidate | resolved/unresolved counters only; `agent_feedback()` is always `None` |

Held-out results must not drive iterative repair. Harness logs are written under
`trusted/evaluation/<run_id>/`, may contain reference-patch and held-out-test information, and must
never be shown to the repair agent or committed (git-ignored).

## SWE-bench version

Pinned to **3.0.17** (`requirements-lock.txt`). 5.0.2 failed with `KeyError: 'image'` on the legacy
Verified dataset. Apple Silicon settings: `--max_workers 1 --namespace ''`. The dataset schema,
image metadata and grading logic are not modified. No upgrade happens automatically (adapter refuses
any other version). **A case counts as validated only when the official harness reports it resolved.**

## Reproducibility

`run_id = pp-<kind>-<instance>-<sha256(kind|instance|patch|dataset|version|nonce)[:8]>`.
