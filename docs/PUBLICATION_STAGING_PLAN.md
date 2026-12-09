# Publication staging plan (reviewed; NOT executed: no commit, no push)

Facts verified in Phase 8.6
- `PatchProof/` is its own Git repository (branch `feat/phase4.1-reliability`, 4 commits, **no remote configured**). Its history was scanned (all 4 commits, all paths): no `.env`, gold patches, results, trusted/evaluator data, product storage, key-like strings or host paths; the only unusual tracked file is the old dependency backup `requirements-before-swebench-fix.txt` (a plain pip requirements list).
- The parent directory `Inferathon/` is a **different** Git repository (branch `main`, remote `origin = https://github.com/Arya185/PatchProof.git`, one commit "first commit" containing only a README). Do not run Git commands for publication from the parent directory.
- `docs/PUBLICATION_ALLOWLIST.txt` lists 404 files; 300 of them are new or modified in the working tree. Every changed file in the working tree is allowlisted (0 changed files outside the allowlist). No allowlisted file is git-ignored, so `git add -f` is never needed. Private areas (`results/*` except `results/active_protocol.json`, `product_data/`, `trusted/`, `workspaces/`, `runs/`, `logs/`, `audit/`, `cache/`, `index/`, `.env*`, `gold.*.json`) are ignored and must stay unstaged.
- Scan of allowlisted text files: no credentials or host paths except clearly synthetic test fixtures (dummy `sk-test-…` strings planted to prove redaction, `/Users/x`) and prose mentions of "gold patch" in exclusion statements.

Proposed commands (run from `PatchProof/`, only after human review; never `git add .`, `git add -A` or `git add -f`):
```bash
cd PatchProof
git status --porcelain -uall | cut -c4- | grep -Fxf docs/PUBLICATION_ALLOWLIST.txt | xargs git add --
git diff --cached --name-only | grep -vFxf docs/PUBLICATION_ALLOWLIST.txt   # must print nothing
git diff --cached --name-only | wc -l                                       # expect 300
git diff --cached | grep -nE "sk-[A-Za-z0-9]{20,}|/Users/[a]ryapatel" | head      # must print nothing
git commit -m "PatchProof: submission snapshot"                              # human decision
```
Publishing the history: the existing GitHub repository `Arya185/PatchProof` contains an unrelated one-commit history (README only). Do not force-push and do not rewrite history. Safe options: (1) push this repository's branch to a **new empty** repository, or (2) add the remote, `git fetch origin`, and merge with `--allow-unrelated-histories` resolving the README, then push normally. The 4-commit history in this repository was found clean, so publishing it is acceptable.


## Phase 8.14 staging plan (reviewed; NOT executed: nothing staged, committed, pushed or deployed)

