"""Phase 8.6: curated PUBLIC derivatives for the successor experiments, budget validation and the Research Lab data file. Reads private originals with explicit field allowlists,
asserts the values the submission states, hashes sources and derivatives, appends to evidence/MANIFEST.json (existing entries untouched) and writes dashboard/public/data/lab.json from
CURATED evidence only (so a fresh clone can render it). Raw provider responses, transcripts, host paths, tokens, private check source and storage are never copied."""

from __future__ import annotations

import glob
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence"
EXCLUDED = "raw model replies and transcripts, credentials, session tokens, host paths, private correctness-check source, raw audit logs, raw product storage, held-out tests, gold patches, evaluator data"
manifest: list[dict] = []


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def J(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text())


def emit(rel: str, obj: dict, sources: list[str], fields: str) -> None:
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, sort_keys=True) + "\n")
    manifest.append({"derivative": f"evidence/{rel}", "derivative_sha256": sha(p), "fields_retained": fields, "excluded_categories": EXCLUDED, "sources": [{"path": s, "sha256": sha(ROOT / s), "source_remains_private_or_unpublished": True} for s in sources],
                     "note": "source hashes are provenance references to originals that are not published; they are not independent public verification", "sources_inspected_in_this_phase": True})


def run_dir(pattern: str) -> str:
    return str(Path(sorted(glob.glob(str(ROOT / pattern)))[-1]).relative_to(ROOT))


R1 = "results/phase8_4_live/run_20261207T150140Z_LIVE"
R2 = run_dir("results/phase8_4_live/run_*_R2_LIVE")


def spec_stats(lin: dict) -> dict:
    s = lin["specifications"]
    return {"generated": len(s), "grounded_for_baseline": sum(x["outcome"] == "ACCEPTED_FOR_BASELINE" for x in s), "INVALID_EVIDENCE_SPAN": sum("INVALID_EVIDENCE_SPAN" in x["reason_codes"] for x in s),
            "rejection_reason_counts": {c: sum(c in x["reason_codes"] for x in s) for c in sorted({c for x in s for c in x["reason_codes"]})}}


def live(run: str, label: str, protocol: str, cls: str) -> tuple[dict, list[str]]:
    rep, lin, led, met = J(f"{run}/report_product_report.json"), J(f"{run}/report_successor_lineage.json"), J(f"{run}/report_budget_ledger.json")["summary"], J(f"{run}/runs_product-run-1_metrics.json")
    cov = lin["coverage"]
    ev = [e for e in re.findall(r"^event: (\S+)", (ROOT / f"{run}/api_events.sse").read_text(), re.M) if e != "end"]
    d = {"label": label, "evidence_class": "LIVE" if "R2" not in run else "LIVE (POST-SMOKE EXPLORATORY)", "protocol": protocol, "classification": cls, "job_id_suffix": rep["job_id"][-6:], "specifications": spec_stats(lin),
         "required_constraints": {"total": len(cov["required"]), "covered": len(cov["required"]) - len(cov["required_uncovered"]), "uncovered": len(cov["required_uncovered"])}, "frozen_suite_digest": lin["frozen_suite_digest"], "ecv_preparation": rep["ecv_preparation"]["status"],
         "repair_actions": {"invalid": met["invalid_actions"], "generations": met["llm_requests"], "executed_tools": met["tool_calls"]}, "candidates": [{"attempt": c["attempt"], "sha256": c["candidate_sha256"], "parent": c["parent_candidate_sha256"], "public_status": c["public_status"], "ecv_decision": c["ecv_decision"], "reason_codes": c["reason_codes"],
                  "mutation_status": (c.get("mutation") or {}).get("status", "NOT_RUN")} for c in lin["candidates"]], "public_tests": rep["public_tests"]["public_test_status"], "final_status": rep["final_status"],
         "budget": {k: led[k] for k in ("http_attempts", "http_by_kind", "logical_generation", "role_generation", "input_tokens_committed", "output_tokens_committed", "credits_reported", "credits_known_calls", "credits_unknown_calls", "uncertain_requests", "usage_discrepancies", "halted", "blocked_requests")},
         "duration_s": rep["duration_s"], "events_in_delivery_order": ev, "invalid_action_note": "sanitized: nested action types and validator reason only"}
    return d, [f"{run}/report_product_report.json", f"{run}/report_successor_lineage.json", f"{run}/report_budget_ledger.json", f"{run}/runs_product-run-1_metrics.json", f"{run}/final_outcome.json", f"{run}/api_events.sse", f"{run}/frozen_config.json"]


