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
