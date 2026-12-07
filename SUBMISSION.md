# PatchProof: competition submission

**Title:** PatchProof: Evidence-Guided Adversarial Verification for Autonomous Software Repair
**Tagline:** Green tests don't always mean correct code.
**Event:** Geek Room × Superlinked Infer-a-thon, Track 2: Agentic Engineering

**One-line description:** PatchProof is a SIE-powered software repair agent that retrieves behavioral evidence, challenges candidate patches through adversarial verification, and requires human authorization before exporting an immutable, hash-bound repair.

## Problem
Autonomous coding agents can produce patches that pass the existing tests while not fixing the reported defect. A green test run says the tests agree with the patch, not that the behavior is right. Teams then either distrust agents entirely or merge unverified code.

## Solution
PatchProof separates *repair* from *verification* and keeps a human in control of delivery. A repair agent works in an isolated workspace. A separate verifier, built from the same retrieved evidence, writes behavioral counterexamples and freezes them before any patch exists. The patch is then run against public tests, the frozen counterexamples and mutants of the patch. The result is ACCEPT, REJECT or ABSTAIN, and ABSTAIN is a first-class answer when required evidence is missing. Export of a patch needs explicit human approval, and the approved bytes are bound by SHA-256 to the job and the repository snapshot.

## Core contribution
Not a claim of being first, but a specific combination: **evidence-guided verification (counterexamples grounded in retrieved, quoted evidence and frozen before the candidate), mutation-informed adequacy, uncertainty-aware decisions (ABSTAIN), and human-authorized, hash-bound delivery**, with official grading kept outside the loop.

## Superlinked SIE integration
SIE provides the three models the system runs on: `BAAI/bge-m3` for semantic retrieval over code and documentation, `Qwen/Qwen3-Reranker-0.6B` for evidence ranking, and `deepseek-ai/DeepSeek-V4.1-Flash-1017` generation for behavioral constraint extraction, verification-specification generation and the repair agent's reasoning and typed actions. Retrieval feeds both repair and verification, so the verifier challenges the patch with evidence the repairer could also see but through an independent path. Constraint extraction uses generation; no native SIE extraction endpoint is used.

## Architecture and workflow
React website, FastAPI on 127.0.0.1, a single-job scheduler, a separate worker process, hardened public-GitHub ingestion into an immutable snapshot, SIE retrieval, ECV preparation (constraints, specifications, frozen suite), a typed-action repair agent, a Docker sandbox (no network, non-root, job-only mounts), ECV verification with mutation analysis, hash-bound human approval and authenticated export, hash-chained audit logs, and a read-only Research Lab of recorded historical results. See the diagram and workflow in [README](README.md).

## Historical results (frozen research; SymPy, repositories above 50,000 lines)
3 real cases, 8 repair attempts, 4 generated candidates, all 4 officially graded: **1 resolved, 3 unresolved** (conservative yield 1 of 8). ECV verified 2 of the 4: 1 REJECT, 1 ABSTAIN, 0 ACCEPT; false-acceptance rate unavailable (not zero). A scripted synthetic fixture killed 5 of 5 eligible mutants, 1 only by ECV tests. These are modest, one-run-per-arm results with no significance or retrieval-superiority claim.

## Live product results (one controlled toy fixture; separate from the above)
Browser-submitted repair of `https://github.com/Arya185/medianlib-demo` (commit `8db22c4…`), real subprocess worker, job `job_5bfd5d5ac54fdca5`: 35.9 s, 6 SIE requests, 14,183 input and 3,258 output tokens, 819 credits; 3 agent requests, 8 authorized tool executions, 0 invalid or blocked actions; public tests passed; independent fixture check passed; ECV ABSTAIN (`REQUIRED_CONSTRAINT_UNVERIFIED`: 3 frozen regression tests, 0 bug-reproducing tests); 3 of 3 eligible mutants killed, 0 extra ECV kills; human approval with explicit uncertified-risk acknowledgement; downloaded patch byte-identical to the frozen candidate (`b4b277ab…6bd`); 0 policy violations; classification `FULL_WORKFLOW_VALIDATED_UNCERTIFIED`. ECV did not certify the patch; correctness for this example comes from a separate fixture check. No dollar cost is reported.