def build() -> None:
    r1, s1 = live(R1, "Run 1", "patchproof-next-budget-0.7", "LIVE_SUCCESSOR_NO_CANDIDATE")
    r2, s2 = live(R2, "Run 2", "patchproof-next-compat-0.8", "LIVE_SUCCESSOR_UNCERTIFIED")
    ind_ok, ind_bad = J(f"{R2}/independent_correctness_valid.json"), J(f"{R2}/independent_correctness.json")
    ap = J(f"{R2}/api_approval.json")
    # values stated by the submission are asserted against the artifacts
    assert (r1["specifications"]["generated"], r1["specifications"]["grounded_for_baseline"], r1["specifications"]["INVALID_EVIDENCE_SPAN"]) == (9, 1, 6)
    assert (r2["specifications"]["generated"], r2["specifications"]["grounded_for_baseline"], r2["specifications"]["INVALID_EVIDENCE_SPAN"]) == (9, 1, 0)
    assert r1["required_constraints"] == {"total": 3, "covered": 1, "uncovered": 2} == r2["required_constraints"]
    assert (r1["repair_actions"]["invalid"], r1["repair_actions"]["executed_tools"], r2["repair_actions"]["invalid"], r2["repair_actions"]["executed_tools"]) == (5, 0, 2, 8)
    assert (r1["budget"]["http_attempts"], r1["budget"]["credits_reported"], r1["budget"]["credits_unknown_calls"], r1["duration_s"]) == (13, 803.0, 2, 25.619)
    assert (r2["budget"]["http_attempts"], r2["budget"]["credits_reported"], r2["budget"]["credits_unknown_calls"], r2["duration_s"]) == (13, 908.0, 2, 31.619)
    assert r1["candidates"] == [] and r2["candidates"][0]["ecv_decision"] == "ABSTAIN" and r2["candidates"][0]["reason_codes"] == ["REQUIRED_CONSTRAINT_UNVERIFIED"] and r2["public_tests"] == "verified"
    assert ind_ok["passed"] is True and ind_ok["candidate_sha256"] == r2["candidates"][0]["sha256"] and ind_bad["exit_code"] == 1
    assert ap["eligibility"]["tier"] == "UNCERTIFIED_WITH_ACKNOWLEDGEMENT" and ap["risk_acknowledgement_required"] is True and ap["approval"]["status"] == "NONE"
    r2["independent_correctness"] = {"status": "PASSED", "canonical_artifact": "independent_correctness_valid.json", "exit_code": ind_ok["exit_code"], "bound_to_candidate_sha256": ind_ok["candidate_sha256"],
                                      "earlier_artifact": "independent_correctness.json is INVALID: the patch was not applied (read-only baseline copy); retained for transparency, never used as a result"}
    r2["approval"] = {"eligibility": ap["eligibility"]["tier"], "risk_acknowledgement_required": True, "approval_status": ap["approval"]["status"], "exported": False}
    r1["independent_correctness"] = {"status": "NOT_RUN", "reason": "no frozen candidate"}
    r1["public_tests"], r1["mutation"], r1["ecv_decision"] = "NOT_RUN", "NOT_RUN", "NOT_RUN"
    r2["mutation"], r2["ecv_decision"] = "NOT_RUN (skipped: decision settled by uncovered required constraints)", "ABSTAIN"
    r1["credits_note"] = "provider-reported credits from the budget ledger; 2 calls reported no usage and are unknown, not zero; not verified billing"
    r2["credits_note"] = r1["credits_note"]
    comp = {"label": "DESCRIPTIVE before/after on the same fixture; Run 2 was informed by Run 1; single runs; no causal, statistical or general success-rate claim", "run1_invalid_evidence_span_count_corrected_to": 6,
            "quotation_grounding": "quotation-based grounding was available in Run 2 but whether the model used it was not recorded; no causal attribution", "required_constraints_uncovered": {"run1": "2 of 3", "run2": "2 of 3"}}
    timeline = "Events are listed in DELIVERY order. The audit tailer emits candidate_generated after the ECV events, so delivery order differs from occurrence order; original events are unaltered and no corrected chronology is reconstructed."
    emit("successor/live_runs.json", {"classification_note": "recorded live provider runs on one tiny public fixture (tallylib, 6 files); exploratory; NOT the large-repository evaluation", "fixture": {"repository": "https://github.com/Arya185/tallylib", "commit": "ed1788565d2343c677f6ec9718391eb3a775caa1",
         "snapshot_sha256": "66ece89f894e8dfa09f1d4eb4245fb5d98bc88be76fd233ed22826d90ba99b89", "independent_check_sha256": "aa705fc55d094bc4bca71fd45f0a44da98f58647beb43b8fa40bd9fe16e21662"}, "run1": r1, "run2": r2, "comparison": comp, "timeline_note": timeline,
         "frozen_run2_configuration": {"classification": J(f"{R2}/frozen_config.json")["classification"], "models": {k: v for k, v in J(f"{R2}/frozen_config.json")["models"].items() if k != "credentials"}}}, s1 + s2 + [f"{R2}/independent_correctness_valid.json", f"{R2}/independent_correctness.json", f"{R2}/api_approval.json"],
         "counts, codes, hashes, budget totals and statuses only")
    # ---- scripted experiments
    f2c, s83, m84, i84 = J("results/phase8_2c/fixtures_summary.json"), J(run_dir("results/phase8_3/run_*") + "/summary.json"), J(run_dir("results/phase8_4/run_*") + "/mutation_results.json"), J(run_dir("results/phase8_4/run_*") + "/integrated_summary.json")
    assert (m84["eligible"], m84["public_killed"], m84["combined_killed"], m84["additional_ecv_only_kills"]) == (4, 0, 4, 4)
    bud = {p.name: J(str(p.relative_to(ROOT))) for p in (ROOT / run_dir("results/phase8_4_3/run_*")).glob("integrated_*.json")}
    full, exh = bud["integrated_full_budget.json"], bud["integrated_exhausted_budget_logical_generation_4.json"]
    emit("successor/scripted_experiments.json", {"evidence_class": "SCRIPTED", "note": "scripted provider/model behavior with real local components (parsers, validators, Docker sandbox, scheduler); NOT live model results", "typed_verifier_fixtures_8_2C": {"fixtures": f2c["fixtures"], "matched_expectation": f2c["passed"], "decision_counts": f2c["decision_counts"]},
         "repair_revision_REJECT_to_ACCEPT_8_3": [{"scenario": s["scenario"], "initial": s["verification_decision_initial"], "final": s["verification_decision_final"], "candidates": s["candidate_count"]} for s in s83["scenarios"]],
         "constructed_mutation_experiment": {"label": "CONSTRUCTED FIXTURE with scripted provider behavior; not general mutation-detection evidence; no live successor mutation verification occurred", "eligible_mutants_common_denominator": m84["eligible"], "killed_by_public_tests": m84["public_killed"], "killed_by_combined_verification": m84["combined_killed"], "killed_only_by_frozen_suite": m84["additional_ecv_only_kills"]},
         "integrated_8_4": [{k: s[k] for k in ("scenario", "verification_decision_initial", "verification_decision_final", "candidate_count")} for s in i84], "compat_recovery_8_4_4": "tests/compat (18): observed inspect_batch shape recovered through bounded feedback; persistent invalid actions stop at the unchanged limit of 5 with 0 executions; quotation grounding accepts only unique exact quotes",
         "budget_exhaustion_8_4_3": {"full_budget": {"http_attempts": full["summary"]["http_attempts"], "role_generation": full["summary"]["role_generation"], "final": full["ecv_decision"]}, "exhausted_generation_limit_4": {"http_attempts": exh["summary"]["http_attempts"], "final_status": exh["final_status"], "transport_calls_after_block": exh["transport_calls_seen_by_scripted_http"] - exh["http_attempts_authorised"]},
         "note": "authorised attempts equal calls seen by the scripted transport"}},
         ["results/phase8_2c/fixtures_summary.json", run_dir("results/phase8_3/run_*") + "/summary.json", run_dir("results/phase8_4/run_*") + "/mutation_results.json", run_dir("results/phase8_4/run_*") + "/integrated_summary.json"] + [str(p.relative_to(ROOT)) for p in (ROOT / run_dir("results/phase8_4_3/run_*")).glob("integrated_*.json")], "counts and decisions only")
    # ---- budget
    cfgp = J(f"{R2}/frozen_config.json")
    emit("budget/budget_validation.json", {"protocol": "patchproof-next-budget-0.7", "limits": cfgp["budget_limits"], "enforcement": "every provider HTTP attempt (generation, embedding, reranking, metadata, retries) is authorised by one job-scoped controller before dispatch; verified with scripted HTTP asserting zero additional transport calls for blocked requests",
         "input_reservation": "UTF-8 request bytes + 512 per attempt: a CONSERVATIVE HEURISTIC bound (not exact provider token counting and not a mathematically proven bound); it is reconciled to provider-reported usage when present", "reported_vs_reserved": "reported token usage and reserved tokens are different quantities and are shown separately",
         "credits": "provider-reported soft target (15,000); an in-flight request may exceed it; reported credits are not verified billing; missing usage stays unknown", "live_observed": {"run1": {"reported_input_tokens": r1["budget"]["input_tokens_committed"], "reported_output_tokens": r1["budget"]["output_tokens_committed"], "http_attempts": 13}, "run2": {"reported_input_tokens": r2["budget"]["input_tokens_committed"], "reported_output_tokens": r2["budget"]["output_tokens_committed"], "http_attempts": 13}},
         "tests": "tests/budget (22): 17 transport-boundary tests + 3 integrated worker tests + manifest"}, [f"{R2}/frozen_config.json", f"{R1}/report_budget_ledger.json", f"{R2}/report_budget_ledger.json"], "limits, descriptions and totals only")
    # ---- manifest (append; existing entries untouched)
    mp = OUT / "MANIFEST.json"
    m = json.loads(mp.read_text())
    have = {e["derivative"] for e in m["files"]}
    m["files"] = [e for e in m["files"] if e["derivative"] not in {x["derivative"] for x in manifest}] + manifest
    mp.write_text(json.dumps(m, indent=1, sort_keys=True) + "\n")
    # ---- lab data (curated evidence only)
    sec = J("evidence/security/security_validation.json")
    layers: dict[str, int] = {}
    for t in sec["tests"]:
        layers[t["layer"]] = layers.get(t["layer"], 0) + 1
    hist = J("evidence/historical/benchmark_summary.json")
    live_json = J("evidence/successor/live_runs.json")
    ss = sec["summary"]
    assert (ss["total_tests"], ss["prohibited_correctly_denied_or_blocked"], ss["legitimate_correctly_allowed"], ss["prohibited_operations_executed"], ss["legitimate_unexpectedly_denied"], ss["fixture_integrity_failures"], len(ss["audit_chains_verified"])) == (37, 29, 8, 0, 0, 0, 5)
    lab = {"generated_from": "curated evidence/ only", "headline": {"non_live_tests": 839, "non_live_tests_note": "last recorded full-suite run (Phase 8.4.4); not a repair benchmark", "skipped_paid_opt_in": 1, "security_checks": "37/37", "historical_cases": 3, "successor_live_runs": 2, "independently_checked_successor_repairs": 1, "ecv_certified_live_successor_candidates": 0},
           "categories": [["A", "Historical real-repository evaluation", "HISTORICAL"], ["B", "Stable live product demonstration", "LIVE"], ["C", "Successor live exploratory experiments", "POST-SMOKE EXPLORATORY"], ["D", "Controlled scripted verification experiments", "SCRIPTED"], ["E", "Real security validation", "LIVE-LOCAL (real policy, Docker, API code; scripted candidates)"],
                          ["F", "Global inference budget validation", "SCRIPTED (limits) + LIVE (observed usage)"], ["G", "Regression and browser QA", "LOCAL"]], "historical": hist, "live": live_json, "scripted": J("evidence/successor/scripted_experiments.json"), "budget": J("evidence/budget/budget_validation.json"), "stable_demo": J("evidence/product/live_validation.json"),
           "security": {"classification": sec["classification"], "summary": ss, "layers": layers, "limitations": sec["limitations"], "not_claimed": "multi-tenant production security; resource exhaustion (limits verified by configuration only)"}}
    prev_lab = ROOT / "dashboard/public/data/lab.json"
    if prev_lab.exists() and "prospective" in json.loads(prev_lab.read_text()):  # Phase 8.14 block is owned by scripts/build_prospective_evidence.py; keep it (and its headline/categories) on rebuild
        old = json.loads(prev_lab.read_text())
        lab["prospective"] = old["prospective"]
        lab["headline"].update({k: v for k, v in old["headline"].items() if k.startswith("prospective_")})
        lab["categories"] += [c for c in old["categories"] if c[0] in ("H", "I", "J")]
    Path(ROOT / "dashboard/public/data/lab.json").write_text(json.dumps(lab, indent=1, sort_keys=True))
    print("derivatives:", [e["derivative"] for e in manifest], "layers:", layers, "have_before:", len(have))


if __name__ == "__main__":
    build()
