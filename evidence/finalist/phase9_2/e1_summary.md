# E1: deterministic capability validation (no inference)

Scripted specifications (not model output); real restricted Docker sandbox; fixed controlled candidates; newly constructed benign development fixtures (not a benchmark of real repair). Expected behaviors were declared before execution (`experiments/finalist_oracle_eval/e1_fixtures.py::EXPECTED`, frozen in the protocol manifest).

**Gate (mandatory S1-S7): PASS**. Result digest (excluding runtime) `e901f0e9725aeccae0ae811aaafab6523902e1c25209cb73e2eff39396998546`; second full run identical: True.

| ID | Scenario | Expected = actual | Legacy 0.3 result | New 0.4 result | Runtime s | Artifact digest |
|---|---|---|---|---|---:|---|
| S1 | valid documentation regression (baseline passes; correct candidate passes) | PASS | prepare ABSTAIN; verdict NOT_RUN | prepare FROZEN; verdict ABSTAIN ['MUTATION_EVIDENCE_MISSING'] | 2.24 | `2e1ed5caf585` |
| S2 | candidate regression (baseline passes; defective candidate violates the documented example; public tests do not catch it) | PASS | prepare ABSTAIN; verdict NOT_RUN | prepare FROZEN; verdict REJECT ['INVARIANT_VIOLATED'] | 0.68 | `2e1ed5caf585` |
| S3 | doctest-form documentation examples unsupported by the legacy six-rule grammar but supported by the new rule | PASS | prepare ABSTAIN (0/8 usable; ['RULE_NOT_SUPPORTED_BY_EVIDENCE']) | prepare FROZEN (8/8 usable regression oracles) | 6.21 | `f16dc2940087` |
| S4 | stale/contradictory documentation example quarantined as potential_defect_unconfirmed; never a defect oracle | PASS | n/a (doctest form unsupported) | both variants: QUARANTINED potential_defect_unconfirmed; ABSTAIN, no frozen suite, NOT_RUN | 2.61 | `65059d929e08` |
| S5 | valid documentation regression coverage but a required defect constraint stays uncovered -> ABSTAIN; the new rule never certifies a repair alone | PASS | n/a | prepare FROZEN_INCOMPLETE_COVERAGE; verdict ABSTAIN ['REQUIRED_CONSTRAINT_UNVERIFIED'] | 1.51 | `99339901111e` |
| S6 | invalid evidence / applicability / unsupported constructs fail closed | PASS | legacy-form rule rejects every case | 23/23 negative controls fail closed; controller-level NOT_RUN | 0.03 | `e5b9d5ed26e9` |
| S7 | frozen-suite integrity: post-freeze alteration detected; acceptance prevented | PASS | n/a | manifest_expected_value_altered: ABSTAIN ['INTEGRITY_FAILURE']; snapshot_file_added: ABSTAIN ['INTEGRITY_FAILURE']; runner_hash_altered: ABSTAIN ['INTEGRITY_FAILURE']; candidate_patch_hash_mismatch: ABSTAIN ['CANDIDATE_HASH_MISMATCH'] | 4.57 | `979804522cd8` |
| S8 | mutation-informed adequacy on constructed benign mutants: public tests vs public + validated documentation-example regression tests (same eligible denominator) | PASS | public tests only | public 2/6, combined 5/6, extra 3, survivors ['M6_chunk_zero_step'], excluded {'M7_equivalent_slice': 'equivalent', 'M8_syntax_error': 'invalid'} | 9.36 | `57b917e6b398` |
