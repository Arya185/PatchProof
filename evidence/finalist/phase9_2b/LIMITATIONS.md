# Phase 9.2B limitations and deviations

1. **Six constructed fixtures, one run, temperature 0, one model.** No significance, no generalization, not a benchmark, not real repositories, not Phase 8.
2. **The input contract changes the task.** Module path, approved symbol, applicability, evidence length and exact evidence offsets were given as facts. Success here shows the models can build valid specifications *when given the facts*; it does not show they can discover module identity or compute spans. The E2-R off-by-one span did not recur, but span computation was not tested.
3. **Not comparable to E2/E2-R as a verifier effect.** The change from 0/12 module-valid (E2) to 11/11 (9.2B) is caused by the corrected input contract, not by the new verifier.
4. **Group B confounds grammar and guidance.** P0 cannot retain a doctest oracle under 0.3 regardless of the model; P1 retained them. The choice of `doc_example` by the P1 model also reflects the 0.4 prompt's rule list.
5. **Group A shows parity, not improvement:** identical specifications and one request each under both conditions. There is no evidence here that grammar-aware guidance improves generation on the shared grammar.
6. **Correction feedback recovered no invalid positive specification** (P0 resubmitted the same rejected rule on B1/B2). Correction rounds only occurred for P0 on B and for both conditions on C (and the controller asks for one whenever a required constraint stays uncovered).
7. **Usable defect-covering oracle (A1)** is a bug-reproducing test on a constructed buggy baseline (`repeat_word` repeats n-1 times); it is not defect verification of any real repair. Group B gives regression coverage only.
8. **Unsupported-constraint reporting is scored from the raw reply by the harness;** the controllers (0.3 and 0.4) do not consume that field.
9. **Readiness-gate deviation (pre-freeze):** the first gate run failed 6/58 checks because the identity check compared whole user messages although the two prompt versions word their section headings differently; the check, not a fixture, was corrected before the freeze and the gate then passed 58/58 (and again on a repeat). No model response had been observed.
10. **Budget:** 18 of 24 requests, 1,346 of 2,500 credits; the six requests not used were not requested by the controllers. No post-hoc amendment; no paid re-run; no transfer of earlier allowances.
11. Offline analysis and the validators used for cross-checking are the frozen native ones; "module-valid" and "callable-valid" are derived from the native validator's module stage.
12. No full-suite validation was run.
