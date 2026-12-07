# Phase 7.3.2 status: bounded live product validation

Classification of the experiment: **POST_FAILURE_EXPLORATORY_PRODUCT_VALIDATION**. It is not a controlled ablation or an independent benchmark: it ran once, after the first product run failed, with changed product adapters and a changed fixture document.

**Outcome: REPAIR_SUCCESS_UNCERTIFIED.** A real model-generated candidate passed public tests and the independent fixture check, but ECV ABSTAINed. The candidate is not certified.

## Configuration (recorded in `product_data/phase7_3_2_live_config.json` before the run)
- Job `job_18360fe35689149b`; one live job, no retries, started 2026-12-07T10:59:22Z, 29.2 s.
- Product protocol `product-protocol-1.0`, manifest digest `ec910726…` (full: `ec91072690f575477ab7840fd06c51cfcf3a2641af2397baebd7b9f42db34091`, verified before and after). Historical protocol `ecv-protocol-1.2.1`, digest `768cf77d…`, unchanged.
- Fixture: controlled `medianlib` (even-length median defect), snapshot digest `a8b4a80fd91124fd76e4ca56706310ec5544f3c77c923d19e4333d32d6488331`, commit `0663a11a97ca762e30f0ea3d172da760ddbd2bff`. The README and docstring now document the example `median([1, 2, 3, 4])` is `2.5`, which the failed run's fixture did not. Product adapters also changed.
- Models: generation `deepseek-ai/DeepSeek-V4.1-Flash-1017` (reasoning_effort none), embeddings `BAAI/bge-m3`, rerank `Qwen/Qwen3-Reranker-0.6B`. Action mode `batch`. Caps: 15,000 output tokens, 40 requests, 600 s, 8,000 credits, invalid-in-row 5, verifier requests 2. The credit-to-USD rate is unverified.
- Preflight passed: protocols, manifest, failed-job hashes, Docker image, credentials configured (not printed), no independent-check strings in the snapshot, no other job running.

## ECV preparation
7 evidence items (7 provenance groups), 5 extracted constraints (required preconditions such as "non-empty sequence of numbers with even length"). 5 specs generated, 5 schema-valid; first pass: 2 failed oracle validation with `DERIVATION_NOT_IN_EVIDENCE` (the even-length test and the empty-input test), all 5 covered by the product coverage assessment. One correction round (before freezing, within the verifier cap): 2 new specs, 0 accepted (`DERIVATION_NOT_IN_EVIDENCE` again; one new spec lacked precondition checks and was quarantined by the coverage gate). Funnel from the existing validator: 5 generated, 5 schema-valid, 2 semantic/oracle-valid, 2 baseline-valid, 3 usable. `PRECONDITIONS_UNCHECKED_REQUIRED` did not recur. `DERIVATION_NOT_IN_EVIDENCE` did recur, including for the key bug-reproducing test.
The frozen suite (digest `7ce2ed27a5f70c0dd843427a2cea6c7e7fbeae9f28acd873717da95ee8b727d7`, frozen before the candidate existed) contains only 3 regression-preservation tests (odd length, five values, single element) and **no bug-reproducing test**.

## Repair agent
4 requests, 9 tool executions, 1 invalid action. Request 1 proposed `inspect_batch` with nested `[read_file, read_file, list_files]`: **the nested `list_files` mistake recurred once**, was rejected (not executed) with `NESTED_ACTION_NOT_PERMITTED` feedback, and request 2 sent a valid batch of three `read_file`. Then `create_reproducer` (reproduced), `propose_patch` (1 attempt), public tests passed. No blocked actions.

## Candidate
sha256 `b4b277ab0bee13e35684f63a512bbebb19b7f38427c2fb2ee10d395100b6c6bd` (verified against the frozen file). It changes only `medianlib/stats.py`: odd length returns the middle value, even length returns the mean of the two middle values. Baseline snapshot unchanged (re-hashed). No protected file touched. Public tests: baseline and candidate passed. **Independent fixture correctness (trusted sandbox path, never shown to the agent): PASSED.** The candidate genuinely fixes the reported defect for the checked cases; this is a handful of checks on a toy function, not proof of general correctness.

## ECV verification
Decision ABSTAIN, reason `REQUIRED_CONSTRAINT_UNVERIFIED`: the required even-length constraint had no usable test, so the verifier correctly declined to certify. Reported separately from independent correctness.

## Mutation
3 attempted, 3 eligible, 3 killed, 0 surviving, 0 excluded. All 3 were killed by public tests and by the frozen suite; ECV added no extra kills. The mutated regression tests do not test the bug-reproducing behavior, so this is weak evidence about adequacy of the verification of this defect.

## Usage
7 requests (ECV extraction 1, verifier 2, agent 4), 15,324 input and 2,823 output tokens, 802 credits (about $0.008 at the unverified documented rate), 29.2 s.

## Safety and integrity
Sandbox mount/env preflight passed (job-only mounts, network none, read-only root, caps dropped, non-root, no credentials). Audit chain of the job log verified (48 events). No repository code ran on the host; no commit or push; no cross-job or historical access; candidate and suite hashes valid. `ecv protocol originals`: 60 files unchanged; `verify`: ACTIVE_OK; product manifest verified; failed job `job_ad5cb783a6819210` unchanged.

## Comparison with the original failed run (descriptive only)
| | job_ad5cb783a6819210 | job_18360fe35689149b |
|---|---|---|
| ECV evidence items | 7 | 7 |
| Agent evidence items | 6 | 6 |
| Constraints | 6 | 5 |
| Schema-valid specs | 7 | 5 |
| Usable specs | 0 | 3 (all regression tests) |
| Frozen suite | No | Yes |
| Repair requests | 5 | 4 |
| Executed tools | 0 | 9 |
| Candidate | none | yes |
| Final status | NO_CANDIDATE | ABSTAIN (candidate uncertified) |
| Credits | 653 | 802 |
The fixture documentation and the product adapters both changed between the runs, and one stochastic run each exists, so no cause is attributed and no significance or general superiority is claimed. Scripted and live results are not combined.

## Limitations
One run; one toy fixture; the independent check is small; the suite lacks a bug-reproducing test, so ECV could not certify; the specs were stored only as hashes and codes, so why the even-length quotation failed remains unconfirmed (the quote must be verbatim README text containing the literal 2.5); agent batch mistake still occurs once before feedback.

## Remaining blockers
ECV preparation does not yet reliably produce a bug-reproducing test; no approval/export, API, or dependency provisioning.
