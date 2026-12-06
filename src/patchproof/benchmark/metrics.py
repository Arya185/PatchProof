from __future__ import annotations

from typing import Any


def rate(num: int, den: int) -> float | None:
    """Never divide by zero: a rate with an empty denominator is None (unavailable), not 0 or 1."""
    return round(num / den, 4) if den else None


def ecv_case_metrics(manifest: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    diag = manifest.get("diagnostics", {})
    cons = manifest.get("constraints", [])
    proposed = len(cons) + len(diag.get("extraction", {}).get("rejected", []))
    executable = [
        c for c in cons if c["executable_status"] == "executable" and c["conflict_status"] == "none"
    ]
    definitive_exec = [
        c
        for c in executable
        if c["confidence_category"] in ("explicit_documented", "public_test_supported")
    ]
    tests = manifest.get("tests", [])
    covered = {t["spec"]["constraint_id"] for t in tests if t["strength"] == "definitive"}
    mu = report.get("mutation", {})
    pub = report.get("public", {})
    outcomes = {o["test_id"]: o["status"] for o in report.get("frozen", {}).get("outcomes", [])}
    retr = diag.get("retrieval", {})
    budget = report.get("budget", {}).get("used", {})
    return {
        "retrieval_and_evidence": {
            "retrieved_evidence_count": diag.get("evidence_count"),
            "unique_evidence_count": diag.get("unique_evidence"),
            "provenance_group_count": diag.get("provenance_groups"),
            "duplicate_reduction": (
                retr.get("candidate_pool_size", 0) - retr.get("retrieved_chunks", 0)
            )
            if retr
            else None,
            "constraint_count": len(cons),
            "constraints_proposed_by_model": proposed,
            "evidence_backed_constraint_rate": rate(len(cons), proposed),
            "conflicting_constraint_count": sum(
                c["conflict_status"] == "conflicting" for c in cons
            ),
            "executable_constraint_coverage": rate(
                len(covered & {c["constraint_id"] for c in definitive_exec}), len(definitive_exec)
            ),
            "retrieval_latency_ms": retr.get("retrieval_latency_ms"),
            "rerank_latency_ms": retr.get("rerank_latency_ms"),
            "embed_latency_ms": retr.get("embed_latency_ms"),
        },  # fmt: skip
        "verification": {
            "generated_counterexample_count": (
                diag.get("specs", {}).get("valid", 0)
                + len(diag.get("specs", {}).get("rejected", []))
            ),
            "valid_frozen_counterexample_count": len(tests),
            "bug_reproducing_tests": sum(t["kind"] == "bug_reproducing" for t in tests),
            "regression_preservation_tests": sum(
                t["kind"] == "regression_preservation" for t in tests
            ),
            "counterexample_failures_on_candidate": sum(s == "fail" for s in outcomes.values()),
            "decision": report.get("decision", {}).get("state"),
            "decision_reason_codes": report.get("decision", {}).get("reason_codes"),
            "verification_runtime_s": report.get("duration_s"),
        },  # fmt: skip
        "mutation_adequacy": {
            "attempted": mu.get("attempted"),
            "eligible": mu.get("eligible"),
            "killed": mu.get("killed"),
            "survived": mu.get("survived"),
            "invalid": mu.get("invalid"),
            "timeouts": mu.get("timeouts"),
            "errors": mu.get("errors"),
            "suspected_equivalent": mu.get("suspected_equivalent"),
            "public_test_mutation_score": mu.get("public_only_score"),
            "ecv_mutation_score": mu.get("ecv_only_score"),
            "combined_mutation_score": mu.get("mutation_score"),
            "additional_ecv_only_kills": mu.get("killed_by_ecv_only"),
            "unavailable_reason": mu.get("unavailable_reason"),
        },  # fmt: skip
        "operational": {
            "api_requests_verifier_side": (
                budget.get("extraction_requests", 0) + budget.get("verifier_requests", 0)
            )
            if budget
            else None,
            "input_tokens": budget.get("input_tokens"),
            "output_tokens": budget.get("output_tokens"),
            "sie_credits_provider_reported": budget.get("credits"),
            "monetary_cost": "unavailable (credit pricing unverified; no conversion made)",
            "http_attempts": budget.get("http_attempts"),
            "execution_seconds": budget.get("exec_s"),
            "public_candidate_outcome": pub.get("candidate_outcome"),
        },  # fmt: skip
    }


def decision_tally(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """entries: {decision, origin, official (resolved|unresolved|error|blocked|None)}. Denominators always reported."""
    n = len(entries)
    acc = [e for e in entries if e["decision"] == "ACCEPT"]
    rej = [e for e in entries if e["decision"] == "REJECT"]
    abst = [e for e in entries if e["decision"] == "ABSTAIN"]
    graded = [e for e in entries if e.get("official") in ("resolved", "unresolved")]
    acc_g = [e for e in acc if e in graded]
    rej_g = [e for e in rej if e in graded]
    res = lambda es: sum(e["official"] == "resolved" for e in es)  # noqa: E731
    return {
        "cases": n, "accept": len(acc), "reject": len(rej), "abstain": len(abst),
        "graded": len(graded), "official_resolved": res(graded),
        "accepted_and_resolved": res(acc_g), "accepted_but_unresolved": len(acc_g) - res(acc_g),
        "rejected_but_resolved": res(rej_g),
        "false_acceptance_rate": {"value": rate(len(acc_g) - res(acc_g), len(acc_g)), "numerator": len(acc_g) - res(acc_g), "denominator": len(acc_g)},
        "acceptance_coverage": {"value": rate(len(acc), n), "numerator": len(acc), "denominator": n},
        "official_resolution_rate": {"value": rate(res(graded), len(graded)), "numerator": res(graded), "denominator": len(graded)},
        "origins": sorted({e.get("origin", "unknown") for e in entries}),
        "note": "synthetic and historical_agent entries must not be pooled in a headline rate; no significance claim is made",
    }  # fmt: skip
