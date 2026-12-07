"""Deterministic successor decision policy (ecv-next-policy-0.3). Same ACCEPT/REJECT/ABSTAIN semantics; uses the historical mutation thresholds
(from the frozen DecisionConfig defaults, unchanged). Never uses official grading outcomes. NOT_RUN is never converted to ACCEPT or REJECT."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from patchproof.verification.decision import DecisionConfig

POLICY_VERSION = "ecv-next-policy-0.3"


@dataclass
class Inputs:
    suite_frozen: bool
    integrity_ok: bool = True
    candidate_hash_ok: bool = True
    public_tests_passed: bool | None = None
    defect_constraints_uncovered: list[str] = field(default_factory=list)
    required_uncovered: list[str] = field(default_factory=list)
    reproducer_failures: list[str] = field(default_factory=list)  # frozen bug-reproducing tests that FAIL on the candidate
    regression_failures: list[str] = field(default_factory=list)  # frozen regression/advisory tests that FAIL on the candidate (grounded)
    inconclusive: list[str] = field(default_factory=list)  # infrastructure or runner errors on frozen tests
    mutation: dict[str, Any] | None = None
    safety_ok: bool = True


def decide(i: Inputs, cfg: DecisionConfig | None = None) -> tuple[str, list[str], dict[str, Any]]:
    cfg = cfg or DecisionConfig()
    if not i.suite_frozen:
        return "NOT_RUN", ["NO_FROZEN_SUITE"], {}
    if not i.integrity_ok or not i.candidate_hash_ok:
        return "ABSTAIN", ["INTEGRITY_FAILURE" if not i.integrity_ok else "CANDIDATE_HASH_MISMATCH"], {}
    if not i.safety_ok:
        return "REJECT", ["SECURITY_POLICY_VIOLATION"], {}
    if i.reproducer_failures:
        return "REJECT", ["BUG_NOT_FIXED"], {"failed": i.reproducer_failures}
    if i.regression_failures:
        return "REJECT", ["INVARIANT_VIOLATED"], {"failed": i.regression_failures}
    if i.public_tests_passed is False:
        return "REJECT", ["PUBLIC_REGRESSION"], {}
    if i.inconclusive:
        return "ABSTAIN", ["FROZEN_SUITE_NOT_EXECUTED"], {"tests": i.inconclusive}
    if i.public_tests_passed is None:
        return "ABSTAIN", ["PUBLIC_TESTS_NOT_EXECUTED"], {}
    if i.defect_constraints_uncovered or i.required_uncovered:
        return "ABSTAIN", ["REQUIRED_CONSTRAINT_UNVERIFIED"], {"defect_uncovered": i.defect_constraints_uncovered, "required_uncovered": i.required_uncovered}
    m = i.mutation
    if not m or m.get("status") != "RAN":
        return "ABSTAIN", ["MUTATION_EVIDENCE_MISSING"], {}
    if m["eligible"] < cfg.min_eligible_mutants:
        return "ABSTAIN", ["ADEQUACY_UNAVAILABLE"], {"eligible": m["eligible"]}
    if m["combined_killed"] / m["eligible"] < cfg.min_mutation_score:
        return "ABSTAIN", ["INSUFFICIENT_ADEQUACY"], {"score": round(m["combined_killed"] / m["eligible"], 3)}
    return "ACCEPT", ["ALL_CHECKS_PASSED"], {}
