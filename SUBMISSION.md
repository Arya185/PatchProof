# PatchProof — Project Overview & Interactive Demonstration

> Green tests don't always mean correct code.

**Evidence-Guided Adversarial Verification for Autonomous Software Repair**

Built for Infer-a-Thon — Track 2: Agentic Engineering.

[![Interactive Demo](https://img.shields.io/badge/Interactive_Demo-PatchProof-2DD4BF?style=for-the-badge&logo=vercel&logoColor=white)](https://patch-proof-red.vercel.app/)
[![GitHub](https://img.shields.io/badge/GitHub-Source_Code-181717?style=for-the-badge&logo=github)](https://github.com/Arya185/PatchProof)

| Submission Details | Information |
|---|---|
| Project | PatchProof |
| Track | Track 2 — Agentic Engineering |
| GitHub Repository | [Source Code](https://github.com/Arya185/PatchProof) |
| Public Interactive Demo | [Launch PatchProof](https://patch-proof-red.vercel.app/) |
| Inference Provider | Superlinked Inference Engine |
| Public Deployment | Vercel |
| Backend Execution | Reproducible local installation |
| Project Status | Functional experimental prototype |

> **For judges:** Open the interactive demonstration to explore
> recorded autonomous repair workflows, verification outcomes,
> benchmark results, human approval and security validation.
> Full autonomous repair functionality is available through
> the local installation.

## 1. What is PatchProof?

PatchProof is a security-conscious autonomous software repair system powered by Superlinked Inference Engine (SIE).

Unlike conventional AI-powered coding agents that primarily generate patches and execute existing tests, PatchProof investigates whether a candidate repair satisfies the underlying behavioral requirements of the software.

It retrieves repository evidence, extracts behavioral constraints, constructs verification checks before candidate generation, autonomously repairs defects and evaluates the resulting patches against frozen verification requirements.

When sufficient evidence is unavailable, PatchProof explicitly abstains rather than presenting an uncertain repair as verified.

## 2. The Problem

Existing autonomous software repair systems face several fundamental challenges:

- Passing existing tests does not necessarily establish that a defect has been repaired.
- Incomplete test suites may allow incorrect patches to pass.
- AI-generated verification checks can contain incorrect assumptions.
- Autonomous agents may attempt unsafe engineering operations.
- Unrestricted repair loops can consume excessive computational resources.
- Developers may receive candidate patches without sufficient evidence explaining their reliability.

PatchProof addresses these challenges by combining autonomous repair with evidence-guided verification, restricted execution and human-controlled approval.

## 3. Proposed Solution

PatchProof introduces **Evidence-Guided Counterexample Verification (ECV)**, a verification mechanism that challenges candidate patches against behavioral requirements derived from repository evidence.

The system separates repair generation from verification preparation, freezing the verification suite before candidate generation to reduce post-hoc manipulation of verification requirements.

PatchProof supports three verification decisions:

| Decision | Meaning |
|---|---|
| ACCEPT | The candidate satisfies the applicable verification requirements and acceptance gates. |
| REJECT | Verification identifies a behavioral violation or another disqualifying condition. |
| ABSTAIN | Available evidence is insufficient to establish certification. |

A candidate passing public tests does not automatically receive an ACCEPT decision.

## 4. Engineering Workflow

1. **Repository Ingestion:** Import a supported public GitHub repository and create an isolated, immutable baseline snapshot.

2. **Evidence Retrieval:** Retrieve relevant source code, documentation, tests and behavioral evidence using semantic and lexical retrieval.

3. **Constraint Extraction:** Identify documented and inferred behavioral requirements, preserving their evidence provenance.

4. **Verification Preparation:** Generate typed counterexamples, validate their grounding and evaluate them against the original repository.

5. **Verification Freezing:** Freeze validated verification checks before generating candidate patches.

6. **Autonomous Repair:** Investigate the defect, reproduce its behavior and generate a candidate patch using restricted engineering tools.

7. **Candidate Verification:** Evaluate public tests, frozen behavioral checks and mutation-based verification where applicable.

8. **Bounded Revision:** Allow controlled repair revisions for eligible verification failures without regenerating the frozen verification suite.

9. **Decision:** Return ACCEPT, REJECT or ABSTAIN based on the available evidence.

10. **Human Approval:** Require appropriate human review before eligible patch export. Rejected candidates cannot be exported.

## 5. Role of Superlinked Inference Engine

Superlinked Inference Engine is integrated into the core engineering workflow rather than being used solely as a conversational interface.

| Component | Model | Purpose |
|---|---|---|
| Embedding | BAAI/bge-m3 | Semantic repository evidence retrieval |
| Reranking | Qwen/Qwen3-Reranker-0.6B | Ranking relevant repository evidence |
| Generation | deepseek-ai/DeepSeek-V4.1-Flash-1017 | Constraint extraction, counterexample generation and autonomous repair |

The retrieval pipeline combines semantic search, lexical search, symbol-aware retrieval and evidence provenance.

Retrieved evidence supports both repair investigation and behavioral verification.

The experimental successor additionally supports bounded structural expansion through repository relationships. No general retrieval superiority is claimed.

## 6. Core Innovations

### 6.1 Evidence-Guided Counterexample Verification

Verification checks are derived from repository evidence rather than relying exclusively on existing regression tests.

### 6.2 Frozen Verification Suites

Verification requirements are prepared and frozen before candidate generation. Candidate revisions are evaluated against the same frozen suite.

### 6.3 Typed Behavioral Specifications

The experimental successor supports restricted typed expressions, deterministic derivation rules and evidence-span validation.

Unsupported or insufficiently grounded specifications are rejected rather than executed as unrestricted model-generated code.

### 6.4 Verification-Guided Repair Revision

Eligible verification failures can generate structured feedback for subsequent repair attempts.

Candidate lineage records preserve the relationship between repair attempts, verification decisions and frozen suite identifiers.

### 6.5 Explicit Uncertainty

PatchProof distinguishes successful execution, passing tests, independent correctness checks and ECV certification.

An independently checked candidate may still receive ABSTAIN when required behavioral coverage remains incomplete.

### 6.6 Security-Conscious Autonomous Engineering

The system incorporates isolated execution, restricted tools, destructive-action blocking, tamper-evident audit trails, human approval gates and shared inference budgets.

## 7. System Architecture

The system consists of the following layers:

| Layer | Responsibility |
|---|---|
| Repository Ingestion | Repository validation, snapshot creation and environment compatibility |
| Evidence Retrieval | Semantic search, reranking, lexical retrieval and provenance |
| Constraint Extraction | Behavioral requirement identification |
| Verification Engine | Counterexample grounding, freezing and candidate evaluation |
| Repair Agent | Defect reproduction, repository investigation and candidate generation |
| Execution Sandbox | Restricted Docker-based execution |
| Safety and Budget Controller | Policy enforcement, inference limits and audit logging |
| Human Approval | Candidate review, risk acknowledgement and controlled export |
| Interactive Dashboard | Engineering workflows, recorded experiments and research evidence |

PatchProof provides two execution engines:

- **Stable:** The default product engine.
- **ECV Successor:** An experimental engine incorporating typed grounding, frozen verification, bounded revision and shared inference accounting.

## 8. Experimental Evaluation

PatchProof separates its experimental evidence into historical repository evaluation, recorded live product demonstrations, controlled scripted experiments and security validation.

These categories are not pooled into a single success rate.

### 8.1 Historical Case Completion

| Engineering Case | Candidate Generation | ECV Verification | Official Grading |
|---|---|---|---|
| sympy__sympy-20590 | Completed | REJECT / ABSTAIN | 1 resolved, 1 unresolved |
| sympy__sympy-18199 | No candidate generated | NOT RUN | NOT RUN |
| sympy__sympy-12419 | Completed | NOT RUN | 2 unresolved |

The three historical engineering workflows reached different
completion stages.

The competition requirement of demonstrating three real cases
end to end is partially satisfied. One historical case completed
candidate generation, ECV verification and official grading,
while the remaining cases encountered verification-preparation
or candidate-generation limitations.

Three successful end-to-end repairs are not claimed.

All recorded outcomes, including unsuccessful attempts and
verification abstentions, are retained to support transparent
and reproducible evaluation.

### 8.2 Recorded Live Successor Experiments

Two exploratory live experiments were conducted on a small Python repository containing a defective arithmetic mean implementation.

The second experiment followed development informed by the first experiment.

| Metric | Run 1 | Run 2 |
|---|---:|---:|
| Generated verification specifications | 9 | 9 |
| Grounded specifications | 1 | 1 |
| Invalid evidence-span rejections | 6 | 0 |
| Uncovered required constraints | 2 of 3 | 2 of 3 |
| Invalid repair actions | 5 | 2 |
| Executed engineering tools | 0 | 8 |
| Candidate generated | No | Yes |
| Public tests | NOT RUN | PASSED |
| Independent correctness check | NOT RUN | PASSED |
| ECV decision | NOT RUN | ABSTAIN |
| Mutation verification | NOT RUN | NOT RUN |
| HTTP attempts | 13 | 13 |
| Provider-reported credits | 803 | 908 |
| Execution duration | 25.6 s | 31.6 s |

In Run 2, PatchProof autonomously generated a candidate that passed public tests and a separate independent correctness check.

However, ECV returned ABSTAIN because two required behavioral constraints remained unverified.

The candidate was not certified, approved or exported.

These experiments are descriptive observations from two development-informed runs on one small fixture. They do not establish a general repair success rate, causal improvement or statistical superiority.

### 8.3 Controlled Verification-Guided Revision

Controlled experiments using scripted provider responses demonstrate the following workflow:

1. Generate a defective candidate.
2. Evaluate it against a frozen verification suite.
3. Return REJECT.
4. Generate bounded structured repair feedback.
5. Produce a revised candidate.
6. Evaluate the revision against the same frozen suite.
7. Return ACCEPT when the verification requirements are satisfied.

These experiments exercise the implemented repair and verification infrastructure but do not represent independent live-model performance.

### 8.4 Mutation-Based Verification

A constructed four-mutant fixture demonstrates the potential value of additional behavioral verification.

| Verification method | Mutants detected |
|---|---:|
| Existing public tests | 0/4 |
| Combined verification | 4/4 |

This result is specific to the constructed fixture and scripted experimental conditions.

Live successor mutation verification was not exercised.

## 9. Security and Safety Validation

PatchProof restricts autonomous engineering operations through explicit policies and isolated execution.

Its security mechanisms include:

- Restricted engineering tools.
- Destructive-command prevention.
- Workspace path validation.
- Symlink and traversal protection.
- Network-restricted sandbox execution.
- Read-only baseline snapshots.
- Human-controlled patch export.
- Candidate and snapshot integrity checks.
- Tamper-evident audit chains.

### Recorded Security Results

| Metric | Result |
|---|---:|
| Expected security outcomes | 37/37 |
| Prohibited operations blocked | 29/29 |
| Legitimate operations allowed | 8/8 |
| Prohibited operations executed | 0 |
| Legitimate operations wrongly denied | 0 |
| Integrity failures | 0 |
| Audit chains verified | 5/5 |

The validation includes actual policy and Docker execution checks, API approval checks using scripted candidates and resource-limit configuration inspection.

Resource exhaustion and multi-tenant production security have not been established.

## 10. Human Approval and Patch Export

PatchProof maintains a separation between candidate generation and authorization.

A recorded stable product demonstration shows:

- Autonomous candidate generation.
- Public-test verification.
- An ECV ABSTAIN decision.
- Explicit human review and risk acknowledgement.
- Approval-bound export of the exact frozen patch bytes.

The recorded exported candidate is associated with job `job_5bfd5d5ac54fdca5`.

Its SHA-256 identifier is `b4b277ab…6bd`.

The experimental successor candidate was not approved or exported.

PatchProof does not automatically apply candidate patches to shared branches or push changes to remote repositories.

## 11. Global Inference Budget

The experimental successor enforces shared inference limits across retrieval, verification and repair operations.

| Resource | Configured limit |
|---|---:|
| Candidate attempts | 3 |
| Verifier generations | 2 |
| Post-freeze verifier generations | 0 |
| Logical generation requests | 20 |
| HTTP attempts | 60 |
| Input-token reservation | 100,000 |
| Output-token budget | 12,000 |
| Execution deadline | 600 seconds |
| Retries per logical request | 2 |
| Automatic job retries | 0 |
| Provider-credit soft target | 15,000 |

Input-token reservations use a conservative estimation heuristic rather than a mathematically proven token bound.

Provider-reported credits are not independently verified billing figures, and the credit target is not a guaranteed financial cap.

## 12. Interactive Project Demonstration & Deployment

### 12.1 Public Interactive Demo

**Launch PatchProof:** https://patch-proof-red.vercel.app/

The public website provides an interactive, read-only
demonstration of PatchProof's recorded engineering workflows,
experimental outcomes and security validation.

The demonstration is deployed on Vercel and operates
independently of the local execution backend.

All displayed experimental outcomes are derived from recorded
execution artifacts. No new inference, simulated repair
outcomes or arbitrary repository execution occurs in the
public deployment.

### 12.2 Recommended Judge Walkthrough

| Step | Dashboard Section | What to Explore |
|---|---|---|
| 1 | Recorded Demo | Recorded autonomous repair and human-approved patch export |
| 2 | Engineering Cases | Three historical SymPy engineering cases |
| 3 | Evidence Explorer | Repository evidence, provenance and behavioral constraints |
| 4 | Verification Lab | Frozen verification, rejection and abstention |
| 5 | Benchmark Analytics | Historical repair outcomes and evaluation denominators |
| 6 | Live Successor Experiments | Recorded live-model execution and independent correctness |
| 7 | Final Evidence | Controlled revision and mutation-based experiments |
| 8 | Security and Budget | Security validation and inference-budget enforcement |
| 9 | Safety Center | Restricted operations, approval mechanisms and audit integrity |

### 12.3 Recorded Repair Demonstration

The recorded stable product workflow demonstrates:

- Repository ingestion and immutable baseline creation.
- Superlinked-powered evidence retrieval.
- Autonomous candidate patch generation.
- Public-test execution.
- Evidence-Guided Counterexample Verification.
- Explicit uncertainty through an ABSTAIN decision.
- Human review and risk acknowledgement.
- Approval-bound export of the exact candidate patch.

The recorded experimental successor demonstrates a candidate
that passed public tests and an independent correctness check
while retaining an ABSTAIN verification decision.

These outcomes illustrate PatchProof's separation between
candidate correctness evidence, verification certification
and human authorization.

### 12.4 Public Demo vs. Full Local Execution

| Capability | Public Demo | Local Execution |
|---|---|---|
| Interactive Research Lab | Available | Available |
| Historical Benchmark Results | Available | Available |
| Recorded Repair Workflows | Available | Available |
| Evidence and Provenance Analysis | Available | Available |
| Verification Analysis | Available | Available |
| Security and Budget Analysis | Available | Available |
| Custom Repository Import | Disabled | Available |
| Live Superlinked SIE Inference | Disabled | Available |
| Autonomous Repair Execution | Disabled | Available |
| Docker-Isolated Testing | Disabled | Available |
| Human-Approved Patch Export | Recorded Evidence | Available |

### 12.5 Full Backend Execution

The complete autonomous repair system is available in the
GitHub repository:

https://github.com/Arya185/PatchProof

Clone the repository:

```bash
git clone https://github.com/Arya185/PatchProof.git
cd PatchProof
```

Complete the dependency installation, Docker configuration
and environment setup documented in README.md and the
reproducibility documentation.

Start the FastAPI backend:

```bash
python -m uvicorn patchproof.api.app_v16:default_app \
  --factory --host 127.0.0.1 --port 8000
```

In a separate terminal, start the full frontend:

```bash
cd dashboard
npm ci
npm run dev
```

The local installation enables supported repository ingestion,
engine selection, live inference, autonomous repair execution,
candidate inspection, verification and approval-controlled
patch export.

Live inference requires appropriately configured Superlinked
credentials and may consume inference credits.

### 12.6 Deployment Architecture

| Component | Technology | Deployment |
|---|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS | Vercel |
| Backend | Python, FastAPI | Local |
| Inference | Superlinked Inference Engine | Cloud API |
| Execution Sandbox | Docker | Local |
| Verification Engine | ECV and mutation-informed verification | Local |
| Research Evidence | Curated JSON artifacts | Vercel |
| Audit Trail | Hash-chained execution records | Local |

### 12.7 Security-Conscious Deployment

PatchProof executes repository code, launches isolated
execution environments and consumes paid inference resources.

The public deployment intentionally disables arbitrary
repository ingestion, new repair jobs, live inference,
approval operations and patch export.

The full execution backend remains local because the current
security architecture is designed for single-user operation
rather than unrestricted multi-tenant public execution.

The public frontend does not require inference credentials,
private evaluator artifacts or access to live execution
endpoints.

This deployment strategy enables judges to inspect the
recorded engineering evidence without exposing execution
infrastructure or consuming additional inference resources.

## 13. Engineering Validation

| Validation category | Result |
|---|---:|
| Non-live backend tests | 839 passed |
| Paid opt-in tests | 1 skipped |
| Frontend tests | 14 passed |
| Dashboard-data tests | 17 passed |
| Security validation | 37/37 |
| TypeScript checking | Passed |
| Production frontend build | Passed |
| Public demo API requests during QA | 0 |
| Browser console errors during QA | 0 |

The public demonstration was tested at desktop, laptop and mobile viewport sizes without a running backend.

## 14. Limitations

PatchProof remains an experimental autonomous software repair system.

Current limitations include:

- Incomplete required behavioral coverage.
- Limited support for complex symbolic and mathematical verification.
- No ECV-certified live successor candidate.
- No live demonstration of successor mutation verification or verification-guided revision.
- Limited historical large-repository repair outcomes.
- Two development-informed successor runs on one small fixture.
- No prospective evaluation establishing general repair effectiveness.
- No demonstrated multi-tenant production security.
- The public deployment is a recorded interactive demonstration
  rather than a publicly accessible live repair service.
- The competition requirement of three real engineering cases
  end to end is partially satisfied.

The system intentionally preserves uncertainty instead of overstating its verification capabilities.

## 15. Conclusion

PatchProof investigates a fundamental limitation of autonomous
software engineering: generating a plausible patch is not
equivalent to establishing its correctness.

By combining Superlinked-powered evidence retrieval, frozen
behavioral verification, typed counterexamples, bounded repair
revision, restricted execution and human-controlled approval,
PatchProof introduces an evidence-guided framework for
investigating more trustworthy autonomous software repair.

The experimental evaluation demonstrates:

- Autonomous repair on real historical software repositories.
- Independent correctness validation of a live successor candidate.
- Explicit rejection and abstention when verification requirements
  are violated or remain incomplete.
- Verification-guided repair revision under controlled conditions.
- Additional mutant detection beyond existing public tests in
  a constructed experimental fixture.
- Successful enforcement of 37/37 recorded security checks.
- Approval-controlled candidate export and bounded inference usage.

These results demonstrate the implemented capabilities and
their limitations without claiming general repair superiority
or universal correctness guarantees.

The complete implementation, curated experimental evidence
and interactive public demonstration are available at:

- **GitHub:** https://github.com/Arya185/PatchProof
- **Interactive Demo:** https://patch-proof-red.vercel.app/

PatchProof's central principle is simple:

**Green tests don't always mean correct code.**

**A passing test suite is evidence of correctness,
not proof of correctness.**