## Successor engine: live exploratory experiments (separate evidence class; not a benchmark)
An experimental **ECV Successor** engine (selectable; Stable is the default) adds typed behavioral grounding, a verification suite frozen before candidate generation, bounded verification-guided revision (maximum three candidates) and one shared inference budget. It was run live twice on one tiny public fixture (`https://github.com/Arya185/tallylib`, 6 files; commit `ed1788565d2343c677f6ec9718391eb3a775caa1`; this fixture does **not** satisfy the 50,000-line requirement).
- **Run 1** (`LIVE_SUCCESSOR_NO_CANDIDATE`): 9 specifications generated, 1 grounded (6 `INVALID_EVIDENCE_SPAN`); 2 of 3 required constraints uncovered; the repair agent made 5 invalid batch actions and executed 0 tools; no candidate; 13 HTTP attempts; 803 reported credits (2 calls unknown); 25.6 s.
- **Run 2** (post-smoke exploratory, after a compatibility correction informed by Run 1; `LIVE_SUCCESSOR_UNCERTIFIED`): 9 generated, 1 grounded (0 `INVALID_EVIDENCE_SPAN`); 2 of 3 required constraints uncovered; 2 invalid actions then recovery, 8 executed tools; one frozen candidate; public tests verified; **ECV ABSTAIN** (`REQUIRED_CONSTRAINT_UNVERIFIED`); mutation NOT_RUN; independent correctness check **PASSED** for the exact frozen candidate (separate from, and not changing, the ECV decision); 13 HTTP attempts; 908 reported credits (2 calls unknown); 31.6 s. Not approved, not exported; approval would require an explicit risk acknowledgement.
Run 2 is not a prospective experiment. We make no claim of causal improvement, a repair success rate or a false-acceptance rate, and the live runs did not exercise mutation verification or the revision loop.

## Controlled scripted experiments (separate evidence class; scripted provider behavior, real local components)
17 typed verifier fixtures matched expectation (6 ACCEPT, 3 REJECT, 6 ABSTAIN, 2 NOT_RUN); REJECT-to-ACCEPT revision with a constant frozen suite; a constructed four-mutant fixture (public tests killed 0 of 4, combined verification 4 of 4; constructed, not general evidence); compatibility recovery of the observed invalid action shape; budget exhaustion with zero calls dispatched after the limit.

## Real security validation and inference budget
`sec-validation-1.0`: 37 of 37 expected outcomes (29 prohibited operations blocked, 8 legitimate allowed, 0 prohibited executed, 0 wrongly denied, 0 integrity failures, 5 of 5 audit chains verified) using the real policy layer, real Docker probes and real API code with scripted candidate fixtures; resource limits were checked by configuration only. Budget protocol 0.7: 3 candidates, 2 verifier generations, 20 logical generations, 60 HTTP attempts, 100,000 conservative input-token reservations (a heuristic, not exact counting), 12,000 output tokens, 600 s, 2 retries per request, 15,000-credit soft target (provider-reported usage, not verified billing).

## Public interactive demo
A static, recorded-results build of the dashboard (`VITE_DEMO_MODE=true`) can be deployed on Vercel with no backend. It shows the recorded stable repair with human-approved export, both successor runs (Run 1 no candidate; Run 2 candidate, public tests passed, independent check passed, ECV ABSTAIN), the historical SymPy cases, scripted verification-guided revision, the real security validation and the inference budget. It never runs live inference, repairs, approvals or exports; live autonomous repair requires a local installation.

## Test evidence
839 non-live tests passed in the last recorded full-suite run (1 paid opt-in test skipped); frontend tests and production build pass. This is software test evidence, not a repair benchmark.

## Safety and human oversight
Typed actions only (no shell), policy-checked; Docker sandbox with no network; protected files; credentials confined to the worker; hash-chained, tamper-evident audit logs; approval bound to job, snapshot, candidate hash and ECV decision, one-hour expiry, revocation; REJECT, NOT_RUN and no-candidate never exportable; ABSTAIN exportable only with an explicit risk acknowledgement and stays ABSTAIN; no automatic patch application, commit or push.

## Technology stack
Python 3.12, Pydantic, FastAPI, Uvicorn, Docker, pytest, SWE-bench harness 3.0.17 (grading only), React, TypeScript, Vite, Tailwind, Recharts, Lucide, Superlinked SIE.

## Limitations
Successor engine: two development-informed live runs on one tiny fixture; ECV abstained on the one candidate; required public-test constraints remain uncovered; no live mutation or revision evidence; the 50,000-line requirement is met only by the historical SymPy cases, of which one of four candidates resolved ("three real cases end to end" is only partially satisfied: one case produced no candidate, one had no frozen verification suite, and one of four candidates resolved).
One resolved historical candidate; no historical ECV acceptance; the one correct historical candidate was left uncertified; limited bug-reproducing counterexample coverage (again in the live run); small sample; live evidence is one toy fixture; Python 3.9 sandbox without third-party dependencies; public GitHub only; single local user; prompt injection mitigated, not solved; audit chains are tamper-evident, not tamper-proof; approval governs the app's export, not local file access.

## Future work
Reliable bug-reproducing counterexample generation (the main gap); dependency provisioning in sandboxes; larger and controlled benchmark runs including retrieval ablations; signed approval records and anchored audit logs; multi-user authentication; containerized patch application.

## Repository and demo
Run instructions are in the [README](README.md). Demo repositories: `https://github.com/Arya185/medianlib-demo` (stable product demonstration) and `https://github.com/Arya185/tallylib` (successor fixture). PatchProof repository URL: [to be added after publication]. Public interactive demo (recorded, static): [deployment URL to be added]; see the README section "Public interactive demo". Demo script: [DEMO_SCRIPT](DEMO_SCRIPT.md). The recorded live job can be inspected in the website under Job History without spending credits.
