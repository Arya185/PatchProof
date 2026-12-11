# Phase 9.2 limitations and deviations

1. E1/E2 fixtures are small, synthetic development fixtures, not a benchmark of real software repair; n=4 fixtures (+1 amended), one temperature-0 response per request; no statistics, no generalization.
2. **E2 fixture defect (deviation):** no fixture named the approved module, so every spec died at the module stage (12/12). Discovered after observing outcomes; the fixtures stayed frozen and E2 results are reported as obtained. The 0.4 implementation was not touched.
3. **E2-R amendment (post-hoc, deviation):** frozen before its requests, but motivated by observed E2 outcomes. One fixture, initial request only (no correction round) because the remaining requested-output budget under the conservative reading (sum of max_tokens: 10,240 of 12,000 already requested) allowed two requests. A corrected full re-run, including G1 and correction rounds, was not run.
4. The correction-round recovery question is unanswered in the one informative case (P1's span error).
5. The controllers do not consume the model's `unsupported_constraints` field (both 0.3 and 0.4); "correct unsupported reporting" was scored from the raw reply by the harness, not from controller state.
6. The generator never sees `applicable_symbols`; G3 therefore tests fail-closed validator behavior, not generator behavior.
7. Evidence spans equal the whole evidence text in the E2 fixtures (span arithmetic was meant to be easy). A one-character span error still occurred.
8. P0 vs P1 differ in prompt, feedback and validator at once; attribution could not be separated because every spec failed before the stages where the versions differ.
9. E3 (historical-input) not run. S8 mutants are hand-constructed and the public tests deliberately minimal; the 5/6 vs 2/6 numbers describe those constructed fixtures only.
10. Credits are provider-reported usage only (soft target); the transport budget is an operational limit, not a spending cap. Metadata calls carry no credit record.
11. Dry runs of the E1 harness and of the E2 harness (scripted empty replies, no network) preceded the protocol freeze for harness debugging; disclosed in the protocol.
12. No full-suite validation; only targeted tests and manifest verification.
