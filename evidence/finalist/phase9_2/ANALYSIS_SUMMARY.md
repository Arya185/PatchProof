# Phase 9.2 analysis summary

Six levels are kept apart; only the first four carry measurements here.

| Level | Evidence | Status |
|---|---|---|
| 1. Static grammar compatibility | Phase 9.1 census, SymPy 24562 snapshot: 856 non-test modules; 28,994 complete docstring examples; 3,972 eligible single-call; 621 grammar-compatible arguments; 390 parser-compatible; 0 legacy prose-pattern matches | static measurement only (the superseded 823/43 and 19.1x figures are not used) |
| 2. Implemented oracle capability | `ecv-next-expressibility-0.4` (frozen): doc_example rule, strict type-exact comparison, baseline classification | implemented, unchanged in 9.2 |
| 3. Deterministic controlled verification | E1: S1-S7 mandatory scenarios all matched predeclared expectations (gate PASS); 23/23 invalid-input controls fail closed; 4/4 integrity tamper variants detected; S8 constructed mutants: public tests 2/6, public + documentation regression tests 5/6 (+3), 1 survivor, 2 declared exclusions; result digest identical across two runs | passed; development fixtures, not real-world coverage |
| 4. Model specification-generation behavior | E2 (16 requests): 0 usable oracles in all 8 fixture-conditions; 12/12 specs rejected at the module stage because the fixtures never told the generator the module path (fixture defect, found after observing outcomes). E2-R (2 requests, post-hoc amendment): P1 produced a correct doc_example spec except for a 1-character span error, rejected fail-closed; P0 used the wrong rule, rejected at rule stage | **inconclusive-to-negative**: no model-level improvement demonstrated; no model-level regression demonstrated either |
| 5. Exploratory historical-input outcomes | E3 not executed (predeclared: output-token arithmetic; exact Phase 8 generation inputs were not persisted) | none |
| 6. Real-world effectiveness | none | **unestablished** |

What the evidence supports: the new verifier path is sound under adversarial and malformed inputs on benign fixtures, adds expressibility the legacy grammar lacks, only ever contributes regression coverage, and never certifies a repair alone (S5: ABSTAIN). What it does not support: any claim that the prompt/feedback changes improve live-model oracle generation, reduce the Phase 8 rule-stage bottleneck, or help on real repositories.
