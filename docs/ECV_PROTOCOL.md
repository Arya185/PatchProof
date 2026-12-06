# ECV protocol (Phase 3)

## Design (what is compared)
| Condition | Retrieval | Candidate | Acceptance basis |
|---|---|---|---|
| **B0** | BM25 + generic symbol localisation | its own repair run | existing public tests (+ the repair loop's own reproducer) |
| **B1** | BM25 → SIE embed → SIE rerank → provenance-aware selection | its own repair run | same as B0 |
| **ECV** | (verifier-side) SIE retrieval | **the exact B1 candidate hash** | frozen independent suite + public tests + mutation adequacy |

* B0 vs B1 isolates (loosely) a *retrieval* effect; B1 changes several components at once.
* B1 vs ECV isolates a *verification* effect: same candidate bytes, different verification. `compare` marks the effect **invalid** if hashes differ.
* ECV never regenerates a candidate. An ECV-guided revision would be a separate, labelled experiment (not run in Phase 3).
* Provider generation is non-deterministic even at temperature 0; this is not a perfectly controlled stochastic experiment.

## Order of operations (prospective run)
1. `ecv prepare` freezes the suite (no candidate exists). 2. repair runs (B0/B1) generate candidates **after** the freeze. 3. `ecv verify`. 4. `ecv compare`. 5. (optional, authorised) one-way official grading. A candidate that existed before the suite was frozen is reported as **retrospective**.

## Decision rules (deterministic; thresholds in `DecisionConfig`)
Order, first match wins: integrity failure → ABSTAIN · security violation → REJECT · provider/infra/budget failure → ABSTAIN ·
public regression → REJECT · definitive frozen test fails → REJECT (`BUG_NOT_FIXED` if a bug-reproducing test, else `INVARIANT_VIOLATED`) ·
conflicting constraint → ABSTAIN · no valid suite / suite or public tests not executed → ABSTAIN · too little definitive coverage (default: ≥1 definitive test,
≥1 definitive bug-reproducing test, ≥50% of definitive executable constraints covered) → ABSTAIN · advisory (inferred/hypothesised) test fails → ABSTAIN (never REJECT) ·
adequacy unavailable or < thresholds (default: ≥2 eligible mutants **and** score ≥ 0.67) → ABSTAIN · else ACCEPT.
The thresholds are heuristics fixed before any historical result was seen and not tuned on hidden outcomes.
**ACCEPT = verified under the implemented checks; not a proof; does not authorise merging.**

## Strength of tests
`definitive` only if the backing constraint is explicit-documented or public-test-supported, non-conflicting, and the test is stable on the base. A baseline failure alone does not make a test valid
(a bug-reproducing test tied to an inferred constraint stays advisory).

## Mutation
Operators: condition negation, comparison inversion, boundary change, boolean literal flip, numeric ±1, `return None` replacement, simple-guard removal. Sites: only inside functions containing lines changed by the
candidate; never tests; ≤ 3 eligible mutants for historical candidates (6 on synthetic). A mutant is **KILLED** only by an eligible behavioural failure (a public test not failing on the candidate, or a frozen test that
passed on the candidate); syntax errors, import/collection breakage, timeouts, infrastructure errors and suspected-equivalent mutants are excluded from the denominator. `score = killed / (killed + survived)`;
no eligible mutants ⇒ **unavailable** (never 0, never 100%). Reported separately: public-only score, ECV-only score, additional ECV-only kills.

## Budgets (per case; fail closed)
2 extraction requests · 2 verifier requests (one correction round) · 1 retrieval pass · 3 eligible mutants · 8,000 generation tokens (≤4,000 per request) · 180 s per execution · 600 s total execution ·
8,000 provider credits. Repair budgets from Phase 2.1 are unchanged.

## Contamination controls
Evidence/prompt inputs: public issue + base-snapshot chunks only. No held-out data, reference patches, future commits or web search. Verifier-context forbidden fields raise. Sentinel tests prove private
strings in repository or evaluator-named paths never reach evidence, prompts, manifests or reports. Prompt/schema changes in Phase 3 were made from **public run diagnostics** (schema errors in the model's own spec
output) and synthetic fixtures; nothing was tuned on official outcomes (none were obtained).
