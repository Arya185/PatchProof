# Final publication checklist

> **Phase 8.14 update (written while staging; superseded by the Phase 8.16 release).** The prospective campaign and its independent grading are complete. New curated evidence is in `evidence/prospective/` (7 files registered in `evidence/MANIFEST.json`), the Research Lab has a Prospective Evaluation tab, and README, SUBMISSION, DEMO_SCRIPT, COMPLIANCE, REPRODUCIBILITY and the benchmark report were updated; see [PHASE8_14_STATUS](PHASE8_14_STATUS.md) and [PHASE8_15_STATUS](PHASE8_15_STATUS.md) (final integrity gate: clean public-only checkout results, security test isolation, provenance exception) for validation results and the exact staging plan. The repository now has remote `origin` (https://github.com/Arya185/PatchProof), and `main` equals `origin/main`; the working branch is `feat/prospective-evaluation`. Where the older text below says no remote is configured, it is superseded. The recorded demo is a static build of `dashboard/`; a deployment built before the new tab was added will not show it.

Nothing has been staged, committed or pushed by PatchProof.

## Verified
- Full Python regression (previous phase): 727 collected, 726 passed, 0 failed, 1 skipped (paid opt-in test, disabled). Frontend: 8 Vitest tests, TypeScript and production build passed. Ruff clean. API 1.3 verified.
- Historical figures re-derived from the local reports in this phase (no discrepancy): 3 cases; 8 repair attempts (4 with a candidate, 4 without); 4 candidates, all graded: 1 resolved, 3 unresolved; ECV verified 2 of 4 (1 REJECT, 1 ABSTAIN, 0 ACCEPT), false-acceptance rate unavailable; synthetic fixture 5 of 5 eligible mutants killed with 1 killed only by ECV tests.
- Integrity: historical protocol ACTIVE_OK, 60 files unchanged; product protocol 1.0 and API 1.0, 1.1, 1.2, 1.2.1, 1.3 verify; original artifact hashes, all four product jobs, the approval and export records, both audit chains and the downloaded patch unchanged.

## Publication package
- `evidence/` holds curated derivatives built with explicit field allowlists (`scripts/build_public_evidence.py`); `evidence/MANIFEST.json` gives source path, original SHA-256, derivative SHA-256, retained fields and excluded categories. Original hashes are provenance references for unpublished originals, not public verification of their contents.
- `.gitignore`: `results/*` stays excluded. The previous exception `!results/phase3/` was **removed** (it would have allowed raw diagnostics, constraints and evidence snippets to be staged). The only exception is `results/active_protocol.json` (a three-field pointer, reviewed, no host paths), which lets the product protocol integrity check work in a fresh clone. Added: `.gstack/`, `*.log`, and the earlier screenshot folders and the scripted-not-live screenshots (still on disk). No tracked files were removed (none were under `results/`).
- Exact file-level allowlist: `docs/PUBLICATION_ALLOWLIST.txt` (255 files, about 6 MB). Every file stages without `-f` (dry-run verified); all private paths are confirmed ignored (`.env`, `runs`, `product_data`, `results/phase*`, `audit`, `trusted`, `workspaces`, `gold.*.json`, `sie_models.json`, `.gstack`).
- Selected screenshots live in `dashboard/qa-screenshots-final/`; they show application UI, job IDs and hashes (no keys, no usernames); they were not exhaustively reviewed pixel by pixel.

## Fresh-clone limitations (tested in an isolated publication-only tree)
- 80 selected dashboard-data, API and product-correction tests passed, 4 skipped, 0 failed; a wider run of unit, API, security and product tests before the last two small fixes had 643 passed and 4 failed, all four traced to private-artifact dependencies (fixed or now skipped as shown).
- The Research Lab works from the committed `dashboard/public/data/dashboard.json`. Regenerating it (`scripts/build_dashboard_data.py`), `patchproof ecv protocol verify` / `originals`, and recorded-job views (`product_data`) need the private original research artifacts, which are not published. Integration tests that need Docker or live SIE are skipped or unavailable without them. `docs/REPRODUCIBILITY.md` and the README state this.

## Security inspection (not an exhaustive guarantee)
- Pattern scan (secrets, tokens, private keys, key assignments) over the allowlist and over all 4 reachable commits: no hits. No secret scanner (gitleaks, trufflehog) was available. No sensitive path names in history. Commit metadata contains the author's name and email, as normal.
- Absolute host paths of the author were removed from `docs/PHASE7_7_STATUS.md`; none remain in the allowlist. Generic placeholder paths appear in a few security tests.
- The `medianlib-demo` repository is separate and not inside PatchProof.

## Repository state
Root is the PatchProof directory; branch `feat/phase4.1-reliability`; **no git remote is configured**.

## Safe publication commands (review first; run by you)
```bash
cd <PatchProof root>
git remote add origin https://github.com/<you>/PatchProof.git      # no remote exists yet
sh scripts/stage_publication.sh                                     # stages only docs/PUBLICATION_ALLOWLIST.txt, never -A, . or -f
git status --short
git diff --cached --stat
git commit -m "PatchProof: final competition submission"
git push -u origin HEAD
```

## Manual actions remaining
1. Create the empty GitHub repository and add the remote. 2. Review `git diff --cached` (especially the screenshots and `evidence/`). 3. Confirm the organisers' exact requirement text and the December 7 deadline. 4. Record the demo from the recorded jobs without new paid runs.
