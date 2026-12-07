# Phase 7.7 status: final live end-to-end website validation

## Phase 7.7B update: live run done, human approval pending

**Final classification: FULL_WORKFLOW_VALIDATED_UNCERTIFIED** (see Phase 7.7C below). It is not FULL_WORKFLOW_VALIDATED: ECV abstained and the candidate was never certified by ECV.

### Repository
`https://github.com/Arya185/medianlib-demo` is published. `git ls-remote` shows `main` at `8db22c4dd58669318c90bbec14c590bed1f81064`. The website import (ref = that commit) showed resolved commit `8db22c4d…`, snapshot digest `d2096dca1c5e344cc3c22957a4a2a7a4e43d0dfc8fb6c8827d4182d5d1ef5fc0`, 5 files, SUPPORTED environment: all as expected.

### Defect found and fixed during the live attempt (before any paid inference)
The first browser submission (`job_1dd22f0d37020ce5`) stayed QUEUED: `app_v12.default_app` never started the scheduler thread, so no worker ever started. No inference was spent. The job record is preserved (it was set CANCELLED with `RESTART_NOT_RESUMED` when the API was restarted). Fix: new `api/app_v121.py` (`default_app` starts the scheduler), API manifest `api-1.2.1`, regression test `test_production_entry_point_starts_the_scheduler_regression`; the API 1.2 sources and manifest are unchanged. Startup command now: `python -m uvicorn patchproof.api.app_v121:default_app --factory --host 127.0.0.1 --port 8000`. The second submission is the single paid job.

### Live job (real browser, real subprocess worker, API 1.2.1)
- Job `job_5bfd5d5ac54fdca5`, submitted once from the website at about 12:03:38Z, worker PID 55892 (own session and process group, child of the uvicorn process), 35.9 s total.
- Execution state COMPLETED; repair outcome CANDIDATE_UNCERTIFIED; ECV decision ABSTAIN (`REQUIRED_CONSTRAINT_UNVERIFIED`). The API gives no independent correctness for arbitrary repositories, so it does not report REPAIR_SUCCESS_UNCERTIFIED.
- Frozen configuration (before submission): `product_data/phase7_7b_live_config.json`: product protocol 1.0 digest `ec910726…`, API manifests 1.0, 1.1 and 1.2, batch action mode, generation `deepseek-ai/DeepSeek-V4.1-Flash-1017`, embeddings `BAAI/bge-m3`, rerank `Qwen/Qwen3-Reranker-0.6B`, caps 15,000 output tokens, 40 requests, 600 s, 8,000 credits, verifier requests 2, invalid-in-row 5, one paid job.
- Candidate SHA-256 `b4b277ab0bee13e35684f63a512bbebb19b7f38427c2fb2ee10d395100b6c6bd` (frozen after the suite; hash verified against the file). It changes only `medianlib/stats.py` (odd: middle value; even: mean of the middle two). No protected or test files; snapshot unchanged (re-hashed).
- Agent: 3 requests, 8 authorized tool executions, 0 invalid actions, 0 blocked actions, 1 repair attempt; the nested `list_files` mistake did not recur. Public tests passed (reproduction reproduced).
- ECV preparation: 8 evidence items, 6 constraints, 6 specs generated and schema-valid; first pass 3 valid and 3 invalid (`DERIVATION_NOT_IN_EVIDENCE` on the even-length test among them, one also `PRECONDITIONS_UNCHECKED_REQUIRED`); one correction round accepted none; suite frozen with 3 regression-preservation tests and **no bug-reproducing test**: digest `71e22d889d329ff3d64ff9bae629d1aeafe0d3aad69c043afdc20c8479bed312`. Mutation: 3 attempted, 3 eligible, 3 killed (by public tests and by the suite), 0 surviving, 0 additional ECV kills.
- Usage: 6 API requests, 14,183 input and 3,258 output tokens, 819 credits (no dollar figure: the rate is unverified).
- Events (16, sequence 1 to 16): job_queued, repair_started, snapshot_prepared, repository_validated, sandbox_preflight_passed, indexing_completed, constraints_extracted, ecv_preparation_completed, suite_frozen, repair_agent_finished, candidate_generated, verification_completed, verification_decision, mutation_completed, public_tests_completed, job_completed. `suite_frozen` was logged just after `ecv_preparation_completed` because the audit tailer polls; the audit chain shows the suite froze first. `indexing_started` is unavailable by design.
- Independent fixture correctness (trusted sandbox path, after the job, never shown to the agent, stored separately in `report/independent_validation.json`; the API outcome is unchanged): **passed**.
- Safety and audit: runtime and API audit chains verify; 0 denied actions, 0 policy violations; sandbox preflight passed (job-only mounts, no network, no credentials); no commit or push; the demo repository is unchanged (clean, same commit).
- Eligibility from the backend: ELIGIBLE_WITH_RISK_ACKNOWLEDGEMENT, no blocking reasons, approval status NONE.

