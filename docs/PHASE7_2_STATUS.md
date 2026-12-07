# Phase 7.2 status: safe repository ingestion and job isolation

Milestone complete for **public GitHub ingestion**. ZIP ingestion was not implemented. No SIE call, repair, ECV run, API server, grading, commit or push occurred.

## Baseline preservation
Before any change: `git status` recorded, protocol originals UNCHANGED (60 files), protocol ACTIVE_OK, and a hash over `results/ cases/ runs/ audit/` (`cc9329c0…`). Local backup outside the repository: `../PatchProof-Archives/phase7_2_baseline_<timestamp>.tar.gz` (working tree minus `.venv`, `node_modules`, `workspaces`, `trusted`, `index`, `cache`, `.git`) plus a `git diff` of tracked changes. Nothing was reset, stashed or discarded. After the work the same hash is unchanged and ACTIVE_OK still holds.

## Delivered
`src/patchproof/product/{config,jobs,ingest,case_factory,environment}.py`, `tests/product/`, three product docs, `product_data/` in `.gitignore`. No frozen backend source or `registry.py` was edited.

## Tests
`tests/product`: 82 passed (URL/ref validation, hostname spoofing, credentials, ports, private destinations, option injection, git config hardening via a Popen spy, no-credential env, timeout, live size cap, file/path/size/count limits, symlink and gitlink rejection, no repository code or hook execution, job isolation, historical-directory overlap, job disk limit, adapter validation, dependency policy). Existing `tests/security` and `tests/unit`: 460 passed. Dashboard data tests: 17 passed. Ruff clean on new files.

## Smoke tests (bounded, no model calls)
- Local fixture: 3 files, 80 bytes, 0.26 s, commit `4b180add…`, digest `08b7de5c…`, environment SUPPORTED_NO_THIRD_PARTY_DEPS.
- Real public repository `pypa/sampleproject` over HTTPS with the hardened path: 12 files, 13,390 bytes, 1.7 s, commit `621e4974…`, digest `7324cab6…`; environment correctly reported UNSUPPORTED_ENVIRONMENT (declares `peppercorn`).

## Findings
- `Preparer` reads the user's `HOME` and global git config, so product ingestion uses `HardenedPreparer` (overrides only its git-touching methods).
- `CaseRecord` cannot represent a non-benchmark case; `ProductCaseRecord` solves this without editing `registry.py`.

## Remaining blockers
Sandbox image has no user dependencies; no ZIP; no API, queue, cancellation or approval-bound download; `RepairAgent`, `ECVController` and `Retriever` are not yet run on a `ProductCaseRecord` (compatibility unverified); prompt injection from repository text unaddressed; DNS rebinding window; live redirect refusal untested against a real redirecting server; the temporary smoke directories under the system temp folder were not deleted.

## Phase 7.3
GO, scoped to wiring a product job through retrieval, repair and ECV on a stdlib-only fixture repository, with the sandbox and prompt-injection tests first.
