# Phase 9.0: finalist technical audit and improvement prioritization

Audit and planning only. Written 2026-12-11 (about 16:45 IST) for the mentoring round on 2026-12-12, 18:00–22:00 IST (seven minutes per team). No application code, test, frozen protocol, historical or prospective artifact was modified; no paid inference, repair run, grading or full test suite was run; nothing was committed, pushed or deployed. This file is the only new artifact.

Labels used throughout: **[Confirmed]** = shown by code, an artifact or a command run in this audit; **[Hypothesis]** = plausible, not shown; **[Proposal]** = recommended action.

## 1. Repository and release integrity

| Item | Finding |
|---|---|
| Branch / HEAD | `main` at `215a82c…` (equal to `origin/main`), working tree clean **[Confirmed]** |
| **Unexpected change since Phase 8.16** | `main` is **not** `5b27fbe` any more: the history was rewritten (author/attribution cleanup is suggested by the backup branch names `backup-before-author-fix` = `717f11b` and `backup-before-attribution-removal` = `5b27fbe`; not verified). The **tree is identical**: `5b27fbe^{tree}` = `717f11b^{tree}` = `main^{tree}` = `8e3806be…` **[Confirmed]** |
| Where the original baseline lives | `5b27fbe` resolves only on the local backup branch, local `feat/prospective-evaluation` and `origin/feat/prospective-evaluation`; it is **not an ancestor of `main`** **[Confirmed]** |
| Tags | only `phase3-ecv-checkpoint`, `phase3.1-protocol-frozen`; no release tag **[Confirmed]** |
| Parent directory | `Inferathon/` is a separate repository with everything untracked, including `video-output/` (the video-production artifacts, 371 MB) **[Confirmed]** |
| Local servers | backend (pid 59624) on :8000 and Vite (pid 59663) on :5173 have been running since Dec 8 against the original `product_data`; `/api/health` returns ok **[Confirmed]** |
| Frozen artifacts | four prospective attempt trees, protocol, registry, cases, execution manifests, 5 grading records, historical result trees, evidence, product jobs (7), active protocol, drifted security source files: **byte-identical** to the last recorded baseline **[Confirmed]** |
| Manifests | `prospective-exec-0.9.4` chain verifies; `ecv_next3` protocol manifest verifies **[Confirmed]** |
| Evidence | 20 curated artifacts, all registered, 0 derivative-digest mismatches; exactly one source mismatch, the documented security provenance exception **[Confirmed]** |
| Not run (by restriction) | full backend suite; the 17 clean-checkout private-input failures and the research-tree grading-test hazard remain as documented **[Confirmed from earlier phases]** |

**Preservation recommendation for Phase 9.1 [Proposal]:** (1) annotated tag `competition-release-2026-12-09` on `215a82c` (tree `8e3806be`), plus a lightweight tag `release-tree-8e3806be-orig-5b27fbe` on `5b27fbe` so the original hash stays addressable; (2) work only on a new branch `phase9/finalist` cut from `215a82c`; (3) **do not push to `main` during Phase 9**: Vercel auto-deploys `main`, so the public demo stays untouched until a deliberate release decision (branch pushes create previews only); (4) keep the two backup branches; (5) any new verifier code goes into **new versioned modules** (section 4), never edits of frozen files.

## 2. Current technical strengths (all [Confirmed] unless noted)

1. End-to-end local product: import → immutable snapshot → SIE retrieval → typed-action repair in a Docker sandbox (no network, non-root, read-only) → public tests → ECV decision → hash-bound human approval → byte-identical export; 7 stored jobs, working API and dashboard.
2. Real-repository evidence with independent grading: three SymPy cases, 2 unique candidates graded (1 resolved, 1 unresolved), 1 no-candidate case; every number has numerator and denominator; failures, abstentions and an exploratory rerun are separated and published.
3. A frozen, hash-chained methodology: 8 protocol manifests, budget enforcement at the HTTP boundary (0 blocked, 0 discrepancies across 79 attempts), audit chains, a documented provenance exception.
4. An honest negative result that is also a diagnosis: 0/21 usable oracles, all 20 rule-stage rejections attributable to the oracle-derivation layer (section 4).
5. Safety: 37/37 dedicated checks (29 prohibited blocked, 8 legitimate allowed, 0 executed).
6. Controlled verification experiments: 17/17 typed fixtures matched, REJECT→feedback→ACCEPT on one frozen suite, constructed mutation fixture 0/4 vs 4/4 (labelled constructed/scripted).
7. Strongest "show it" asset for the pitch: the historical SymPy 20590 SIE candidate passed **227 public tests yet was officially UNRESOLVED**, and ECV rejected it (`BUG_NOT_FIXED`).

