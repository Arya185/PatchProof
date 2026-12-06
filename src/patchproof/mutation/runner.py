"""Run each mutant in a FRESH disposable workspace copied from the candidate. The candidate, the
historical base and the frozen suite are never touched. Only eligible BEHAVIOURAL test failures kill a mutant."""

from __future__ import annotations

import shutil
import stat
import time
from collections.abc import Callable
from pathlib import Path

from patchproof.agent.controller import parse_pytest
from patchproof.mutation.generator import MutantPlan
from patchproof.mutation.models import MutantRecord, MutantStatus, MutationSummary
from patchproof.mutation.operators import OPERATORS, OPERATORS_V11
from patchproof.tools.executor import ToolExecutor
from patchproof.verification.budget import BudgetExceeded, Phase3Budget
from patchproof.verification.freeze import SuiteIntegrityError
from patchproof.verification.models import SuiteExecution
from patchproof.verification.runner import run_suite


def _rmtree(path: Path) -> None:
    for p in [path, *path.rglob("*")]:
        if not p.is_symlink():
            p.chmod(p.stat().st_mode | stat.S_IWUSR)
    shutil.rmtree(path, ignore_errors=True)


def summarize(records: list[MutantRecord]) -> MutationSummary:
    s = MutationSummary(attempted=len(records), mutants=records)
    for r in records:
        st = r.execution_status
        s.invalid += st == MutantStatus.INVALID
        s.timeouts += st == MutantStatus.TIMEOUT
        s.errors += st == MutantStatus.ERROR
        s.suspected_equivalent += st == MutantStatus.SUSPECTED_EQUIVALENT
        s.killed += st == MutantStatus.KILLED
        s.survived += st == MutantStatus.SURVIVED
        if st == MutantStatus.KILLED:
            s.killed_by_public += r.killed_by in ("public", "both")
            s.killed_by_ecv += r.killed_by in ("ecv", "both")
            s.killed_by_ecv_only += r.killed_by == "ecv"
    s.eligible = (
        s.killed + s.survived
    )  # invalid/timeout/error/equivalent NEVER enter the denominator
    if s.eligible:
        s.mutation_score = round(s.killed / s.eligible, 4)
        s.public_only_score = round(s.killed_by_public / s.eligible, 4)
        s.ecv_only_score = round(s.killed_by_ecv / s.eligible, 4)
        s.public_mutation_score = s.public_only_score
        s.combined_mutation_score = s.mutation_score
        s.additional_ecv_kills = s.killed - s.killed_by_public
        s.mutation_score_delta = round(s.additional_ecv_kills / s.eligible, 4)
    else:
        s.unavailable_reason = (
            "no eligible mutants (none generated, or all invalid/timeout/error/equivalent)"
        )
    return s


def classify(
    plan_public: dict, public_baseline_failed: set[str], ecv: SuiteExecution | None, candidate_ecv: SuiteExecution | None,
    *, ran_public: bool,
) -> tuple[MutantStatus, str | None, str, str, str | None]:  # fmt: skip
    """-> (status, killed_by, public_outcome_label, ecv_outcome_label, invalid_reason)"""
    pub_label = plan_public["outcome"] if ran_public else "not_executed"
    ecv_label = "not_executed"
    if (
        (ran_public and plan_public["timed_out"])
        or (ecv and ecv.timed_out)
        or (ecv and any(o.status == "timeout" for o in ecv.outcomes))
    ):
        return MutantStatus.TIMEOUT, None, pub_label, "timeout", None
    if ran_public and plan_public["outcome"] == "environment_error":
        return (
            MutantStatus.INVALID,
            None,
            pub_label,
            ecv_label,
            "public test run could not collect/import (mutant broke loading)",
        )
    if ecv is not None:
        if ecv.infrastructure_error:
            return MutantStatus.ERROR, None, pub_label, "infrastructure_error", None
        msgs = [o.message for o in ecv.outcomes if o.status == "error"]
        if any(m.startswith(("import_error", "symbol_missing")) for m in msgs):
            return (
                MutantStatus.INVALID,
                None,
                pub_label,
                "import_error",
                "mutant broke importing the target module",
            )
    killed_pub = (
        ran_public
        and plan_public["outcome"] == "failed"
        and bool(set(plan_public["failed"]) - public_baseline_failed)
    )
    base = {o.test_id: o.status for o in (candidate_ecv.outcomes if candidate_ecv else [])}
    new_fail = [
        o.test_id
        for o in (ecv.outcomes if ecv else [])
        if o.status == "fail" and base.get(o.test_id) == "pass"
    ]
    killed_ecv = bool(new_fail)
    if ecv is not None:
        ecv_label = "failed" if killed_ecv else "passed"
    if killed_pub or killed_ecv:
        return (
            MutantStatus.KILLED,
            "both" if killed_pub and killed_ecv else "public" if killed_pub else "ecv",
            pub_label,
            ecv_label,
            None,
        )
    if ecv is not None and any(o.status == "error" for o in ecv.outcomes):
        return MutantStatus.ERROR, None, pub_label, "error", None
    return MutantStatus.SURVIVED, None, pub_label, ecv_label, None


