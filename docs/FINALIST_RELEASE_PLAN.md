# Finalist release plan (superseded for staging by `evidence/finalist/phase9_6a/release_allowlist.json`; preparation only: nothing is staged, committed, pushed, merged or deployed in Phase 9.5)

The release decision belongs to **Phase 9.6**. This file is the file-level publication allowlist and the exclusion list, prepared so Phase 9.6 can decide quickly. State when written: branch `phase9/finalist` at `215a82c` (= `main`, 0 commits ahead), working tree with new untracked files and 3 modified tracked files, tags `inferathon-submission-original` (5b27fbe) and `inferathon-qualifying-release` (215a82c) untouched.

## Proposed publication allowlist (file level)
`A` = new file, `M` = modified tracked file. Directory entries marked "(all files)" are small digest-listed evidence directories; `validation_outputs/` excludes the first-attempt diagnostic log (see exclusions).

### 1. New verifier implementation (ecv-next-expressibility-0.4)  (14 entries)
```
A src/patchproof/ecv_next4/__init__.py
A src/patchproof/ecv_next4/analyze4.py
A src/patchproof/ecv_next4/census.py
A src/patchproof/ecv_next4/controller4.py
A src/patchproof/ecv_next4/docexample.py
A src/patchproof/ecv_next4/execute4.py
A src/patchproof/ecv_next4/feedback4.py
A src/patchproof/ecv_next4/grounding4.py
A src/patchproof/ecv_next4/prompt4.py
A src/patchproof/ecv_next4/protocol4.py
A src/patchproof/ecv_next4/protocol_manifest_0_4.json
A src/patchproof/ecv_next4/protocol_manifest_0_4.sha256
A src/patchproof/ecv_next4/registry4.py
A src/patchproof/ecv_next4/typed_runner4.py
```

### 2. New experiment harnesses and frozen protocols  (28 entries)
```
A experiments/finalist_oracle_eval/common.py
A experiments/finalist_oracle_eval/e1.py
A experiments/finalist_oracle_eval/e1_fixtures.py
A experiments/finalist_oracle_eval/e2.py
A experiments/finalist_oracle_eval/e2_fixtures.py
A experiments/finalist_oracle_eval/e2r.py
A experiments/finalist_oracle_eval/e2r_fixtures.py
A experiments/finalist_oracle_eval/protocol.py
A experiments/finalist_oracle_eval/protocol_amendment_1.json
A experiments/finalist_oracle_eval/protocol_amendment_1.sha256
A experiments/finalist_oracle_eval/protocol_manifest.json
A experiments/finalist_oracle_eval/protocol_manifest.sha256
A experiments/finalist_oracle_eval_corrected/ctl_common.py
A experiments/finalist_oracle_eval_corrected/fixtures_c.py
A experiments/finalist_oracle_eval_corrected/protocol_c.py
A experiments/finalist_oracle_eval_corrected/protocol_manifest.json
A experiments/finalist_oracle_eval_corrected/protocol_manifest.sha256
A experiments/finalist_oracle_eval_corrected/readiness.py
A experiments/finalist_oracle_eval_corrected/run_c.py
A experiments/finalist_retrieval_eval/analyze.py
A experiments/finalist_retrieval_eval/build_artifacts.py
A experiments/finalist_retrieval_eval/corpus.py
A experiments/finalist_retrieval_eval/harness.py
A experiments/finalist_retrieval_eval/metrics.py
A experiments/finalist_retrieval_eval/protocol.py
A experiments/finalist_retrieval_eval/protocol_manifest.json
A experiments/finalist_retrieval_eval/protocol_manifest.sha256
A experiments/finalist_retrieval_eval/queries.py
```

