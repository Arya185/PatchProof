# Phase 9.2 status: controlled oracle expressibility and specification-generation evaluation

Fri 2026-12-11 IST. Branch `phase9/finalist` @ 215a82c (tags preserved). Nothing committed/pushed/deployed. Verifier under test: `ecv-next-expressibility-0.4`, frozen (unchanged). Evidence: `evidence/finalist/phase9_2/` (manifest `MANIFEST.json`, parent = Phase 9.1 manifest, unchanged). Protocol: `experiments/finalist_oracle_eval/protocol_manifest.json` (digest adb69ed2...), amendment 1 digest 8d982783...

## Results in one paragraph
E1 (no inference) passed its gate: S1-S7 matched predeclared expectations, 23/23 invalid-input controls fail closed, post-freeze tampering is detected, results are identical across two runs; S8 on constructed mutants: public tests killed 2/6, public + documentation-example regression tests 5/6. E2 (16 live requests) produced **no usable oracle in any condition**; every specification failed at the module stage because the fixtures never named the module (fixture defect, not a verifier defect), so E2 is uninformative about the rule stage. Post-hoc amendment E2-R (2 requests): the 0.4 prompt led the model to the right rule and fields but a one-character span error was rejected fail-closed; the 0.3 prompt chose the wrong rule. Inconclusive. E3 not run. **No model-level improvement is demonstrated. Real-world effectiveness is unestablished.**

## Deviations
1. E2 fixture defect discovered after observing outcomes (module identity not provided). Results reported as obtained.
2. Post-hoc amendment 1 (E2-R): frozen before its requests; one fixture, initial request only, because the conservative remaining requested-output budget allowed two requests.
3. Dry harness runs before the freeze (E1 once; E2 with scripted empty replies), disclosed in the protocol.
4. E3 skipped (predeclared in the protocol).

## Resources (E2 + E2-R; authorized in brackets)
Logical generation requests 18 [24]; HTTP attempts 20 (18 generation + 2 metadata, 0 retries) [36]; input tokens 31,330 actual [60,000 reserved]; output tokens 3,904 actual, 11,520 requested (sum of max_tokens) [12,000]; reported credits 1,417 [2,500]; paid wall time 28.5 s [45 min]; blocked requests 0; generation calls missing usage 0.

## Exact commands and exit status
Full list with true exit codes: `evidence/finalist/phase9_2/commands_and_exit_codes.log`. Summary (all exit 0):
- `python experiments/finalist_oracle_eval/protocol.py --freeze` (before E1) and `protocol.py` (verify, before/after E1)
- `python experiments/finalist_oracle_eval/e1.py evidence/finalist/phase9_2/e1_results.json` (twice; identical digests)
- `python experiments/finalist_oracle_eval/e2.py --paid evidence/finalist/phase9_2/e2_raw.json` (background; log shown in the commands file) then `e2.py --analyze`
- `python experiments/finalist_oracle_eval/e2r.py --freeze`, `--verify`, `--paid e2r_raw.json`, `--analyze`
- `ruff check` (ecv_next4, four test files, experiments, census script): passed
- `python -m pytest tests/unit/test_phase9_2_protocol.py tests/unit/test_ecv_next4.py tests/unit/test_ecv_next4_doc.py tests/unit/test_ecv_next4_census.py -p no:cacheprovider -q`: 129 passed
- `python -m pytest tests/unit/test_ecv_next.py tests/unit/test_ecv_next2.py tests/unit/test_ecv_next3.py tests/unit/test_prospective_diagnostics.py -p no:cacheprovider -q`: 70 passed
- protocol 0.2/0.3/0.4 verify, experiment protocol verify, amendment verify, `scripts/run_prospective_case_v2.py verify-manifest`, all nine `protocol_manifest_*` digests, 33 protected-artifact hashes, original `evidence/MANIFEST.json` and Phase 9.1 manifest: unchanged / OK
- Not run: full research-tree suite, grading, Phase 9.3, any SIE embedding/rerank request.

## Recommended next step
Phase 9.3 (retrieval comparison, separate budget) is independent of these results. Separately, a corrected E2 (module identity in the fixtures, correction rounds, a second legacy-compatible fixture) would need its own authorization and about 16 requests.
