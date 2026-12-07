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
git diff --cached | grep -nE "sk-[A-Za-z0-9]{20,}|/Users/aryapatel" | head      # must print nothing
git commit -m "PatchProof: submission snapshot"                              # human decision
```
Publishing the history: the existing GitHub repository `Arya185/PatchProof` contains an unrelated one-commit history (README only). Do not force-push and do not rewrite history. Safe options: (1) push this repository's branch to a **new empty** repository, or (2) add the remote, `git fetch origin`, and merge with `--allow-unrelated-histories` resolving the README, then push normally. The 4-commit history in this repository was found clean, so publishing it is acceptable.
