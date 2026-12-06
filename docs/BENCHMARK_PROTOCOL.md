# Benchmark protocol and contamination controls

Cases (order of use): `sympy__sympy-20590`, `sympy__sympy-12419`, `sympy__sympy-18199`
(SWE-bench Verified ∩ Lite). No substitution without reporting and approval.

## Separation

* **Public**: `cases/manifest.json`, `cases/<id>/case.json` — id, repo, base commit, version,
  problem statement, dataset membership. The registry **rejects** `patch`, `test_patch`,
  `FAIL_TO_PASS`, `PASS_TO_PASS`, `environment_setup_commit`, `eval_script`, `hints_text`.
* **Private**: reference patches and held-out tests live outside the repository
  (`../PatchProof-Evaluator/evaluator_private`, configurable via `PATCHPROOF_EVALUATOR_DIR`).
  During Phase 1 development this directory was **not read, listed, searched or summarised**.
  Config refuses overlap with workspace/audit dirs; the mount validator and path policy reject it.
* The repair agent only sees an exported snapshot (no `.git`, no remotes, no future history).
  Only the single base commit is fetched (`--depth 1`).
* No internet search for the three bugs, no upstream PR diffs, no cached dataset rows opened.

## Evaluation roles

| Operation | Purpose | Allowed output |
|---|---|---|
| `evaluate gold` | **infrastructure validation**: confirms Docker/harness/env can resolve the instance with the official reference patch | status + run id only |
| public-test execution | repair-agent feedback; runs through the restricted executor against *existing* repo tests | test output (untrusted) |
| `SWEBenchAdapter.evaluate_candidate` | **held-out grading** of a finished candidate | resolved/unresolved counters only; `agent_feedback()` is always `None` |

Held-out results must not drive iterative repair. Harness logs are written under
`trusted/evaluation/<run_id>/`, may contain reference-patch and held-out-test information, and must
never be shown to the repair agent or committed (git-ignored).

## SWE-bench version

Pinned to **3.0.17** (`requirements-lock.txt`). 5.0.2 failed with `KeyError: 'image'` on the legacy
Verified dataset. Apple Silicon settings: `--max_workers 1 --namespace ''`. The dataset schema,
image metadata and grading logic are not modified. No upgrade happens automatically (adapter refuses
any other version). **A case counts as validated only when the official harness reports it resolved.**

## Reproducibility

`run_id = pp-<kind>-<instance>-<sha256(kind|instance|patch|dataset|version|nonce)[:8]>`.


## Phase 2 protocol

* **Result classes (never mixed):** synthetic fixtures · gold-patch infrastructure validation (Phase 1) · public
  verification (frozen reproducer + existing public tests, baseline vs candidate) · independent held-out grading.
* **Configurations:** B0 = BM25 only; B1 = BM25 → SIE embeddings → SIE rerank → provenance-aware selection. Same
  model, snapshot, issue text, budgets, tool policy and verification. B1 changes several components at once and does
  not isolate reranking.
* **Evidence inputs:** the public issue text and the exact base snapshot only. Retrieval labels are never derived
  from private data; no gold-patch locations are used.
* **Freeze then grade:** the repair loop writes `candidate.patch` + `frozen.json` (SHA-256) and stops. Held-out grading
  is a separate command, once per frozen candidate, result stored in `runs/<id>/evaluation.json` and never fed back.
  A candidate changed after grading is a new run.
* **Not graded so far:** none of the Phase 2 candidates has been held-out graded.
* **Run-to-run variance:** temperature 0 is not deterministic on this provider; arms swapped outcomes between pairs.
  Report all runs, not the best.

## Phase 2.1 protocol notes
* Controller configurations are versioned (`controller_version` in `config.json`/`metrics.json`/`frozen.json`); runs from different versions are never pooled into one comparison.
* Localisation uses only the public issue text and the immutable snapshot index. Issue symbols are extracted generically; no file/class names are configured per case.
* Pilot rule: at most one extra pilot per case after a justified *generic* fix; stop on first publicly verified candidate. Publicly verified ≠ resolved; held-out grading remains a separate, authorised, once-per-candidate step.

## Phase 3 protocol
See ECV_PROTOCOL.md. B1-vs-ECV comparisons are valid only on identical candidate hashes; prospective vs retrospective is recorded; official grading remains one-way, optional and authorised; denominators are always reported.
