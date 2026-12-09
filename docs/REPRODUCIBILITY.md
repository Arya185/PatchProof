# Reproducibility

Commands run from the repository root. Only existing commands are listed.

## Python and dependencies
Python 3.12+, `pyproject.toml`, pinned harness in `requirements-lock.txt`.
```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pip install "swebench==3.0.17"
```

## Docker
A running Docker daemon is required for sandbox execution and tests marked `docker`. Without Docker those tests skip, and a skip means NOT verified.
```bash
patchproof doctor
patchproof sandbox build
```

## SIE configuration
```bash
cp .env.example .env     # set SIE_API_KEY; never commit .env
patchproof doctor --live-sie   # optional, makes real provider calls
```
Recorded results and the dashboard need no key. Re-running repairs or live checks needs a key and spends credits; the historical experiments are not meant to be re-run.

## Public case preparation
`cases/manifest.json` and `cases/<id>/case.json` hold public fields only (no patches, hidden tests or hints).
```bash
patchproof cases list
patchproof cases validate
patchproof cases prepare --case sympy__sympy-20590
```
Preparation needs network access to fetch the single base commit and the evaluator location from `.env`. See [BENCHMARK_PROTOCOL](BENCHMARK_PROTOCOL.md).

## Frozen artifacts
Do not edit or overwrite: candidate runs under `runs/`, suites and failed-preparation diagnostics under `results/phase3/`, protocol manifests (`results/active_protocol.json`, `results/phase4_1_1/`), `results/phase4_2/final_experiment_manifest.json` (digest `901b3957…`), and `results/phase4_3/official_outcomes_recovered.json` (digest `618ee82a…`).

## Recorded dashboard regeneration
```bash
python scripts/build_dashboard_data.py     # verifies digests, writes dashboard/public/data/dashboard.json
cd dashboard && npm ci
npm run dev                                # or: npm run build && npm run preview
```
The builder reads only an explicit allowlist of public artifacts and refuses unlisted paths, traversal and symlinks.

## Tests
```bash
pytest -q                                  # full suite
pytest tests/unit/test_dashboard_data.py -q
ruff check src tests
cd dashboard && npx tsc --noEmit
```

## Integrity verification
```bash
patchproof ecv protocol originals          # original Phase 3 artifacts unchanged
patchproof ecv protocol verify             # active protocol and source integrity
shasum -a 256 results/phase4_3/official_outcomes_recovered.json
```

## Official grading isolation
Held-out grading is run separately from repair and verification, once per frozen candidate, and its results never feed back. The four graded candidates have been graded; **do not regrade them** and do not use `--force`. Harness logs may contain private evaluator information and stay out of the repository and out of public artifacts. Reference patches and held-out tests are stored outside the repository and were never read during development.

## Phase 8.6: Research Lab data and checks
The Research Lab reads `dashboard/public/data/dashboard.json` (historical) and `dashboard/public/data/lab.json` (built from the curated `evidence/` package by `scripts/build_final_evidence.py`; the builder asserts the stated values against private originals and therefore only re-runs where those originals exist). A fresh clone renders everything from the committed files. Checks: `pytest tests -q --ignore=tests/live` (Docker required for sandbox tests), `cd dashboard && npm test && npm run build`. The test count recorded in submission documents is the last full-suite run (see PHASE8_6_STATUS).

## Phase 8.14: prospective evidence
Curated prospective derivatives live in `evidence/prospective/` (campaign summary, original and exploratory attempts, independent grading, verifier diagnostics summary, resource usage, limitations) and in the `prospective` block of `dashboard/public/data/lab.json`. They are built by `scripts/build_prospective_evidence.py` from private originals (`results/prospective/**`, `results/prospective_grading/**`) with explicit field allowlists; the script asserts the stated values and binds each derivative to its source digests in `evidence/MANIFEST.json`. It re-runs only where those originals exist (run `scripts/build_final_evidence.py` first; it preserves an existing prospective block). Checks: `pytest tests/unit/test_prospective_evidence.py -q`, `cd dashboard && npm test && npx tsc --noEmit && npm run build:demo`. Do **not** re-run the prospective campaign or its grading: all three cases were graded or have no candidate, the frozen protocol and manifests (`prospective-eval-0.9`, `prospective-exec-0.9.1`..`0.9.4`) must not be edited, and any change to the verifier, oracle rules or reproduction classifier requires a separately frozen protocol and fresh cases. Details: [PROSPECTIVE_EVALUATION_REPORT](PROSPECTIVE_EVALUATION_REPORT.md).

## Phase 8.15: security test isolation and a known source-provenance exception
`scripts/run_security_validation.py` accepts `--out-dir` (default unchanged: `results/phase8_1`); `tests/security/test_security_validation_runner.py` passes a temporary directory and asserts that the historical security artifacts are byte-identical before and after. Before this fix, the full regression suite overwrote `results/phase8_1/security_validation*.json`, so that one local source no longer matches the digest recorded in `evidence/MANIFEST.json` (original `f1a5a579…0664`, current `67f093bf…`); the published derivative still matches its digest and is digest-identical to the original. This is recorded in `evidence/provenance_exceptions.json` and does not alter the historical manifest entry. Source-level verification of the evidence manifest therefore reports exactly one mismatch locally and is unavailable on a clean checkout (private originals are not published); derivative digests verify everywhere. Do not "fix" the mismatch by editing the manifest or regenerating the source.

### Public-only checkout (Phase 8.15 result)
A disposable tree built from exactly the publication allowlist (no results, snapshots, product jobs, evaluator data or credentials) gave: **901 passed, 17 failed, 22 skipped**; ruff clean; 25 frontend tests, TypeScript check and both builds pass; all 20 evidence derivative digests verify; source-level evidence verification is unavailable (the 85 source references point to unpublished originals). The 17 failures are frozen Phase 8.8-8.10 prospective validation tests that need private inputs (16 need the baseline snapshots under `workspaces/prospective_0_9`; 1 needs the recorded `p16886-r1` ledger) and fail instead of skipping; with those inputs supplied read-only they pass. They were not edited, skipped or weakened. Warning: `tests/unit/test_prospective_runner.py::test_grading_blocked_before_campaign_finalization_and_without_authorization` runs the real grading script against whatever `results/prospective` exists; do not run the full suite in a tree that holds real campaign results.