### 3. Curated evidence (digest-pinned)  (64 entries)
```
A evidence/finalist/IMPLEMENTATION_SUMMARY.md
A evidence/finalist/LIMITATIONS.md
A evidence/finalist/MANIFEST.json
A evidence/finalist/MANIFEST.sha256
A evidence/finalist/ORACLE_GRAMMAR_AND_CAPABILITIES.md
A evidence/finalist/census_results.json
A evidence/finalist/census_summary.md
A evidence/finalist/phase9_2/ANALYSIS_SUMMARY.md
A evidence/finalist/phase9_2/LIMITATIONS.md
A evidence/finalist/phase9_2/MANIFEST.json
A evidence/finalist/phase9_2/MANIFEST.sha256
A evidence/finalist/phase9_2/budget/ (all files)
A evidence/finalist/phase9_2/budget_amendment_1/ (all files)
A evidence/finalist/phase9_2/e1_results.json
A evidence/finalist/phase9_2/e1_summary.md
A evidence/finalist/phase9_2/e2_analysis.json
A evidence/finalist/phase9_2/e2_raw.json
A evidence/finalist/phase9_2/e2_summary.md
A evidence/finalist/phase9_2/e2r_analysis.json
A evidence/finalist/phase9_2/e2r_raw.json
A evidence/finalist/phase9_2/protocol_amendment_1.json
A evidence/finalist/phase9_2/protocol_amendment_1.sha256
A evidence/finalist/phase9_2/protocol_manifest.json
A evidence/finalist/phase9_2/protocol_manifest.sha256
A evidence/finalist/phase9_2/resource_accounting.json
A evidence/finalist/phase9_2b/LIMITATIONS.md
A evidence/finalist/phase9_2b/MANIFEST.json
A evidence/finalist/phase9_2b/MANIFEST.sha256
A evidence/finalist/phase9_2b/analysis_summary.md
A evidence/finalist/phase9_2b/budget/ (all files)
A evidence/finalist/phase9_2b/fixture_manifest.json
A evidence/finalist/phase9_2b/input_contract_specification.md
A evidence/finalist/phase9_2b/model_results_analysis.json
A evidence/finalist/phase9_2b/model_results_raw.json
A evidence/finalist/phase9_2b/protocol_manifest.json
A evidence/finalist/phase9_2b/protocol_manifest.sha256
A evidence/finalist/phase9_2b/readiness_gate.json
A evidence/finalist/phase9_3/LIMITATIONS.md
A evidence/finalist/phase9_3/MANIFEST.json
A evidence/finalist/phase9_3/MANIFEST.sha256
A evidence/finalist/phase9_3/REPRODUCIBILITY.md
A evidence/finalist/phase9_3/analysis.json
A evidence/finalist/phase9_3/analysis_summary.md
A evidence/finalist/phase9_3/budget_main/ (all files)
A evidence/finalist/phase9_3/budget_pilot/ (all files)
A evidence/finalist/phase9_3/corpus_chunks.json
A evidence/finalist/phase9_3/corpus_manifest.json
A evidence/finalist/phase9_3/main_plan.json
A evidence/finalist/phase9_3/main_plan.sha256
A evidence/finalist/phase9_3/main_results.json
A evidence/finalist/phase9_3/pilot_go_decision.json
A evidence/finalist/phase9_3/pilot_results.json
A evidence/finalist/phase9_3/protocol_manifest.json
A evidence/finalist/phase9_3/protocol_manifest.sha256
A evidence/finalist/phase9_3/protocol_manifest_original.json
A evidence/finalist/phase9_3/protocol_manifest_original.sha256
A evidence/finalist/phase9_3/queries.json
A evidence/finalist/phase9_3/relevance_labels.json
A evidence/finalist/phase9_5/isolation_verification.json
A evidence/finalist/phase9_5/preservation_baseline_before_phase9.json
A evidence/finalist/phase9_5/screenshots/ (all files)
A evidence/finalist/phase9_5/validation_outputs/ (all files)
A evidence/finalist/version_manifest_0_4.json
A evidence/finalist/version_manifest_0_4.sha256
```

### 4. Incident documentation  (2 entries)
```
A docs/PHASE9_INCIDENT_REPORT.md
A evidence/finalist/phase9_2b/incident/ (all files)
```

