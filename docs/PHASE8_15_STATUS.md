# Phase 8.15: final publication integrity gate

Branch `feat/prospective-evaluation` (HEAD `04baaf5` = `origin/main`). Offline phase: **zero paid inference, zero repair runs, zero additional grading, zero methodology or frozen-protocol changes, zero commits, pushes, merges or deployments.** Everything is uncommitted working-tree state.

## 1. Security regression test isolation
- `scripts/run_security_validation.py` had a hard-coded output path (`results/phase8_1`) and no output-directory option. It now accepts `--out-dir` (default unchanged, so a manual run behaves as before). Nothing else changed: no validation criteria, policy, sandbox configuration or expected outcome.
- `tests/security/test_security_validation_runner.py` passes a temporary `--out-dir`, asserts the historical artifacts are byte-identical before and after, and a new Docker-free guard test asserts the default is the historical path, an explicit `--out-dir` redirects it, and the test module passes it.
- Neither file is bound by any frozen manifest (no manifest, execution manifest or protocol names them).
- Targeted run: 2 passed (the Docker test executed, 16.8 s). A before/after digest comparison over every baselined artifact (four attempt trees, protocol, registry, cases, execution manifests, grading records and manifest, curated evidence, historical result trees, the drifted security sources, seven product jobs, active protocol) found **no change**.

## 2. Historical security source-provenance exception (known, not new)
| Item | Value |
|---|---|
| Source artifact | `results/phase8_1/security_validation.json` |
| Original expected source digest (historical manifest entry, unchanged) | `f1a5a5791e6c7f2cb769a68d0f462092a5e12fe66e8435c0ac18ecb2fd300664` |
| Current observed source digest | `67f093bf7ae33f64…` |
| Published derivative digest | `f1a5a579…0664` (verifies) |
| Known cause | the security test wrote to the historical path on every suite run (fixed above) |
| Observed differences | `executed_at` 2026-12-07T13:01:19Z → 2026-12-09T11:20:30Z; `duration_s` 5.3 → 5.7; nothing else |
| Aggregate outcomes | identical (37/37; 29 blocked, 8 allowed, 0 executed, 0 wrongly denied, 0 integrity failures) |
| Source verification status | **MISMATCH** (original bytes not reconstructed or restored) |
| Derivative verification status | **VERIFIED** |

The historical manifest recorded the same digest for the source and the derivative, so the published derivative is digest-identical to the original source as curated; this corrects my Phase 8.14 statement that the original bytes were unrecoverable. I did not copy anything back into `results/`. Derivative integrity is not source provenance: this exception covers provenance only, and not every source artifact verifies.
Recorded in `evidence/provenance_exceptions.json` (built by `scripts/build_provenance_exceptions.py`), registered as a **separate** manifest entry (manifest now 20 entries; the 19 prior entries are byte-identical), and documented in `evidence/README.md`, `docs/REPRODUCIBILITY.md` and `docs/PHASE8_14_STATUS.md`. Tests: `tests/unit/test_provenance_exceptions.py` (4).

## 3. The grading regression test
`tests/unit/test_prospective_runner.py::test_grading_blocked_before_campaign_finalization_and_without_authorization` **passes in the clean publication-equivalent tree** (no results, no evaluator data, no credentials, outbound network blocked): the script reports `BLOCKED: grading unavailable until every primary case has a final recorded outcome` and creates nothing. Locally it fails because the real campaign results now hold a final outcome for every case, so the gate opens (and, with `--authorize-grading`, the script would then queue only cases that have a `queued_for_grading` stage; none do). The frozen test is unmodified. **Important:** that test runs the real grading script against whatever `results/prospective` exists, so the full suite must not be run in the research tree again; the Phase 8.14 research-tree run did execute it once and graded nothing (no queued stage, no `evaluation.json`, evaluator directory unchanged). In this phase an attempted research-tree rerun was blocked by the permission classifier, and I did not retry. Local research-state validation and clean-publication validation are different things and are reported separately.

## 4. Clean publication-equivalent validation
Tree: the exact allowlist (487 files, 17.8 MB) copied to a disposable directory outside the repository; `results/` contains only `active_protocol.json`; no snapshots, evaluator data, product jobs, `.env` or credentials. The package was imported from the clean tree; outbound network was blocked by proxy settings (the sandbox Docker still ran).

| Result | Count / detail |
|---|---|
| **Backend suite (passes)** | **901 passed** |
| **Backend suite (fails)** | **17 failed** (see below) |
| Skipped | 22 (private originals or snapshots absent, no SIE key, paid opt-in test) |
| Ruff | clean |
| Frontend | `npm ci`, 25 tests passed, `tsc --noEmit` clean, local build and recorded-demo build succeed; demo `dist/data` holds only `dashboard.json` and `lab.json` |
| Public evidence derivatives | 20/20 derivative digests verify; `lab.json` carries the prospective block |
| Security tests | pass in the clean tree and wrote nothing to `results/phase8_1` |

