# Phase 7.6 status: human approval and hash-bound patch export

No paid inference, grading, commit or push. Recorded jobs were not modified.

## Delivered
`src/patchproof/api/approval.py` (eligibility, grant, revoke, export), `src/patchproof/api/app_v12.py` (API 1.2 routes), `api_manifest_1_2.{json,sha256}` (api-1.0 and api-1.1 manifests untouched), `tests/api/test_approval.py` (23 tests), frontend candidate review panel (`JobDetail.tsx`, `api.ts`, `types.ts`), docs. No product-protocol-covered source changed.

## Start
```bash
python -m uvicorn patchproof.api.app_v12:default_app --factory --host 127.0.0.1 --port 8000
cd dashboard && npm run dev
```

## Policy, binding, expiry, revocation, export
See `docs/API.md` (Approval and export). Policy table: ACCEPT ordinary; ABSTAIN only with risk acknowledgement; REJECT/NOT_RUN/NO_CANDIDATE never; recorded jobs never.

## Verification
- Backend: 23 approval tests (ACCEPT, ABSTAIN with and without acknowledgement, REJECT, NOT_RUN, public failure, missing safety evidence, broken audit chain, missing candidate, protected files, active/cancelled/queued jobs, stale candidate and snapshot hashes, expiry, revocation, concurrent revoke and export, cross-job replay, candidate changed after approval, symlink replacement, traversal, missing token, bad Host and Origin, token in query, exact exported bytes, ECV decision unchanged, source repository and snapshot unchanged, recorded jobs untouched). All scripted, temporary jobs only.
- Browser (real API 1.2 with a scripted worker and the real frontend): uncertified candidate review, approve and download disabled until backend approval, review-only checkbox insufficient for ABSTAIN, both checkboxes then approval confirmed by the backend, download verified in the browser against the approved SHA-256 and independently with curl (identical hash `c44126dc…`), revoke blocks export (403), a REJECT candidate shows "Export is blocked" with no acknowledgement controls and the API denies approval (403). No page-level overflow at 1440, 1280 and 390 px; 0 console errors and 0 failed requests in a clean session.
- Screenshots: `dashboard/qa-screenshots-approval/` (uncertified review, approved state, revoked/blocked, rejected/blocked, mobile panel).

## Limitations
These browser results come from a scripted worker, not a live repair. After revocation the form allows a fresh explicit approval (acknowledgements reset). Approval state is not signed. Local file access is not restricted. The full regression suite is run in the completion report (or deferred to Phase 7.7 if stated there).