Branch `feat/prospective-evaluation` at `04baaf5` (= `origin/main`; remote `origin` is https://github.com/Arya185/PatchProof). Every changed or new file below is in `docs/PUBLICATION_ALLOWLIST.txt` (483 entries), none is git-ignored (`git check-ignore --stdin` over the allowlist prints nothing), and a `git add --dry-run` of the exact list (no `-f`) succeeded. Total about 1.7 MB. Files were reviewed individually: no host paths, credentials, evaluator-private records, held-out test names, official patches, raw results, snapshots, logs or the temporary grading driver; the only matches in the scan are synthetic redaction fixtures and lists of excluded field names. `results/*` (including `results/prospective/` and `results/prospective_grading/`), `trusted/`, `workspaces/`, `runs/`, `product_data/`, `audit/` and `.env*` stay ignored and unstaged. Group C is independent of the others and may be dropped if you prefer to publish evidence and documentation only (the frozen manifests then cannot be re-verified from the public tree).

Groups (`M` = modified tracked, `??` = new):

**A1 Curated evidence and public data** (10)
- `mod` dashboard/public/data/lab.json
- `mod` evidence/MANIFEST.json
- `mod` evidence/README.md
- `new` evidence/prospective/campaign_summary.json
- `new` evidence/prospective/exploratory_attempts.json
- `new` evidence/prospective/independent_grading.json
- `new` evidence/prospective/limitations.json
- `new` evidence/prospective/original_attempts.json
- `new` evidence/prospective/resource_usage.json
- `new` evidence/prospective/verifier_diagnostics_summary.json

**A2 Research Lab Prospective tab, tests, screenshots** (7)
- `new` dashboard/qa-screenshots-prospective/Prospective-1280x800.png
- `new` dashboard/qa-screenshots-prospective/Prospective-1440x900.png
- `new` dashboard/qa-screenshots-prospective/Prospective-390x844.png
- `mod` dashboard/src/research/FinalEvidence.tsx
- `new` dashboard/src/research/Prospective.tsx
- `mod` dashboard/src/research/ResearchLab.tsx
- `new` dashboard/src/research/prospective.test.ts

**A3 Submission and research documentation** (10, plus this plan file)
- `mod` DEMO_SCRIPT.md
- `mod` README.md
- `mod` SUBMISSION.md
- `mod` docs/COMPETITION_COMPLIANCE.md
- `mod` docs/FINAL_BENCHMARK_REPORT.md
- `mod` docs/FINAL_SUBMISSION_CHECKLIST.md
- `new` docs/PHASE8_14_STATUS.md
- `new` docs/PROSPECTIVE_EVALUATION_REPORT.md
- `mod` docs/PUBLICATION_ALLOWLIST.txt
- `mod` docs/REPRODUCIBILITY.md

**A4 Evidence builder and its regression tests** (3)
- `mod` scripts/build_final_evidence.py
- `new` scripts/build_prospective_evidence.py
- `new` tests/unit/test_prospective_evidence.py

**B Demo no-backend guard (protocol-0.6 api.ts restored to its historical bytes)** (4)
- `mod` dashboard/src/demo.ts
- `new` dashboard/src/demoGuard.test.ts
- `mod` dashboard/src/main.tsx
- `mod` dashboard/src/product/api.ts

**C Frozen prospective protocol, implementation, tests and phase notes (separable)** (47)
- `new` docs/PHASE8_10_STATUS.md
- `new` docs/PHASE8_8_PROSPECTIVE_PLAN.md
- `new` docs/PHASE8_9_1_STATUS.md
- `new` docs/PHASE8_9_STATUS.md
- `new` prospective/cases/manifest.json
- `new` prospective/cases/sympy__sympy-15809/case.json
- `new` prospective/cases/sympy__sympy-16886/case.json
- `new` prospective/cases/sympy__sympy-24562/case.json
- `new` prospective/execution/baseline_public_tests.json
- `new` prospective/execution/environment_readiness_report.json
- `new` prospective/execution/environment_readiness_snapshots.json
- `new` prospective/execution/execution_manifest_0_9_2.json
- `new` prospective/execution/execution_manifest_0_9_2.sha256
- `new` prospective/execution/execution_manifest_0_9_3.json
- `new` prospective/execution/execution_manifest_0_9_3.sha256
- `new` prospective/execution/execution_manifest_0_9_4.json
- `new` prospective/execution/execution_manifest_0_9_4.sha256
- `new` prospective/execution/execution_readiness_manifest.json
- `new` prospective/execution/execution_readiness_manifest.sha256
- `new` prospective/execution/testrunner_validation.json
- `new` prospective/feasibility_report.json
- `new` prospective/protocol/prospective-eval-0.9.json
- `new` prospective/protocol/prospective-eval-0.9.sha256
- `new` prospective/registry/case_registry.json
- `new` scripts/baseline_public_tests_prospective.py
- `new` scripts/build_prospective_protocol.py
- `new` scripts/grade_prospective_campaign.py
- `new` scripts/prepare_prospective_cases.py
- `new` scripts/run_prospective_case.py
- `new` scripts/run_prospective_case_v2.py
- `new` scripts/validate_prospective_testrunner.py
- `new` src/patchproof/prospective_exec/__init__.py
- `new` src/patchproof/prospective_exec/agent.py
- `new` src/patchproof/prospective_exec/diagnostics.py
- `new` src/patchproof/prospective_exec/testrunner.py
- `new` tests/fixtures/prospective_native/coll.txt
- `new` tests/fixtures/prospective_native/empty.txt
- `new` tests/fixtures/prospective_native/missing.txt
- `new` tests/fixtures/prospective_native/mix.txt
- `new` tests/fixtures/prospective_native/multi.txt
- `new` tests/fixtures/prospective_native/sleep.txt
- `new` tests/integration/test_prospective_partsv2.py
- `new` tests/unit/test_prospective_diagnostics.py
- `new` tests/unit/test_prospective_exec.py
- `new` tests/unit/test_prospective_protocol.py
- `new` tests/unit/test_prospective_runner.py
- `new` tests/unit/test_prospective_testrunner.py

Exact staging commands (run by you, from the repository root, only after review; never `git add .`, `git add -A` or `git add -f`):
```bash
git status --porcelain -uall | cut -c4- | grep -Fxf docs/PUBLICATION_ALLOWLIST.txt | xargs git add --
git diff --cached --name-only | grep -vFxf docs/PUBLICATION_ALLOWLIST.txt   # must print nothing
git diff --cached --name-only | wc -l                                       # expect 82 (the 81 files listed plus this plan file)
git diff --cached | grep -nE "sk-[A-Za-z0-9]{20,}|/Users/[a]ryapatel" | head  # must print nothing
git commit                                                                   # human decision; message and attribution are yours
```
Safe publication note: `main` already equals `origin/main`; commit on the feature branch and open a pull request or fast-forward as you prefer; do not force-push or rewrite history. After publication, redeploy the recorded demo (Vercel, `dashboard/vercel.json`) so that the Prospective Evaluation tab appears at https://patch-proof-red.vercel.app/; until then that URL serves an earlier build.


## Phase 8.15 final staging plan (supersedes the counts above; NOT executed: nothing staged, committed, pushed, merged or deployed)

Branch `feat/prospective-evaluation` at `04baaf5` (= `origin/main`). **88 files** to stage (about 1.7 MB), all in `docs/PUBLICATION_ALLOWLIST.txt` (487 entries); none is git-ignored; a `git add --dry-run` of the exact list succeeds without `-f`. A disposable tree built from exactly the allowlist was validated (see `docs/PHASE8_15_STATUS.md`): 901 passed, 17 failed (frozen tests that need private snapshots or ledgers, unedited), 22 skipped; ruff clean; frontend and both builds pass. Group C (47 files) was reviewed file by file and is included in full; nothing was excluded. `SUBMISSION.md` was the owner's GitHub rewrite (identical to `origin/main`); Phase 8.16 reconciled it by adding the prospective results and correcting the validation table. Private areas (`results/*` including `results/prospective/` and `results/prospective_grading/`, `trusted/`, `workspaces/`, `runs/`, `product_data/`, `audit/`, `.env*`) stay ignored and unstaged; the temporary grading and freeze drivers live outside the repository and are not published.

Groups (`mod` = modified tracked, `new` = new):

**A1 Curated evidence, provenance exception record, public data** (11)
- `mod` dashboard/public/data/lab.json
- `mod` evidence/MANIFEST.json
- `mod` evidence/README.md
- `mod` evidence/prospective/campaign_summary.json
- `mod` evidence/prospective/exploratory_attempts.json
- `mod` evidence/prospective/independent_grading.json
- `mod` evidence/prospective/limitations.json
- `mod` evidence/prospective/original_attempts.json
- `mod` evidence/prospective/resource_usage.json
- `mod` evidence/prospective/verifier_diagnostics_summary.json
- `mod` evidence/provenance_exceptions.json

**A2 Research Lab Prospective tab, tests, screenshots** (7)
- `mod` dashboard/qa-screenshots-prospective/Prospective-1280x800.png
- `mod` dashboard/qa-screenshots-prospective/Prospective-1440x900.png
- `mod` dashboard/qa-screenshots-prospective/Prospective-390x844.png
- `mod` dashboard/src/research/FinalEvidence.tsx
- `mod` dashboard/src/research/Prospective.tsx
- `mod` dashboard/src/research/ResearchLab.tsx
- `mod` dashboard/src/research/prospective.test.ts

**A3 Submission and research documentation** (12)
- `mod` DEMO_SCRIPT.md
- `mod` README.md
- `mod` SUBMISSION.md
- `mod` docs/COMPETITION_COMPLIANCE.md
- `mod` docs/FINAL_BENCHMARK_REPORT.md
- `mod` docs/FINAL_SUBMISSION_CHECKLIST.md
- `mod` docs/PHASE8_14_STATUS.md
- `mod` docs/PHASE8_15_STATUS.md
- `mod` docs/PROSPECTIVE_EVALUATION_REPORT.md
- `mod` docs/PUBLICATION_ALLOWLIST.txt
- `mod` docs/PUBLICATION_STAGING_PLAN.md
- `mod` docs/REPRODUCIBILITY.md

**A4 Evidence builders and their regression tests** (5)
- `mod` scripts/build_final_evidence.py
- `mod` scripts/build_prospective_evidence.py
- `mod` scripts/build_provenance_exceptions.py
- `mod` tests/unit/test_prospective_evidence.py
- `mod` tests/unit/test_provenance_exceptions.py

**A5 Security regression test isolation (Phase 8.15)** (2)
- `mod` scripts/run_security_validation.py
- `mod` tests/security/test_security_validation_runner.py

**B Demo no-backend guard (protocol-0.6 api.ts restored to its historical bytes)** (4)
- `mod` dashboard/src/demo.ts
- `mod` dashboard/src/demoGuard.test.ts
- `mod` dashboard/src/main.tsx
- `mod` dashboard/src/product/api.ts

**C Frozen prospective protocol, implementation, tests and phase notes** (47)
- `mod` docs/PHASE8_10_STATUS.md
- `mod` docs/PHASE8_8_PROSPECTIVE_PLAN.md
- `mod` docs/PHASE8_9_1_STATUS.md
- `mod` docs/PHASE8_9_STATUS.md
- `mod` prospective/cases/manifest.json
- `mod` prospective/cases/sympy__sympy-15809/case.json
- `mod` prospective/cases/sympy__sympy-16886/case.json
- `mod` prospective/cases/sympy__sympy-24562/case.json
- `mod` prospective/execution/baseline_public_tests.json
- `mod` prospective/execution/environment_readiness_report.json
- `mod` prospective/execution/environment_readiness_snapshots.json
- `mod` prospective/execution/execution_manifest_0_9_2.json
- `mod` prospective/execution/execution_manifest_0_9_2.sha256
- `mod` prospective/execution/execution_manifest_0_9_3.json
- `mod` prospective/execution/execution_manifest_0_9_3.sha256
- `mod` prospective/execution/execution_manifest_0_9_4.json
- `mod` prospective/execution/execution_manifest_0_9_4.sha256
- `mod` prospective/execution/execution_readiness_manifest.json
- `mod` prospective/execution/execution_readiness_manifest.sha256
- `mod` prospective/execution/testrunner_validation.json
- `mod` prospective/feasibility_report.json
- `mod` prospective/protocol/prospective-eval-0.9.json
- `mod` prospective/protocol/prospective-eval-0.9.sha256
- `mod` prospective/registry/case_registry.json
- `mod` scripts/baseline_public_tests_prospective.py
- `mod` scripts/build_prospective_protocol.py
- `mod` scripts/grade_prospective_campaign.py
- `mod` scripts/prepare_prospective_cases.py
- `mod` scripts/run_prospective_case.py
- `mod` scripts/run_prospective_case_v2.py
- `mod` scripts/validate_prospective_testrunner.py
- `mod` src/patchproof/prospective_exec/__init__.py
- `mod` src/patchproof/prospective_exec/agent.py
- `mod` src/patchproof/prospective_exec/diagnostics.py
- `mod` src/patchproof/prospective_exec/testrunner.py
- `mod` tests/fixtures/prospective_native/coll.txt
- `mod` tests/fixtures/prospective_native/empty.txt
- `mod` tests/fixtures/prospective_native/missing.txt
- `mod` tests/fixtures/prospective_native/mix.txt
- `mod` tests/fixtures/prospective_native/multi.txt
- `mod` tests/fixtures/prospective_native/sleep.txt
- `mod` tests/integration/test_prospective_partsv2.py
- `mod` tests/unit/test_prospective_diagnostics.py
- `mod` tests/unit/test_prospective_exec.py
- `mod` tests/unit/test_prospective_protocol.py
- `mod` tests/unit/test_prospective_runner.py
- `mod` tests/unit/test_prospective_testrunner.py

Exact commands (run by you, from the repository root, only after review; never `git add .`, `git add -A` or `git add -f`):
```bash
git status --porcelain -uall | cut -c4- | grep -Fxf docs/PUBLICATION_ALLOWLIST.txt | xargs git add --
git diff --cached --name-only | grep -vFxf docs/PUBLICATION_ALLOWLIST.txt   # must print nothing
git diff --cached --name-only | wc -l                                       # expect 88
git diff --cached | grep -nE "sk-[A-Za-z0-9]{20,}|/Users/[a]ryapatel" | head    # expect only synthetic test fixtures (sk-DUMMY..., sk-abcdef...), nothing else
git commit                                                                   # human decision; message and attribution are yours
```
After publication, redeploy the recorded demo (Vercel, `dashboard/vercel.json`) so the Prospective Evaluation tab appears at https://patch-proof-red.vercel.app/ (it serves an earlier build until then). Do not run the full test suite in a tree that holds real campaign results.
