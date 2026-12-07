"""Generic, deterministic semantic test-validity gate (runs BEFORE freeze, with no candidate in existence).

VALID / INVALID / UNCERTAIN. Cross-type equality is NOT categorically rejected: the declared `post`
transformation and the observed operand category (reported by the trusted runner on the HISTORICAL BASE) decide
comparability. Only clearly malformed relations are INVALID; anything not establishable is UNCERTAIN and is
quarantined (never executed as a gating test, never able to trigger a definitive REJECT).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from patchproof.evidence.constraints import Constraint
from patchproof.evidence.extraction import VerifierEvidence
from patchproof.verification.models import CounterexampleSpec, TestOutcome
from patchproof.verification.oracle_validation import ORACLE_VALIDATOR_VERSION, validate_oracle

SEMANTIC_VALIDATOR_VERSION = (
    "semantic-1.1.1"  # 1.1.1: unchecked free-text preconditions are UNCERTAIN, not VALID
)
COMPARABLE = {
    ("number", "number"), ("number", "bool"), ("bool", "number"), ("bool", "bool"), ("string", "string"),
    ("sequence", "sequence"), ("mapping", "mapping"), ("none", "none"),
}  # fmt: skip
POST_CATEGORY = {
    "len": "number",
    "sorted_list": "sequence",
    "sorted_set": "sequence",
    "str": "string",
    "repr": "string",
    "type_name": "string",
    "bool": "bool",
}


def category(v: Any) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int | float):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list | tuple | set | frozenset):
        return "sequence"
    if isinstance(v, dict):
        return "mapping"
    if v is None:
        return "none"
    return "object"


class SemanticResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test_id: str
    constraint_id: str
    validation_status: str  # VALID | INVALID | UNCERTAIN
    reason_codes: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    relation_type: str
    expected_operand_category: str | None = None
    observed_operand_category: str | None = None
    oracle_validation_status: str = "UNCERTAIN"
    oracle_independence_status: str = "UNKNOWN"
    precondition_status: str = "NONE_DECLARED"
    validator_version: str = f"{SEMANTIC_VALIDATOR_VERSION}+{ORACLE_VALIDATOR_VERSION}"


def _decode(v: Any) -> Any:
    if isinstance(v, dict) and set(v) == {"$tuple"}:
        return [_decode(x) for x in v["$tuple"]]
    return v


def check_preconditions(spec: CounterexampleSpec, constraint: Constraint) -> tuple[str, list[str]]:
    """Bounded deterministic checks of the LITERAL inputs; no model-supplied expression is ever evaluated."""
    if not spec.precondition_checks:
        return (
            ("UNCHECKED_TEXT", ["PRECONDITIONS_UNCHECKED"])
            if constraint.preconditions
            else ("NONE_DECLARED", [])
        )
    reasons: list[str] = []
    for c in spec.precondition_checks:
        if c.arg >= len(spec.bounded_inputs):
            return "VIOLATED", ["PRECONDITION_ARG_OUT_OF_RANGE"]
        v = _decode(spec.bounded_inputs[c.arg])
        ok = True
        if c.kind == "arg_int_range":
            ok = (
                isinstance(v, int)
                and not isinstance(v, bool)
                and (c.lo is None or v >= c.lo)
                and (c.hi is None or v <= c.hi)
            )
        elif c.kind == "arg_nonempty":
            ok = hasattr(v, "__len__") and len(v) > 0
        elif c.kind == "arg_type":
            ok = {
                "int": int,
                "float": float,
                "str": str,
                "list": list,
                "tuple": list,
                "dict": dict,
                "bool": bool,
            }[c.type or "int"] is type(v) or (
                c.type == "float" and isinstance(v, int | float) and not isinstance(v, bool)
            )
        elif c.kind == "arg_sorted":
            ok = isinstance(v, list) and v == sorted(v)
        elif c.kind == "arg_len_max":
            ok = hasattr(v, "__len__") and c.hi is not None and len(v) <= c.hi
        if not ok:
            reasons.append(f"PRECONDITION_VIOLATED:{c.kind}")
    return ("VIOLATED", reasons) if reasons else ("CHECKED", [])


def check_relation_static(spec: CounterexampleSpec) -> tuple[list[str], list[str], str | None]:
    """-> (invalid_reasons, uncertain_reasons, expected_operand_category)."""
    rel, inv, unc = spec.expected_relation, [], []
    ecat = category(rel.expected) if rel.expected is not None or rel.kind == "equals" else None
    post = POST_CATEGORY.get(rel.post)
    if rel.kind == "raises":
        if rel.expected is not None or not rel.exception:
            inv.append("MALFORMED_EXCEPTION_SPEC")
    elif rel.kind in ("equals", "not_equals"):
        if post and ecat and (ecat, post) not in COMPARABLE:
            inv.append(
                "RELATION_OPERAND_MISMATCH"
            )  # e.g. len(...) compared with a list: can never be equal
    elif rel.kind == "contains":
        if rel.post in ("len", "bool", "type_name"):
            inv.append("CONTAINS_ON_NON_COLLECTION")
        elif rel.post in ("str", "repr") and ecat != "string":
            inv.append("RELATION_OPERAND_MISMATCH")
    elif rel.kind == "in_set":
        if post and any((category(x), post) not in COMPARABLE for x in (rel.expected or [])):
            inv.append("RELATION_OPERAND_MISMATCH")
    elif rel.kind in ("is_sorted", "all_distinct") and rel.post in (
        "len",
        "bool",
        "type_name",
        "str",
        "repr",
    ):
        inv.append("STRUCTURAL_ON_NON_COLLECTION")
    return inv, unc, ecat


def validate_semantics(
    spec: CounterexampleSpec,
    constraint: Constraint,
    evidence: dict[str, VerifierEvidence],
    *,
    case_id: str,
    base_commit: str,
) -> SemanticResult:
    inv, unc, ecat = check_relation_static(spec)
    pstatus, preasons = check_preconditions(spec, constraint)
    o = validate_oracle(spec, constraint, evidence, case_id=case_id, base_commit=base_commit)
    reasons = [*inv, *preasons, *o.reasons]
    if (
        pstatus == "UNCHECKED_TEXT"
    ):  # a declared precondition we cannot verify with trusted structured checks must not authorise ACCEPT
        reasons.append("PRECONDITIONS_UNCHECKED_REQUIRED")
    status = "VALID"
    if inv or pstatus == "VIOLATED" or o.status == "INVALID":
        status = "INVALID"
    elif unc or o.status == "UNCERTAIN" or pstatus == "UNCHECKED_TEXT":
        status = "UNCERTAIN"
    return SemanticResult(
        test_id=spec.test_id, constraint_id=spec.constraint_id, validation_status=status, reason_codes=reasons,
        evidence_ids=list(spec.evidence_ids), relation_type=spec.expected_relation.kind, expected_operand_category=ecat,
        oracle_validation_status=o.status, oracle_independence_status=o.independence, precondition_status=pstatus,
    )  # fmt: skip


@dataclass
class BaselineInterpretation:
    kind: str  # valid_assertion_pass | valid_behavioral_failure | expected_exception | uncertain | invalid | unstable | timeout | infrastructure
    usable: bool
    reasons: list[str]
    observed_category: str | None = None


def interpret_baseline(spec: CounterexampleSpec, runs: list[TestOutcome]) -> BaselineInterpretation:
    """Interpret two repeated BASE executions. A baseline failure alone never proves a valid bug-reproducing test."""
    a, b = runs[0], runs[-1]
    if a.status != b.status:
        return BaselineInterpretation("unstable", False, ["UNSTABLE_ON_BASE"])
    st = a.status
    if st == "timeout":
        return BaselineInterpretation("timeout", False, ["TIMEOUT_ON_BASE"])
    if st == "missing":
        return BaselineInterpretation("infrastructure", False, ["NOT_EXECUTED_ON_BASE"])
    if st == "error":
        msg = a.message
        if msg.startswith(("import_error", "symbol_missing")):
            return BaselineInterpretation("invalid", False, ["UNRESOLVABLE_TARGET_ON_BASE"])
        return BaselineInterpretation(
            "uncertain", False, ["UNEXPECTED_EXCEPTION_ON_BASE"]
        )  # quarantined, not evidence of a defect
    rel = spec.expected_relation
    if st == "pass":
        return BaselineInterpretation(
            "expected_exception" if rel.kind == "raises" else "valid_assertion_pass",
            True,
            [],
            a.observed_category,
        )
    # st == "fail": a behavioural assertion failed; is the comparison itself meaningful?
    obs = a.observed_category
    if rel.kind in ("equals", "not_equals", "in_set") and obs is not None:
        ecat = category(rel.expected if rel.kind != "in_set" else (rel.expected or [None])[0])
        if (ecat, obs) not in COMPARABLE:
            return BaselineInterpretation(
                "uncertain", False, ["CROSS_TYPE_COMPARISON_UNSUPPORTED"], obs
            )
    if rel.kind == "contains" and obs not in (None, "sequence", "string"):
        return BaselineInterpretation(
            "uncertain", False, ["CONTAINS_ON_NON_COLLECTION_OBSERVED"], obs
        )
    return BaselineInterpretation("valid_behavioral_failure", True, [], obs)
