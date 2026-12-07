# PatchProof Dashboard

Static, read-only demonstration of the recorded experimental results. No backend server; no live model calls.

## Install and run
```
export PATH="$PWD/.venv/bin:$PATH"
python scripts/build_dashboard_data.py        # regenerate dashboard/public/data/dashboard.json
cd dashboard && npm install                   # Node 20+, first time only
npm run dev                                   # development, http://localhost:5173
npm run build && npm run preview              # production build and preview
npx tsc --noEmit                              # type check
python -m pytest tests/unit/test_dashboard_data.py -q
```

## Pages
1. **Overview**: headline metrics (descriptive), graded-candidates table.
2. **Engineering Cases**: 20590 / 12419 / 18199: public issue text, base commit, index size, runs, candidates, ECV state, official outcome, hashes. NO_CANDIDATE, UNRESOLVED, ABSTAIN and NOT RUN are distinct.
3. **Evidence Explorer**: recorded 12419 retrieval pipeline (25,021 → 228 → 58 → 12 chunks; 13 evidence items → 8 constraints), latency, cache, models, constraints with evidence IDs and provenance groups. Recorded, not live. No precision/recall claim.
4. **Verification Lab**: 18199 pipeline and preparation funnel; historical 20590 B0 vs B1 comparison; synthetic mutation counts.
5. **Safety Center**: recorded security demonstration, audit log status, controls.
6. **Benchmark Analytics**: per-phase results, cross-phase descriptive totals, historical ECV decisions, provenance notes, runs by case.

## Approved public data sources (explicit allowlist in `scripts/build_dashboard_data.py`)
`results/phase4_3/official_outcomes_recovered.json` (digest-checked), `results/phase4_2/{final_candidate_registry,final_experiment_manifest,case_results,api_usage}.json`, `cases/manifest.json`, `results/phase4/security_demo.json`, `audit/security_demo.jsonl`, `results/phase3/ecv12-{12419,18199}-exploratory-001-failed/synthetic_results.json`, `results/phase3/ecv-20590-003-v2-{b0,b1}/` (freeze and verification results), `results/phase3/synthetic/synthetic_results.json`. Anything else is denied (`InputDenied`): unlisted files, absolute paths, `..`, symlinks. Output fields are picked explicitly. The frontend reads only `/data/dashboard.json`.

## Recorded vs live
Everything is recorded. Nothing executes commands, grades, or calls a provider from the page.

## Synthetic mutation provenance
Recorded artifact: scenario `correct_candidate_accepted`, 5 eligible mutants, 5 killed, 1 killed exclusively by ECV. The artifact stores counters only, not per-mutant paired outcomes, so no public-only percentage is shown. A previously circulated "1/2 vs 2/2, +50 points" figure was **not found** in any recorded artifact and was removed. Scripted verifier on a synthetic fixture; not historical effectiveness.

## Audit integrity
18 recorded audit events. The existing `patchproof.audit.verify_chain` (unchanged) reports the chain consistent. It is tamper-evidence only (unsigned, unanchored): cryptographic integrity is not independently verified.

## Limitations
Three cases, one run per arm; no significance or controlled retrieval claim; policy versions not pooled; test/coverage counts are last-reported values hard-coded in the builder; credit→USD rate unverified; Evidence Explorer covers only the 12419 pipeline; grading records predate the final aggregation manifest; the grading-guard investigation briefly exposed outcome status values to the operator.

## Judge demo sequence (about 3 minutes)
Overview (tagline, 1/3 resolved, NOT RUN ≠ rejected) → Engineering Cases 20590 (resolved lexical vs unresolved SIE) → 18199 (NO CANDIDATE, not unresolved) → Verification Lab (ECV REJECT on B1 with 227 passing public tests; no unique-prevention claim) → Evidence Explorer (recorded pipeline) → Safety Center (blocked actions) → Benchmark Analytics (descriptive totals, N/A false-acceptance).
