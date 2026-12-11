# Finalist release notes: `v0.9.0-finalist` (post-selection Phase 9)

Base: qualifying release `215a82c` (= `main`). Original submission `5b27fbe` and the qualifying release are preserved and unchanged. Everything below was done after finalist selection and is **not part of the original submission**. The experimental campaign is closed.

## Unchanged historical results
Phase 8 evidence, the 33 protected artifact groups, the original `evidence/MANIFEST.json`, the frozen verifier versions 0.2 and 0.3 (and their manifests), the stable retrieval implementation, existing product jobs and historical grading records are unchanged (verified by `scripts/verify_preservation.py`). Historical (case 20590: a candidate passed 227/227 public tests, independently unresolved; ECV rejected it) and prospective (3 real cases, 2 unique graded candidates, 1 resolved, 1 unresolved, 1 without a candidate; 0 ECV evaluations across 4 attempts; effectiveness NOT ESTIMABLE) results keep separate denominators.

## Phase 9.1: verifier `ecv-next-expressibility-0.4`
Separate package `src/patchproof/ecv_next4/` (explicit version selection, no default). New: seventh oracle rule for strict documentation examples (static AST allowlist parsing, one literal call and one literal output, type-exact comparison, documentation evidence only); prompt generated from a declarative rule registry; structured feedback for 17 rule-stage and related codes; baseline classification that quarantines a failing documentation example (never a defect oracle); a versioned manifest. Static census (SymPy snapshot, no execution): 856 non-test modules, 28,994 complete documentation examples, 3,972 eligible single-call, 621 grammar-compatible arguments, 390 parser-compatible (about 1.35%); not validated oracles. Disclosure: the design was informed by Phase 8 diagnostics.

## Phase 9.2: deterministic evaluation (scripted, no model)
7/7 mandatory scenarios matched predeclared expectations; scripted documentation oracles 0/8 (0.3) vs 8/8 (0.4); 23/23 invalid-input controls failed closed; 4/4 tamper variants prevented acceptance; an uncovered defect constraint gave ABSTAIN. Mutation (8 constructed mutants, 2 predeclared exclusions, 6 eligible): public tests detected 2, public plus documentation regression tests 5 (3 additional), 1 survived; constructed fixtures with deliberately minimal public tests. The original live E2 (12 specifications, all failed module validation, 0 usable) and the post-hoc E2-R (2 requests, 0 usable) are retained as separate, compromised-input records.

## Phase 9.2B: corrected live-model evaluation
6 constructed fixtures, 12 fixture-conditions, 18 requests, one run. Shared grammar: 2/2 positive fixtures under both versions (identical specifications). Documentation examples: 0/2 under 0.3, 2/2 under 0.4. Negative controls: 2/2 correct under both; 0/12 incorrect acceptances. 11 specifications, all passing module and exact-span validation; 2 usable oracles (0.3) vs 4 (0.4); no correction recovered an invalid positive specification. Limits: module identity and evidence offsets were supplied; span computation not evaluated; no demonstrated shared-grammar prompting improvement; the documentation result reflects expanded grammar and guidance together; the constructed defect oracle is not verification of a real repair.

## Phase 9.3: Superlinked retrieval comparison (proxy)
24 paired main queries (+3 separate pilot), 1,269 chunks in 73 files, exact-target labels, production components, cold cache. B0 BM25 / B1 SIE embeddings / B2 full SIE pipeline: Recall@5 0.875 / 1.000 / 0.917; Recall@10 1.000 / 1.000 / 0.958; MRR 0.823 / 0.882 / 0.803; nDCG@10 0.865 / 0.912 / 0.841. All 24 targets were in the shared candidate pool; BM25 ranked the target first in 18. The full pipeline did not beat BM25 on MRR. No significance test; not repair success.

## Phase 9.5: dashboard and presentation
Finalist Evidence tab (11 Research Lab tabs, the ten existing ones preserved), seven-scene read-only presentation mode, recorded replay of job `job_5bfd5d5ac54fdca5` (historical approval shown as EXPIRED, no new approval or export), offline static build, curated deterministic evidence (`scripts/build_finalist_evidence.py` → `dashboard/public/data/finalist.json` and a separate manifest).

## Incident containment
During Phase 9.2B validation a test run in a process that held provider credentials reached a paid experiment entry point (16 requests, about 1,263 reported credits, one historical ledger overwritten and restored byte-for-byte). It is excluded from every metric and reported separately. Validation now runs through `scripts/validate_isolated.py` (no credentials, network denied except loopback, repository write-protected, paid entry points unreadable), verified with a harmless simulated request. Provider-reported credits: authorized Phase 9 about 4,629 (1,417 + 1,866 + 1,346); incident about 1,263; total about 5,892; not verified financial charges. See `docs/PHASE9_INCIDENT_REPORT.md`.

## Known limitations
Prospective effectiveness not estimable; constructed fixtures and a proxy retrieval task; static census is not coverage; Docker-dependent tests were skipped in the isolated environment; the frozen scripts that import a module named `protocol` at call time remain a documented hazard (contained by the sandbox); the public Vercel deployment does not contain Phase 9 evidence.

## Test and validation scope
Credential-free, network-denied runs of: isolation self-test, preservation verification, evidence builder, claim audit, targeted Python tests (Docker-dependent tests skipped), ruff, `tsc`, vitest, normal/static/offline builds, headless-browser checks at 1440×900, 1280×800 and 390×844. **The full backend research-tree suite was not run and is untested in this release.** Exact commands and exit codes: `evidence/finalist/phase9_6a/validation_outputs/`.