## 3. Workstream B: oracle-derivation bottleneck

### 3.1 What the prospective diagnostics establish [Confirmed]

Across the three diagnostic-enabled attempts (21 specifications, from sanitized `verifier_diagnostics.json`):

| Validator stage | Result |
|---|---|
| schema, expression grammar | 21/21 OK |
| evidence identity (case, digest, cited by constraint, trusted kind) | 20 OK, **1 FAIL** (`IMPLEMENTATION_ONLY_EVIDENCE`) |
| span (valid, ≤512 code points) | 20/20 OK |
| **rule (span supports a registered behavioral rule)** | **20/20 FAIL** (`RULE_NOT_SUPPORTED_BY_EVIDENCE`) |
| derivation, preconditions, advisory type, baseline execution | never reached |

Further facts: zero `RULE_GROUNDING_UNCERTAIN` (the negation/alternative-wording guard rejected nothing); zero `unsupported_constraints` reported by the model in any run; 17 specs went through the single correction round and all 17 were `STILL_REJECTED`; 4 round-2 specs were generated without a further correction; 20 of the 21 specs were classified required, 1 advisory. The persisted diagnostics hold **no rule id and no span text** (sanitized by design), so *which* rule id the model chose and *why* the span did not match cannot be reconstructed from artifacts. That limits what can be confirmed.

### 3.2 What the code does [Confirmed]

- **Rule registry (`ecv_next2/rules.py`) has six rules:** `median_even`, `median_odd`, `mean_all`, `explicit_example`, `member_value`, `length_equals`. Three are text-form-specific to the toy fixtures (median/mean); the other three are `re.fullmatch` forms over the **whole span**: `f(args) returns|is|==|equals|gives value.`, `f(arg).member is value`, `len(f(args)) == n`.
- **Expected values come from trusted rule semantics, never from the model**; expected-side expressions cannot reference `result` (circular-oracle protection).
- **Typed expression language (`typed.py`):** int/float/bool/str/null/list/tuple, `arg`, `result` (actual side only), `add/sub/mul/div`, `len`, `index`, `sum/mean/min/max`, comparisons, `and/or/not`, five predicates, `member` (registry = `{name}` only), `approx`. Inputs must be literal nodes. Limits: depth 8, 64 nodes, 128-item collections, 2000 steps. No `eval`/`exec`/getattr dispatch.
- **Runner (`typed_runner.py`)** evaluates only `result`, `member(name)`, `len`, `index` on the actual side and compares by **plain scalar/list equality with a strict number/bool type check**: a repository result that is a class instance (for example a SymPy object) cannot be compared at all except through the single registered member.
- **Prompt (`prompt3.py`):** lists the rule *names* only ("narrow text forms; anything else is unsupported") and states that symbolic variables, matrices and assumption contexts are unsupported; no grammar or template is shown.
- **Correction feedback:** `controller3` reuses `ecv_next/feedback.py`, whose `supported_alternatives` use spec-1 vocabulary and contain **no entry for any `RULE_*` code**, so a rule-stage rejection reaches the model as a bare code **[Confirmed from code; effect on model behavior is a Hypothesis]**.
- **No relation for raised exceptions** (`raises`): only value relations exist.
- **Coverage/decision:** a required constraint counts only with a baseline-passing, oracle-OK, semantically valid spec citing evidence the constraint itself cites; any uncovered required or defect constraint forces `ABSTAIN: REQUIRED_CONSTRAINT_UNVERIFIED` before mutation evidence is even considered (`decision3.py`).

### 3.3 A corpus measurement (static, public snapshot code, no execution) [Confirmed]

SymPy snapshot `24562`: 801 non-test modules, 490 with doctests, **29,133 doctest prompts**.

| Doctest prompt form | Count | Share |
|---|---|---|
| statement, import or assignment (not a single expression) | 16,467 | 56.5% |
| expression but not a plain function call | 6,867 | 23.6% |
| plain call with Symbols/nested calls as arguments | 4,190 | 14.4% |
| plain call with kwargs/starargs | 760 | 2.6% |
| **single call, literal arguments, one-line output (compilable under a strict sound grammar)** | **823** | **2.8%** |
| (for comparison) single-line prose spans matching the registry's `explicit_example` form | 43 | 0.15% |

