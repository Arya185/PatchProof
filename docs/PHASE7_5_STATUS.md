# Phase 7.5 status: functional website

The website talks to the real local API; nothing is mocked in the UI code. No paid inference ran in this phase.

## Run it
```bash
python -m uvicorn patchproof.api.app_ext:default_app --factory --host 127.0.0.1 --port 8000
cd dashboard && npm ci && npm run dev      # open http://127.0.0.1:5173
npm run build && npm test                  # production build and frontend unit tests
```
Both the API (`127.0.0.1`) and the dev server are local only. The default allowed origins are `http://127.0.0.1:5173` and `http://localhost:5173`.

## What was built
- **Shell:** Repair Workspace (default), Job History, Safety Center, Research Lab, with a sidebar on desktop and a compact scrolling bar on mobile. Research Lab keeps all six existing research pages, data and caveats, and says that product jobs are never counted in them.
- **Repair Workspace:** stage 1 imports a public GitHub URL (+ optional ref) via `POST /api/repos` and polls `GET /api/repos/{id}`, showing the canonical URL, resolved commit, snapshot digest, file count, environment status and unsupported reasons; stage 2 (defect description, `POST /api/jobs`) stays disabled until the repository is READY and supported. Double submission is blocked; failures are shown and never retried automatically.
- **Job History:** `GET /api/jobs` with real pagination, state filter, per-row metadata, and a RECORDED/NEW label.
- **Job detail:** three separate concepts (execution state, repair outcome, ECV decision), live timeline over SSE, tabs for Overview, Evidence, Candidate (escaped-text diff viewer plus review panel with disabled approval and download controls), Verification, Audit and Usage, and a cancel flow with confirmation that shows CANCELLING until the backend confirms CANCELLED.
- **Safety Center:** controls from `/api/capabilities` and the latest job's audit chain, each marked Implemented or Planned (approval is Planned; prompt injection is not claimed to be solved; not a hosted service).

## API addition
The existing API had no endpoint for the defect text, repository name or duration needed by Job History. A read-only `GET /api/jobs/{job_id}/meta` was added in a new module (`api/app_ext.py`, manifest `api_manifest_1_1.json`). The api-1.0 sources and manifest are unchanged and still verify; the frozen protocol still verifies.

## Verification performed
- TypeScript check and production build pass; 8 frontend unit tests pass (outcome and ECV presentation, missing values, event de-duplication, diff parsing as text, error classification). The project has no ESLint configuration, so no lint run exists.
- Python: `tests/api`, `tests/product`, dashboard data tests: 182 passed together; Ruff clean on the API.
- Real API + frontend in a real browser: session, health, capabilities, job history (3 recorded jobs), recorded successful job (all tabs), recorded failed job, candidate diff, verification, audit, usage; Safety Center; Research Lab; a real import of a public repository with a third-party dependency, which the UI showed as unsupported with the start button disabled.
- Scripted API (fake worker, no inference): repository import, job submission, navigation to the new job, live events, confirmation-gated cancellation reaching CANCELLED, and a completed scripted job showing "Not run" for ECV. These are scripted results, not repair performance.
- Browser checks at 1440x900, 1280x800 and 390x844: no page-level horizontal overflow on the five main routes; 0 console errors and 0 failed requests in a clean session.
- Screenshots (`dashboard/qa-screenshots-product/`): workspace, import status, job history, recorded job overview and tabs, candidate diff (desktop and mobile), verification, safety, research lab, mobile workspace, scripted submit, cancel confirmation, scripted completion. Earlier research screenshots are kept.

## Recorded jobs
`job_18360fe35689149b` and `job_ad5cb783a6819210` are served from their saved reports, labelled RECORDED, not re-executed, and show the values read from the API (REPAIR_SUCCESS_UNCERTIFIED, ABSTAIN `REQUIRED_CONSTRAINT_UNVERIFIED`, three regression-preservation tests, no bug-reproducing test, 3 of 3 mutants killed with 0 extra ECV kills, 802 credits; and NO_CANDIDATE). Nothing is hard-coded in the frontend.

## Limits and blockers
No approval, download or patch application (controls disabled); no job events for stages the runtime does not expose (`indexing_started` is shown as unavailable); retrieval measurements are not available for product jobs; no ESLint; the real subprocess worker was still not run live from the UI in this phase; token-based local access, not user authentication; independent correctness exists only for the fixture.
