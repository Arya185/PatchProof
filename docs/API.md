# PatchProof local API (Phase 7.4)

Single-user, local-first. Binds to `127.0.0.1`. **Not a multi-tenant or internet-facing service.** Everything it serves about a job comes from that job's recorded artifacts; recorded historical jobs are labelled `recorded` and are never re-run.

## Install and start
```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pip install -r requirements-product.txt      # fastapi, uvicorn, httpx (kept out of pyproject.toml: the frozen protocol covers it)
patchproof sandbox build                     # sandbox image (Docker required for repair jobs)
cp .env.example .env                         # set SIE_API_KEY for live repair jobs (read by the worker only)
python -m uvicorn patchproof.api.app_v12:default_app --factory --host 127.0.0.1 --port 8000   # API 1.2 = 1.1 plus approval and export
```
Storage root: `product_data/` (override with `PATCHPROOF_PRODUCT_DIR`). Starting the API never starts inference.

## Local security model
- Host header must be `127.0.0.1` or `localhost` (otherwise 400). `Origin`, when present, must be an allowed local frontend origin (default `http://127.0.0.1:5173`, `http://localhost:5173`; otherwise 403). CORS has explicit origins, no credentials, no wildcard.
- Every `POST` needs the header `X-PatchProof-Token`. Fetch it from `GET /api/session` (allowed origins only). It is a per-process local capability, not an account.
- The browser never receives provider credentials, host paths or raw model transcripts; responses are sanitized.

## Endpoints
| Method and path | Purpose |
|---|---|
| `GET /api/session` | local session token |
| `GET /api/health` | API, worker, Docker, product protocol integrity |
| `GET /api/capabilities` | supported features and limits (ZIP false, private repos false, approval export false) |
| `POST /api/repos` `{url, ref?}` | validate and acquire a public GitHub repository (202, background); returns `repo_id` |
| `GET /api/repos/{repo_id}` | `ACQUIRING`/`READY`/`FAILED`, canonical URL, resolved commit, snapshot digest, file count, environment status and unsupported reasons |
| `POST /api/jobs` `{repo_id, description}` | queue a repair job (422 for unsupported environment, 429 if the queue is full) |
| `GET /api/jobs?offset&limit` | paginated list (limit at most 50) |
| `GET /api/jobs/{job_id}` | summary: execution state, repair outcome, ECV decision, approval fields |
| `GET /api/jobs/{job_id}/events` | server-sent events (`id`, `event`, `data`), resumable via `Last-Event-ID` or `?after=`; `?follow=false` returns the backlog |
| `GET /api/jobs/{job_id}/evidence` / `candidate` / `verification` / `audit` / `usage` | result views; missing data is `null`, never zero |
| `GET /api/jobs/{job_id}/meta` | (API 1.1) defect text, repository name, duration for the website |
| `GET /api/jobs/{job_id}/approval` | (API 1.2) eligibility with reasons, approval status, export availability |
| `POST /api/jobs/{job_id}/approve` | (API 1.2) `{candidate_sha256, snapshot_sha256, review_acknowledged, risk_acknowledged}`; unknown fields rejected |
| `POST /api/jobs/{job_id}/approval/revoke` | (API 1.2) revoke the approval |
| `GET /api/jobs/{job_id}/patch` | (API 1.2) the approved frozen patch bytes; needs `X-PatchProof-Token` header (never a query parameter) and an active approval |
| `POST /api/jobs/{job_id}/cancel` | cancel queued or active jobs |

Users cannot choose models, budgets, commands, tests, paths or action modes; the server fixes them (product protocol 1.0, batch action mode, 15,000 output-token cap).

Example:
```bash
TOKEN=$(curl -s localhost:8000/api/session | python -c "import sys,json;print(json.load(sys.stdin)['token'])")
curl -s -X POST localhost:8000/api/repos -H "X-PatchProof-Token: $TOKEN" -H 'content-type: application/json' -d '{"url":"https://github.com/owner/repo"}'
```