Reading: the registry's text forms essentially do not occur in real documentation (43 spans in 801 modules), while a strict doctest grammar would admit about 19 times as many examples, still only 2.8% of doctests. The gain is real but thin for SymPy, whose doctests are dominated by symbolic setup. **Do not expect ECV acceptance on SymPy tomorrow.**

### 3.4 Deliberate soundness protections vs unnecessarily narrow capabilities

| Deliberate protections (keep) **[Confirmed]** | Unnecessarily narrow implementation choices **[Confirmed in code; impact Hypothesis]** |
|---|---|
| no eval/exec; closed expression grammar; literal-only inputs | evidence-form coupling: only six regex text forms, two of them fixture-shaped |
| expected value built by trusted rule, never by the model | `fullmatch` on the entire span: doctest and code-block forms never match |
| validator extracts the span itself; model quotes never trusted | no repr/str relation, so non-scalar results (SymPy objects) cannot be asserted |
| evidence identity (case, base commit, digest) | no `raises` relation although many defects are exceptions |
| implementation-only evidence rejected as an oracle source | prompt shows rule names without grammar; correction gives no guidance for `RULE_*` |
| negation/alternative-wording guard | model never used the available `unsupported_constraints` channel |
| mandatory, evaluated preconditions; advisory ≠ required | |
| suite frozen before any candidate; abstain when coverage is incomplete | |

The semantic checks must **not** be relaxed to raise acceptance. Every proposal below widens *what the trusted compiler can recognize*, not what it will trust.

### 3.5 Evaluation of the options A–F

| Option | Enables | Evidence for necessity | Required changes | Soundness risk | Tests | Time | Before tomorrow? |
|---|---|---|---|---|---|---|---|
| **A** typed arithmetic / symbolic expressions | SymPy-object inputs and results (`Rational`, `Symbol`, `oo`) | 14.4% of doctest calls and the prospective issues need symbolic construction; the grammar excludes it by design | object model, constructor registry, canonical equality; sandbox runner redesign | high (equality semantics, assumptions) | extensive | 2+ days | **No** |
| **B** explicit I/O examples from public documentation | doctest examples as oracles via repr-equality; explicit examples in issue text | 29,133 doctests vs 43 prose forms; 823 compilable | new rule, `repr` actual node, runner op, baseline classification | medium-low (docs can be stale; mitigated by baseline execution and trust level) | ~30 | 4–5 h | **Yes, time-boxed** |
| **C** metamorphic relations | order/duplicate/scale invariants | needs independently justified applicability; nothing in prospective data requires it | transform whitelist, applicability evidence | medium (self-comparison, wrong invariants) | ~25 | 5–6 h | No |
| **D** trusted mathematical derivations | more `median`/`mean`-like rules (sum, min, max, sort, gcd) | helps toy fixtures; SymPy defects were not of this shape | per-rule regex + semantics | low per rule, but case-shaped | 4 per rule | 1 h per rule | No (risk of fixture-tuning) |
| **E** structured verifier feedback | model learns exact accepted forms, unsupported rules and missing preconditions | 17/17 corrections failed; feedback has no `RULE_*` alternatives; prompt lacks grammar | prompt3 successor, feedback successor with rule templates and span-form hints | none (does not change validation) | ~10 | 1.5–2 h | **Yes** |
| **F** deterministic compilation of evidence-backed specs | the compiler, not the model, scans evidence and emits specs from matching spans; model only classifies constraints | removes model variance in rule/span choice; aligns with "the LLM never authors oracles" | evidence scanner, spec builder, constraint linking by symbol | low if built on B's grammar | ~20 | 4–6 h | Only as a follow-up to B |

**Recommended Phase 9.1 scope (at most two):**

