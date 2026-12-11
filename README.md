# PatchProof

**Workflow:** Fixing a reported bug in a Python repository: engineers read the issue, find the cause, patch it, and check that the patch is right. PatchProof automates the investigation and repair, and checks the patch before a human decides to ship it.
**Input:** A public GitHub repository URL (optional ref or commit) and a plain-language defect description, from the website or API; the repository is frozen into an immutable snapshot.
**Action:** The agent retrieves evidence with Superlinked SIE, reproduces the defect, and produces a candidate patch in an isolated sandbox workspace through typed tool actions; it never touches the original repository, commits or pushes. A human approves the export of the exact patch bytes.
**Proof:** Frozen counterexamples, public tests and mutation analysis give a deterministic ACCEPT, REJECT or ABSTAIN; hash-chained audit records; SWE-bench grading outside the loop on three real SymPy cases (1 of 4 graded candidates resolved); and one live toy-fixture run with a hash-verified, human-approved export.

## Finalist release (post-selection improvements)

PatchProof has three release identities. The **original submission** (tag `inferathon-submission-original`, 5b27fbe) and the **qualifying release** (tag `inferathon-qualifying-release`, 215a82c, equal to `main`) are unchanged. The **finalist release** (branch `phase9/finalist`, tag `v0.9.0-finalist`) adds improvements made *after* selection as a finalist; **the Phase 9 experiments described here were not part of the original submission.**

**Problem and value.** Green tests don't always mean correct code: in historical SymPy case 20590 a candidate passed 227 of 227 public tests yet was independently unresolved, and PatchProof's verifier rejected it (one case, not a rate). PatchProof retrieves evidence with Superlinked SIE, builds independent frozen checks from that evidence, abstains when it cannot verify, and requires explicit human approval before any export.

**Added in the finalist release**
- Verifier `ecv-next-expressibility-0.4`: strict static documentation-example oracles (regression coverage only), grammar-aware prompt and feedback, fail-closed validation. Frozen predecessors are unchanged.
- A **Finalist Evidence** tab in the Research Lab (11 tabs now) and a read-only, recorded **presentation mode** (`#/present`), including a recorded replay of an existing local job (its approval is shown as expired; nothing is renewed or exported).
- Credential-free, network-denied validation tooling, added after a disclosed experiment-isolation incident (`docs/PHASE9_INCIDENT_REPORT.md`).

**Measured results (controlled constructed fixtures or proxies; denominators and limits in [`FINALIST.md`](FINALIST.md))**: 7/7 mandatory deterministic scenarios matched; scripted documentation oracles 0/8 under 0.3 vs 8/8 under 0.4; 23/23 invalid inputs failed closed; on constructed mutants public tests detected 2 of 6 and public plus documentation tests 5 of 6; in a corrected live-model test 0/12 incorrect acceptances. A retrieval proxy (24 queries) gave Recall@5 0.875 (BM25), 1.000 (SIE embeddings), 0.917 (full SIE pipeline) and MRR 0.823, 0.882, 0.803: the full pipeline did **not** beat BM25 on MRR. A static census found 390 of 28,994 documentation examples (about 1.35%) parser-compatible; this is not verified oracle coverage.

**Limitations.** Prospective verifier effectiveness is **not estimable** (0 ECV evaluations across 4 attempts; 3 real cases, 2 candidates graded, 1 resolved). The live-model tests used constructed fixtures with module identity and evidence offsets supplied and showed no shared-grammar prompting improvement. No significance tests; no repair-success claim. Reported credits (authorized Phase 9: 4,629; unauthorized incident: about 1,263) are provider-reported, not verified charges.

**Try it.** Local: `cd dashboard && npm run dev`, open `#/research/finalist` or `#/present/1`. Static/offline: see [`FINALIST.md`](FINALIST.md) and `docs/FINALIST_DEMO_RUNBOOK.md`. Details: [`docs/FINALIST_RELEASE_NOTES.md`](docs/FINALIST_RELEASE_NOTES.md), `evidence/finalist/`.

## Live Demo & Deployment

