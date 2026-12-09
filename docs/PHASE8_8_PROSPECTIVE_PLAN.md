# Phase 8.8 — Prospective Evaluation Design

Status: design frozen, **nothing executed**. No inference, no Docker run, no grading, no commits. Branch `feat/prospective-evaluation` (from `main` @ 04baaf5, clean tree at start). The deployed submission on `main` is untouched.

Frozen protocol: `prospective-eval-0.9`, SHA-256 `30b31481f97f9d216bfc01eacec6703adc04a9f382f4cbe3681e9bad4dcc3b59`
Case registry SHA-256 `5af693f4f59acf425ea43393e551c1275d7a9029ab0927e37d28d3fca0cd0038` (bound inside the manifest).

## 1. Verification capability matrix (what ECV can verify today, no new algorithm)

Derived from `capabilities-1.0` (digest prefix `50866cc2956a6f6a`), cross-checked against the trusted runner.

| Defect category | Verifiable now | Basis |
|---|---|---|
| Wrong literal value from a call with JSON-literal args (string, int, float, bool, list, dict, tuple) | YES | `equals`, `DOCUMENTED_LITERAL` oracle |
| Result rendered as text (via `str`, `repr`, `type_name`, `len`, `bool`) | YES | post transforms |
| Numeric boundary or off-by-one on ints | YES | `bounded_oracle` (abs, double, identity, is_even, isqrt, negate, square) |
| Expected exception type (ValueError, TypeError, KeyError, ...) | YES | `raises` |
| Collection properties (sorted, distinct, length, membership) | YES | `is_sorted`, `all_distinct`, `length_equals`, `contains`, `in_set` |
| Idempotence, input order invariance | YES | `idempotent`, `metamorphic` (reverse/sort/swap) |
| Attribute presence or absence | YES | `has_attribute`, `no_attribute` |
| "Must not raise" with no stated expected value | PARTIAL | no dedicated relation; needs an evidence-stated literal |
| Defects needing constructed objects (Points, Symbols, matrices, custom classes) | NO | inputs must be JSON literals |
| Iterators and generators (reuse of yielded objects) | NO | result is not materialised |
| Mutation of an argument, side effects, iteration while mutating | NO | no state setup or context managers |
| Symbolic equivalence, simplification, printing of expression trees | NO | literal equality of the observed value only |
| I/O, network, nondeterminism | NO | excluded by the sandbox |

Supporting components inspected, unchanged: stable product engine, successor `patchproof-next-compat-0.8` (digest `bfecc6ca…be11`), quotation grounding and constraint coverage, repository ingestion (public GitHub, Python 3.9 + pytest, no third-party dependencies declared), budget controller (`patchproof-next-budget-0.7`), revision orchestration (`repair_next`), SWE-bench evaluator (`evaluation/harness.py`) and the B0/B1/ECV condition loaders (`benchmark/conditions.py`).

**Honest status of the ECV claim.** In both live successor runs ECV ended ABSTAIN because two of three required public-test constraints were not covered by a grounded specification. This design does not change that; it tests whether fresh, grammar-friendly cases behave differently.

## 2. Case pool (selected before any run)

Sources used for selection: `instance_id`, `repo`, `base_commit`, `version`, `created_at`, `environment_setup_commit`, public issue text. The dataset was loaded with `select_columns`, so `patch`, `test_patch`, `FAIL_TO_PASS`, `PASS_TO_PASS` and `hints_text` never entered the process. Baseline commits were fetched shallow (depth 1, one commit each, no history) only to count lines.

| Role | Case | Version | Baseline Python lines | Fit | Why it qualifies |
|---|---|---|---|---|---|
| Primary 1 | sympy__sympy-16886 | 1.5 | 612,215 | HIGH | string mapping; the issue states the correct value literally |
| Primary 2 | sympy__sympy-24562 | 1.12 | 685,411 | HIGH | `Rational('0.5','100')`; issue states 1/200; checkable through `str` |
| Primary 3 | sympy__sympy-15809 | 1.4 | 596,822 | HIGH | `Min()`/`Max()` with no arguments; issue states `oo` and `-oo` |
| Reserve 1 | sympy__sympy-24661 | 1.12 | 687,372 | MEDIUM | `parse_expr` on a string; issue states the unevaluated rendering |
| Reserve 2 | sympy__sympy-19637 | 1.7 | 685,164 | MEDIUM_LOW | string input; only the absence of an exception is stated |
| Reserve 3 | sympy__sympy-12481 | 1.0 | 453,069 | MEDIUM_LOW | list-of-list literal; identity-permutation expectation |