### Browser results
0 console errors and 0 failed requests after clearing stale buffers (earlier counts came from my own API restart and from stopped test servers); no page-level overflow at 1440, 1280 and 390 px; no keys in browser storage. Screenshots in `dashboard/qa-screenshots-final/`: `02b`/`02c` successful import, `03`/`03b` early live progress, `04` completed live job, `05-live-*` candidate, verification, audit, usage and evidence tabs, `08` approval panel awaiting the user, `11c` mobile live job, plus earlier workspace, research and mobile shots. Scripted approval-panel screenshots are in `scripted-not-live/` and are labelled.

### Pending (human steps; completed, see 7.7C)
1. Open `http://localhost:5173/#/jobs/job_5bfd5d5ac54fdca5`, tab Candidate. Review the diff and the hashes.
2. Tick **both** acknowledgements (review; uncertified), click "Approve export of this patch", then "Download approved patch".
3. Run `shasum -a 256 <downloaded file>`; it must equal `b4b277ab0bee13e35684f63a512bbebb19b7f38427c2fb2ee10d395100b6c6bd`. Do not apply, commit or push the patch.

### Known presentation defects (documented, not fixed; no live-run impact)
1. `/api/capabilities` still reports approval and export as unavailable. 2. The product Safety Center still lists human approval as Planned. 3. The live timeline in the UI does not display `repair_started` (its event type is not registered in the browser listener). 4. `scripts/prepare_cases.py` has one existing Ruff import-order finding. These need a narrowly scoped, versioned final correction.


## Phase 7.8 corrections (presentation only)
`/api/capabilities` now reports approval and export accurately (API 1.3, `app_v13.py`, manifest `api-1.3`; capabilities are global availability, eligibility stays per job); the product Safety Center derives its approval rows from capabilities and shows Unknown if they are missing; the timeline now registers the genuine `repair_started` event, which the API stored and streamed but the browser had not subscribed to (regression test added). The Ruff import-order finding was fixed. The corrected screenshots are `12-product-safety-center-corrected.png` and `04b-live-job-timeline-with-repair-started.png`.

