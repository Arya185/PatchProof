from __future__ import annotations

from typing import Any

from patchproof.benchmark.conditions import ConditionResult


def compare(
    b0: ConditionResult | None,
    b1: ConditionResult,
    ecv: ConditionResult,
    public_tests_only: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """B0-vs-B1 (retrieval) and B1-vs-ECV (verification, identical candidate hash)."""
    out: dict[str, Any] = {
        "case_id": b1.case_id,
        "design": "B0 vs B1 = retrieval effect; B1 vs ECV = verification effect on the identical candidate",
    }
    identical = b1.candidate_sha256 is not None and b1.candidate_sha256 == ecv.candidate_sha256
    out["verification_effect"] = {
        "valid": identical,
        "b1_candidate_sha256": b1.candidate_sha256,
        "ecv_candidate_sha256": ecv.candidate_sha256,
        "b1_public_decision": b1.public_decision,
        "ecv_decision": ecv.ecv_decision,
        "ecv_reason_codes": ecv.ecv_reasons,
        "interpretation": (
            "identical candidate: only the verification method differs"
            if identical
            else "INVALID: B1 and ECV were not run on the same candidate hash; no verification-effect claim is made"
        ),
    }
    if public_tests_only is not None:
        out["verification_effect"]["b1_existing_public_tests_only"] = public_tests_only
    if b0 is not None:
        out["retrieval_effect"] = {
            "b0": {"run_id": b0.run_id, "candidate_sha256": b0.candidate_sha256, "public_decision": b0.public_decision,
                   "controller_version": b0.controller_version, "official": b0.official},
            "b1": {"run_id": b1.run_id, "candidate_sha256": b1.candidate_sha256, "public_decision": b1.public_decision,
                   "controller_version": b1.controller_version, "official": b1.official},
            "same_controller_version": b0.controller_version == b1.controller_version,
            "interpretation": (
                "different candidates by construction; one run per arm is an anecdote. B1 changes embeddings, reranking AND selection together."
            ),
        }  # fmt: skip
        if b0.controller_version != b1.controller_version:
            out["retrieval_effect"]["warning"] = (
                "runs use different controller versions: NOT a controlled comparison"
            )
    out["caveats"] = [
        "Provider generation is non-deterministic even at temperature 0; this is not a perfectly controlled stochastic experiment.",
        "Three (or fewer) historical cases support no statistical-significance claim.",
        "ECV ACCEPT means verified under the implemented checks, not proven correct.",
    ]
    if not ecv.prospective:
        out["caveats"].append(
            "RETROSPECTIVE: the ECV suite was frozen after this candidate existed (the verifier never saw it); not a prospectively frozen experiment."
        )
    out["official"] = {
        "b0": b0.official if b0 else None,
        "b1": b1.official,
        "note": "official grading is one-way and optional; None = not graded",
    }
    return out