1. **E: grammar-aware prompt and rule-stage feedback** (1.5–2 h, no validation change).
2. **B: a versioned doctest-example rule with a repr-equality relation** (4–5 h, hard cap 5 h), implemented as a **new module** (`ecv_next4/`: `rules4.py`, `typed_runner4.py`, `prompt4.py`, `feedback4.py`, a new protocol manifest). Accepted form: one doctest prompt that is a single call of the approved symbol with `ast.literal_eval`-able positional arguments (no `eval`), followed by exactly one output line, no directives, no ellipsis, no state setup. The actual side is `repr(result)` computed inside the existing sandbox; expected is the doctest output text compared after whitespace normalization. The baseline-execution classification stays as is: passing on baseline = regression-only coverage; disagreeing with baseline is never trusted as defect coverage unless the evidence is public-issue text. Negative controls: stale doctest, nondeterministic output, side-effecting call, ellipsis, kwargs, class-valued results that do not round-trip.

Because `rules.py`, `typed.py`, `typed_runner.py` (manifest 0.2), `prompt3.py`/`controller3.py` (0.3) and the v16 worker (compat 0.8) are hash-bound and each manifest has a verifying test, **in-place edits are not allowed**; a new module plus a new manifest keeps the release verifiable. Wiring the new module into the product worker would need a new worker/app version and is **out of scope tomorrow**; Phase 9.2 validates it offline.

Disclosure to preserve research integrity: the doctest hypothesis came from diagnosing the prospective failures. The three graded cases must not be re-run and presented as independent evidence; any rerun is exploratory.

## 4. Workstream C: Superlinked integration

**Confirmed facts.**

- Embeddings `BAAI/bge-m3` (dim 1024), reranking `Qwen/Qwen3-Reranker-0.6B`, generation `deepseek-ai/DeepSeek-V4.1-Flash-1017` (set through `LLM_MODEL`, provider default `sie`). Models are checked against SIE capability discovery before use.
- **100% of provider requests go through SIE.** Across the four prospective attempts (79 HTTP attempts): 34 generation, 29 embedding, 8 rerank, 8 metadata. Roles of the generation calls: constraint extraction (1 per attempt), repair agent, verifier (2 per attempt). The successor live run: 1 embedding, 8 generation, 2 rerank.
- Pipeline (`retrieval/pipeline.py`, two modes only): `lexical` = BM25 passthrough; `sie` = BM25 top-200 candidate pool + symbol localization → embed pool (batch 32, char limit 2000, SQLite cache keyed by text hash, model and revision) → semantic top-30 → rerank → provenance-aware greedy selector → ≤12 items / ≤12,000 tokens. The design doc states this is **lexical-prefiltered, not exhaustive vector search**, a recall ceiling of about 1% of chunks (≈200 of ~42.7k).
- Evidence provenance (groups, content hashes, selection reasons) is persisted; the verifier uses a separate index on the same immutable snapshot; per-case budget controller counts every attempt.
- A structural-expansion mode exists (`retrieval_next/expand.py`, depth-1, heuristic priors) but is not part of the prospective campaign.
- `retrieval_quality()` computes Recall@K, Precision@K and MRR on synthetic fixtures; no nDCG; no retrieval measurement on real repositories exists. The public documents explicitly say no retrieval precision/recall was measured.

**Strongest evidence of SIE's contribution:** it is functionally integral (all inference, retrieval and generation) and accounted for per request; the verifier and repair agent consume SIE-ranked evidence with provenance. **There is no measured performance advantage**, and the one historical paired result points the other way (20590: lexical B0 resolved, SIE B1 unresolved; n=1, confounded by several simultaneous changes). Claim only dependence and accounting, never superiority.

### Proposed controlled retrieval comparison (Phase 9.3, do not run yet) [Proposal]

A **proxy task that needs no repair patches**: *docstring-to-definition retrieval* on one fixed public snapshot (SymPy 24562, 801 modules, same corpus and chunking).