Ranking used only predicted grammar fit and issue clarity. Reviewed and excluded for grammar reasons: sympy-20154 (generator result), sympy-18835 (argument mutation during iteration), sympy-11618 (needs `Point` objects). Previously evaluated 20590, 18199 and 12419 are excluded.

**Limitations that must be reported with any result.** All six cases are from one repository (sympy), because only its environment image exists locally; building other repository images was out of budget. Sympy is symbolic-math software, but these six issues are string, literal or zero-argument behaviour. The selection can be predicted by a reviewer to favour ECV; treat any result as a feasibility demonstration on friendly cases, not as a performance estimate.

## 3. Environment compatibility

`MAP_REPO_VERSION_TO_SPECS` gives identical environment specs for all sympy versions (python 3.9, mpmath 1.3.0, flake8-comprehensions, `pip install -e .`), so the already-built `sweb.env.py.arm64.c795f4b88616b8462021ed` (2.29 GB) serves all six cases. Instance images are not built yet (estimated 3–8 minutes per case). The agent sandbox is `patchproof-sandbox:py39`. Docker reports 8 CPUs and 3.8 GiB memory.

## 4. Evaluation conditions

- **B0** lexical retrieval + autonomous repair + public tests.
- **B1** SIE retrieval and reranking + autonomous repair + public tests.
- **ECV** SIE retrieval + frozen grounded verification + bounded repair revision.

Three comparisons, kept separate:
1. **C1 retrieval:** B0 vs B1, independent runs, each with its own candidate (descriptive).
2. **C2 matched verification:** ECV verifies the identical B1 candidate hash without regenerating it. This is the only comparison that isolates verification.
3. **C3 successor end-to-end:** revision runs with independent candidates (descriptive, not matched).

Model, budgets, snapshot and Docker image are identical across a case's conditions. One run per cell. No causal or superiority claim.

## 5. Metrics and rules

All seventeen requested metrics are listed in the manifest. Unavailable or unexecuted values are `NOT_RUN` or `UNKNOWN`, never zero; ABSTAIN is never reported as ACCEPT; every failed run and abstention is kept.

## 6. Replacement and stopping rules

Reserves replace a primary only for: environment image failure, snapshot fetch failure, evaluator infrastructure error before any candidate exists, or a predeclared grammar incompatibility found at baseline reproduction before any repair run. Never for a model failure, ECV abstain or reject, or any observed outcome. The replaced case stays in the report as `EXCLUDED_INFRA`. Stopping: executed tier complete or halted by budget, campaign credit cap, deadline, or any integrity or safety failure. Later implementation changes need a new protocol version disclosed before the first run.

## 7. Independent grading

SWE-bench harness through `patchproof.evaluation.harness`, only on frozen, hashed candidates after the ECV decision is recorded. Evaluator-only data (gold patch, held-out tests) will live under `trusted/`, outside the agent workspace and sandbox, and is not prepared in this phase. Results are never fed back to the agent.

## 8. Budget and feasibility

Estimates, not measurements (basis: Phase 8.4L-R2 used 13 HTTP attempts and 908 reported credits; Phase 4 used 12,565 credits over 45 requests for four repair arms). The credit-to-dollar rate is unverified.

| Item | Estimate |
|---|---|
| Per job HTTP attempts | 10–45 expected, 60 hard cap |
| Per job credits | 1,000–12,000 expected, 15,000 soft target |
| Full campaign (3 cases × 3 conditions, 9 jobs) | 100–270 attempts (cap 540); 20,000–60,000 credits; about $0.20–0.60 at the unverified rate |
| Repair wall clock | 20–90 min (600 s per-job cap) |
| Grading wall clock | 20–45 min plus 3–8 min per instance image build |
| Local resources | 8 CPUs, 8 GiB RAM, 29 GiB free disk at 85% use |

**Minimum viable evaluation.** Tier 1: three primary cases, B1 candidate plus ECV matched verification on the identical hash. Tier 2: add independent B0 runs. Tier 3: add ECV end-to-end revision runs; reserves only on declared infrastructure failure. The deadline is December 9 but the time of day is unknown; confirm it before starting.

## 9. Leakage-prevention checks

- Only public columns loaded; the builder asserts no evaluator-only column is present.
- Registry and manifest contain no patches, tests or hints; a unit test scans keys and text.
- No gold patch, held-out test, future commit or official outcome was opened.
- Baseline fetch was depth-1 for the declared commits only.
- Selection did not use observed repair success; none has been observed for these cases.

## 10. Files

`prospective/protocol/prospective-eval-0.9.json` and `.sha256`, `prospective/registry/case_registry.json`, `prospective/feasibility_report.json`, `scripts/build_prospective_protocol.py` (write-once), `tests/unit/test_prospective_protocol.py`, this document. No existing file was modified.
