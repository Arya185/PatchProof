# Phase 8.9.1 — Budget-Enforced Prospective Live Runner

Branch `feat/prospective-evaluation`. No paid inference, live jobs, official grading or commits. Frozen artifacts verified unchanged: `prospective-eval-0.9` (`30b31481…3b59`), registry (`5af693f4…0038`), `prospective-exec-0.9.1` (`a3634151…ad9`), three baseline snapshot checksums, 7 product job directories.

New freeze: **`prospective-exec-0.9.2`**, SHA-256 `2fe198e04f887a1901c9e5cdbf084120b38e80b98619ad0594f0bbf5bac43a25` (`prospective/execution/execution_manifest_0_9_2.json`). It binds the protocol, exec-0.9.1, registry, snapshots, hashes of the runner, grader and adapter, compat-0.8 and budget-0.7 digests, model and budget configuration, conditions and failure rules.

Disclosure: the first 0.9.2 draft was replaced before any live use after a pre-live signature check found that the ECV stage read a nonexistent attribute (`targets_now`). The runner now takes public test targets from the recorded run, as the historical `ecv verify` does.

## What exists

- `scripts/run_prospective_case.py` — subcommands `readiness`, `verify-manifest`, `run`, `finalize`. `run` refuses without `--authorize-paid-live`, refuses non-primary cases, refuses a second run of a case (a rerun needs `--rerun-authorized` and a new run id), and refuses until 0.9.2 is frozen.
- `scripts/grade_prospective_campaign.py` — separate grading entry point; blocked until every primary case has a final outcome and `--authorize-grading` is given. It never imports the runner.
- `prospective/cases/manifest.json` — public records for the three primary cases (the historical `cases/` registry is untouched).
- `patchproof.prospective_exec` — ledger, freeze ordering, grading gate (Phase 8.9).

## Components reused (production)

`StructuralRetriever` and `QuoteController` (compat-0.8) for verifier evidence, extraction and suite freeze; `extract_constraints`; stable `Retriever` and `ProductRepairAgent` for B1; `ToolExecutor`/`ActionPolicy`; `DockerBackend` with the evaluator root forbidden; `RunStore`, `AuditLog`, `load_run_candidate`; `Preparer`/`load_registry`; `BudgetController`, `guard_client`, `GuardedLLM`, `RoleScopedSIE`.

## Budget coverage

Provider clients are built only in `build_clients()`, which wraps the LLM transport and the SIE client with `guard_client` on one `BudgetController` per case. During a run `forbid_unguarded_clients()` makes `llm_from_settings` and `client_from_settings` raise, so no component can create its own client. Limits are the frozen defaults (20 logical generations, 60 HTTP attempts, 100k input, 12k output, 600 s, 2 retries per request, 0 job retries). Directory overrides use only the verified `PATCHPROOF_*` aliases, and the runner asserts the resulting `Settings` honour them.

## Validation status (be precise)

Non-live tests (SCRIPTED providers) exercise the real `execute_case`, ledger, `build_clients`, budget gate, `forbid_unguarded_clients`, `run_dir_for`, CLI guards and the grading gate. They do **not** execute `ProductionParts` against the real retriever, controller or agent. For those I only verified constructor signatures by binding. The first live run is therefore the first real execution of `ProductionParts`. That is the main residual risk.

## Commands

```bash
export PATH="$PWD/.venv/bin:$PATH" PYTHONPATH=$PWD
# 1. non-live readiness (no provider requests)
python scripts/run_prospective_case.py readiness
python scripts/run_prospective_case.py verify-manifest
# 2-4. live runs, one case each (PAID; run only with explicit authorization)
python scripts/run_prospective_case.py run --case sympy__sympy-16886 --run-id p16886-r1 --authorize-paid-live
python scripts/run_prospective_case.py run --case sympy__sympy-24562 --run-id p24562-r1 --authorize-paid-live
python scripts/run_prospective_case.py run --case sympy__sympy-15809 --run-id p15809-r1 --authorize-paid-live
# 5. campaign finalization (queues candidates; does not grade)
python scripts/run_prospective_case.py finalize
# 6. separately authorized official grading
python scripts/grade_prospective_campaign.py --authorize-grading
```

Tested now: commands 1 and 5, the default refusal of `run`, and the grading block (rc 2). Commands 2–4 and 6 are not executed in this phase.

## Estimated live time

About 5–10 minutes per case (600 s per-job cap) for retrieval, extraction, freeze, B1 repair and matched ECV, so roughly 15–30 minutes for three cases, plus 3–8 minutes per instance image and 2–5 minutes per case for grading.
