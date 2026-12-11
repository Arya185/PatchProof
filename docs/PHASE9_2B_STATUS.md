# Phase 9.2B status: corrected controlled oracle-generation evaluation

Fri 2026-12-11 IST. Branch `phase9/finalist` @ 215a82c, tags preserved, nothing committed/pushed/deployed, servers not restarted. Evidence: `evidence/finalist/phase9_2b/` (manifest `MANIFEST.json`; parents: Phase 9.1, 9.2, 9.3 manifests, unchanged). Protocol: `experiments/finalist_oracle_eval_corrected/protocol_manifest.json` (digest `1b4af521…`), frozen after a 58/58 offline readiness gate and before the single paid run.

## INCIDENT (read first)
A test run I executed (one pytest process containing both the Phase 9.2 and Phase 9.3 tests) caused an **unauthorized real Phase 9.2 E2 paid run**: 16 generation requests, 17 HTTP attempts, about 1,263 reported credits. Cause: two experiment directories each define a module named `protocol`; frozen `e2.paid()` imports it at call time. It overwrote the Phase 9.2 file `budget/report/budget_ledger.json`, which I restored byte-for-byte (hash equals the Phase 9.2 manifest). Its output was not used. Counted against Phase 9.2B the session total is 34 requests / ~2,609 credits against limits of 24 / 2,500. Full account and the preserved ledger: `evidence/finalist/phase9_2b/incident/`. Tests were fixed (load by path, no-network guard); the combined suite re-ran with 0 paid calls. **The overrun needs the owner's decision.**

## Result (the authorized run itself; single run, 18 of 24 requests)
- **Positive fixtures:** Group A (shared grammar): both conditions produced the identical usable oracle on both fixtures (A1 defect-covering, A2 regression), one request each. Group B (doctest): 0.4 produced a usable regression oracle on 2/2; 0.3 produced none (0/2) and did not report the evidence unsupported.
- **Negative controls:** 4/4 fixture-conditions ended with no usable oracle; 0/12 incorrect acceptances.
- **Corrected contract:** 0 module/callable-stage failures in 11 specifications (E2: 12/12 failed there); 11/11 spans exact (offsets were supplied).
- **No evidence that grammar-aware guidance improves generation on the shared grammar; correction feedback recovered no invalid positive specification.** Group B confounds grammar and guidance. Not comparable to E2 as a verifier effect. No significance, no generalization, no repair claim.

## Resources (9.2B run only; authorized in brackets)
Logical generation requests 18 [24]; HTTP attempts 19 incl. 1 metadata, 0 retries [36]; input tokens 30,595 actual [80,000 reserved]; output tokens 3,485 actual, 11,520 requested at 640 each [15,360]; credits 1,346 [2,500]; embedding/rerank 0 [0]; paid wall time 32.6 s [45 min]; blocked 0; generation calls missing usage 0.

## Targeted validation (commands and true exit codes in `evidence/finalist/phase9_2b/commands_and_exit_codes.log`; the first combined run is kept there with exit 1, the incident run)
- `ruff check` (corrected experiment, Phase 9.2/9.3/9.2B test files): passed
- `python -m pytest tests/unit/test_phase9_2b.py -p no:cacheprovider -q`: 11 passed (run after the manifest was written; exit 0)
- combined run after the fix (Phase 9.2 protocol, 9.3 metrics+eval, ecv_next4 x3, 9.2B tests minus the manifest test): 152 passed, ledger hash unchanged
- frozen predecessor tests (`test_ecv_next.py`, `_2`, `_3`, `test_prospective_diagnostics.py`): 70 passed
- protocols 0.2/0.3/0.4, Phase 9.2 protocol and amendment, Phase 9.3 protocol, `verify-manifest`, Phase 9.2B protocol: OK; 33 protected hashes, original `evidence/MANIFEST.json`, Phase 9.1/9.2/9.3 manifests: unchanged
- Not run: full research-tree suite.

## Deviations
1. Pre-freeze readiness-check correction (first gate run 52/58; the identity check compared whole user messages; check fixed, no fixture changed; then 58/58 twice).
2. The incident above.
3. Earlier-phase test files (`test_phase9_2_protocol.py`, `test_phase9_3_eval.py`) edited to remove the module-name hazard; no frozen implementation or evidence changed.
