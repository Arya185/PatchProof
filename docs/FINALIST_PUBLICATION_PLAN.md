# Phase 9.6B remote publication plan (PREPARED ONLY: nothing here has been executed)

Phase 9.6A authorizes local staging, local commits and a local tag only. Every step below needs separate approval. No push, merge into `main`, deployment, server restart or paid request has been performed.

## 0. Preconditions (re-check immediately before 9.6B)
1. Working tree clean on `phase9/finalist`; HEAD equals the commit tagged `v0.9.0-finalist` (annotated, local).
2. `scripts/validate_isolated.py --self-test` passes; `scripts/verify_preservation.py` passes (needs the local protected trees); `scripts/claim_audit.py` and the sandboxed `scripts/release_audit.py` pattern scan report no findings. (The optional exact-credential-value scan, `release_audit.py --with-env-needles`, was **not** run in Phase 9.6A because reading `.env` was not permitted; the owner may run it locally outside any agent session.)
3. Tags `inferathon-submission-original` = `5b27fbe8…` and `inferathon-qualifying-release` -> `215a82ca…` verified locally.
4. The public Vercel site (https://patch-proof-red.vercel.app/) is still the pre-Phase-9 deployment and must stay unchanged until step 7.

## 1. Safe remote verification (read-only network)
`git ls-remote origin` and `git fetch origin --prune` (no merge). Expect `origin/main` = `215a82ca…`, `origin/feat/prospective-evaluation` = `5b27fbe8…`, no `phase9/finalist`, no `v0.9.0-finalist`. **Stop and report** if `origin/main` moved, if either preserved ref differs, or if the tag/branch names already exist remotely. Do not force anything.

## 2. Review the difference against remote main
`git diff --stat origin/main..phase9/finalist` and `git log --oneline origin/main..phase9/finalist`; confirm only the allowlisted files (see `evidence/finalist/phase9_6a/release_allowlist.json`) and the three modified dashboard files plus `.gitignore` and `README.md` additions appear, and that history is a plain fast-forward from `origin/main`.

## 3. Publish the branch (new branch only)
`git push -u origin phase9/finalist` (no `--force`, no `--tags` shorthand, no push of `main`). Pushing a branch can trigger a Vercel **preview** build if the repository is connected; confirm the preview is the static demo build (`VITE_DEMO_MODE=true`) before sharing its URL. Check the preview with the checks in step 6.

## 4. Preserve original and qualifying references
Do not push or move `inferathon-submission-original` or `inferathon-qualifying-release`; after the push, re-run `git ls-remote --tags origin` and confirm both are unchanged (or absent exactly as before). Never delete or recreate them.

## 5. Publish the finalist tag
Verify `v0.9.0-finalist` is absent remotely, then `git push origin refs/tags/v0.9.0-finalist` (single explicit ref). Verify the remote tag object hash equals the local one (`git ls-remote origin refs/tags/v0.9.0-finalist`).

## 6. Verify the published evidence and routes (before any merge)
On the preview URL (or a local build of the pushed commit): `/data/finalist.json` SHA-256 equals `finalist_manifest.json`'s `finalist_json_sha256`; routes `#/research/finalist`, `#/present/1` … `#/present/7`, `#/recorded` load; Finalist tab shows 11 Research Lab tabs; replay labelled RECORDED REPLAY with expired approval; no live-execution controls; no request to `/api`; no console errors; no host paths or credentials in the page or data files.

## 7. Merge strategy (no history rewriting)
Because `phase9/finalist` is ahead of `origin/main`, prefer `git merge --ff-only phase9/finalist` into `main` locally or a pull request merged without squash/rebase (squash would rewrite the commit grouping). Do not rebase, amend or force-push. **Merging into `main` triggers the production Vercel deployment** (Root Directory `dashboard`, `npm ci`, `VITE_DEMO_MODE=true npm run build`, output `dist`): only merge after step 6 passes and the owner approves the public change.

## 8. Static-only deployment verification
After the production deploy: repeat step 6 against https://patch-proof-red.vercel.app/ ; confirm the site is the recorded demo (banner "PUBLIC RECORDED DEMONSTRATION"), Repair Workspace and Job History show "not available in the recorded demo", no backend is deployed, no environment variable or credential is configured for the project, and the live repair functionality remains disabled.

## 9. Unexpected remote changes
If `git fetch` shows new remote commits on `main`: stop; do not merge blindly. Inspect, then integrate by merging `origin/main` into a new branch (`phase9/finalist-sync`) and re-run the validation set; never rewrite published history. If a preserved tag differs remotely, stop and report.

## 10. Rollback
- Before merge: delete only the remote branch/tag that this phase created (`git push origin --delete phase9/finalist`, `git push origin :refs/tags/v0.9.0-finalist`) after owner approval.
- After merge/deploy: use Vercel "Instant Rollback" to the previous production deployment, then `git revert -m 1 <merge>` (a new revert commit) if the merge must be undone. No `reset --hard` of published history.
- The historical tags are never part of a rollback.

## 11. Exposure and safety reminders
Never publish `.env`, `product_data/`, caches, workspaces, evaluator material or the accidental run's outputs (only the sanitized incident report and its resource ledger are public). Do not enable any live backend. Public wording must keep: recorded evidence, constructed fixtures, proxy task, NOT ESTIMABLE, no significance, no repair-success claim, reported credits are not verified charges.
