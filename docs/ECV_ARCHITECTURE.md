# ECV architecture (Phase 3) — Evidence-Guided Counterexample Verification

Novelty of ECV is **provisional**; this repository does not claim it is the first such mechanism. ECV is a
verification layer that sits **after** repair and never writes patches.

```
 PREPARE (no candidate exists; method has no candidate parameter)            VERIFY (candidate arrives AFTER freeze)
 ───────────────────────────────────────────────────────────────            ──────────────────────────────────────
 public issue + base snapshot                                                frozen suite (digest checked)  ◄── before AND after
   │ retrieval (BM25 + symbol localisation [+ SIE embed/rerank])                 │
   ▼                                                                             ├─ security validation of the patch (paths, tests, protected files)
 evidence pool (stable ids, trust category, provenance groups)                   ├─ apply in a DISPOSABLE workspace copied from the immutable base
   │ extraction LLM handle #1 (own request counter, fresh messages)              ├─ existing public tests: base vs candidate (sandbox, ro mount)
   ▼                                                                             ├─ frozen ECV suite on candidate (sandbox, fixed trusted runner)
 constraints (cite evidence ids; fabricated ids rejected; confidence ≠ prob.)    ├─ ≤N mutants from the candidate's changed functions (fresh workspaces)
   │ verifier LLM handle #2 (separate handle; ≤1 correction round)               ▼
   ▼                                                                         deterministic decision engine → ACCEPT | REJECT | ABSTAIN (+ reason codes)
 declarative counterexample specs (DATA ONLY) → static validation                │
   │ compile with the reviewed template runner (no model text is code)           ▼
   ▼                                                                         report + metrics + audit events (no model involved after freeze)
 run twice on the HISTORICAL BASE → classify bug_reproducing / regression_preservation, drop unstable/erroring
   ▼
 FREEZE: canonical manifest + SHA-256, files chmod 444, dir 555, never overwritten
```

## Modules
| Module | Role |
|---|---|
| `evidence/constraints.py`, `evidence/extraction.py` | constraint model; strict JSON extraction; fabricated-id rejection; confidence downgrade when cited evidence cannot support the claim; provenance groups and corroboration computed by the controller |
| `evidence/models.py` (extended) | adds `case_id, repository, derived_from, trust_category` to `EvidenceItem` |
| `verification/context.py` | `VerifierContext`; forbidden inputs (candidate patch, repair history, reference/held-out data, secrets, paths…) **raise** `ContextViolation` |
| `verification/counterexamples.py` + `templates/ecv_runner.py` | spec schema, static validation (AST resolution of module/symbol, banned modules, bounded literal inputs, relation allowlist), deterministic compilation; the runner is fixed reviewed code with no `eval/exec/subprocess/network/env` access |
| `verification/freeze.py` | manifest, digests, read-only permissions, `verify_integrity` (checked before every run and again after execution) |
| `verification/runner.py`, `tools/executor.py::run_ecv_suite` | sandbox execution through the existing policy/Docker backend; `/repro` read-only mount |
| `mutation/*` | AST operators (compare/boundary/bool-literal/numeric/return/guard-removal/condition-negation), deterministic round-robin generator limited to changed functions, runner with strict kill criteria |
| `verification/decision.py` | pure deterministic decision function |
| `verification/budget.py` | fail-closed Phase 3 budgets (separate from repair budgets) |
| `verification/controller.py` | `prepare` / `verify`; audit events for every stage |
| `benchmark/*` | B0/B1/ECV conditions, comparison, metrics (rates with denominators), reporting |
| `verification/synthetic.py` | synthetic scenario fixture (scripted verifier; real sandbox) |

## Trust boundaries
* Model output is data. It is validated, bounded and compiled by trusted code; it never reaches `eval/exec/shell`.
* The verifier and the repair agent share a *provider* but have separate handles, counters, prompts and states. Shared provider ≠ statistical independence; none is claimed.
* After freeze **no model is called** (tested: call counters unchanged by `verify`).
* The held-out harness is never imported by ECV/verifier/repair code (AST-tested). `ecv compare` only *reads* the one-way `evaluation.json` status if the user has run grading.

## Known structural limits
* Patch application is still the hardened host-side `git apply` into a disposable per-verification workspace (containerisation not done; see PHASE3_STATUS).
* Mutation only mutates functions the patch touches; declarative patches (class attributes, module constants) have **no eligible mutants ⇒ adequacy unavailable ⇒ ABSTAIN** under the default protocol.
* Constraint conflicts are model-reported; there is no independent contradiction detector.
