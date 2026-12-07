# Public evidence package

Curated, publication-safe derivatives of PatchProof's research and live-validation artifacts, built by `scripts/build_public_evidence.py` with **explicit field allowlists** (nothing was copied wholesale and then scrubbed). `MANIFEST.json` lists, for every file, the source artifacts, the original SHA-256, the derivative SHA-256, the retained fields and the excluded categories.

Important: the original artifacts are private and unpublished. Their hashes in `MANIFEST.json` are provenance references recorded by the author; they are **not** independent public verification of the originals' contents, and the derivative hashes do not equal the original hashes. Historical, synthetic and live product results are separate and are never pooled. Excluded: raw model transcripts, session tokens, host paths, process IDs, private correctness-check code, raw approval-state files, held-out tests, gold patches, evaluator data.

- `historical/`: three SymPy cases, 4 graded candidates (1 resolved), 8 repair attempts, ECV decisions (1 REJECT, 1 ABSTAIN, 0 ACCEPT).
- `synthetic/`: scripted mutation fixture (5 of 5 eligible killed, 1 killed only by ECV tests).
- `product/`: the single live toy-fixture validation (`FULL_WORKFLOW_VALIDATED_UNCERTIFIED`; ECV did not certify the patch).

## Phase 8.6 additions (successor experiments, budget validation)
`successor/live_runs.json` (two recorded live exploratory runs on a tiny fixture; Run 2 is post-smoke and development-informed), `successor/scripted_experiments.json` (scripted provider behavior, not live), `budget/budget_validation.json` (limits and descriptions; reserved vs reported tokens kept separate; credits are provider-reported usage, not verified billing). Built by `scripts/build_final_evidence.py`, which also writes `dashboard/public/data/lab.json` from this package only. Raw replies, credentials, host paths, the private independent-check source and raw product storage are excluded; source hashes are provenance references to unpublished originals.
