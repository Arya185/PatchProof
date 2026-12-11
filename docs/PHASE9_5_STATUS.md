# Phase 9.5 status: finalist evidence dashboard, incident containment and demo reliability

Fri 2026-12-11 IST. Branch `phase9/finalist` @ `215a82c` (0 commits beyond `main`), tags preserved. **Nothing staged, committed, pushed, merged or deployed. No server restarted.** Experimental campaign closed: zero paid inference, zero embedding, zero reranking, zero repair, zero grading runs.

## A. Incident containment (done first)
- Report: `docs/PHASE9_INCIDENT_REPORT.md` (root cause, 16 requests, 17 HTTP attempts, about 1,263 reported credits, overrun, overwrite and restoration, remediation, remaining hazard, environment requirements, exclusion, lessons). Described as a test/experiment isolation failure, not a product-runtime budget failure.
- Verified: accidental ledger preserved (`evidence/finalist/phase9_2b/incident/`); restored Phase 9.2 ledger equals its manifest digest; the accidental run's outputs appear in no published file; 9.2B results were written at 18:10 and finalized before the incident; both fixed test files load their protocol by file path (unique names); frozen `e2.py` unchanged (Phase 9.2 protocol digests verify).
- Documented, not fixed (frozen): call-time `import protocol` in `e2.py`, `e2r.py` and the Phase 9.3 `harness.py`.
- **Enforceable isolation** (`scripts/validate_isolated.py`, macOS Seatbelt): allowlisted environment (no credentials), network denied except loopback, `.env` and credential directories unreadable, repository write-protected except build/output directories, historical grading/live runners unreadable. Demonstrated with a harmless simulated provider request (`sie.invalid`) and a reserved TEST-NET connect: both blocked (EPERM); loopback worked; writes to historical evidence/results/source denied (`evidence/finalist/phase9_5/isolation_verification.json`). The first profile draft let outbound connects through; the self-test caught it before use.
- The isolation also caught frozen code reading `.env`: Phase 9.3 `protocol.verify()` builds `Settings()`. Remedy without code changes: the Phase 9.3 test re-hashes recorded digests directly, and `scripts/verify_preservation.py` never constructs `Settings` (first attempt kept in `validation_outputs/`).

## B. Preservation (credential-free, `validation_outputs/preservation_report.json`)
33 protected hashes and the evidence tree (excluding `evidence/finalist`) unchanged; original `evidence/MANIFEST.json` unchanged; frozen protocols 0.2/0.3/0.4 verify; all nine `protocol_manifest_*` digests; Phase 9.1, 9.2, 9.2B, 9.3 evidence manifests; Phase 9.2 protocol and amendment; Phase 9.2B protocol; Phase 9.3 protocol, original and main plan; stable retrieval hashes; product jobs and Phase 8 records (inside the 33). **The two previously edited test files** (`tests/unit/test_phase9_2_protocol.py`, `tests/unit/test_phase9_3_eval.py`) are bound by no manifest (checked across all manifests); no bound file changed. Git: three tracked dashboard files modified (`App.tsx`, `DemoPages.tsx`, `ResearchLab.tsx`), none bound by a manifest (protocol 0.6 binds only `product/` files, unchanged).

## C. Curated finalist evidence
`scripts/build_finalist_evidence.py` (deterministic; allowlist of 26 digest-pinned sources; cross-checks every headline number against its source; refuses host paths or credentials) → `dashboard/public/data/finalist.json` and a separate `finalist_manifest.json`. Seven groups with classifications; authorized credits (1,417 + 1,866 + 1,346 = 4,629) and the unauthorized incident (about 1,263; total about 5,892) kept separate; reported credits are not verified charges; superseded Phase 9.0 census figures not used.

## D-F. Dashboard, presentation, recorded demo
- New "Finalist Evidence" tab (11 tabs now; the ten existing tabs preserved): five sections, denominators and classification on every chart, expandable methodology, all three retrieval conditions shown.
- Presentation mode (`#/present/N`, 7 scenes, keyboard and buttons, progress bar, Esc exits, no auto-transitions, read-only, recorded labelling).
- Recorded replay of `job_5bfd5d5ac54fdca5` from allowlisted fields of the existing job artifacts; historical approval shown as EXPIRED, not renewed, no new export.
- Fallbacks: A local dashboard; B offline static build (`dashboard/dist-offline`, served with `python3 -m http.server`); C video and screenshots. Public Vercel site untouched (no Phase 9 evidence there).

## G-H. Documents
`docs/FINALIST_PITCH_7MIN.md` (spoken script about 1,000 words ≈ 6:40; five-minute version about 690 words), `docs/FINALIST_MENTOR_QA.md` (23 questions), `docs/FINALIST_DEMO_RUNBOOK.md`, `docs/FINALIST_RELEASE_PLAN.md` (file-level allowlist; nothing staged).

## I. Validation (all through the isolation wrapper; true exit codes in `validation_outputs/commands_and_exit_codes.log`)
Isolation self-test 0; preservation 0; builder 0; ruff 0; pytest (cwd `tests/`; 8 files) **149 passed, 13 skipped** (Docker-dependent tests skip because the sandbox cannot reach Docker), exit 0; `tsc --noEmit` 0; vitest **42 passed (6 files)**; normal build 0; demo build 0; offline build 0. Browser (headless, loopback only; `browser_validation.log`): 58 checks at 1440x900, 1280x800, 390x844: no console errors, 0 px horizontal overflow, 0 external requests, no host paths or credentials in rendered text, all 11 Research Lab tabs render, presentation keyboard navigation verified. Not run: full backend suite, paid scripts, historical grading.

## Provider-call accounting
Zero provider requests (inference, embedding, reranking, metadata) in Phase 9.5. Layers: isolated environment without credentials; OS-level network denial for every validation process; browser sessions visited only loopback pages (the static build issues no external request). Quick check of the live dev server (Level A) made one cosmetic web-font request to `fonts.googleapis.com` (not a provider). No budget ledger was created or modified (preservation verified).

## Deviations and limitations
1. An offline-build regex bug (web-font URL contains `;`) corrupted the first CSS rule; found by browser validation and fixed; a stale browser cache then briefly showed phantom overflow until the browser was restarted.
2. Python tests run from `tests/` and Docker tests skip under isolation.
3. Offline build uses system fonts (Inter/JetBrains Mono come from Google Fonts online only).
4. Presentation scenes reuse recorded data; the replay is not live and must stay labelled.
5. No time rehearsal with a stopwatch was performed (word counts only).