### 5. Dashboard implementation (modified + new)  (13 entries)
```
A dashboard/public/data/finalist.json
A dashboard/public/data/finalist_manifest.json
A dashboard/src/Present.tsx
A dashboard/src/research/Finalist.tsx
A dashboard/src/research/FinalistParts.tsx
A dashboard/src/research/Replay.tsx
A dashboard/src/research/finalistData.test.ts
A dashboard/src/research/finalistLogic.test.ts
A dashboard/src/research/finalistLogic.ts
A dashboard/src/research/useFinalist.ts
M dashboard/src/App.tsx
M dashboard/src/DemoPages.tsx
M dashboard/src/research/ResearchLab.tsx
```

### 6. Tests  (8 entries)
```
A tests/unit/test_ecv_next4.py
A tests/unit/test_ecv_next4_census.py
A tests/unit/test_ecv_next4_doc.py
A tests/unit/test_finalist_evidence.py
A tests/unit/test_phase9_2_protocol.py
A tests/unit/test_phase9_2b.py
A tests/unit/test_phase9_3_eval.py
A tests/unit/test_phase9_3_metrics.py
```

### 7. Presentation and planning documents  (4 entries)
```
A docs/FINALIST_DEMO_RUNBOOK.md
A docs/FINALIST_MENTOR_QA.md
A docs/FINALIST_PITCH_7MIN.md
A docs/FINALIST_RELEASE_PLAN.md
```

### 8. Tooling scripts (validation, builders)  (6 entries)
```
A scripts/browser_validate_static.sh
A scripts/build_finalist_evidence.py
A scripts/census_oracle_expressibility.py
A scripts/make_offline_static.py
A scripts/validate_isolated.py
A scripts/verify_preservation.py
```

### 9. Phase 9 status and audit documents  (6 entries)
```
A docs/PHASE9_0_FINALIST_AUDIT.md
A docs/PHASE9_1_STATUS.md
A docs/PHASE9_2B_STATUS.md
A docs/PHASE9_2_STATUS.md
A docs/PHASE9_3_STATUS.md
A docs/PHASE9_5_STATUS.md
```

## Private or excluded artifacts (do NOT publish)
- `.env` (provider credentials), `.venv/`, `dashboard/node_modules/`.
- `product_data/` (local job artifacts, including private paths and caches), `cache/`, `workspaces/`, `trusted/`, `runs/`, `results/` raw trees, `prospective/` (evaluator material), `index/`, `audit/`, `logs/`: unchanged by Phase 9; the curated replay in `finalist.json` is the only public derivative.
- `evidence/finalist/phase9_5/validation_outputs/first_attempt_log_isolation_blocked_dotenv_read.txt` (diagnostic log of a fail-closed validation attempt; sanitized of host paths, but not needed publicly).
- Build outputs `dashboard/dist`, `dashboard/dist-static`, `dashboard/dist-offline` (regenerate; Phase 9.6 decides whether to deploy a new static build).
- Session scratch files (outside the repository), pytest temporary directories, the unauthorized run's outputs (never saved to evidence).
- Raw model responses in `evidence/finalist/phase9_2*/**/*_raw.json` are synthetic-fixture outputs; publish only if Phase 9.6 wants full transparency, otherwise keep the analysis files.

## Items for the Phase 9.6 decision
1. Commit structure (suggested: verifier + tests; experiments + evidence; dashboard + curated data; documents) and whether to commit the modified `App.tsx`, `DemoPages.tsx`, `ResearchLab.tsx` with the new components.
2. Whether to merge `phase9/finalist` into `main` or keep it as a branch; whether to tag a finalist release (do not move the two existing tags).
3. Whether to redeploy the public Vercel demo with `finalist.json` (requires a new demo build; the existing deployment has no Phase 9 evidence).
4. Whether to include the isolation tool and preservation verifier in the public repository (recommended: yes, they document the incident remediation).
5. Re-run the credential-free validation (`scripts/validate_isolated.py`, `scripts/verify_preservation.py`) immediately before any staging.
6. Public wording check against `docs/FINALIST_MENTOR_QA.md` and the Finalist Evidence limitations; keep the incident disclosed and separate from results.
