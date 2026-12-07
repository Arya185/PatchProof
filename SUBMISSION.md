# PatchProof — Project Overview & Interactive Demonstration

> Green tests don't always mean correct code.

**Evidence-Guided Adversarial Verification for Autonomous Software Repair**

Built for Infer-a-Thon — Track 2: Agentic Engineering.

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

### 8.1 Historical Real-Repository Evaluation

PatchProof was evaluated on three historical SymPy engineering cases:

- sympy__sympy-20590
- sympy__sympy-18199
- sympy__sympy-12419

These cases use real historical repositories exceeding 50,000 lines of code.

| Metric | Recorded result |
|---|---:|
| Historical engineering cases | 3 |
| Recorded generation attempts | 8 |
| Generated and graded candidates | 4 |
| Resolved candidates | 1 |
| Unresolved candidates | 3 |
| Attempts without candidates | 4 |
| Candidate generation coverage | 4/8 |
| Resolution among graded candidates | 1/4 |
| Conservative end-to-end yield | 1/8 |

Historical ECV decisions include one REJECT and one ABSTAIN, with no ACCEPT decisions.

The false-acceptance rate is unavailable.

The three historical workflows reached different completion stages. Three successful end-to-end repairs are not claimed.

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

## 12. Interactive Project Demonstration

The public website provides an interactive, read-only demonstration of PatchProof's recorded engineering workflows and experimental evidence.

No new inference or arbitrary repository execution occurs in the public deployment.

### Recorded Demo

Explore the recorded stable repair workflow, verification decision and human-approved patch export.

### Research Lab

Explore:

- Historical engineering cases.
- Repository evidence and provenance.
- Behavioral constraint extraction.
- Verification outcomes.
- Historical benchmark analytics.
- Live successor experiments.
- Controlled scripted revision.
- Security and budget validation.
- Final experimental evidence.

### Safety Center

Explore recorded security enforcement, restricted operations, audit integrity and approval mechanisms.

### Repair Workspace

The local installation provides repository ingestion, engine selection, autonomous repair execution and candidate inspection.

New repair jobs and live patch export are disabled in the public demonstration for security and resource-control reasons.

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

The system intentionally preserves uncertainty instead of overstating its verification capabilities.

## 15. Conclusion

PatchProof explores a different approach to autonomous software engineering: generating a patch is only one part of the task; establishing evidence for its correctness is equally important.

By combining Superlinked-powered evidence retrieval, frozen behavioral verification, bounded repair revision, restricted execution and human-controlled approval, PatchProof provides a framework for investigating more trustworthy autonomous software repair.

Its central principle is simple:

**A passing test suite is evidence of correctness, not proof of correctness.**
