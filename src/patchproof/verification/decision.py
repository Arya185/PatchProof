"""Deterministic verification decision engine. No model participates in ACCEPT/REJECT/ABSTAIN.

Decision order (first match wins), all thresholds in `DecisionConfig`:
 1. suite integrity failure -> ABSTAIN          2. security violation -> REJECT
 3. provider/infra/budget failure -> ABSTAIN    4. public regression -> REJECT
 5. definitive frozen test fails -> REJECT      6. unresolved critical conflict -> ABSTAIN
 7. public tests not validly executed / no valid or too little definitive coverage -> ABSTAIN
 8. advisory (inferred) failure -> ABSTAIN      9. adequacy unavailable/insufficient -> ABSTAIN
10. otherwise ACCEPT ("verified under the implemented checks"; NOT proof of correctness).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from patchproof.evidence.constraints import ConflictStatus, Constraint, ExecutableStatus
from patchproof.verification.models import DecisionState, Reason, SuiteExecution, SuiteTest

POLICY_V10 = "ecv-v1.0"
POLICY_V11 = "ecv-v1.1"
SUPPORTED_POLICIES = (POLICY_V10, POLICY_V11)


@dataclass(frozen=True)
class DecisionConfig:
    policy_version: str = (
        POLICY_V10  # legacy semantics stay the default; v1.1 is opt-in and recorded in the manifest
    )
    # v1.1 expresses the adequacy threshold as an EXACT ratio (killed*den >= num*eligible); 0.67 != 2/3
    min_mutation_ratio: tuple[int, int] = (2, 3)
    require_adequacy: bool = True
    min_eligible_mutants: int = 2  # heuristic, set before any historical outcome was seen
    min_mutation_score: float = 0.67  # heuristic, not tuned on hidden results
    min_definitive_tests: int = 1
    require_bug_reproducing: bool = True
    min_constraint_coverage: float = (
        0.5  # share of definitive executable constraints with >=1 valid frozen test
    )


@dataclass
class PublicResult:
    executed: bool = False
    new_failures: list[str] = field(default_factory=list)
    candidate_outcome: str = "not_executed"
    baseline_outcome: str = "not_executed"
    passed: int = 0


@dataclass
class MutationSummaryView:
    attempted: int = 0
    eligible: int = 0
    killed: int = 0
    survived: int = 0
    score: float | None = None  # None == unavailable


@dataclass
class DecisionInputs:
    integrity_ok: bool
    security_violation: str | None
    failure: str | None  # provider_failure | infrastructure_failure | budget_exhausted | None
    public: PublicResult
    suite_tests: list[SuiteTest]
    suite_run: SuiteExecution | None
    constraints: list[Constraint]
    mutation: MutationSummaryView | None
    policy: dict[str, Any] | None = (
        None  # v1.1: frozen materiality / required constraints / quarantine summary
    )


@dataclass
class Decision:
    state: DecisionState
    reasons: list[Reason]
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "reason_codes": [r.value for r in self.reasons],
            "details": self.details,
        }


def _abstain(reason: Reason, **d: Any) -> Decision:
    return Decision(DecisionState.ABSTAIN, [reason], d)


def decide(i: DecisionInputs, cfg: DecisionConfig | None = None) -> Decision:
    cfg = cfg or DecisionConfig()
    if cfg.policy_version == POLICY_V11:
        return decide_v11(i, cfg)
    if not i.integrity_ok:
        return _abstain(Reason.SUITE_INTEGRITY_FAILURE)
    if i.security_violation:
        return Decision(
            DecisionState.REJECT,
            [Reason.SECURITY_POLICY_VIOLATION],
            {"violation": i.security_violation},
        )
    if i.failure:
        return _abstain({"provider_failure": Reason.PROVIDER_FAILURE, "budget_exhausted": Reason.BUDGET_EXHAUSTED}.get(i.failure, Reason.INFRASTRUCTURE_FAILURE), failure=i.failure)  # fmt: skip
    if i.public.new_failures:
        return Decision(
            DecisionState.REJECT,
            [Reason.PUBLIC_REGRESSION],
            {"new_failures": i.public.new_failures[:10]},
        )

    by_id = {t.spec.test_id: t for t in i.suite_tests}
    ran = {o.test_id: o for o in (i.suite_run.outcomes if i.suite_run else [])}
    failing_def, failing_adv, unexecuted = [], [], []
    for tid, t in by_id.items():
        o = ran.get(tid)
        if o is None or o.status in ("missing", "error", "timeout"):
            unexecuted.append(tid)
        elif o.status == "fail":
            (failing_def if t.strength == "definitive" else failing_adv).append((tid, t.kind))
    if failing_def:
        kinds = {k for _, k in failing_def}
        reason = Reason.BUG_NOT_FIXED if "bug_reproducing" in kinds else Reason.INVARIANT_VIOLATED
        return Decision(
            DecisionState.REJECT, [reason], {"failed_tests": [t for t, _ in failing_def]}
        )

    conflicts = [
        c.constraint_id for c in i.constraints if c.conflict_status == ConflictStatus.CONFLICTING
    ]
    if conflicts:
        return _abstain(Reason.EVIDENCE_CONFLICT, conflicting_constraints=conflicts)
    if not i.suite_tests:
        return _abstain(Reason.NO_VALID_COUNTEREXAMPLE)
    if (
        i.suite_run is None
        or i.suite_run.infrastructure_error
        or i.suite_run.timed_out
        or unexecuted
    ):
        return _abstain(Reason.FROZEN_SUITE_NOT_EXECUTED, unexecuted=unexecuted, error=(i.suite_run.infrastructure_error if i.suite_run else "not run"))  # fmt: skip
    if not i.public.executed or i.public.candidate_outcome not in ("passed", "failed"):
        return _abstain(Reason.PUBLIC_TESTS_NOT_EXECUTED, outcome=i.public.candidate_outcome)

    definitive = [t for t in i.suite_tests if t.strength == "definitive"]
    exec_def_cons = {
        c.constraint_id
        for c in i.constraints
        if c.definitive and c.executable_status == ExecutableStatus.EXECUTABLE
    }
    covered = {t.spec.constraint_id for t in definitive} & exec_def_cons
    coverage = (len(covered) / len(exec_def_cons)) if exec_def_cons else 0.0
    details: dict[str, Any] = {
        "definitive_tests": len(definitive),
        "constraint_coverage": round(coverage, 3),
    }
    if len(definitive) < cfg.min_definitive_tests or coverage < cfg.min_constraint_coverage:
        return _abstain(Reason.INSUFFICIENT_EXECUTABLE_COVERAGE, **details)
    if cfg.require_bug_reproducing and not any(t.kind == "bug_reproducing" for t in definitive):
        return _abstain(
            Reason.INSUFFICIENT_EXECUTABLE_COVERAGE,
            note="no definitive bug-reproducing test",
            **details,
        )
    if failing_adv:
        return _abstain(
            Reason.ADVISORY_INVARIANT_FAILED, advisory_failed=[t for t, _ in failing_adv], **details
        )

    m = i.mutation
    if cfg.require_adequacy:
        if m is None or m.score is None or m.eligible == 0:
            return _abstain(Reason.ADEQUACY_UNAVAILABLE, **details)
        if m.eligible < cfg.min_eligible_mutants:
            return _abstain(
                Reason.ADEQUACY_UNAVAILABLE,
                note=f"only {m.eligible} eligible mutant(s)",
                eligible=m.eligible,
                **details,
            )
        if m.score < cfg.min_mutation_score:
            return _abstain(
                Reason.INSUFFICIENT_ADEQUACY, mutation_score=m.score, survived=m.survived, **details
            )
    return Decision(DecisionState.ACCEPT, [Reason.ALL_CHECKS_PASSED], {**details, "mutation_score": m.score if m else None,
                    "note": "verified under the implemented checks; not a proof of correctness; does not authorise merging"})  # fmt: skip


def decide_v11(i: DecisionInputs, cfg: DecisionConfig) -> Decision:
    """ecv-v1.1. Evidence classes and materiality were FROZEN at suite-freeze time (before any candidate existed);
    nothing below consults the candidate to decide what is material."""
    if not i.integrity_ok:
        return _abstain(Reason.SUITE_INTEGRITY_FAILURE)
    if i.security_violation:
        return Decision(
            DecisionState.REJECT,
            [Reason.SECURITY_POLICY_VIOLATION],
            {"violation": i.security_violation},
        )
    if i.failure:
        return _abstain({"provider_failure": Reason.PROVIDER_FAILURE, "budget_exhausted": Reason.BUDGET_EXHAUSTED}.get(i.failure, Reason.INFRASTRUCTURE_FAILURE), failure=i.failure)  # fmt: skip
    if i.public.new_failures:
        return Decision(
            DecisionState.REJECT,
            [Reason.PUBLIC_REGRESSION],
            {"new_failures": i.public.new_failures[:10]},
        )
    pol = i.policy or {}
    by_id = {t.spec.test_id: t for t in i.suite_tests}
    ran = {o.test_id: o for o in (i.suite_run.outcomes if i.suite_run else [])}
    failed = {
        tid: t for tid, t in by_id.items() if ran.get(tid) is not None and ran[tid].status == "fail"
    }
    unexecuted = [
        tid
        for tid in by_id
        if ran.get(tid) is None or ran[tid].status in ("missing", "error", "timeout")
    ]
    cls = lambda t: t.evidence_class or ("definitive" if t.strength == "definitive" else "advisory")  # noqa: E731
    failing_def = [(tid, t.kind) for tid, t in failed.items() if cls(t) == "definitive"]
    if failing_def:
        reason = (
            Reason.BUG_NOT_FIXED
            if any(k == "bug_reproducing" for _, k in failing_def)
            else Reason.INVARIANT_VIOLATED
        )
        return Decision(
            DecisionState.REJECT, [reason], {"failed_tests": [t for t, _ in failing_def]}
        )
    cmat = pol.get("constraint_materiality", {})
    material_conflicts = [
        c.constraint_id
        for c in i.constraints
        if c.conflict_status == ConflictStatus.CONFLICTING and cmat.get(c.constraint_id, True)
    ]
    if material_conflicts:
        return _abstain(Reason.EVIDENCE_CONFLICT, conflicting_constraints=material_conflicts)
    if not i.suite_tests:
        return _abstain(Reason.NO_VALID_COUNTEREXAMPLE, quarantine=pol.get("quarantine_counts"))
    if (
        i.suite_run is None
        or i.suite_run.infrastructure_error
        or i.suite_run.timed_out
        or unexecuted
    ):
        return _abstain(Reason.FROZEN_SUITE_NOT_EXECUTED, unexecuted=unexecuted)
    if not i.public.executed or i.public.candidate_outcome not in ("passed", "failed"):
        return _abstain(Reason.PUBLIC_TESTS_NOT_EXECUTED, outcome=i.public.candidate_outcome)
    required = (
        pol[
            "required_constraints"
        ]  # frozen at freeze time; an explicit empty list means "nothing verifiable"
        if "required_constraints" in pol
        else [
            c.constraint_id
            for c in i.constraints
            if c.definitive and c.executable_status == ExecutableStatus.EXECUTABLE
        ]
    )
    covered = {t.spec.constraint_id for t in i.suite_tests if cls(t) == "definitive"}
    uncovered = sorted(
        set(required) - covered
    )  # includes constraints whose tests were quarantined / invalid / never generated
    details: dict[str, Any] = {
        "required_constraints": len(required),
        "uncovered_required_constraints": uncovered,
        "quarantine": pol.get("quarantine_counts"),
    }
    if uncovered or not required:
        return _abstain(Reason.REQUIRED_CONSTRAINT_UNVERIFIED, **details)
    if cfg.require_bug_reproducing and not any(
        t.kind == "bug_reproducing" and cls(t) == "definitive" for t in i.suite_tests
    ):
        return _abstain(
            Reason.INSUFFICIENT_EXECUTABLE_COVERAGE,
            note="no definitive bug-reproducing test",
            **details,
        )
    material_fail = [
        (tid, cls(t))
        for tid, t in failed.items()
        if cls(t) != "definitive" and (t.material is not False)
    ]
    nonmaterial_fail = [
        tid for tid, t in failed.items() if cls(t) != "definitive" and t.material is False
    ]
    if material_fail:
        reason = (
            Reason.MATERIAL_CORROBORATIVE_FAILURE
            if any(c == "corroborative" for _, c in material_fail)
            else Reason.MATERIAL_ADVISORY_FAILURE
        )
        return _abstain(reason, material_failed=[t for t, _ in material_fail], **details)
    if nonmaterial_fail:
        details["warnings_nonmaterial_failures"] = (
            nonmaterial_fail  # preclassified non-material: reported, never silently dropped
        )
    m = i.mutation
    if cfg.require_adequacy:
        if m is None or m.score is None or m.eligible == 0:
            return _abstain(Reason.ADEQUACY_UNAVAILABLE, **details)
        if m.eligible < cfg.min_eligible_mutants:
            return _abstain(
                Reason.ADEQUACY_UNAVAILABLE, note=f"only {m.eligible} eligible mutant(s)", **details
            )
        num, den = cfg.min_mutation_ratio
        if m.killed * den < num * m.eligible:  # exact rational comparison
            return _abstain(
                Reason.INSUFFICIENT_ADEQUACY, mutation_score=m.score, survived=m.survived, **details
            )
    return Decision(DecisionState.ACCEPT, [Reason.ALL_CHECKS_PASSED], {**details, "mutation_score": m.score if m else None,
                    "note": "verified under the implemented checks; not a proof of correctness; does not authorise merging"})  # fmt: skip
