"""Phase 8.14: curated PUBLIC derivatives of the prospective campaign (evidence/prospective/), registered in evidence/MANIFEST.json and merged into dashboard/public/data/lab.json.

Reads the private originals (results/prospective/**, results/prospective_grading/**) through explicit field allowlists, asserts the values the submission states, binds every derivative to the
SHA-256 of its source artifacts, and never copies raw results, model output, test names, patches, evaluator records, host paths or credentials. Read-only on every source; no inference, no grading.
Existing manifest entries and the rest of lab.json are left untouched."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence" / "prospective"
RES = ROOT / "results" / "prospective"
GRD = ROOT / "results" / "prospective_grading"
EXCLUDED = "held-out test names, official patches, reference solutions, raw evaluator records, unrestricted model responses, credentials, absolute host paths, private evaluator locations, raw repository snapshots, candidate patch bytes, public-test failure identifiers"
NOTE = "source hashes are provenance references to originals that are not published; they are not independent public verification of the originals' contents"

ATTEMPTS = [  # (case, run, class)
    ("sympy__sympy-16886", "p16886-r1", "ORIGINAL_PROSPECTIVE"),
    ("sympy__sympy-24562", "p24562-r1", "ORIGINAL_PROSPECTIVE"),
    ("sympy__sympy-15809", "p15809-r1", "ORIGINAL_PROSPECTIVE"),
    ("sympy__sympy-16886", "p16886-r2", "EXPLORATORY_POST_INFRASTRUCTURE_FIX_RERUN"),
]
BUDGET_KEYS = ("http_attempts", "http_by_kind", "logical_generation", "role_generation", "input_tokens_committed", "output_tokens_committed", "credits_reported", "credits_known_calls", "credits_unknown_calls", "blocked_requests", "uncertain_requests", "usage_discrepancies", "halted")
manifest: list[dict] = []


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def J(p: Path) -> dict:
    return json.loads(p.read_text())


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def ratio(label: str, n: int, d: int, note: str = "") -> dict:
    return {"label": label, "value": f"{n}/{d}", "numerator": n, "denominator": d, **({"note": note} if note else {})}


def emit(name: str, obj: dict, sources: list[Path], fields: str) -> None:
    p = OUT / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, sort_keys=True) + "\n")
    manifest.append({"derivative": f"evidence/prospective/{name}", "derivative_sha256": sha(p), "fields_retained": fields, "excluded_categories": EXCLUDED, "note": NOTE, "sources_inspected_in_this_phase": True,
                     "sources": [{"path": rel(s), "sha256": sha(s), "source_remains_private_or_unpublished": True} for s in sorted(set(sources))]})


def build() -> None:
    summ, diag, pub, srcs = {}, {}, {}, []
    for case, run, _ in ATTEMPTS:
        d = RES / case / run
        summ[run] = J(d / "run_summary.json")
        srcs.append(d / "run_summary.json")
        if (d / "diagnostics" / "verifier_diagnostics.json").exists():
            diag[run] = J(d / "diagnostics" / "verifier_diagnostics.json")
            srcs.append(d / "diagnostics" / "verifier_diagnostics.json")
        if (d / "diagnostics" / "matched_public_evaluation_result.json").exists():
            pub[run] = J(d / "diagnostics" / "matched_public_evaluation_result.json")
            srcs.append(d / "diagnostics" / "matched_public_evaluation_result.json")
    g16, g24 = J(GRD / "sympy__sympy-16886.grading.json"), J(GRD / "sympy__sympy-24562.grading.json")
    assoc, nocand = J(GRD / "sympy__sympy-16886.association.json"), J(GRD / "sympy__sympy-15809.no_candidate.json")
    gsrcs = [GRD / "sympy__sympy-16886.grading.json", GRD / "sympy__sympy-24562.grading.json", GRD / "sympy__sympy-16886.association.json", GRD / "sympy__sympy-15809.no_candidate.json", GRD / "grading_input_manifest.json"]

    # ---------- attempts (allowlisted)
    def attempt(case: str, run: str, cls: str) -> dict:
        s = summ[run]
        st = s["stages"]
        cand = st["candidate_generated"].get("candidate_sha256")
        pt = st.get("public_tests_run")
        grading = {"sympy__sympy-16886": "RESOLVED (via identical patch, graded once)", "sympy__sympy-24562": "UNRESOLVED"}.get(case, "NOT_APPLICABLE_NO_CANDIDATE")
        if case == "sympy__sympy-15809":
            status_state, runner_completed = "NO_CANDIDATE", False
        else:
            status_state, runner_completed = ("RESOLVED" if case == "sympy__sympy-16886" else "UNRESOLVED"), True
        a = {"case_id": case, "run_id": run, "classification": cls, "runner_status": s["status"], "runner_completed": runner_completed,
             "candidate_generated": cand is not None, "candidate_sha256": cand, "suite": {"outcome": st["suite_frozen"]["outcome"], "reason": st["suite_frozen"].get("reason"), "suite_digest": None},
             "ecv_decision": st["ecv_evaluated"]["decision"] if "ecv_evaluated" in st else "NOT_RUN", "ecv_reason": st["ecv_evaluated"].get("reason") if "ecv_evaluated" in st else "no candidate; ECV not reached",
             "evidence_count": st["evidence_retrieved"]["evidence_count"], "constraints_extracted": st["constraints_extracted"]["constraints"], "constraints_rejected": st["constraints_extracted"]["rejected_constraints"],
             "runner_profile": st["evidence_retrieved"].get("runner", "pytest (recorded as incompatible: infrastructure failure; no frozen profile existed)"),
             "independent_grading": grading, "outcome_state": status_state, "duration_s": s["duration_s"], "execution_manifest": s.get("execution_manifest", "prospective-exec-0.9.2 (original attempt; before the infrastructure amendment)"), "correctness_before_grading": "UNKNOWN_GRADING_NOT_RUN"}
        if run in pub:
            pr = pub[run]
            a["matched_public"] = {"available": True, "verified": pr["matched_public_verified"], "baseline": {k: pr["baseline"][k] for k in ("executed", "passed", "failed_count", "exit_code")},
                                   "candidate": {k: pr["candidate"][k] for k in ("executed", "passed", "failed_count", "exit_code")}, "new_failures_count": len(pr["new_failures"]), "candidate_classification": pr["candidate_classification"]}
        elif pt:
            a["matched_public"] = {"available": False, "verified": False, "reason": "original attempt: the repository's py.test-based runner was incompatible with the pinned pytest (infrastructure failure); the matched protocol did not yet exist", "recorded_outcome": pt["outcome"]}
        else:
            a["matched_public"] = {"available": False, "verified": "NOT_RUN", "reason": "no candidate"}
        a["verifier_diagnostics_available"] = run in diag
        return a

    allatt = {run: attempt(c, run, cl) for c, run, cl in ATTEMPTS}
    original = [allatt["p16886-r1"], allatt["p24562-r1"], allatt["p15809-r1"]]
    exploratory = [allatt["p16886-r2"]]

    # ---------- independent grading (allowlisted keys only)
    def gr(g: dict) -> dict:
        return {"case_id": g["case_id"], "candidate_sha256": g["candidate_sha256"], "evaluation_status": g["evaluation_status"], "resolved": g["resolved"], "patch_applied": g["patch_applied"], "infrastructure_failure": g["infrastructure_failure"],
                "aggregate_test_counts": {k: g["aggregate_test_counts"][k] for k in ("FAIL_TO_PASS", "PASS_TO_PASS")}, "duration_s": g["duration_s"], "grading_artifact_sha256": g["grading_artifact_sha256"], "environment": g["environment"]}
    gr16, gr24 = gr(g16), gr(g24)
    gr16["associated_attempts"] = [a["run_id"] for a in assoc["associated_attempts"]]
    gr16["counted_as_unique_graded_candidates"] = 1
    gr16["deduplication"] = "patch bytes identical, SHA-256 equal, same base commit and snapshot, single evaluation configuration; graded once"
    gr24["associated_attempts"] = ["p24562-r1"]
    gr24["matched_public_failures_recorded_before_grading"] = "2 new failures (counts only)"
    assert (gr16["resolved"], gr16["aggregate_test_counts"]) == (True, {"FAIL_TO_PASS": {"failed": 0, "passed": 1}, "PASS_TO_PASS": {"failed": 0, "passed": 42}}) and gr16["duration_s"] == 118.7
    assert (gr24["resolved"], gr24["aggregate_test_counts"]) == (False, {"FAIL_TO_PASS": {"failed": 1, "passed": 0}, "PASS_TO_PASS": {"failed": 2, "passed": 103}}) and gr24["duration_s"] == 126.4
    assert gr16["candidate_sha256"] == allatt["p16886-r1"]["candidate_sha256"] == allatt["p16886-r2"]["candidate_sha256"]
    assert gr24["candidate_sha256"] == allatt["p24562-r1"]["candidate_sha256"]
    assert nocand["independent_grading"] == "NOT_APPLICABLE_NO_CANDIDATE" and nocand["finalized"] is False
    grading = {"evidence_class": "INDEPENDENT_GRADING", "harness": "SWE-bench Verified official harness (swebench 3.0.17); one held-out evaluation per unique frozen candidate; no retries", "graded": [gr16, gr24],
               "no_candidate": {"case_id": "sympy__sympy-15809", "run_id": "p15809-r1", "candidate_generated": False, "independent_grading": "NOT_APPLICABLE_NO_CANDIDATE", "original_execution_status": nocand["original_execution_status"],
                                "reproduction_status": nocand["reproduction_status"], "finalized": False, "note": "preserved as an incomplete execution; not retroactively finalized or relabelled"},
               "grading_infrastructure_failures": ratio("Grading infrastructure failures", 0, 2),
               "deviation": "The standard campaign grading script requires all three cases to be finalized and would have written into the original run directories. A separate driver used the same SWEBenchAdapter and settings to grade the two eligible candidates while preserving the original artifacts.",
               "isolation": "held-out test names, official patches and detailed harness output stay in a separate evaluator directory; only allowlisted counts are published; nothing was fed back to the repair agent or verifier",
               "manifest_binding": {"grading_input_manifest_sha256": sha(GRD / "grading_input_manifest.json")}}
    emit("independent_grading.json", grading, gsrcs, "case ids, candidate hashes, statuses, aggregate counts, durations, digests")

    # ---------- verifier diagnostics (3 diagnostic-enabled runs)
    def vsum(run: str) -> dict:
        v, t = diag[run], diag[run]["totals"]
        rej: dict[str, int] = {}
        for s in v["specs"]:
            rej[s["oracle_grounding_failure"]] = rej.get(s["oracle_grounding_failure"], 0) + 1
        cov = v["coverage"]
        return {"run_id": run, "generation_responses": t["generation_responses"], "response_level_failures": t["response_level_failures"], "correction_rounds": v["correction_rounds"], "correction_requests": v["correction"]["requests"],
                "specifications_generated": t["specifications_generated"], "schema_valid": t["schema_valid"], "evidence_span_grounded": t["grounded"], "semantically_valid": t["semantic_valid"],
                "baseline_executable": sum(1 for s in v["specs"] if s["baseline_ok"]), "usable": t["usable"], "oracle_rejections": rej,
                "required_constraints": {"total": len(cov["required"]), "covered": len(cov["required"]) - len(cov["required_uncovered"])}, "defect_constraints": {"total": len(cov["defect_required"]), "covered": len(cov["defect_required"]) - len(cov["defect_uncovered"])},
                "freeze": {"status": v["freeze"]["status"], "reason": v["freeze"]["reason"], "suite_digest": v["freeze"]["suite_digest"]}}
    runs3 = ["p16886-r2", "p24562-r1", "p15809-r1"]
    per = [vsum(r) for r in runs3]
    tot = lambda k: sum(p[k] for p in per)  # noqa: E731
    rejt: dict[str, int] = {}
    for p in per:
        for k, n in p["oracle_rejections"].items():
            rejt[k] = rejt.get(k, 0) + n
    agg = {"specifications_generated": tot("specifications_generated"), "schema_valid": tot("schema_valid"), "evidence_span_grounded": tot("evidence_span_grounded"), "semantically_valid": tot("semantically_valid"), "baseline_executable": tot("baseline_executable"), "usable": tot("usable"),
           "required_constraints": {"total": sum(p["required_constraints"]["total"] for p in per), "covered": sum(p["required_constraints"]["covered"] for p in per)},
           "defect_constraints": {"total": sum(p["defect_constraints"]["total"] for p in per), "covered": sum(p["defect_constraints"]["covered"] for p in per)}, "oracle_rejections": rejt}
    assert agg["specifications_generated"] == 21 and agg["schema_valid"] == 21 and agg["evidence_span_grounded"] == 20 and agg["semantically_valid"] == 0 and agg["baseline_executable"] == 0 and agg["usable"] == 0
    assert agg["required_constraints"] == {"total": 18, "covered": 0} and agg["defect_constraints"] == {"total": 7, "covered": 0}
    assert rejt == {"RULE_NOT_SUPPORTED_BY_EVIDENCE": 20, "IMPLEMENTATION_ONLY_EVIDENCE": 1}
    vd = {"evidence_class": "LIVE_PROSPECTIVE_DIAGNOSTICS", "diagnostic_enabled_runs": runs3, "unavailable": {"run_id": "p16886-r1", "reason": "verifier diagnostics were not persisted for the original attempt (persistence contract added in the infrastructure amendment); its counts are unavailable, and its abstention is not assumed to share the cause observed in the exploratory rerun"},
          "per_run": per, "aggregate": agg,
          "interpretation": "Evidence-span grounding (is the cited evidence real and does the span exist?) is distinct from trusted oracle derivation (does the evidence support a rule the trusted derivation can turn into an oracle?). 20 of 21 specifications passed evidence and span grounding; none passed oracle derivation. The funnel's coarse 'grounding_failure' class label lumps oracle-stage rejections and must not be read as span-grounding failure.",
          "ecv_metrics": {m: "NOT_ESTIMABLE" for m in ("effectiveness", "sensitivity", "specificity", "false_acceptance_rate", "mutation_improvement")}}
    emit("verifier_diagnostics_summary.json", vd, [s for s in srcs if s.name == "verifier_diagnostics.json"], "counts, rejection codes, constraint coverage, freeze outcome")

    # ---------- resources
    def res(run: str) -> dict:
        b = summ[run]["budget"]
        return {"run_id": run, **{k: b[k] for k in BUDGET_KEYS}, "live_inference_duration_s": summ[run]["duration_s"]}
    rl = [res(r) for _, r, _ in ATTEMPTS]
    ag = {"http_attempts": sum(r["http_attempts"] for r in rl), "logical_generations": sum(r["logical_generation"] for r in rl), "input_tokens_committed": sum(r["input_tokens_committed"] for r in rl), "output_tokens_committed": sum(r["output_tokens_committed"] for r in rl),
          "credits_reported": sum(r["credits_reported"] for r in rl), "credits_unknown_calls": sum(r["credits_unknown_calls"] for r in rl), "blocked_requests": sum(r["blocked_requests"] for r in rl), "usage_discrepancies": sum(r["usage_discrepancies"] for r in rl)}
    assert (ag["http_attempts"], ag["logical_generations"], ag["input_tokens_committed"], ag["output_tokens_committed"], ag["credits_reported"]) == (79, 34, 184733, 18051, 9070.0)
    assert ag["credits_unknown_calls"] == 8 and ag["blocked_requests"] == 0 and ag["usage_discrepancies"] == 0
    resources = {"evidence_class": "PROVIDER_REPORTED", "per_run": rl, "aggregate_four_attempts": ag, "grading_duration_s": {"sympy__sympy-16886": gr16["duration_s"], "sympy__sympy-24562": gr24["duration_s"], "total": round(gr16["duration_s"] + gr24["duration_s"], 1), "note": "reported separately from live inference duration; grading made no model requests"},
                 "live_inference_duration_s_total": round(sum(r["live_inference_duration_s"] for r in rl), 1),
                 "notes": ["token counts are committed (provider-reported where available); reservation-based accounting is a separate conservative bound and is not summed here", "credits are provider-reported usage, not verified financial charges", "8 calls (2 per attempt) reported no credits: unknown, not zero, so the credit total is a lower bound",
                           "retries 0, blocked requests 0, usage discrepancies 0, no halts in any attempt"]}
    emit("resource_usage.json", resources, [s for s in srcs if s.name == "run_summary.json"] + gsrcs[:2], "request, token, credit and duration totals")

    # ---------- attempts files
    emit("original_attempts.json", {"evidence_class": "ORIGINAL_PROSPECTIVE", "note": "first prospective attempts under the frozen protocol; 16886-r1 ran before the infrastructure amendment; kept separate from the exploratory rerun", "attempts": original}, [s for s in srcs if s.name != "verifier_diagnostics.json"], "statuses, hashes, counts, classifications")
    emit("exploratory_attempts.json", {"evidence_class": "EXPLORATORY_RERUN", "note": "an exploratory rerun after the infrastructure fix; the candidate is byte-identical to the original attempt's, so it is the same graded candidate and is not counted twice", "attempts": exploratory,
                                        "identical_patch_association": {"original_run": "p16886-r1", "exploratory_run": "p16886-r2", "candidate_sha256": gr16["candidate_sha256"], "byte_identical": True, "graded_once": True}}, [s for s in srcs if s.name != "verifier_diagnostics.json"], "statuses, hashes, counts, classifications")

    # ---------- campaign
    graded = [gr16, gr24]
    metrics = {"distinct_cases": 3, "original_attempts": 3, "exploratory_attempts": 1, "total_executions": 4,
               "candidate_generation_coverage": ratio("Candidate generation coverage (original attempts)", sum(a["candidate_generated"] for a in original), len(original)),
               "unique_candidates_graded": len(graded), "resolved": sum(g["resolved"] for g in graded), "unresolved": sum(not g["resolved"] for g in graded), "no_candidate_cases": 1,
               "resolution_among_graded_unique": ratio("Resolution among graded unique candidates", sum(g["resolved"] for g in graded), len(graded), "descriptive only; not a general repair accuracy"),
               "conservative_resolution_yield": ratio("Conservative resolution yield (original cases)", 1, 3, "15809 counted as not resolved"),
               "grading_infrastructure_failures": ratio("Grading infrastructure failures", sum(g["infrastructure_failure"] for g in graded), len(graded)),
               "matched_public_availability_original": ratio("Matched public-test availability (original attempts)", sum(a["matched_public"]["available"] for a in original), 3),
               "matched_public_availability_all": ratio("Matched public-test availability (all attempts)", sum(a["matched_public"]["available"] for a in original + exploratory), 4),
               "frozen_suite_coverage": ratio("Frozen-suite coverage (all attempts)", sum(a["suite"]["suite_digest"] is not None for a in original + exploratory), 4),
               "ecv_evaluation_coverage": ratio("Prospective ECV evaluation coverage (all attempts)", sum(a["ecv_decision"] != "NOT_RUN" for a in original + exploratory), 4)}
    assert [metrics[k]["value"] for k in ("candidate_generation_coverage", "resolution_among_graded_unique", "conservative_resolution_yield", "grading_infrastructure_failures", "matched_public_availability_original", "matched_public_availability_all", "frozen_suite_coverage", "ecv_evaluation_coverage")] == ["2/3", "1/2", "1/3", "0/2", "1/3", "2/4", "0/4", "0/4"]
    assert (metrics["resolved"], metrics["unresolved"]) == (1, 1)
    campaign = {"evidence_class": "PROSPECTIVE_CAMPAIGN", "title": "Prospective evaluation (prospective-eval-0.9, execution manifest prospective-exec-0.9.4)", "protocol": "prospective-eval-0.9", "execution_manifest_chain_head": "prospective-exec-0.9.4",
                "execution_manifest_sha256": "765193a80144d5f3ef8e25b5a7ec59b2ecbdd0cb2ac0fdeae4dc0befb127206e", "metrics": metrics,
                "not_estimable": {m: "NOT_ESTIMABLE" for m in ("ecv_effectiveness", "ecv_sensitivity", "ecv_specificity", "ecv_false_acceptance_rate", "ecv_mutation_improvement")},
                "not_estimable_reason": "no prospective attempt produced a frozen suite, so ECV never evaluated a candidate; a matched ECV comparison was impossible",
                "headline": "One of two uniquely graded candidates was independently resolved (descriptive). No prospective ECV verdicts exist.", "claims_not_made": ["general repair accuracy", "ECV effectiveness or false-acceptance rate", "that ECV improved repair accuracy or prevented incorrect repairs", "retrieval superiority", "that four attempts are four independent cases"],
                "conclusion": "PatchProof demonstrated autonomous repair on real software repositories, including an independently resolved SWE-bench Verified candidate. Its controlled experiments validated the mechanics of frozen counterexample verification and mutation-informed testing. However, prospective evaluation exposed a substantial oracle-derivation coverage limitation: none of the generated specifications became usable verification oracles. Consequently, prospective ECV effectiveness remains unestablished.",
                "amendments": [
                    {"id": "A1", "title": "Original pytest compatibility failure", "detail": "On the first original attempt (16886-r1) the repository's runner was incompatible with the pinned pytest, so matched public verification was unavailable (infrastructure failure, not a candidate result)."},
                    {"id": "A2", "title": "Frozen native SymPy runner", "detail": "A repository-aware runner profile (pytest or native `bin/test`) is selected once from the immutable baseline, frozen before repair and never switched; identical for baseline, candidate and ECV."},
                    {"id": "A3", "title": "Diagnostic persistence", "detail": "Sanitized, allowlisted, write-once diagnostics now persist the verifier funnel and public-test execution; 16886-r1 predates this, so its funnel is unavailable."},
                    {"id": "A4", "title": "Execution manifest amendment", "detail": "prospective-exec-0.9.3 and 0.9.4 were frozen before further runs (0.9.4 is the active manifest). The protocol, registry and snapshots were not changed."},
                    {"id": "A5", "title": "Exploratory rerun classification", "detail": "16886-r2 is an EXPLORATORY_POST_INFRASTRUCTURE_FIX_RERUN with its own run id; 16886-r1 remains the original prospective attempt. 24562 and 15809 were first attempts under the amended infrastructure."}],
                "manifest_binding": {"grading_input_manifest_sha256": sha(GRD / "grading_input_manifest.json")}}
    emit("campaign_summary.json", campaign, gsrcs + [s for s in srcs if s.name == "run_summary.json"], "counts, ratios, statuses, labels")

    # ---------- limitations
    lim = {"evidence_class": "LIMITATIONS", "items": [
        {"id": "L1", "title": "Small sample", "detail": "Three distinct cases, four executions; one of two graded unique candidates resolved. No statistical or general repair-accuracy claim."},
        {"id": "L2", "title": "Single model and configuration", "detail": "One generation model, one embedding and one rerank model, one temperature."},
        {"id": "L3", "title": "Infrastructure amendment after the first original attempt", "detail": "16886-r1 ran before the native-runner and diagnostic-persistence amendments; 24562 and 15809 ran after."},
        {"id": "L4", "title": "Exploratory rerun of 16886", "detail": "Kept separate; the identical patch is graded once and counted once."},
        {"id": "L5", "title": "Missing original verifier diagnostics", "detail": "16886-r1 has no persisted verifier funnel; its abstention cause is not inferred from r2."},
        {"id": "L6", "title": "Oracle-rule expressivity limitation", "detail": "No generated specification became a usable oracle (20 of 21 rejected for RULE_NOT_SUPPORTED_BY_EVIDENCE, 1 for IMPLEMENTATION_ONLY_EVIDENCE); required-constraint coverage 0/18, defect-constraint coverage 0/7."},
        {"id": "L7", "title": "Exception-aware reproduction limitation", "detail": "On 15809 the reproducer raised the issue's own exception but the frozen classifier labelled it other_error and the agent abstained. The causal link is a hypothesis, unresolved."},
        {"id": "L8", "title": "Incomplete 15809 finalization", "detail": "15809 ended FAILED_candidate_generated with no candidate; it was not finalized or relabelled."},
        {"id": "L9", "title": "No prospective ECV verdicts", "detail": "ECV evaluated no candidate in any attempt; effectiveness, sensitivity, specificity, false-acceptance rate and mutation improvement are NOT_ESTIMABLE."},
        {"id": "L10", "title": "Incomplete provider credit reporting", "detail": "8 calls reported no credits; totals are provider-reported lower bounds, not verified charges."},
        {"id": "L11", "title": "Grading infrastructure and driver deviation", "detail": "A separate driver (same adapter and settings) graded the two eligible candidates because the campaign script needed all three cases finalized and would have modified original run directories. Grading is a single local evaluation per candidate with no retries."},
        {"id": "L12", "title": "Git history discrepancy", "detail": "HEAD is a merge commit dated 2026-12-07, before the campaign, whose tree equals its first parent's; it changed no frozen artifact. The session-start status snapshot showed an earlier commit, which the reflog does not explain; unresolved and not attributed."}]}
    emit("limitations.json", lim, gsrcs[:1], "limitation statements only")

    # ---------- manifest + lab.json
    mp = ROOT / "evidence" / "MANIFEST.json"
    m = json.loads(mp.read_text())
    mine = {e["derivative"] for e in manifest}
    m["files"] = [e for e in m["files"] if e["derivative"] not in mine] + manifest
    mp.write_text(json.dumps(m, indent=1, sort_keys=True) + "\n")
    lp = ROOT / "dashboard" / "public" / "data" / "lab.json"
    lab = json.loads(lp.read_text())
    lab["prospective"] = {"campaign": campaign, "original_attempts": original, "exploratory_attempts": exploratory, "independent_grading": grading, "verifier_diagnostics": vd, "resources": resources, "limitations": lim["items"]}
    lab["headline"].update({"prospective_distinct_cases": 3, "prospective_unique_candidates_graded": 2, "prospective_resolved": 1, "prospective_ecv_verdicts": 0})
    lab["categories"] = [c for c in lab["categories"] if c[0] not in ("H", "I")] + [["H", "Original prospective evaluation", "PROSPECTIVE (ORIGINAL)"], ["I", "Exploratory prospective rerun", "EXPLORATORY RERUN"], ["J", "Independent grading", "INDEPENDENT GRADING"]]
    lp.write_text(json.dumps(lab, indent=1, sort_keys=True))
    print("derivatives:", [e["derivative"] for e in manifest])


if __name__ == "__main__":
    build()
