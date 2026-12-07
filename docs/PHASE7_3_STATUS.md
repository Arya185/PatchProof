# Phase 7.3 status: generic repair runtime

Partially complete. The runtime is assembled and tested end to end with mocked inference. **One live SIE product job ran and produced no candidate**, so no live repair, ECV verification, mutation result or independent correctness check exists.

## Delivered
`src/patchproof/product/{runtime,result,safety}.py`, additions to `jobs.py`, `tests/product/{test_runtime.py,fixtures/median_fixture.py}`, `scripts/product_live_smoke.py`, doc updates. No frozen backend source, `registry.py`, cases, runs, results or protocol file was edited.

## Compatibility
`ProductCaseRecord` was exercised with `Preparer`, `Retriever`, `ECVController`, `RepairAgent`, `ToolExecutor`, `DockerBackend` and `AuditLog`. Benchmark-specific assumptions found: dataset labels (adapter), fixed Python 3.9 + mpmath + pytest image, `ActionPolicy.evaluator_dir` (meaningless for product jobs).

## Tests
`tests/product`: 98 passed (including a real restricted-Docker smoke, mount/credential checks, malicious repository text, unsupported dependencies, provider-failure, budget, NO_CANDIDATE and uncertified-candidate pipelines with `ScriptedLLM`). **Mocked results prove plumbing only, not model performance.** In the mocked pipeline an ECV abstention plus a verified candidate was reported `NOT_RUN`, the candidate hash matched the frozen patch, the baseline snapshot stayed unchanged, and the sandboxed independent check passed on the scripted candidate.

## Live product smoke (one attempt, no retries)
Controlled fixture `medianlib` (even-length median defect; not a historical benchmark), SIE mode, job `job_ad5cb783a6819210`:
- Retrieval and index: succeeded (7 evidence items, 6 constraints extracted).
- ECV preparation: ABSTAIN `NO_VALID_COUNTEREXAMPLE`; 7 specs generated, 7 schema-valid, 0 semantic/oracle-valid, 0 usable (`PRECONDITIONS_UNCHECKED_REQUIRED` x7, `DERIVATION_NOT_IN_EVIDENCE` x3). No suite frozen, verification NOT RUN. This is the same failure mode seen on historical case 18199.
- Repair agent: ended `limit:too_many_invalid_actions` after 5 requests (435 output tokens, no tool calls): the model proposed `inspect_batch` lookups that the frozen action schema rejected (the transcript shows `list_files` and extra fields inside a batch). No candidate was produced. It was not retried or tuned.
- Final status: NO_CANDIDATE. API usage: 7 requests, 10,906 input and 2,688 output tokens, 653 credits (about $0.007 at the unverified documented rate), 20.1 s, far inside the 15,000-token, 10-minute caps.
- Public tests, independent correctness: not run (no candidate).

## Findings
1. A first live attempt (`job_077c379b…`) failed closed at the mount preflight before any model call (HOME was a forbidden root while the project sits under HOME); fixed, costing 0 credits.
2. The first status mapping labelled `too_many_invalid_actions` as INFRASTRUCTURE_FAILURE; fixed (`classify_no_candidate`, tested) and the stored live report was relabelled NO_CANDIDATE with a note, with no model calls.
3. The live run reproduced the ECV preparation weakness (required-precondition quarantine), so on current evidence ECV preparation is unreliable even on a trivial fixture.

## Supported environment
Only repositories with no third-party dependencies beyond pytest/mpmath on Python 3.9. Others report UNSUPPORTED_ENVIRONMENT; `setup.py`/pyproject-only repositories report UNVERIFIED_ENVIRONMENT.

## Remaining blockers
No successful live repair; ECV preparation abstains on the fixture; model emits invalid batch actions under the frozen schema; no approval/export; no API or queue; no dependency provisioning; prompt injection is mitigated, not solved.

## Phase 7.4
NO-GO for product API and approval export on a promise of working repairs. Recommend a bounded diagnosis first (why the model's batch actions are invalid and why the fixture's required preconditions are unchecked), under a new product protocol version, before building the API.
