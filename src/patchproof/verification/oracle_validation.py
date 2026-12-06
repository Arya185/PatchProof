"""Evidence-backed oracle validation (deterministic, textual support only).

A frozen test is only as good as its expected value. This module checks that the expectation is TRACEABLE to
public evidence of the right kind, that the cited evidence exists in this case/base snapshot, that the oracle is
not circular, and that metamorphic relations are not self-comparisons. It does NOT prove semantic entailment:
"the cited snippet textually supports the expectation" is the strongest claim made (see docs/ECV_PROTOCOL_V1_1.md).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from patchproof.evidence.constraints import Constraint
from patchproof.evidence.extraction import VerifierEvidence
from patchproof.verification.models import CounterexampleSpec

ORACLE_VALIDATOR_VERSION = "oracle-1.1"
STRUCTURAL = {
    "no_attribute",
    "has_attribute",
    "type_is",
    "length_equals",
    "is_sorted",
    "all_distinct",
}
VALUE_KINDS = {"equals", "not_equals", "contains", "in_set", "type_is", "length_equals"}
DOC_TRUST = {"public_issue", "documentation"}
METAMORPHIC_WORDS = (
    "invariant",
    "same",
    "unchanged",
    "regardless",
    "order",
    "idempot",
    "twice",
    "commut",
    "symmetr",
    "independent of",
)
STRUCTURAL_WORDS = {
    "is_sorted": ("sort", "order"),
    "all_distinct": ("distinct", "unique", "duplicate"),
}


@dataclass
class OracleResult:
    status: str  # VALID | INVALID | UNCERTAIN
    reasons: list[str] = field(default_factory=list)
    independence: str = "UNKNOWN"  # INDEPENDENT | CIRCULAR | IMPLEMENTATION_DERIVED | UNKNOWN


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def literal_forms(v: Any) -> list[str]:
    forms = [json.dumps(v, sort_keys=True), str(v)]
    if isinstance(v, str):
        forms.append(v)
    if isinstance(v, bool):
        forms.append(str(v).lower())
    if isinstance(v, (list, tuple)):
        forms += [json.dumps(x) for x in v] + [str(x) for x in v]
    return [norm(f) for f in forms if f]


def _self_comparison(spec: CounterexampleSpec) -> bool:
    rel = spec.expected_relation
    args = list(spec.bounded_inputs)
    if rel.kind == "metamorphic" and rel.transform:
        try:
            if rel.transform == "swap_first_two":
                t = [args[1], args[0]] + args[2:]
            elif rel.transform == "reverse_arg0":
                t = [list(reversed(args[0]))] + args[1:]
            else:
                t = [sorted(args[0])] + args[1:]
        except (IndexError, TypeError):
            return False
        return (
            t == args
        )  # the "transformed" call is literally the same call: compares an output with itself
    return False


def validate_oracle(
    spec: CounterexampleSpec,
    constraint: Constraint,
    evidence: dict[str, VerifierEvidence],
    *,
    case_id: str,
    base_commit: str,
) -> OracleResult:
    res = OracleResult("VALID")
    rel = spec.expected_relation

    def invalid(code: str, indep: str | None = None) -> OracleResult:
        res.status = "INVALID"
        res.reasons.append(code)
        if indep:
            res.independence = indep
        return res

    if spec.derived_from_implementation:
        return invalid(
            "IMPLEMENTATION_DERIVED_ORACLE", "IMPLEMENTATION_DERIVED"
        )  # base behaviour may be the bug
    if spec.oracle_kind is None:
        res.status, res.independence = "UNCERTAIN", "UNKNOWN"
        res.reasons.append("ORACLE_NOT_DECLARED")
        return res
    sym = spec.approved_symbol.lower()
    tid = (spec.oracle_template_id or "").lower()
    if tid and (tid == sym or sym in tid):
        return invalid(
            "CIRCULAR_ORACLE", "CIRCULAR"
        )  # the expectation would be computed by the function under test
    if _self_comparison(spec):
        return invalid("SELF_COMPARISON", "CIRCULAR")
    ids = list(spec.oracle_evidence_ids)
    if not ids:
        return invalid("ORACLE_EVIDENCE_MISSING")
    for e in ids:
        ev = evidence.get(e)
        if (
            ev is None
            or ev.item.case_id != case_id
            or ev.item.source.repo_commit != base_commit
            or e not in constraint.evidence_ids
        ):
            return invalid("ORACLE_EVIDENCE_FABRICATED_OR_FOREIGN")
    cited = [evidence[e] for e in ids]
    kind = spec.oracle_kind
    deriv = norm(spec.oracle_derivation)
    texts = [norm(c.text) for c in cited]
    trusts = {c.trust for c in cited}

    def uncertain(code: str) -> OracleResult:
        if res.status == "VALID":
            res.status = "UNCERTAIN"
        res.reasons.append(code)
        return res

    # structural / kind-vs-relation consistency (clearly malformed => INVALID)
    if kind == "EXPECTED_EXCEPTION" and rel.kind != "raises":
        return invalid("ORACLE_KIND_RELATION_MISMATCH")
    if kind == "STRUCTURAL_PROPERTY" and rel.kind not in STRUCTURAL:
        return invalid("ORACLE_KIND_RELATION_MISMATCH")
    if kind in ("DOCUMENTED_LITERAL", "PUBLIC_TEST_EXPECTATION") and rel.kind not in VALUE_KINDS:
        return invalid("ORACLE_KIND_RELATION_MISMATCH")
    if kind == "METAMORPHIC_RELATION" and rel.kind not in ("metamorphic", "idempotent"):
        return invalid("ORACLE_KIND_RELATION_MISMATCH")
    if kind == "TRUSTED_MATHEMATICAL_ORACLE":
        if rel.kind != "bounded_oracle" or (spec.oracle_template_id or "") != (rel.oracle or "?"):
            return invalid("MATH_TEMPLATE_MISMATCH")
        res.independence = "INDEPENDENT"  # allowlisted pure template, never the function under test
    if not deriv:
        return uncertain("DERIVATION_MISSING")
    if not any(deriv in t for t in texts):
        return invalid(
            "DERIVATION_NOT_IN_EVIDENCE"
        )  # claimed support does not exist in the cited public text
    if kind == "DOCUMENTED_LITERAL" and not trusts & DOC_TRUST:
        return uncertain("EVIDENCE_NOT_DOCUMENTATION")
    if kind == "PUBLIC_TEST_EXPECTATION" and "public_test" not in trusts:
        return uncertain("EVIDENCE_NOT_PUBLIC_TEST")
    if kind in (
        "STRUCTURAL_PROPERTY",
        "EXPECTED_EXCEPTION",
        "METAMORPHIC_RELATION",
        "TRUSTED_MATHEMATICAL_ORACLE",
    ) and not trusts & (DOC_TRUST | {"public_test"}):
        return uncertain(
            "IMPLEMENTATION_ONLY_EVIDENCE"
        )  # implementation text alone is not an oracle
    if kind in ("DOCUMENTED_LITERAL", "PUBLIC_TEST_EXPECTATION") and rel.kind != "length_equals":
        if not any(f in deriv for f in literal_forms(rel.expected)):
            return uncertain("EXPECTED_LITERAL_NOT_IN_DERIVATION")
    if kind == "STRUCTURAL_PROPERTY":
        if rel.kind in ("no_attribute", "has_attribute") and norm(rel.name or "") not in deriv:
            return uncertain("ATTRIBUTE_NOT_IN_DERIVATION")
        words = STRUCTURAL_WORDS.get(rel.kind)
        if words and not any(w in deriv for w in words):
            return uncertain("PROPERTY_NOT_IN_DERIVATION")
        if rel.kind == "type_is" and norm(str(rel.expected)) not in deriv:
            return uncertain("TYPE_NOT_IN_DERIVATION")
    if kind == "METAMORPHIC_RELATION" and not any(w in deriv for w in METAMORPHIC_WORDS):
        return uncertain("INVARIANCE_NOT_STATED")
    if kind == "EXPECTED_EXCEPTION" and not any(
        w in deriv for w in (norm(rel.exception or "?"), "raise", "error", "exception")
    ):
        return uncertain("EXCEPTION_NOT_IN_DERIVATION")
    if res.independence == "UNKNOWN" and res.status == "VALID":
        res.independence = "INDEPENDENT"
    return res