**The 17 failures are tests that require private research inputs and fail instead of skipping.** They are all in the frozen Phase 8.8–8.10 prospective validation set: 6 in `tests/integration/test_prospective_partsv2.py`, 8 in `tests/unit/test_prospective_runner.py`, 2 in `tests/unit/test_prospective_diagnostics.py`, 1 in `tests/unit/test_prospective_exec.py`. Diagnosis: 16 stop at `FAILED_protocol_verified` because `verify_frozen` needs the read-only baseline snapshots (`workspaces/prospective_0_9`, private); 1 (`test_classification_distinguishes_rerun_from_first_attempt`) needs the recorded `p16886-r1` ledger. Diagnostic confirmation (kept separate from the clean-tree result): with only the read-only snapshots supplied, 79 of the 80 prospective tests passed; with the single ledger file added the last one passed too; the supplied inputs were removed afterwards. I did not skip, weaken or edit those tests (four of them are hash-bound in `prospective-exec-0.9.4`), and I did not add skip guards (a `conftest.py` guard would be a scope change that needs authorization).

For reference, the last research-tree full run (Phase 8.14, before this phase's additions) was 933 passed, 1 failed (the grading test above), 1 skipped. The two runs are not comparable and are not pooled.

## 5. Recorded demonstration (clean-tree build, served with no backend)
At 1440×900, 1280×800 and 390×844: recorded-demo banner, recorded workflow page, disabled Repair Workspace and Job History, Safety Center, all ten Research Lab tabs render; Prospective Evaluation shows every result (cases, resolved/unresolved/no-candidate, grading counts and durations, funnel, 0/18 and 0/7, NOT ESTIMABLE ECV metrics, resources); all seven states present; Obsidian background `rgb(16,16,16)`; only `/data/lab.json` and `/data/dashboard.json` were requested (HTTP 200 each), no `/api` request; no private strings in the page; no console errors; no horizontal overflow. Nothing was deployed.

## 6. Frozen manifest checks
In the clean tree: manifests 0.9.2, 0.9.3 and 0.9.4 each match their recorded canonical digest; all 6 implementation files, 3 parent runner files and 7 validation-test files listed in 0.9.4 match their recorded hashes; `prospective-eval-0.9` matches its digest under its stated rule and the registry digest matches the protocol. **Unavailable without private inputs:** baseline snapshot verification and the full `verify-manifest` command. In the research tree `verify-manifest` still passes (active manifest `765193a8…7206e`).

## 7. Publication review (Groups A1–A4, B, C)
All 88 changed or new files are in `docs/PUBLICATION_ALLOWLIST.txt` (now 487 entries); none is git-ignored (`git check-ignore --stdin` prints nothing); a dry-run `git add` succeeds without `-f`. Group C (47 files) was reviewed individually: no host path, credential, held-out test identifier or value, official patch, raw evaluator record, snapshot, raw result, unrestricted model output, candidate patch bytes or temporary grading driver; matches are limited to synthetic redaction fixtures and the sanitiser's own regular expression. Data-bearing files were read: public module paths and passed counts only (`baseline_public_tests.json`), public issue text (`case.json`, the public SWE-bench problem statement already supplied to the agent), digests, and lists of excluded field *names*. `scripts/prepare_prospective_cases.py` and `scripts/run_prospective_case.py` name the sibling evaluator directory (a relative default, as in the already-published `config.py`). Nothing was excluded. Reproducibility consequence of publishing Group C: the frozen manifests can be checked for internal consistency from the public tree, but not against snapshots, and the 17 tests above need private inputs.

## 8. Claims audit
Preserved: 3 distinct cases; 3 original attempts and 1 exploratory rerun; 2 unique candidates generated and graded; 1 resolved, 1 unresolved, 1 no-candidate; 2/3, 1/2, 1/3; ECV coverage 0/4; usable specifications 0/21; required-constraint coverage 0/18; ECV effectiveness NOT_ESTIMABLE; 9,070 provider-reported credits with 8 calls missing credit reports. No claim of general repair accuracy, retrieval superiority or prospective ECV effectiveness. Preserved limitations: grading-driver deviation, Git status discrepancy, incomplete 15809, the security source-provenance exception.

## 9. Open items needing your decision
1. **`SUBMISSION.md` was replaced by an external rewrite** (539 lines, 17:05) after my Phase 8.14 edit. I did not touch it. It contains no prospective results (only the limitation "No prospective evaluation establishing general repair effectiveness") and its validation table is stale (839 backend, 14 frontend, 17 dashboard-data tests). It contains no host paths or secrets, and it is in the staging set as modified.
2. **17 clean-checkout failures** (section 4): publish with this documented, or authorize a separate change.
3. Redeploy the recorded demo after publication.

## Addendum (Phase 8.16)
The rewritten `SUBMISSION.md` found in Phase 8.15 is byte-identical to the file at `origin/main` (`966860b`), i.e. the owner's own GitHub edit. It was reconciled in Phase 8.16 by adding the prospective results, independent grading, oracle diagnostics, resource accounting, separated validation categories and limitations on top of the owner's structure, leaving the rest unchanged. The 80/80 prospective validation figure was obtained in two diagnostic executions (79 with the baseline snapshots, the last after the recorded ledger was also supplied) and is not added to the clean-tree totals.
