"""Deterministic revision-eligibility policy. Based only on ECV reason codes; never on the agent's wish to obtain ACCEPT."""

from __future__ import annotations

POLICY_VERSION = "repair-revision-policy-0.4"

# decision REJECT + one of these codes: a grounded assertion in the frozen suite failed -> a concrete repairable defect.
ALLOWED = {
    "BUG_NOT_FIXED": "grounded bug-reproducing assertion still fails",
    "INVARIANT_VIOLATED": "grounded regression assertion fails",
}
# Never a trigger (documented; asserted by tests). PUBLIC_REGRESSION is handled by the repair agent's own public-test loop, not by ECV feedback.
PROHIBITED = {
    "REQUIRED_CONSTRAINT_UNVERIFIED": "verifier cannot cover the constraint; the candidate is not at fault",
    "MUTATION_EVIDENCE_MISSING": "missing evidence alone", "ADEQUACY_UNAVAILABLE": "insufficient eligible mutants", "INSUFFICIENT_ADEQUACY": "mutation evidence alone",
    "INTEGRITY_FAILURE": "frozen suite or snapshot integrity", "CANDIDATE_HASH_MISMATCH": "candidate integrity", "SECURITY_POLICY_VIOLATION": "safety",
    "FROZEN_SUITE_NOT_EXECUTED": "infrastructure/inconclusive without recoverable cause", "NO_FROZEN_SUITE": "no verification ran", "PUBLIC_REGRESSION": "owned by the agent's public-test loop",
    "PUBLIC_TESTS_NOT_EXECUTED": "execution failure", "ALL_CHECKS_PASSED": "already accepted",
}  # fmt: skip


def revision_trigger(decision: str, reason_codes: list[str], attempts_used: int, max_attempts: int) -> tuple[bool, str]:
    if decision != "REJECT":
        return False, f"decision_{decision}_not_repairable"
    if any(r in PROHIBITED for r in reason_codes):
        return False, "prohibited_reason_present"
    hit = [r for r in reason_codes if r in ALLOWED]
    if not hit:
        return False, "no_allowed_reason"
    if attempts_used >= max_attempts:
        return False, "budget_exhausted"
    return True, hit[0]
