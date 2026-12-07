# Phase 8.4.1 — Live smoke readiness (NOT EXECUTED; requires separate explicit authorization)

Supersedes the earlier smoke plans' engine details; fixture and independent check are unchanged (`PatchProof-SmokeFixture/tallylib`, repo digest `66ece89f894e8dfa09f1d4eb4245fb5d98bc88be76fd233ed22826d90ba99b89`, check sha256 `aa705fc55d094bc4bca71fd45f0a44da98f58647beb43b8fa40bd9fe16e21662`).

Prerequisites before any live run:
1. Publish the fixture (needs separate authorization) and verify public URL + exact 40-char commit reproduces the digest above.
2. Start API: `python -m uvicorn patchproof.api.app_v14:default_app --factory --host 127.0.0.1 --port 8000`; website `cd dashboard && npm run dev`.
3. Select **ECV Successor** in Repair Workspace (explicit; stable is default). Verify the job's engine/digest in job details.
4. Real credentials stay in the trusted worker environment only. Limits: 3 candidates, 2 verifier generation requests, 40 provider requests, 15k output tokens, 600 s wall clock. Provider credits are NOT prospectively capped: accept the cost uncertainty or add a prospective cap first.
5. Independent check run separately after the job; never shown to the agent. No tuning after the outcome; the run is exploratory, not confirmatory.
Stop on any integrity/safety failure, provider error, budget exhaustion or NO_PROGRESS. No official grading, no automatic apply/commit/push.
