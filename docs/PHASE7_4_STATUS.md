# Phase 7.4 status: FastAPI and job management

Implemented and tested with scripted workers and scripted inference. No paid inference, no frontend, no approval or download.

## Dependency note
The frozen historical protocol covers `pyproject.toml`; adding an optional extra there made `ecv protocol verify` report drift, so it was reverted and the API dependencies live in `requirements-product.txt` instead.

## Delivered
`src/patchproof/api/{app,schemas,store,scheduler,worker,manifest}.py`, `tests/api/` (43 tests), docs. No frozen source or product-protocol-covered file was changed; `product-protocol-1.0` still verifies. A separate `api-1.0` manifest (`src/patchproof/api/api_manifest.json`) covers the API modules.

## Design points
- Repository acquisition runs in a background thread using the existing hardened `Acquirer`; `POST /api/jobs` re-acquires the pinned commit into a fresh job directory and requires the snapshot digest to match the repository record.
- Recorded jobs (directories without `api_job.json`) are read-only and labelled `recorded`; the API never writes into them.
- Events and state use a process-wide `flock` plus unique temp files. A real race between two writers (API and worker) was found by the scripted end-to-end test and fixed, with a regression test.
- Cancellation stops only the worker's process group and containers mounted under that job's directory (found via `docker inspect` mounts), not by broad Docker cleanup.

## Tests
`tests/api`: 43 passed. They cover URL/ref validation, extra-field rejection, ID validation and traversal, host/origin/token controls, no secrets or paths in responses, unsupported environment rejected before any job, queue limit, single active job and lock, cancellation of queued and active jobs, worker/provider/budget failures, restart recovery, event order and reconnection, digest mismatch, missing artifacts, redaction, approval policy, ABSTAIN not mapped to ACCEPT, concurrent writers, recorded-job immutability, and a real `ProductRuntime` with scripted model clients through the worker code path (events and states derived from actual stage completions). Overall test and integrity results are in the completion report.

## Remaining limitations
No approval or export; no frontend; the real subprocess worker path was exercised only structurally (environment allowlist, process-group kill), never with a live paid run in this phase; retrieval measurements are not persisted by the runtime so `evidence.retrieval.measurements` is unavailable; `AWAITING_APPROVAL` unused; localhost token is a capability, not authentication; independent correctness is fixture-only; docker cleanup matching relies on bind-mount paths.
