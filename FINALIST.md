# PatchProof: finalist release (post-selection improvements)

*Green tests don't always mean correct code.*

This file is the competition-facing summary of the work done **after** PatchProof was selected as a finalist ("Phase 9"). It does not replace, and must not be read as part of, the original submission record (`SUBMISSION.md`). All Phase 9 experiments are post-selection; the experimental campaign is **closed** (no further paid inference, embedding, reranking, repair or grading runs).

## Release identities
| Identity | Reference | Status |
|---|---|---|
| Original submitted release | tag `inferathon-submission-original` (5b27fbe) | unchanged |
| Qualifying release | tag `inferathon-qualifying-release` (215a82c), equal to `main` | unchanged |
| Finalist release (this work) | branch `phase9/finalist`, tag `v0.9.0-finalist` | local until a separate publication phase |

## The problem and what PatchProof does
A repair agent's patch can pass every public test and still be wrong. In historical SymPy case 20590 one candidate passed **227 of 227** public tests and was independently **unresolved**; PatchProof's verifier (ECV) rejected it (BUG_NOT_FIXED). That is one case, one run: it illustrates the gap and is not a rate; the other arm's candidate in that case was resolved and the verifier abstained on it.

Workflow (unchanged): import a repository snapshot → retrieve evidence with **Superlinked SIE** (embeddings and reranking over a BM25 candidate pool) → extract constraints grounded in cited evidence → build independent frozen checks → repair candidate in a restricted sandbox → public tests, frozen suite and mutation checks → deterministic **ACCEPT / REJECT / ABSTAIN** → **explicit human approval** with risk acknowledgement. ABSTAIN is a first-class outcome.

## What the finalist release adds
- **Verifier `ecv-next-expressibility-0.4`** (explicitly selected; frozen 0.2/0.3 unchanged): a strict, static documentation-example oracle (one literal call, one literal answer, never executed as code, type-exact comparison), a grammar-aware prompt generated from a rule registry, structured correction feedback, and baseline classification that never turns a failing documentation example into a defect oracle. Seven oracle rules (six legacy plus one).
- **Finalist Evidence** dashboard tab (the 11th Research Lab tab) with denominators and an experimental classification on every figure.
- **Recorded presentation mode** (`#/present`, seven read-only scenes) and a **recorded replay** of the existing local job `job_5bfd5d5ac54fdca5` (its historical approval is shown as expired; nothing is renewed or exported).
- **Credential-free, network-denied validation** (`scripts/validate_isolated.py`) adopted after a disclosed test-isolation incident.

## Results at a glance (recorded evidence; classification and denominator always shown)
| Evidence | Classification | Result | Denominator / limits |
|---|---|---|---|
| Case 20590 | HISTORICAL | candidate passed 227/227 public tests, independently UNRESOLVED; ECV REJECT | one case; not every historical candidate was evaluated by ECV |
| Real-repository campaign | PROSPECTIVE | 3 distinct cases; 2 unique candidates independently graded: 1 resolved, 1 unresolved; 1 case with no candidate; **0** ECV evaluations across 4 attempts | ECV effectiveness **NOT ESTIMABLE**; the resolved count is descriptive, not an accuracy estimate |
| Documentation grammar census | STATIC CENSUS | 856 non-test modules; 28,994 complete documentation examples; 3,972 eligible single-call; 621 grammar-compatible arguments; **390 parser-compatible (about 1.35%)** | static compatibility in one SymPy snapshot; nothing executed; the 390 are not validated oracles |
| Deterministic verification | CONTROLLED SCRIPTED | 7/7 mandatory scenarios matched; scripted documentation oracles 0/8 (0.3) vs 8/8 (0.4); 23/23 invalid-input controls failed closed; 4/4 tamper attempts blocked; missing defect coverage gives ABSTAIN | newly constructed benign fixtures, no model |
| Mutation detection | CONTROLLED SCRIPTED | 8 constructed mutants, 2 predeclared exclusions, 6 eligible: public tests detected 2; public plus documentation regression tests detected 5 (3 additional); 1 survived | constructed fixtures with deliberately minimal public tests; not a real-world improvement |
| Live-model oracle generation (corrected) | CONTROLLED LIVE MODEL | 6 fixtures, 12 fixture-conditions, 18 requests: shared grammar 2/2 under both versions; documentation examples 0/2 (0.3) vs 2/2 (0.4); negative controls 2/2 correct under both; **0/12 incorrect acceptances**; 2 vs 4 usable oracles | corrected input context supplied module identity and evidence offsets; span computation not evaluated; **no demonstrated shared-grammar prompting improvement**; documentation result reflects expanded grammar and guidance together |
| Earlier live-model runs | CONTROLLED LIVE MODEL | original E2: 12 specifications, all failed module validation, 0 usable; E2-R (post-hoc, 2 requests): 0 usable | reported separately, not merged |
| Superlinked retrieval | RETRIEVAL PROXY | 24 paired queries (3 separate pilot queries), 1,269 chunks in 73 files. B0 BM25 / B1 SIE embeddings / B2 full SIE pipeline: Recall@5 0.875 / 1.000 / 0.917; MRR 0.823 / 0.882 / 0.803; nDCG@10 0.865 / 0.912 / 0.841 | exact-target labels; BM25 already ranked the target first in 18/24; cold-cache latency; no significance test; the full pipeline did **not** beat BM25 on MRR; not repair success |

## Not claimed
Improved real-world repair success or verification; verified oracle coverage from the static census; a prompting improvement on the shared grammar; statistical significance; generalization beyond the constructed fixtures, the proxy retrieval task and the three SymPy cases; production latency.

## Incident and resource accounting
Provider-reported credits (not verified financial charges): authorized Phase 9 experiments **4,629** (1,417 + 1,866 + 1,346); an **unauthorized** test-isolation incident of **about 1,263** (16 requests; excluded from every result); total about **5,892**. See `docs/PHASE9_INCIDENT_REPORT.md`.

## Run it
- Local dashboard: `cd dashboard && npm run dev`, then `http://localhost:5173/#/research/finalist` (Finalist Evidence) or `#/present/1` (presentation). The finalist views need only static files.
- Static, offline: `cd dashboard && env VITE_DEMO_MODE=true npx vite build --outDir dist-static --emptyOutDir && python ../scripts/make_offline_static.py dist-static dist-offline`, then `python3 -m http.server 4173 --bind 127.0.0.1 -d dist-offline` and open `http://127.0.0.1:4173/#/present/1`.
- Presentation keys: arrows, Home, End, Esc.

## Reproduce and verify
- Evidence is digest-pinned: `dashboard/public/data/finalist_manifest.json`, `evidence/finalist/**/MANIFEST.json`. Rebuild the dashboard data with `scripts/build_finalist_evidence.py` (needs the local product-job artifacts, which are not published).
- Validate credential-free: `python scripts/validate_isolated.py -- <command>`; preservation checks: `scripts/verify_preservation.py` (needs the local protected trees).
- Research workflows needing separately obtained material: the SymPy snapshot (retrieval corpus rebuild), Docker (sandboxed baseline execution), SIE credentials (any paid rerun; none is authorized).

## Detailed evidence
`docs/FINALIST_RELEASE_NOTES.md` · `evidence/finalist/` (phase 9.1 oracle census and capabilities; `phase9_2`, `phase9_2b`, `phase9_3` experiments; `phase9_5` isolation and preservation; `phase9_6a` release audit) · `docs/PHASE9_*_STATUS.md` · `docs/FINALIST_MENTOR_QA.md`.