[![Live Demo](https://img.shields.io/badge/Live_Demo-PatchProof-2DD4BF?style=for-the-badge&logo=vercel&logoColor=white)](https://patch-proof-red.vercel.app/)
[![GitHub](https://img.shields.io/badge/GitHub-Source_Code-181717?style=for-the-badge&logo=github)](https://github.com/Arya185/PatchProof)

**Public Interactive Demo:** https://patch-proof-red.vercel.app/

PatchProof is available in two execution modes:

| Feature | Public Demo | Local Execution |
|---|---|---|
| Interactive Research Lab | Available | Available |
| Historical SWE-bench Results | Available | Available |
| Recorded Repair Workflows | Available | Available |
| Evidence and Verification Analysis | Available | Available |
| Security and Budget Analysis | Available | Available |
| Custom Repository Import | Disabled | Available |
| Autonomous Software Repair | Disabled | Available |
| Live Superlinked SIE Inference | Disabled | Available |
| Docker-Isolated Execution | Disabled | Available |
| Human-Approved Patch Export | Recorded Evidence | Available |

### Public Interactive Demo

The Vercel-hosted demonstration provides an interactive interface
for exploring actual recorded experiments and engineering outcomes.

- Three historical engineering cases from real SymPy repositories.
- Evidence retrieval and provenance analysis.
- Candidate patch generation and verification outcomes.
- Historical benchmark results and experimental limitations.
- Live successor experiment results.
- Human-approved patch export demonstration.
- 37/37 successful security validation checks.
- Inference usage and budget enforcement analysis.
- Controlled counterexample-guided repair revision experiments.

All displayed experimental outcomes are derived from recorded
execution artifacts. The public demonstration does not simulate
live inference, fabricate repair outcomes or execute repository code.

### Full Local Execution

The complete autonomous repair system is available through the
local installation documented in this repository.

The local backend supports repository ingestion, Superlinked SIE
inference, evidence-guided repair, Docker-isolated testing,
counterexample verification, bounded repair revision and
human-controlled patch export.

After completing the documented dependency, Docker and environment
configuration steps, start the backend:

```bash
python -m uvicorn patchproof.api.app_v16:default_app \
  --factory --host 127.0.0.1 --port 8000
```

In a separate terminal, start the frontend:

```bash
cd dashboard
npm ci
npm run dev
```

### Deployment Architecture

| Component | Technology | Deployment |
|---|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS | Vercel |
| Backend | Python, FastAPI | Local |
| Inference | Superlinked Inference Engine | Cloud API |
| Execution Sandbox | Docker | Local |
| Verification | ECV and mutation-informed testing | Local |
| Research Evidence | Curated JSON artifacts | Vercel |
| Audit Trail | Hash-chained execution records | Local |

### Security-Conscious Deployment

The public deployment intentionally operates in a read-only,
recorded demonstration mode.

Because PatchProof executes repository code and consumes paid
inference resources, unrestricted public execution is not enabled.
The full execution environment remains local to preserve credential
confidentiality, execution isolation and inference-budget control.

No inference credentials, private evaluator artifacts or live
execution endpoints are required by the public frontend.

> The public demo presents reproducible experimental evidence.
> Full autonomous engineering functionality is available through
> the local execution environment.

## PatchProof

**Evidence-Guided Adversarial Verification for Autonomous Software Repair**

> Green tests don't always mean correct code.

Geek Room × Superlinked Infer-a-thon · Track 2: Agentic Engineering

![PatchProof Repair Workspace (real local application)](dashboard/qa-screenshots-final/01-repair-workspace.png)

## Workflow

PatchProof is a local-first software repair application. A user gives it a public Python repository and a bug description; it investigates, repairs, challenges its own patch, and hands over the exact patch bytes only after human approval.

1. Import a public GitHub repository (hardened, size-capped acquisition).
2. Create an immutable, SHA-256-recorded snapshot (no Git metadata, no symlinks).
3. Retrieve relevant engineering evidence through Superlinked SIE.
4. Extract behavioral constraints from that evidence.
5. Prepare verification specifications and freeze the suite before any candidate exists.
6. Reproduce the reported defect.
7. Generate a candidate patch in an isolated workspace.
8. Execute the public tests.
9. Evaluate counterexamples and mutation adequacy.
10. ECV **accepts, rejects or abstains**; it never guesses.
11. Require human approval (an uncertified candidate also needs an explicit risk acknowledgement).
12. Export the exact approved patch bytes, bound to the job, snapshot and candidate hash.

## Input

- A public `https://github.com/<owner>/<repo>` URL.
- An optional branch, tag or full commit SHA.
- A defect description in plain language.
- A restricted Python environment: Python 3.9 sandbox with pytest and no third-party dependencies (repositories declaring other dependencies are reported as unsupported). No private repositories and no ZIP uploads.

## Action

The repair agent acts only through typed, state-gated actions: read, list and search files, retrieve evidence, look up symbols, create a reproducer, propose or finalize a patch, or abstain. There is no shell, no network and no direct file write. Repository tests run in a Docker sandbox (no network, read-only root, non-root user, dropped capabilities, memory and process limits, job-only mounts). Edits are applied to a **disposable candidate workspace**, never to the imported snapshot, an original checkout or a shared repository. PatchProof never applies a patch to your repository, commits, pushes or opens pull requests; it can only hand you the approved patch file.

## Proof

Two kinds of evidence, kept separate and never pooled.

**Historical research (frozen; three real SymPy cases, repositories well above 50,000 lines)**

| Item | Result |
|---|---|
| Cases | 3 (SymPy 20590, 12419, 18199) |
| Repair attempts | 8 |
| Candidates generated | 4 (one case produced none) |
| Officially graded by SWE-bench (separate, one-shot, outside the loop) | 4: **1 resolved, 3 unresolved** |
| Conservative repair yield | 1 resolved of 8 attempts (descriptive) |
| Historical ECV candidate verification | 2 of 4 candidates: **1 REJECT, 1 ABSTAIN, 0 ACCEPT** |
| Historical false-acceptance rate | unavailable (nothing was accepted), not zero |
| Synthetic scripted verification fixture | 5 of 5 eligible mutants killed, 1 killed only by ECV tests (a scripted fixture, not an autonomous result) |

We make no claim of retrieval superiority, statistical significance, or that ECV improved repair success. Details: [FINAL_BENCHMARK_REPORT](docs/FINAL_BENCHMARK_REPORT.md). Curated, publication-safe evidence derivatives with a provenance manifest are in [evidence/](evidence/README.md); the full original research artifacts stay private.

**Prospective evaluation (three new SymPy cases; separate from the historical results above; see [PROSPECTIVE_EVALUATION_REPORT](docs/PROSPECTIVE_EVALUATION_REPORT.md))**

Frozen `prospective-eval-0.9` (execution manifest chain through `prospective-exec-0.9.4`): three distinct cases, **four executions** (three original prospective attempts plus **one exploratory rerun** of 16886 after an infrastructure fix). The four executions are not four independent cases.

| Item | Result |
|---|---|
| Candidate generation (original attempts) | 2/3 (15809: agent abstained, no candidate; not finalized) |
| Unique candidates independently graded (SWE-bench Verified harness, one-shot, outside the loop) | 2 (the identical 16886 patch from the original attempt and the rerun was graded once) |
| Independent outcome | **1 resolved (16886), 1 unresolved (24562)**; 0/2 grading infrastructure failures |
| Resolution among graded unique candidates | 1/2 (descriptive; not general repair accuracy) |
| Conservative yield over the three original cases | 1/3 |
| Matched public-test availability | 1/3 original attempts, 2/4 all attempts |
| Frozen verification suites / prospective ECV verdicts | **0/4 and 0/4** (ECV abstained at preparation every time; ECV effectiveness, sensitivity, specificity, false-acceptance rate and mutation improvement are NOT_ESTIMABLE) |
| Oracle bottleneck | 21 specifications generated, 21 schema-valid, 20 evidence-and-span grounded, **0 usable oracles**; 20 rejected `RULE_NOT_SUPPORTED_BY_EVIDENCE`, 1 `IMPLEMENTATION_ONLY_EVIDENCE`; required-constraint coverage 0/18 |

Evidence grounding is distinct from trusted oracle derivation: the specifications cited real evidence, but none could become a usable verification oracle. We therefore do **not** claim that ECV improved repair accuracy or prevented an incorrect repair in the prospective campaign. Browse it in the Research Lab (**Prospective Evaluation** tab) or in `evidence/prospective/`.

**Live product validation (one controlled toy fixture, not a benchmark)**

Repository `https://github.com/Arya185/medianlib-demo` at commit `8db22c4dd58669318c90bbec14c590bed1f81064` (a tiny package whose `median` is wrong for even-length input). One paid repair submitted from the website and run by a real subprocess worker, job `job_5bfd5d5ac54fdca5`:

| Item | Result |
|---|---|
| Duration / SIE usage | 35.9 s; 6 requests, 14,183 input and 3,258 output tokens, 819 credits |
| Repair agent | 3 requests, 8 authorized tool executions, 0 invalid or blocked actions, 1 attempt |
| Evidence / constraints | 8 evidence items, 6 constraints |
| Public tests | passed |
| Independent fixture check | passed (a separate trusted check never shown to the agent) |
| ECV | **ABSTAIN** (`REQUIRED_CONSTRAINT_UNVERIFIED`): the frozen suite held 3 regression tests and 0 bug-reproducing tests |
| Mutation | 3 of 3 eligible mutants killed; 0 additional ECV-only kills |
| Human step | explicit review and uncertified-risk acknowledgement; authenticated export |
| Export | downloaded file byte-identical to the frozen candidate, SHA-256 `b4b277ab0bee13e35684f63a512bbebb19b7f38427c2fb2ee10d395100b6c6bd` |
| Safety | 0 policy violations; original repository unchanged |
| Classification | `FULL_WORKFLOW_VALIDATED_UNCERTIFIED` |

ECV did **not** certify this candidate; the separate fixture check established correctness for this example only. One run on one toy repository says nothing about general repair ability. No dollar cost is claimed (the credit-to-dollar rate is unverified).

![Completed live job](dashboard/qa-screenshots-final/04-completed-live-job-overview.png)
![Actual candidate diff](dashboard/qa-screenshots-final/05-live-Candidate.png)
![ECV abstention](dashboard/qa-screenshots-final/05-live-Verification.png)
![Persisted active approval with export available (taken after a reload; not the transient download message)](dashboard/qa-screenshots-final/09-approved-state-active-approval-export-available.png)

## Experimental successor engine (ECV Successor)

Selectable explicitly in the Repair Workspace (**Stable** is the default; **ECV Successor** is experimental, development-only). It adds typed behavioral grounding, a frozen verification suite prepared before any candidate exists, bounded verification-guided revision (maximum three candidates), and one shared inference budget enforced at the HTTP boundary. Every number below is a recorded result with its evidence class; classes are never pooled.

**Recorded live successor experiments (one tiny public fixture, `Arya185/tallylib`, 6 files; exploratory, not a benchmark)**

| | Run 1 (`LIVE`, protocol budget-0.7) | Run 2 (`POST-SMOKE EXPLORATORY`, protocol compat-0.8) |
|---|---|---|
| Outcome | `LIVE_SUCCESSOR_NO_CANDIDATE` | `LIVE_SUCCESSOR_UNCERTIFIED` |
| Specifications generated / grounded | 9 / 1 (6 `INVALID_EVIDENCE_SPAN`) | 9 / 1 (0 `INVALID_EVIDENCE_SPAN`) |
| Required constraints covered | 1 of 3 (2 uncovered) | 1 of 3 (2 uncovered) |
| Invalid repair actions / executed tools | 5 / 0 | 2 / 8 |
| Candidate | none | 1 frozen candidate |
| Public tests | NOT_RUN | verified |
| ECV decision | NOT_RUN | **ABSTAIN** (`REQUIRED_CONSTRAINT_UNVERIFIED`) |
| Mutation | NOT_RUN | NOT_RUN |
| Independent correctness | NOT_RUN | **PASSED** (exact frozen candidate; separate from ECV) |
| Provider HTTP attempts | 13 | 13 |
| Reported credits | 803 (2 calls reported none: unknown) | 908 (2 calls reported none: unknown) |
| Duration | 25.6 s | 31.6 s |

Run 2 was informed by Run 1 and is a descriptive before/after on the same fixture: no causal claim, no success rate, no false-acceptance rate. The candidate was **not** approved or exported; approval would require an explicit risk acknowledgement because ECV abstained. Whether the model used quotation grounding in Run 2 was not recorded. The live runs did not exercise the revision loop or mutation verification.

**Controlled scripted experiments (`SCRIPTED`: scripted provider behavior with real local parsers, validators, Docker sandbox and scheduler; not live model results)**

| Experiment | Recorded result |
|---|---|
| Typed verifier fixtures (17) | 17 of 17 matched expectation: 6 ACCEPT, 3 REJECT, 6 ABSTAIN, 2 NOT_RUN |
| REJECT to ACCEPT revision | defective candidate rejected, feedback, corrected candidate accepted against the same frozen suite |
| Constructed mutation fixture | 4 eligible mutants (common denominator): public tests killed 0, combined verification 4 (constructed fixture; not general mutation-detection evidence) |
| Compatibility recovery | observed invalid `inspect_batch` shape recovered through bounded feedback; invalid-action limit unchanged at 5 |
| Budget exhaustion | no provider call dispatched after the limit; authorised attempts equal calls seen by the scripted transport |

**Real security validation (`sec-validation-1.0`, real policy, real Docker probes and real API code; API candidates are scripted fixtures):** 37 of 37 expected outcomes: 29 prohibited operations blocked, 8 legitimate operations allowed, 0 prohibited operations executed, 0 legitimate operations wrongly denied, 0 integrity failures, 5 of 5 audit chains verified. Memory and process limits were verified by configuration inspection only; resource exhaustion was not tested. Not a multi-tenant or production security claim. (The earlier counting-stub demonstration is historical and is not the headline evidence.)

**Global inference budget (`patchproof-next-budget-0.7`):** 3 candidates, 2 verifier generations (0 after freeze), 20 logical generations, 60 HTTP attempts including retries and metadata, 100,000 input-token reservations, 12,000 output-token reservations and consumption, 600 s deadline, 2 retries per request, 0 job retries, 15,000-credit soft target. The input reservation is a conservative byte-based heuristic, not exact token counting or a proven bound; credits are provider-reported usage, not verified billing, and the target is not a financial cap.

**Evidence categories:** A historical real-repository evaluation · B stable live product demonstration · C successor live exploratory experiments · D controlled scripted verification experiments · E real security validation · F inference budget validation · G regression and browser QA · H original prospective evaluation · I exploratory prospective rerun · J independent grading. 839 non-live tests passed in the last recorded full run (1 paid opt-in test skipped); this is a software test count, not a repair benchmark. Browse them all in the Research Lab (Final Evidence, Prospective Evaluation, Live Successor Experiments, Security and Budget). The 839 count predates the prospective campaign; the latest counts, including the public-only checkout result, are in [PHASE8_15_STATUS](docs/PHASE8_15_STATUS.md).

## Why Superlinked SIE is central

| Role | Model |
|---|---|
| Embeddings (semantic code and documentation retrieval) | `BAAI/bge-m3` |
| Reranking (evidence ranking) | `Qwen/Qwen3-Reranker-0.6B` |
| Generation (constraint extraction, verification specifications, repair-agent reasoning and actions) | `deepseek-ai/DeepSeek-V4.1-Flash-1017` through SIE |

Retrieval is lexical prefiltering, then semantic retrieval and reranking, with provenance grouping. The same evidence feeds both sides: the repair agent sees ranked evidence, while a separate verifier uses the same SIE stack to extract behavioral constraints and write counterexample specifications that are frozen before any patch exists. Constraint extraction is done through generation; no native SIE extraction endpoint is used or claimed. Historical retrieval numbers (for example 25,021 indexed chunks narrowed to 12 reranked chunks on one SymPy case) are stage sizes, not precision or recall.

## Architecture

```mermaid
flowchart LR
  UI[React website] -->|local session token| API[FastAPI 127.0.0.1]
  API --> Q[Job scheduler: one active job]
  Q --> W[Separate worker process]
  API --> ING[Hardened GitHub ingestion]
  ING --> SNAP[(Immutable snapshot + SHA-256)]
  W --> SNAP
  W --> RET[Evidence retrieval]
  RET <--> SIE[Superlinked SIE: bge-m3, Qwen3 reranker, generation]
  W --> ECV1[ECV preparation: constraints, specs, frozen suite]
  ECV1 <--> SIE
  W --> AG[Repair agent: typed actions]
  AG <--> SIE
  AG --> SB[Docker sandbox: no network, non-root, job-only mounts]
  AG --> CAND[(Isolated candidate + frozen SHA-256)]
  CAND --> ECV2[ECV verification: public tests, counterexamples, mutants]
  ECV1 --> ECV2
  ECV2 --> DEC{ACCEPT / REJECT / ABSTAIN}
  DEC --> UI
  UI -->|explicit approval, risk acknowledgement| APP[Hash-bound approval, 1 h expiry, revocable]
  APP --> EXP[Authenticated export of exact approved bytes]
  W -.records.-> AUD[(Hash-chained audit logs)]
  APP -.records.-> AUD
  UI --> LAB[Research Lab: recorded historical results]
  GRADE[[SWE-bench grading: separate, one-shot, never fed back]] -.outside the loop.- LAB
```

## Safety and human oversight

Restricted Docker execution; no sandbox network; non-root; path restrictions and protected files; one active job; provider credentials only in the trusted worker; hash-chained audit logs (tamper-evident, **not** tamper-proof or independently anchored); human approval bound to the job, snapshot, candidate hash and ECV decision, expiring after one hour and revocable; ECV REJECT, NOT_RUN and no-candidate jobs are never exportable; approval never changes the ECV decision. The local session token is a capability for one user, not multi-user authentication. Prompt injection is mitigated (typed actions, policy checks, untrusted-data labelling), not solved. See [PRODUCT_THREAT_MODEL](docs/PRODUCT_THREAT_MODEL.md).

![Product Safety Center](dashboard/qa-screenshots-final/12-product-safety-center-corrected.png)
![Research Lab](dashboard/qa-screenshots-final/10-research-lab-overview.png)
![Benchmark Analytics](dashboard/qa-screenshots-final/13-research-benchmark-analytics.png)

## Public interactive demo (recorded, static)

A static build in demo mode (`VITE_DEMO_MODE=true`) needs **no backend**: it opens on a Recorded Demo page and keeps every Research Lab tab (historical SymPy cases, benchmark denominators, both successor runs, scripted revision, real security validation, inference budget) and a recorded Safety Center. It is a *recorded demonstration*, not live repair: repository import, repair jobs, cancellation, approval, revocation, export, session setup, polling and SSE are disabled and no request is made to any API. Live autonomous repair requires the local installation below.

- Build locally: `cd dashboard && npm ci && npm run build:demo && npx vite preview` (serves `dist/`).
- Vercel: import the repository, Framework Preset **Vite**, Root Directory `dashboard`, Install Command `npm ci`, Build Command `npm run build:demo` (equivalent to `VITE_DEMO_MODE=true npm run build`), Output Directory `dist`; optionally set the environment variable `VITE_DEMO_MODE=true`. `dashboard/vercel.json` carries the same settings; no SPA rewrite is needed (hash routing) and no backend proxy is used.
- Repository: <https://github.com/Arya185/PatchProof> · Recorded demo: <https://patch-proof-red.vercel.app/>. The recorded demo is a static build of this repository's `dashboard/` directory (`VITE_DEMO_MODE=true`); the **Prospective Evaluation** tab is part of that source, and a deployment built before this commit will not show it.

## Quickstart (local, single user)

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pip install -r requirements-product.txt          # fastapi, uvicorn, httpx
cp .env.example .env                              # then set SIE_API_KEY (never commit .env)
patchproof doctor && patchproof sandbox build     # needs Docker
LLM_MODEL=deepseek-ai/DeepSeek-V4.1-Flash-1017 python -m uvicorn patchproof.api.app_v16:default_app --factory --host 127.0.0.1 --port 8000   # Stable is the default engine; api-1.3 (app_v13) still works for stable-only use
cd dashboard && npm ci && npm run dev             # http://127.0.0.1:5173 (proxies /api to port 8000)
```
The Research Lab reads the committed, sanitized `dashboard/public/data/dashboard.json`; regenerating it with `scripts/build_dashboard_data.py` and the full protocol verification need the private original research artifacts, which are not in this repository. Tests: `pytest tests` (the paid opt-in test stays skipped); `cd dashboard && npm test && npx tsc --noEmit && npm run build`. Integrity: `patchproof ecv protocol originals && patchproof ecv protocol verify`. Never re-run grading on the existing frozen candidates. A public demo repository is at `https://github.com/Arya185/medianlib-demo`. Starting the API never starts inference; each job is a paid SIE run with fixed caps (15,000 output tokens, 40 requests, 10 minutes).

## Reproducibility

- Fresh clone: `pip install -e ".[dev]"`, `pytest tests -q --ignore=tests/live` (needs Docker for the sandbox tests; the Phase 8.14 research-tree run (historical, not the current release result) was 933 passed, 1 failed, 1 skipped; a clean public-equivalent checkout, validated in Phase 8.15, gave 901 passed, 17 failed, 22 skipped (80/80 of the prospective validation tests pass when their private inputs are supplied read-only, reported separately), because 17 frozen prospective-validation tests need private baseline snapshots and recorded ledgers, see [PHASE8_15_STATUS](docs/PHASE8_15_STATUS.md)), `cd dashboard && npm ci && npm test && npm run build`.
- The Research Lab renders from committed curated data only: `dashboard/public/data/dashboard.json` (historical) and `dashboard/public/data/lab.json`, which is built from the curated `evidence/` package by `scripts/build_final_evidence.py` (source hashes are provenance references to private originals that are not published).
- The prospective block of `lab.json` and `evidence/prospective/` are built from private originals by `scripts/build_prospective_evidence.py` (run after `scripts/build_final_evidence.py`); a fresh clone renders them from the committed files. Do not re-run the prospective campaign or its grading: the cases are graded and a rerun would not be independent evidence.
- Live runs need your own SIE credentials and Docker; they are not required to inspect the recorded results.

## Limitations

- Prospective campaign: three cases, four executions (one exploratory rerun, one patch graded once); 1 of 2 graded unique candidates resolved, which is not a repair-accuracy estimate; no frozen suite and no ECV verdict in any attempt, so ECV effectiveness is unestablished; the oracle-derivation limitation (0 usable oracles in 21 specifications), an exception-aware reproduction limitation (15809), missing verifier diagnostics for the first attempt, an infrastructure amendment after the first attempt, one incomplete case (15809) and 8 provider calls without credit reports.
- One historical candidate resolved of four; ECV never accepted a historical candidate; the one correct historical candidate was left uncertified.
- Counterexample preparation is limited: on several cases it produced no usable bug-reproducing test, and in the live run it again lacked one.
- No demonstrated retrieval superiority; three cases, one run per arm; no significance claims.
- Historical (SWE-bench graded) and live (toy fixture, independently checked) results are different kinds of evidence and are not combined; scripted synthetic results are not autonomous results.
- The live validation is one run on one toy repository; an independent correctness oracle exists only for that fixture.
- Only public GitHub Python repositories without third-party dependencies; single user; localhost only.
- Limited outcome exposure occurred once while investigating a grading-guard message, and the final aggregation manifest was created after the existing grading records.
- Historical patches were applied by hardened host-side `git apply` into a disposable workspace.
- Successor engine: two live runs on one tiny fixture; development-informed; ECV abstained on the one candidate (2 of 3 required constraints, both public-test constraints, remain uncovered); mutation verification and the revision loop were not exercised live; the live fixture does not meet the 50,000-line requirement (the historical SymPy cases do).
- Not production-ready; localhost, single user; input-token and credit controls are heuristic/soft as described above.
- PatchProof does not claim to be the first system to combine evidence retrieval, verification and mutation analysis.

## Documentation

[SUBMISSION](SUBMISSION.md) · [DEMO_SCRIPT](DEMO_SCRIPT.md) · [COMPETITION_COMPLIANCE](docs/COMPETITION_COMPLIANCE.md) · [FINAL_SUBMISSION_CHECKLIST](docs/FINAL_SUBMISSION_CHECKLIST.md) · [API](docs/API.md) · [PRODUCT_ARCHITECTURE](docs/PRODUCT_ARCHITECTURE.md) · [PRODUCT_THREAT_MODEL](docs/PRODUCT_THREAT_MODEL.md) · [FINAL_BENCHMARK_REPORT](docs/FINAL_BENCHMARK_REPORT.md) · [PROSPECTIVE_EVALUATION_REPORT](docs/PROSPECTIVE_EVALUATION_REPORT.md) · [REPRODUCIBILITY](docs/REPRODUCIBILITY.md) · [PHASE7_7_STATUS](docs/PHASE7_7_STATUS.md) · [ARCHITECTURE](docs/ARCHITECTURE.md) · [THREAT_MODEL](docs/THREAT_MODEL.md) · [BENCHMARK_PROTOCOL](docs/BENCHMARK_PROTOCOL.md) · [ECV_PROTOCOL](docs/ECV_PROTOCOL.md) · [DECISIONS](docs/DECISIONS.md)
