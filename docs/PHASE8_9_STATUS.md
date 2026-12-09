# Phase 8.9 — Prospective Execution Readiness

Branch `feat/prospective-evaluation`. No paid inference, no live jobs, no official grading, no commits. Frozen `prospective-eval-0.9` (`30b31481…3b59`) and its registry (`5af693f4…0038`) verified and unmodified. Execution readiness manifest `prospective-exec-0.9.1`, SHA-256 `a3634151e98b2a37647ab7a64ed4a474c909705a7eb8669c194f3ee3fc8a6ad9`.

## Ready

| Item | Status |
|---|---|
| Baseline snapshots (depth-1 fetch, exact commit, no `.git`, read-only, checksum re-verified) | 16886 `adfd13b8…`, 24562 `6d3b189c…`, 15809 `4594edbf…` |
| Evaluator-only records | outside the repository, mode 0600, write-once, values never printed; 0 private-line hits in public artifacts |
| Environment image | shared `sweb.env.py.arm64.c795f4b88616…` reused; Python 3.9, mpmath 1.3.0 |
| Baseline public tests (network-less, read-only mount, no evaluator data) | 16886: 44 passed; 24562: 106 passed, 1 skipped, 1 expected to fail; 15809: 13 passed, 1 skipped |
| Adapter invariants (`patchproof.prospective_exec`) | scripted tests pass |
| Budget gate reuse | shared controller verified at the transport boundary (scripted) |
| Disk | 29.85 → 28.64 GiB free; no Docker cleanup performed |

Instance images are **not** prebuilt. The SWE-bench harness builds them at grading time (network clone, about 3–8 minutes per case).

## Not ready (blocker for live execution)

The historical CLI path (`ecv prepare`, `repair`, `ecv verify`) cannot run the prospective cases as is:
1. `cli.py` hardcodes `CASES_DIR = cases/`. Adding the new cases there would modify the historical registry, which is not permitted.
2. It builds SIE and LLM clients without the budget gate, so the 60-attempt and 15k-credit limits would not be enforced.

Required before Phase 9.0 live runs: a small general-purpose prospective runner that loads `prospective/cases`, sets the `PATCHPROOF_*` directory overrides, wraps every client with `guard_client`, shares one `BudgetController` per case, and injects the stage callables into `run_case`. This is orchestration, not a new verification algorithm. After it exists, re-freeze a new execution manifest (do not overwrite `prospective-exec-0.9.1` or `prospective-eval-0.9`).

## What the adapter enforces (scripted-tested, not live performance)

Suite freeze (or recorded ABSTAIN or PREPARATION_FAILED) before candidate generation; one candidate hash across public tests and ECV; ECV cannot modify the candidate; no stage overwrite; hash-chained append-only ledger; failures preserved; grading queued only after finalization and unavailable until every case has a final recorded outcome.

## Commands

Preparation (already run, write-once, idempotent for evaluator records):
```bash
export PATH="$PWD/.venv/bin:$PATH" PYTHONPATH=$PWD
python scripts/prepare_prospective_cases.py
python scripts/baseline_public_tests_prospective.py
```

Non-live validation:
```bash
python -m pytest tests/unit/test_prospective_exec.py tests/unit/test_prospective_protocol.py tests/budget -q
```

Phase 9.0 (after the runner exists; names are provisional, `scripts/run_prospective_case.py` does not exist yet):
```bash
export PATCHPROOF_WORKSPACE_DIR=$PWD/workspaces/prospective_0_9 PATCHPROOF_TRUSTED_DIR=$PWD/trusted/prospective_0_9
for c in sympy__sympy-16886 sympy__sympy-24562 sympy__sympy-15809; do
  python scripts/run_prospective_case.py --case $c --protocol prospective-eval-0.9   # B1 + matched ECV, one case at a time
done
```
Separate grading, only after all three cases are finalized and the ledgers show `campaign_finalized: true`:
```bash
for c in sympy__sympy-16886 sympy__sympy-24562 sympy__sympy-15809; do
  patchproof evaluate candidate --case $c --run-id <frozen-B1-run-id> --confirm-final
done
```
The grading command must be run with the evaluator directory configured and only after your explicit authorization.

## Estimated live runtime

About 5–10 minutes of repair and ECV per case (600 s per-job cap), plus 3–8 minutes of instance image build and 2–5 minutes of grading per case. Three cases take roughly 35–75 minutes end to end, excluding the runner implementation.
