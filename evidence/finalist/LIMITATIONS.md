# Limitations (Phase 9.1)

1. **Static grammar compatibility ≠ implemented capability ≠ controlled validation ≠ real-world effectiveness.** The census shows only how many documentation examples fit the grammar. The tests show the implementation behaves as designed on newly built benign fixtures. Neither shows improved verified oracle coverage, accepted repairs, or SymPy performance.
2. On the SymPy 24562 snapshot only 390 of 28,994 docstring examples (1.35%) are accepted by the static parser, and most SymPy doctests are symbolic. Do not expect ACCEPT decisions on SymPy from this rule.
3. The rule yields **regression** coverage. A documented example the baseline fails is quarantined, not a defect reproducer; so defect-constraint coverage is unchanged by this phase.
4. Documentation can be stale or wrong; the controller only checks consistency with the baseline, and a passing example does not prove the candidate is correct.
5. Prompt/feedback quality was verified for consistency (generated from the registry, mechanically checked), not for its effect on a real model: no model was called. Effect on rule-stage rejection rates is untested (a Phase 9.2 question).
6. The design is informed by Phase 8 diagnostics on the graded cases, so any evaluation on them is exploratory.
7. Python 3.9 sandbox runner; strict comparison covers scalars and lists only.
8. Full-suite regression was not run (frozen grading tests are hazardous); only targeted tests and manifest verification were run.
9. Nothing was committed, pushed, deployed or restarted; no inference, no SIE requests.