## Lifecycle
Execution state: `QUEUED, PREPARING, RETRIEVING, EXTRACTING_CONSTRAINTS, PREPARING_VERIFICATION, REPAIRING, TESTING, VERIFYING, AWAITING_APPROVAL, COMPLETED, FAILED, CANCELLING, CANCELLED`, with an explicit transition table and atomic, process-locked persistence. Execution state is separate from `repair_outcome` (for example `REPAIR_SUCCESS_UNCERTIFIED`, `CANDIDATE_UNCERTIFIED`, `NO_CANDIDATE`, `PROVIDER_FAILURE`) and from the ECV decision (`ACCEPT`, `REJECT`, `ABSTAIN`). A `COMPLETED` job is not a successful repair, and `ABSTAIN` is never mapped to `ACCEPT`. `REPAIR_SUCCESS_UNCERTIFIED` requires an independent correctness result, which exists only for the recorded fixture job; API-created jobs on arbitrary repositories report `CANDIDATE_UNCERTIFIED` instead. `AWAITING_APPROVAL` is defined but not used yet.

## Worker, queue and cancellation
One active job (process-safe `flock` plus a bounded queue of 3). The worker is a separate process (`python -m patchproof.api.worker JOB_ID`) in its own session with an allowlisted environment (PATH, HOME, LANG, SIE/LLM variables, product dir), running the unmodified `ProductRuntime` with the existing sandbox, budgets and limits. Sandbox containers get no credentials. The scheduler starts only when the app enables it; queued jobs are never auto-started after a restart (they become `CANCELLED: RESTART_NOT_RESUMED`; interrupted active jobs become `FAILED: INTERRUPTED_BY_RESTART`).
Cancel: queued jobs become `CANCELLED` immediately. For an active job the API sets `CANCELLING`, signals only that worker's process group (SIGTERM, then SIGKILL), stops only containers whose bind mounts lie under that job's directory, and reports `CANCELLED` only after the worker is confirmed gone. A provider request already sent cannot be recalled and may still be billed. The cancellation is recorded in the job's hash-chained `audit/api.jsonl`.

## Events
Events come from real stage completions (observed on the runtime's stage list), the job's audit log (`action_rejected`, `candidate_generated`, `suite_frozen`, `constraints_extracted`), and the final report (`verification_decision`, `mutation_completed`). Stages the runtime does not expose (for example `indexing_started`) are not simulated. For recorded jobs the endpoint replays stages from the saved report, marked `recorded`.

## Approval preparation (no approval, download or patch application exists yet)
`approval` in the job summary: `ACCEPT` is `ELIGIBLE`; `ABSTAIN` with a candidate and passing public tests is `ELIGIBLE_WITH_RISK_ACKNOWLEDGEMENT`; `REJECT` is `NOT_ELIGIBLE`; `NOT_RUN` is `BLOCKED`; no candidate is `NOT_ELIGIBLE`. `export_available` is always `false` in this phase.

## Limits
Public GitHub only; no ZIP; no private repositories; no third-party dependencies; Python 3.9 pytest sandbox; single user. Independent correctness exists only for the controlled fixture.

## Website
```bash
cd dashboard && npm ci
npm run dev          # http://127.0.0.1:5173, proxies /api to http://127.0.0.1:8000 (override: PATCHPROOF_API_TARGET)
npm run build && npm run preview
npm test             # frontend unit tests
```
See `docs/PHASE7_5_STATUS.md`.

## Approval and export (API 1.2)
Eligibility is computed on the server from the job's own artifacts and fails closed: a completed, non-recorded job; a frozen candidate whose bytes hash to the recorded SHA-256; a snapshot digest that matches both the report and the recomputed immutable snapshot; passed public tests; a valid audit chain; recorded sandbox-preflight evidence; no recorded policy violation (safely denied operations are not violations); no protected or test files in the patch. By ECV decision: ACCEPT is eligible for ordinary approval; ABSTAIN is eligible only with an explicit risk acknowledgement and stays ABSTAIN; REJECT, NOT_RUN and NO_CANDIDATE are never eligible; recorded jobs are never approvable. Independent correctness is not required (no oracle exists for arbitrary repositories).
An approval binds the job ID, action `download_patch`, snapshot digest, candidate SHA-256, ECV decision, risk acknowledgement, timestamps and a one-hour expiry (reusing `ApprovalStore` for the immutable grant, plus a revocable state file). Export re-assesses eligibility, checks the binding, reads the candidate file once (no symlinks, bounded size), hashes those very bytes, compares them with the approved hash, audits `export_authorized` and returns exactly those bytes as an attachment. Approval, denial, risk acknowledgement, revocation and export events are recorded in the job's hash-chained `audit/api.jsonl`. An authorized export does not prove the browser saved the file. The approval governs this application's export workflow only; it does not restrict operating-system access to local artifacts or copying a visible diff. Nothing applies the patch, commits, pushes or opens a pull request.