- Queries: K = 40 public functions sampled by a seeded rule (documented docstring ≥ 15 words, unique name); query = the docstring's first sentences with the function name, module path and identifier-like tokens deterministically masked (so lexical identity matching cannot trivially win).
- Relevance (predeclared before any run, from public code only): the definition chunk of that function (grade 2) and its doctest/test chunks (grade 1), resolved by `ast`.
- Conditions on identical candidate corpus, k and token budget: **B0** BM25; **B1** BM25 pool → SIE embedding top-k (no rerank); **B2** B1 + SIE rerank; **B3** structural expansion only if B2 shows signal and time allows. Also report the **pool-recall ceiling** (relevant chunks inside BM25's top-200), which bounds B1/B2.
- Metrics: Recall@5/@10, Precision@5, MRR, nDCG@10, required-evidence coverage, context tokens, latency, request count and provider-reported usage (unknown credits reported as unknown).
- Predeclared reading: report the result whatever it is; do not tune on it; label as a proxy task, not repair performance. Bias to disclose: queries derived from docstrings favor semantic matching; labels derived from names favor lexical matching, hence the masking.
- Cost: unknown until a 3-query pilot (embedding the pools is the dominant cost); proposed cap 5,000 provider-reported credits, GO only if the pilot extrapolates under the cap. Cached embeddings are reused across conditions.

## 5. Workstream D: real-repository evaluation readiness

**Infrastructure present [Confirmed]:** snapshot preparation (`scripts/prepare_prospective_cases.py`), frozen runner with repository-aware profile selection (pytest or native), matched public-test evaluation, diagnostics persistence, budget-enforced runner v2 (`prospective-exec-0.9.4`), evaluator isolation, a separate grading driver pattern. Wall time per case: 77–114 s live; grading 2 min each plus a first-time image build (a few minutes).

**Blockers/limits [Confirmed]:** (1) the registry has 3 *unattempted reserve* cases (`sympy__sympy-12481`, `-19637`, `-24661`) selected before any outcome, all SymPy because only that environment image exists locally; (2) the protocol and manifests are frozen: using the new verifier needs a **new protocol and execution manifest** (`prospective-eval-1.0`, `prospective-exec-1.0.x`) and runner wiring (the runner binds `ecv_next3` through the compat/budget stack), roughly 3–4 h of manifest, tests and dry-runs before any paid run; (3) the likely outcome is another ECV abstention because SymPy doctests are 97% outside the compilable grammar, so a fresh run would not answer the research question; (4) results arriving the night before cannot be analyzed with the care this project applies elsewhere.

**Recommendation: NO-GO for a fresh prospective evaluation before the round; present a controlled demonstration.** GO criteria if circumstances change (all required): Phase 9.1/9.2 green by Dec 11 23:30; compile-census shows at least 3 reserve-case functions with compilable doctests *determined without outcomes*; a new frozen protocol with manifest verified offline; a credit cap set from a pilot; at least 6 h before the code freeze; rollback = leave artifacts unpublished. Evidence classes must stay separate: controlled fixtures, exploratory reruns (anything on 16886/24562/15809), fresh prospective cases (only the three untouched reserves), independent grading.

## 6. Workstream E: local demonstration reliability

- **Best authentic workflow (about two minutes):** recorded stable job `job_5bfd5d5ac54fdca5` (medianlib-demo, 35.9 s): Repair Workspace form → Job History → Overview timeline (14+ stored events, no estimated progress) → Evidence tab (7 items, provenance groups, 6 constraints) → Usage (6 SIE requests, 14,183/3,258 tokens, 819 credits) → Candidate (diff, public tests passed, reproducer reproduced) → Verification (frozen suite, ABSTAIN, bug-reproducing test absent) → Safety Center → approval panel (the recorded approval is **EXPIRED**, 60-minute expiry; the byte-identical export was recorded at the time). Use `job_aee5e74ce8b7c33e` (tallylib successor Run 2, lineage view) only as a secondary screen.
- All 7 job records exist; the backend and frontend are already up and healthy (stale since Dec 8; restart both fresh as part of the rehearsal); Docker 29.9.2 and image `patchproof-sandbox:py39` present; 25 GiB free; public demo returns 200 and serves the prospective tab; a 2:47 narrated video with captions exists as a local file.
- **Must be labelled "recorded execution (replay)":** every job screen. **Must not be presented as live:** the export (approval expired).
- Recorded views need no SIE, no Docker and no internet; only *starting a new job* needs all three. Recommendation: **no live paid run on stage** (36 s plus SIE latency and a likely ABSTAIN make it a risk without upside). If a live moment is wanted, show the health endpoint and Safety Center only.

| Failure | Fallback |
|---|---|
| SIE unavailable | recorded jobs and Research Lab work unchanged; say so |
| Docker unavailable | same (health shows unavailable; recorded views unaffected) |
| backend startup failure | public recorded demo, then the MP4 |
| internet interruption | local app and local MP4 (public demo not needed) |
| slow inference | none planned live |
| unexpected abstention | ABSTAIN is the recorded story and the thesis |
| screen-sharing issues | MP4 played locally, screenshots in `dashboard/qa-screenshots-*`, public demo on a second device |

## 7. Workstream F: judging alignment

| Criterion | Strongest evidence | Main weakness | Improvement | Show it | Value | Effort |
|---|---|---|---|---|---|---|
| 1 Problem | 20590 candidate: 227 tests pass, unresolved | problem is stated, not quantified beyond one case | open with that real card | Engineering Cases tab | high | 1 h |
| 2 Solution | working local product, frozen ECV, human gate | no prospective ECV verdict | explain abstention as design; show census | job replay | high | 2 h |
| 3 Technical innovation | frozen suites, typed oracles, hash-bound approval, honest negative result | 0 usable oracles in 21 specs | Phase 9.1 compiler + measured census | corpus table, REJECT→ACCEPT | high | 5–7 h |
| 4 Presentation | video, clear thesis | previous script predates prospective results | new 6:30 structure, rehearsed Q&A | live delivery | high | 3 h |
| 5 Demonstration | authentic stored jobs | approval expired, replay only | runbook, restart, fallbacks, rehearsal | 2-minute replay | high | 2 h |
| 6 Superlinked integration | 100% of provider calls via SIE, per-request accounting | no measured advantage | Phase 9.3 proxy comparison with predeclared design | comparison table | high | 3 h |

## 8. Seven-minute structure (6:30 of content, 30 s slack)

0:00–0:35 problem: green tests ≠ correct code, with the real 20590 card · 0:35–1:20 solution and SIE role (diagram, three models, 100% of requests through SIE) · 1:20–3:20 **recorded local demo (labelled replay)**: workspace → timeline → evidence/provenance → candidate → ABSTAIN → safety/approval · 3:20–4:20 ECV innovation: freeze-before-candidate, typed oracles, controlled REJECT→ACCEPT and 0/4→4/4 labelled constructed · 4:20–5:30 prospective results and the limitation (1/2 resolved, 0/21 oracles, ECV NOT ESTIMABLE) and what Phase 9 measured · 5:30–6:10 SIE contribution (accounting plus Phase 9.3 result if completed) · 6:10–6:30 close.

**Three fully supported claims:** (1) a real candidate passed 227 public tests and was independently unresolved, which ECV rejected; (2) safety and human control are validated and verifiable (37/37, hash-bound approval, byte-identical export, tamper-evident audit); (3) the prospective evaluation is transparent and reproducible (independent grading, frozen manifests, a diagnosed negative finding: 20/20 oracle failures at the rule stage).

**Five hardest questions.**

1. *What shows ECV works if it never evaluated a prospective candidate?* Nothing prospective yet, and we say NOT ESTIMABLE. Controlled evidence: 17/17 typed fixtures, REJECT→ACCEPT on a frozen suite, a constructed mutation fixture. The diagnosis: every one of 20 failures was at the rule stage (section 3.1).
2. *Why not let the LLM write the oracle?* An oracle derived from the model or from the implementation can encode the bug; we pay coverage for soundness, and we measured that price (0/21).
3. *What does SIE add over BM25?* Today: it is the only provider, with per-request accounting. Measured advantage: none yet; 20590 paired result favored lexical (n=1, confounded). Our retrieval has a BM25 recall ceiling; the Phase 9.3 proxy comparison is predeclared.
4. *Is 1 of 2 resolved meaningful?* No accuracy claim. Three cases, one repository, predeclared public-metadata selection, official harness, infrastructure amended after the first attempt, exploratory rerun kept separate.
5. *How safe is running untrusted repositories and prompts?* Docker without network, non-root, read-only, typed actions, 37/37 validation, human gate. Limits: single-user localhost, resource limits verified by configuration only, prompt injection mitigated not solved, audit logs tamper-evident not tamper-proof.

## 9. Ranked improvement matrix

Scale 1–5, **higher is better for every column**: judging relevance (JR), technical value (TV), demonstration value (DV), feasibility (F), research integrity (RI), implementation risk (IR, 5 = lowest risk), time (T, 5 = least time). Scores are my judgement under these assumptions: about 10 working hours remain, no paid inference is needed except 9.3, and the release must stay intact. Sum is out of 35.

| Rank | Improvement | JR | TV | DV | F | RI | IR | T | Sum |
|---|---|---|---|---|---|---|---|---|---|
| mandatory | preservation: tag, branch, no push to `main` | 1 | 1 | 1 | 5 | 5 | 5 | 5 | 23 (enabler, do first) |
| 1 | demo reliability pack and runbook | 5 | 2 | 5 | 5 | 5 | 5 | 4 | 31 |
| 2 | new 7-minute script, updated DEMO_SCRIPT, Q&A sheet | 5 | 2 | 4 | 5 | 5 | 5 | 4 | 30 |
| 3 | oracle-coverage census as a reproducible artifact | 4 | 4 | 3 | 5 | 5 | 5 | 4 | 30 |
| 4 | SIE proxy retrieval comparison (9.3) | 5 | 4 | 4 | 3 | 4 | 3 | 3 | 26 |
| 5 | E: grammar-aware prompt and feedback | 3 | 3 | 2 | 4 | 5 | 4 | 4 | 25 |
| 6 | B: doctest example rule (versioned module) | 4 | 5 | 3 | 3 | 4 | 3 | 2 | 24 |
| 7 | fresh prospective evaluation on reserves | 4 | 4 | 3 | 1 | 4 | 1 | 1 | 18 |
| 8 | C: metamorphic relations | 3 | 3 | 2 | 2 | 3 | 2 | 2 | 17 |
| 8 | live paid repair on stage | 3 | 1 | 4 | 2 | 3 | 1 | 3 | 17 |
| 9 | A: symbolic expression support | 3 | 4 | 2 | 1 | 3 | 1 | 1 | 15 |
| deprioritized | frontend redesign, new agent frameworks, public backend, authentication, multi-language, broad refactors, large benchmarks | | | | | | | | not scored |

Priority-adjusted order (your stated priorities: innovation, then measured SIE contribution, then demo reliability, then preservation): preservation (enabler) → 9.1 (E + B) → 9.2 → 9.3 → 9.5 → 9.6 → 9.7, with items 1–3 running in parallel with the waiting time of the others. B ranks lower on raw score because of time and risk, but it is the only substantive technical improvement reachable; it is gated (below).

## 10. Plans

**Minimal viable finalist plan (guaranteed value, little risk):** preservation; oracle-coverage census artifact; E (feedback/prompt); SIE proxy comparison if the pilot passes; demo runbook with restarts and fallbacks; new script and Q&A; evidence freeze. Story: "we diagnosed the bottleneck down to one validator stage, measured the expressibility gap, and kept the verifier sound."

**Optional stretch:** B (doctest rule) with controlled validation and a doctest-bearing fixture demonstrating ACCEPT and REJECT; F follow-up; a labelled exploratory (not confirmatory) offline dry-run of the compiler over the three reserve cases' *public* snapshots to count compilable doctests (no model, no grading).

## 11. Phase 9 implementation plan

Clock: now Fri Dec 11 ~16:45 IST. **Hard stopping rule: all experimental work stops Sat Dec 12 12:00 IST; evidence and release freeze 12:00–13:00; 13:00–18:00 (five hours, at least three guaranteed) is presentation, rehearsal and demo checks only.** Checkpoints: Fri 23:30 (9.1/9.2 gate), Sat 08:00 (start), Sat 10:30 (9.3 gate), Sat 12:00 (hard stop).

| Phase | Objective and scope | Files (new unless noted) | Time | Depends on | Acceptance | GO/NO-GO | Rollback | Evidence | Criteria |
|---|---|---|---|---|---|---|---|---|---|
| **9.1** targeted verifier improvements (Fri 17:15–22:00) | E and B as new versioned modules; no frozen file edited | `src/patchproof/ecv_next4/{rules4,typed_runner4,prompt4,feedback4,protocol4}.py`, `ecv_next4/protocol_manifest_0_9.json`, `tests/unit/test_ecv_next4.py` | 4.5 h (E 2 h, B capped 4 h) | tag and branch | all new tests pass; existing manifest tests still pass; ruff clean; negative controls reject; no `eval`/`exec` | at 20:00: E done and B grammar parser green, else drop B and keep census only | delete branch; nothing merged | tests, manifest digest, design note | 3, 2 |
| **9.2** controlled verification validation (Fri 22:00–23:30) | scripted-provider tests, doctest fixture with good and bad patches, census over snapshots; baseline-execution classification in the sandbox | `scripts/census_oracle_coverage.py`, `tests/fixtures/doctest_fixture/`, `evidence`-style JSON in a non-published folder first | 1.5 h | 9.1 | ACCEPT only for the good patch, REJECT for the bad, ABSTAIN when coverage is incomplete; census reproducible byte-for-byte | 23:30 gate: pass → continue, fail → freeze at E/census only | revert branch to tag | census table, controlled results | 3 |
| **9.3** SIE retrieval contribution (Sat 08:00–10:30) | predeclare queries and labels, 3-query pilot, then K = 40 comparison B0/B1/B2 (B3 optional) | `scripts/retrieval_compare.py`, `docs/` protocol note frozen before run | 2.5 h | cost pilot | metrics for all conditions with identical corpus/k/budget; usage reported with unknowns | GO only if pilot extrapolates under 5,000 credits and 9.1/9.2 are not mid-flight | discard results; claims stay "dependence only" | results JSON, report | 6 |
| **9.4** conditional fresh prospective evaluation | **NO-GO by default** (section 5); controlled demonstration instead | none | 0 | all GO criteria | n/a | recommended NO-GO | n/a | statement of non-run in the report | 2, 3 |
| **9.5** demo reliability and presentation (Sat 10:30–12:00, then rehearsal blocks) | runbook, fresh restart of backend/frontend, fallback drill, new script, Q&A | `docs/FINALIST_RUNBOOK.md`, `DEMO_SCRIPT.md` update | 1.5 h before freeze plus rehearsal | none | full replay run twice without error; all fallbacks tested once | continuous | n/a | runbook | 4, 5 |
| **9.6** finalist release and evidence freeze (Sat 12:00–13:00) | register new evidence, update README/SUBMISSION/dashboard text only for results that exist, decide merge to `main` (Vercel auto-deploys) | docs and evidence only | 1 h | 9.1–9.3 outcomes | tests for touched code pass; claims audit; manifests verify | merge only if all green; otherwise leave on branch | do not merge | updated evidence manifest | all |
| **9.7** rehearsal and technical Q&A (Sat 13:00–18:00) | three timed run-throughs at 6:30, Q&A drill, device and network check | none | ≥3 h (5 h available) | 9.5 | two consecutive runs ≤ 6:45 | n/a | fall back to MP4 and public demo | rehearsal notes | 4, 5 |

## 12. Time and resource estimates

Paid inference: 9.1, 9.2, 9.5–9.7 none; 9.3 capped at 5,000 provider-reported credits after a pilot (for scale, the whole prospective campaign reported 9,070 credits over 79 attempts); credits are never converted to dollars. Docker and CPU only otherwise. Disk 25 GiB free is sufficient.

## 13. Risks and stopping rules

1. **B overruns** → hard cap and 20:00/22:00 gates; fallback is the census plus E.
2. **Scope creep into frozen files** → any diff in `ecv_next2`, `ecv_next3`, `compat_next`, `budget_next`, `product_next`, `prospective_exec` or `prospective/` stops the phase.
3. **Accidental production deploy** → no push to `main` before the 9.6 decision.
4. **Claim inflation** → no ECV effectiveness, SIE superiority or accuracy claim without its own measured artifact.
5. **Demo fragility** → restart servers, rehearse the replay, never click approve/export/start in front of judges.
6. **Fatigue** → nothing new after 12:00.
7. **Same-repository limitation** → all prospective results remain SymPy-only.

## 14. Decisions requested

1. Approve the preservation actions (annotated tag on `215a82c`, lightweight tag on `5b27fbe`, branch `phase9/finalist`, no push to `main` during Phase 9).
2. Approve Phase 9.1 = E + B (versioned module, B capped at 4 h, abandoned at the 22:00 gate).
3. Approve the 5,000-credit cap and pilot-first rule for 9.3, or choose to skip 9.3.
4. Confirm NO-GO for 9.4 (controlled demonstration instead).
5. Confirm the hard stop (Sat 12:00 IST for experiments; 13:00–18:00 presentation only).
6. Confirm that the three graded cases are never rerun as fresh evidence and that the origin of the doctest idea (diagnosis of the prospective failures) is disclosed in any write-up.
7. Decide whether to restart the Dec-8 backend/frontend now or only during the 9.5 rehearsal.

## 15. Limitations of this audit

Persisted diagnostics do not store rule ids or span text, so the exact cause of each rule-stage failure is a hypothesis; the doctest census is static (no execution, one snapshot) and measures grammar fit, not oracle correctness; the effect of the missing correction guidance on model behavior is unverified; the SIE comparison design is untested and its cost unknown until a pilot; the full test suite, Docker-based tests and live SIE were not exercised in this phase.