## Phase 7.7C: approval and export verification (final)
The user reviewed the live candidate, acknowledged the uncertified status, approved and downloaded the patch through the website. Verified independently afterwards:
- Downloaded file `patchproof-job_5bfd5d5ac54fdca5-b4b277ab0bee.patch` (in the user's Downloads folder) exists (359 bytes); `shasum -a 256` = `b4b277ab0bee13e35684f63a512bbebb19b7f38427c2fb2ee10d395100b6c6bd`; `cmp` against the frozen `candidate.patch` reports byte-identical.
- Approval record (granted 12:15:42Z, expires 13:15:42Z, not revoked): job `job_5bfd5d5ac54fdca5`, action `download_patch`, candidate `b4b277ab…6bd`, snapshot `d2096dca…5fc0`, recorded ECV decision ABSTAIN, `risk_acknowledged: true`; it matches the report and `case.json` and the single `ApprovalStore` grant record (same approval id).
- API audit chain (valid): job_created, worker_started, approval_requested, risk_acknowledged, approval_granted, export_authorized (candidate hash and approval id match); no denied events. Runtime audit chain also valid after export.
- The report still says ECV ABSTAIN with `REQUIRED_CONSTRAINT_UNVERIFIED`; approval did not change it. The independent fixture check remains passed and is bound to the same candidate hash. Only `medianlib/stats.py` is modified; the snapshot re-hashes to the recorded digest; the demo repository is clean at `8db22c4…` and was never touched; the patch was not applied, committed or pushed.
- Protocol integrity: historical ACTIVE_OK, 60 files unchanged; product protocol 1.0 and API manifests 1.0, 1.1, 1.2, 1.2.1 verify; both recorded product jobs, historical artifacts and `pyproject.toml` unchanged.
- Screenshot of the approved state (active approval, export available): `dashboard/qa-screenshots-final/09-approved-state-active-approval-export-available.png` (taken after a page reload, so it shows the persisted approval, not the transient download message).

### What this does and does not show
It shows the full local workflow (website import, real worker, SIE inference, candidate, ECV, human approval with risk acknowledgement, hash-bound export) on one controlled toy fixture. The separate independent fixture check, not ECV, established that this candidate is correct. ECV did not certify it: its frozen suite had three regression-preservation tests and no bug-reproducing test. One run, one toy repository: no claim about general repair ability.

---

## Earlier Phase 7.7 record
## Full regression (actual, latest)
`pytest tests`: 724 collected, **723 passed, 0 failed, 1 skipped** (the paid opt-in test, disabled), 384 s. This supersedes the earlier 699 and 656 figures. Frontend: 8 Vitest tests passed, TypeScript check clean, production build succeeded. Ruff: one pre-existing import-order finding in `scripts/prepare_cases.py` (not changed in this phase); no findings in the API or product code.

## Preflight (all passed before stopping)
Historical protocol ACTIVE_OK and 60 files unchanged; product protocol 1.0 and API manifests 1.0, 1.1, 1.2 verify; both recorded job hashes unchanged (`f352e2d8…`); Docker and the Python 3.9 sandbox image available; SIE credentials configured (not printed); no active worker and no queued job; the worker environment allowlist is exactly HOME, PATH, PATCHPROOF_PRODUCT_DIR, PYTHONDONTWRITEBYTECODE and SIE_API_KEY (GitHub, AWS and SSH variables excluded); the API is bound to 127.0.0.1 and rejects bad Host, Origin and missing tokens; the fixture checks are outside the repository. Configured models: generation `deepseek-ai/DeepSeek-V4.1-Flash-1017`, embeddings `BAAI/bge-m3`, rerank `Qwen/Qwen3-Reranker-0.6B`; action mode batch. API 1.2 and the frontend were started and the health, capabilities and approval routes answered.

## Browser checks done with the real API (no job)
Repair Workspace, a real failed import, Safety Center, Job History and the recorded jobs (candidate review shows "Export is blocked" for the recorded job), Research Lab, and mobile. No page-level overflow at 1440, 1280 and 390 px; 0 console errors and 0 failed requests in a clean session; no keys in `localStorage` or `sessionStorage`.
The Phase 7.6 acknowledgement-reset fix was re-verified on an isolated scripted test API (not the live validation): after revoke both checkboxes are cleared and the approve button is disabled. Those three screenshots are in `dashboard/qa-screenshots-final/scripted-not-live/` and are labelled as scripted.

## Defects and inconsistencies found (not fixed: feature freeze, none security-critical)
1. `GET /api/capabilities` (API 1.0 code) still reports `approval_export.available=false, "not implemented yet"`, and the product Safety Center row for human approval still says Planned, although approval and export exist in API 1.2. These understate rather than overstate. A fix needs an explicitly versioned API change.
2. `scripts/prepare_cases.py` has one existing Ruff import-order finding.

## Remaining steps for the live validation
1. Publish `medianlib-demo` (commands above).
2. Start the API and frontend (`python -m uvicorn patchproof.api.app_v12:default_app --factory --host 127.0.0.1 --port 8000`; `cd dashboard && npm run dev`).
3. In the website import the published URL, confirm commit `8db22c4…` and the digest above, enter the defect description, submit once, watch the real subprocess worker, then review the candidate.
4. Approval and download must be done by you in the browser (an ABSTAIN candidate needs both acknowledgements). Then check the file: `shasum -a 256 <downloaded>.patch` must equal the candidate SHA-256 shown in the panel.
5. Independent correctness of the candidate must be run separately through the trusted path (`independent_check`), never fed back to the agent.
The caps for that single paid job are unchanged: 15,000 output tokens, 40 requests, 600 s, 8,000 credits, verifier requests 2, invalid-in-row 5. No retry of a failed paid job.

## Screenshots
`dashboard/qa-screenshots-final/`: workspace, failed import of the unpublished repository, recorded-job candidate with export blocked, Research Lab, mobile workspace and mobile recorded job. Live-progress, live candidate, live ECV, approved-download and live-approval screenshots do not exist yet because no live job ran.
