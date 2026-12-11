# Phase 9 incident report: unauthorized paid inference during test validation

Date: Fri 2026-12-11, about 18:12 IST (during Phase 9.2B targeted validation). Status: contained; acknowledged by the owner as an already-incurred overrun, **not retroactively authorized**.

## 1. What happened
A single pytest process contained both `tests/unit/test_phase9_2_protocol.py` and `tests/unit/test_phase9_3_eval.py`. Phase 9.2 and Phase 9.3 each have an experiment directory with a top-level module named `protocol`. The Phase 9.3 module was already in `sys.modules` when the Phase 9.2 tamper test called the frozen `e2.paid()`, which executes `import protocol` at call time. It therefore verified the wrong protocol, found it valid, passed its other pre-flight checks (E1 gate file present, configured model matching) and ran the full Phase 9.2 E2 plan against the live provider.

## 2. Root cause
- A **test-isolation failure across two separately authorized execution paths**: an ambiguous module name plus a paid entry point reachable from an ordinary test, in a process that still held provider credentials (read from the repository `.env`).
- The test relied on a refusal *inside* the code under test (the protocol check) instead of an external guarantee that no provider could be reached.
- **Not a production runtime budget failure.** The guarded transport/budget controller inside the run worked as designed and stayed within the constants of that experiment. The product runtime was not involved.

## 3. Unauthorized usage (from the preserved ledger)
| Item | Value |
|---|---:|
| Logical generation requests | 16 |
| HTTP attempts (16 generation + 1 metadata, 0 retries) | 17 |
| Input tokens (provider-reported) | 28,193 |
| Output tokens (provider-reported) | 3,412 |
| Reported credits | **1,263** |
| Embedding / rerank requests | 0 / 0 |
| Duration | about 25 s |
Reported credits are provider-reported usage, not verified financial charges.

## 4. Budget overrun
Phase 9.2B authorized 24 requests, 36 HTTP attempts and 2,500 credits; the authorized run used 18 / 19 / 1,346. Counting the incident, the session reached 34 requests (limit 24), 36 HTTP attempts (limit 36, not exceeded), about 2,609 credits (limit 2,500; about 109 over) and 21,760 requested output tokens (limit 15,360). The incident run was not authorized under any phase, so it is reported separately and never counted as an experiment.

## 5. Evidence overwrite and restoration
The run overwrote one historical evidence file, `evidence/finalist/phase9_2/budget/report/budget_ledger.json`. It was rebuilt from `e2_raw.json` (the same `{summary, ledger}` JSON the controller writes) and restored byte-for-byte: its SHA-256 equals the digest recorded in the Phase 9.2 manifest (re-verified in Phase 9.5), and the Phase 9.1/9.2/9.2B/9.3 manifests all verify. The overwritten (accidental) ledger is preserved at `evidence/finalist/phase9_2b/incident/accidental_phase9_2_rerun_budget_ledger.json`. The run's own outputs went to a pytest temporary directory, were never analysed and are in no published file.

## 6. Research-result exclusion
Excluded from every metric, conclusion and comparison: all outputs of the accidental run. Verification: the Phase 9.2B raw results were written at 18:10 and the analysis regenerated at 18:12:07 (deterministic, digest-checked), before the incident; the published finalist data are built only from allowlisted files whose digests are pinned (`dashboard/public/data/finalist.json`, built by `scripts/build_finalist_evidence.py`), none of which reads the incident run's output. The incident appears only in the clearly separate "unauthorized incident" resource line.

## 7. Remediation already applied (Phase 9.2B)
`test_phase9_2_protocol.py` and `test_phase9_3_eval.py` now load their experiment's `protocol` module by file path under unique module names; the tamper test replaces `LLMClient` and `Settings` with functions that raise. Neither test file is bound by any manifest (checked; their digests appear in no manifest), so editing them changed no frozen artifact. The Phase 9.2B test file uses a uniquely named module (`protocol_c`).

## 8. Remaining frozen-code hazard (documented, not fixed)
Frozen `experiments/finalist_oracle_eval/e2.py` (and `e2r.py`) and `experiments/finalist_retrieval_eval/harness.py` import a module named `protocol` **at call time**. They are bound by their protocol manifests and must not be edited. The hazard is therefore contained by the environment, not by code changes (next section).

## 9. Validation environment requirements (enforced from Phase 9.5 on)
All validation runs through `scripts/validate_isolated.py` (macOS Seatbelt via `sandbox-exec`, enforced by the OS for the process and all descendants):
- environment rebuilt from an allowlist: no provider credential or inherited variable; fresh HOME and TMPDIR;
- all network denied except loopback; any other connect fails with EPERM (a first draft of the profile let outbound connects through; the self-test caught this and the profile was fixed before any use);
- `.env` files and user credential directories unreadable (so repository credentials cannot be loaded);
- every repository path write-protected except build output directories and `evidence/finalist/phase9_5/validation_outputs` (historical evidence, results, source, experiments cannot be overwritten);
- historical grading, live-smoke and legacy paid runner scripts unreadable;
- provider calls in tests must use deterministic doubles; any unexpected external request fails closed.
Verification (`evidence/finalist/phase9_5/isolation_verification.json`): a simulated provider request (`SIEClient` to the non-resolvable host `sie.invalid` with a dummy key) and a connect to reserved TEST-NET-3 were blocked; loopback worked; writes into historical evidence/results/source were denied; credentials were absent; no real provider was contacted. Frozen entry points such as `e2.paid()` remain *importable* where tests need them, but with no credentials and no network they cannot reach a provider.

## 10. Lessons for agent budget enforcement
1. Enforce budgets and network reach **outside** the code being tested; a refusal inside an experiment script is not a guard.
2. Never run validation in a process that holds credentials; remove them and deny network at the OS level.
3. Give every paid entry point a unique, import-safe identity and an explicit authorization token that is not inferable from a passing pre-flight check.
4. Separate the "authorized experiment" ledger from any accidental usage, and report both (done: `incident/` plus finalist data).
5. Treat protected evidence as write-protected during validation, and verify digests after every validation run.
6. Run self-tests of the guard itself before relying on it.