def run_mutants(
    plans: list[MutantPlan], *, candidate_dir: Path, mutants_root: Path, make_executor: Callable[[Path], ToolExecutor],
    suite_dir: Path, expected_digest: str, public_targets: list[str], public_baseline_failed: set[str],
    candidate_ecv: SuiteExecution, budget: Phase3Budget, max_eligible: int | None = None,
) -> MutationSummary:  # fmt: skip
    records: list[MutantRecord] = []
    eligible = 0
    cap = max_eligible if max_eligible is not None else budget.max_mutants
    for plan in plans:
        if eligible >= cap:
            break
        base = dict(
            mutant_id=plan.mutant_id, candidate_digest=plan.candidate_digest, mutation_operator=plan.site.operator,
            relative_path=plan.path, source_location=f"{plan.site.lineno}:{plan.site.col}",
            mutation_digest=plan.mutation_digest, description=plan.site.description,
            original_span=f"{plan.site.lineno}:{plan.site.col}-{plan.site.end_lineno}:{plan.site.end_col}",
            operator_version="1.1" if plan.site.operator in OPERATORS_V11[len(OPERATORS) :] else "1.0",
        )  # fmt: skip
        if plan.mutated_source is None:
            records.append(
                MutantRecord(
                    **base,
                    execution_status=MutantStatus.INVALID,
                    invalid_reason=plan.invalid_reason,
                )
            )
            continue
        if plan.suspected_equivalent:
            records.append(MutantRecord(**base, execution_status=MutantStatus.SUSPECTED_EQUIVALENT))
            continue
        try:
            budget.charge("mutants")
        except BudgetExceeded:
            break
        mdir = mutants_root / plan.mutant_id
        t0 = time.perf_counter()
        try:
            if mdir.exists():
                _rmtree(mdir)
            shutil.copytree(
                candidate_dir, mdir, symlinks=True
            )  # fresh isolated copy; original untouched
            target = mdir / plan.path
            target.chmod(target.stat().st_mode | stat.S_IWUSR)
            target.write_text(plan.mutated_source, encoding="utf-8")
            ex = make_executor(mdir)
            pub = {"outcome": "not_executed", "failed": [], "timed_out": False}
            if public_targets:
                r = ex.run_tests(
                    public_targets, flags=("-q", "--tb=short", "-rf"), workspace="candidate"
                )
                parsed = parse_pytest(r.output, r.exit_code, bool(r.meta.get("timed_out")))
                pub = {
                    "outcome": parsed["outcome"],
                    "failed": parsed["failed"],
                    "timed_out": parsed["outcome"] == "timed_out",
                }
            ecv = run_suite(ex, suite_dir, "candidate", budget, expected_digest=expected_digest)
            status, by, pl, el, why = classify(
                pub, public_baseline_failed, ecv, candidate_ecv, ran_public=bool(public_targets)
            )
            records.append(MutantRecord(**base, execution_status=status, public_test_outcome=pl, frozen_test_outcome=el,
                                        killed_by=by, runtime_s=round(time.perf_counter() - t0, 2), invalid_reason=why))  # fmt: skip
            eligible += status in (MutantStatus.KILLED, MutantStatus.SURVIVED)
        except BudgetExceeded:
            records.append(
                MutantRecord(
                    **base,
                    execution_status=MutantStatus.ERROR,
                    invalid_reason="execution budget exhausted",
                )
            )
            break
        except SuiteIntegrityError:
            raise  # a tampered suite aborts the whole verification
        except Exception as exc:  # noqa: BLE001 - infrastructure problems must not look like kills or survivals
            records.append(
                MutantRecord(
                    **base,
                    execution_status=MutantStatus.ERROR,
                    invalid_reason=f"{type(exc).__name__}",
                )
            )
        finally:
            if mdir.exists():
                _rmtree(mdir)
    return summarize(records)
