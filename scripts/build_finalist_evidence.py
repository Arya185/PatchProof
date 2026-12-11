#!/usr/bin/env python3
"""Deterministic finalist evidence builder (Phase 9.5).

Reads ONLY an explicit allowlist of verified source artifacts (digests recorded in the publication manifest), cross-checks the headline numbers against the sources and
writes `dashboard/public/data/finalist.json` plus a SEPARATE curated publication manifest `finalist_manifest.json`. It never modifies the original historical evidence
manifest, the Phase 9 experiment manifests or any source artifact, and never reads outputs of the unauthorized incident run (only its resource ledger is read, for the
separately labelled incident line). Usage: build_finalist_evidence.py [OUT_DIR]"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
BUILDER_VERSION = "finalist-evidence-builder-1"
P = REPO / "evidence/finalist"
ALLOW = {  # source artifact -> role
    "dashboard/public/data/lab.json": "historical, prospective, security, recorded product job", "dashboard/public/data/dashboard.json": "historical 20590 verification",
    "evidence/provenance_exceptions.json": "security source-digest exception", "evidence/finalist/census_results.json": "static census (Phase 9.1)", "src/patchproof/ecv_next4/protocol_manifest_0_4.json": "oracle rule registry (Phase 9.1)",
    "evidence/finalist/phase9_2/e1_results.json": "E1 deterministic validation", "evidence/finalist/phase9_2/e2_analysis.json": "original E2", "evidence/finalist/phase9_2/e2r_analysis.json": "E2-R", "evidence/finalist/phase9_2/e2_raw.json": "E2 budget (credits)",
    "evidence/finalist/phase9_2/e2r_raw.json": "E2-R budget (credits)", "evidence/finalist/phase9_2b/model_results_analysis.json": "Phase 9.2B analysis", "evidence/finalist/phase9_2b/model_results_raw.json": "Phase 9.2B budget",
    "evidence/finalist/phase9_2b/incident/accidental_phase9_2_rerun_budget_ledger.json": "incident resource ledger (usage only)", "evidence/finalist/phase9_3/analysis.json": "retrieval analysis", "evidence/finalist/phase9_3/corpus_manifest.json": "retrieval corpus",
    "evidence/finalist/phase9_3/queries.json": "retrieval queries (pilot)", "product_data/jobs/job_5bfd5d5ac54fdca5/report/product_report.json": "recorded job", "product_data/jobs/job_5bfd5d5ac54fdca5/api_job.json": "recorded job",
    "product_data/jobs/job_5bfd5d5ac54fdca5/approval_state.json": "recorded approval (expired)", "product_data/jobs/job_5bfd5d5ac54fdca5/approvals.jsonl": "recorded approval", "product_data/jobs/job_5bfd5d5ac54fdca5/runs/product-run-1/candidate.patch": "recorded candidate diff",
    "product_data/jobs/job_5bfd5d5ac54fdca5/runs/product-run-1/evidence.json": "recorded retrieval", "product_data/jobs/job_5bfd5d5ac54fdca5/report/diagnostics/ecv_prepare.json": "recorded constraints",
    "product_data/jobs/job_5bfd5d5ac54fdca5/report/independent_validation.json": "recorded independent check", "product_data/jobs/job_5bfd5d5ac54fdca5/audit/product.jsonl": "recorded audit chain", "product_data/jobs/job_5bfd5d5ac54fdca5/meta/ingest.json": "recorded import"}
CLASSES = ["HISTORICAL", "PROSPECTIVE", "CONTROLLED SCRIPTED", "CONTROLLED LIVE MODEL", "STATIC CENSUS", "RETRIEVAL PROXY", "NOT RUN", "NOT ESTIMABLE"]


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def J(rel: str):  # noqa: ANN201
    return json.loads((REPO / rel).read_text())


def need(cond: bool, msg: str) -> None:
    if not cond:
        raise SystemExit(f"finalist evidence cross-check failed: {msg}")


def build() -> dict:  # noqa: PLR0915
    lab, dash = J("dashboard/public/data/lab.json"), J("dashboard/public/data/dashboard.json")
    h20590 = dash["verification_lab"]["historical_20590"]
    hist = lab["historical"]
    camp = lab["prospective"]["campaign"]
    pm = camp["metrics"]
    # ---- Group 1
    need(h20590["arms"]["B1"]["public_tests_passed"] == 227 and h20590["official"]["phase3-20590-b1-001"] == "UNRESOLVED" and h20590["arms"]["B1"]["ecv_state"] == "REJECT", "20590 B1")
    need((pm["distinct_cases"], pm["unique_candidates_graded"], pm["resolved"], pm["unresolved"], pm["no_candidate_cases"], pm["total_executions"]) == (3, 2, 1, 1, 1, 4), "prospective counts")
    need(pm["ecv_evaluation_coverage"]["numerator"] == 0 and pm["ecv_evaluation_coverage"]["denominator"] == 4, "prospective ECV coverage")
    g1 = {"classification_historical": "HISTORICAL", "classification_prospective": "PROSPECTIVE",
          "historical_20590": {"classification": "HISTORICAL", "arms": {k: {"public_tests_passed": v["public_tests_passed"], "ecv_state": v["ecv_state"], "ecv_reason_codes": v["reason_codes"], "independent_outcome": h20590["official"][{"B0": "phase3-20590-b0-001", "B1": "phase3-20590-b1-001"}[k]]} for k, v in h20590["arms"].items()},
                             "headline": "The B1 candidate passed all 227 public tests but was independently UNRESOLVED; ECV rejected it (BUG_NOT_FIXED). The B0 candidate was independently RESOLVED; ECV abstained.", "denominator": "one case, one run per arm"},
          "historical_campaign": {"classification": "HISTORICAL", "cases": hist["cases"], "repair_attempts": hist["repair_attempts"], "candidates_generated": hist["candidates_generated"], "resolved": hist["resolved"], "unresolved": hist["unresolved"], "ecv_verified": hist["ecv_candidate_verification"],
                                  "false_acceptance": hist["historical_false_acceptance_rate"], "limitations": hist["caveats"]},
          "prospective": {"classification": "PROSPECTIVE", "distinct_cases": pm["distinct_cases"], "total_executions": pm["total_executions"], "unique_candidates_graded": pm["unique_candidates_graded"], "resolved": pm["resolved"], "unresolved": pm["unresolved"], "no_candidate_cases": pm["no_candidate_cases"],
                          "ecv_evaluations": {"numerator": 0, "denominator": 4}, "ecv_effectiveness": "NOT ESTIMABLE", "reason": camp["not_estimable_reason"], "note": "Historical and prospective denominators are never merged."}}
    # ---- Group 2
    cen = J("evidence/finalist/census_results.json")
    pe = cen["counts"]["python_docstring_examples"]
    reg = J("src/patchproof/ecv_next4/protocol_manifest_0_4.json")["rule_registry"]["rule_ids"]
    need(cen["counts"]["raw"]["py_modules_scanned"] == 856 and pe["examples"] == 28994 and pe["eligible_single_call_plain_name"] == 3972 and pe["grammar_compatible_arguments"] == 621 and pe["accepted_by_parser"] == 390, "census")
    need(cen["legacy_prose_rules"]["line"]["supported_by_any_rule"] == 0 and cen["legacy_prose_rules"]["sentence"]["supported_by_any_rule"] == 0 and len(reg) == 7, "legacy prose / registry")
    g2 = {"classification": "STATIC CENSUS", "label": "Static grammar compatibility, not verified oracle coverage. No example was executed.", "legacy_rules": len(reg) - 1, "rules_now": len(reg), "snapshot": "SymPy 24562 public snapshot (one repository)",
          "funnel": [["Non-test modules scanned", 856], ["Complete documentation examples", pe["examples"]], ["Eligible single-call examples", pe["eligible_single_call_plain_name"]], ["Grammar-compatible arguments", pe["grammar_compatible_arguments"]], ["Parser-compatible", pe["accepted_by_parser"]]],
          "parser_compatible_percent": round(100 * pe["accepted_by_parser"] / pe["examples"], 2), "legacy_prose_matches": {"lines": 0, "sentences": 0}, "denominator": "28,994 complete docstring examples", "superseded": "Phase 9.0 preliminary figures are not used"}
    # ---- Group 3 / 4
    e1 = J("evidence/finalist/phase9_2/e1_results.json")
    sc = {s["id"]: s for s in e1["scenarios"]}
    need(e1["gate"]["mandatory_all_match"] and len(e1["gate"]["mandatory"]) == 7, "E1 gate")
    need(sc["S3"]["legacy_usable_oracles"] == 0 and sc["S3"]["new_usable_oracles"] == 8 == sc["S3"]["n_examples"] and sc["S6"]["n_passed"] == 23 == sc["S6"]["n_cases"], "E1 numbers")
    need(all(v["accept_prevented"] for v in sc["S7"]["variants"].values()) and sc["S5"]["new_verdict"]["decision"] == "ABSTAIN", "E1 S5/S7")
    g3 = {"classification": "CONTROLLED SCRIPTED", "label": "Scripted specifications on newly constructed benign fixtures; real restricted sandbox; no model", "mandatory_scenarios": {"matched": 7, "of": 7}, "scripted_documentation_oracles": {"v03": {"usable": 0, "of": 8}, "v04": {"usable": 8, "of": 8}},
          "invalid_input_controls": {"failed_closed": sc["S6"]["n_passed"], "of": sc["S6"]["n_cases"]}, "tampering_variants_prevented_acceptance": {"prevented": 4, "of": 4}, "missing_defect_coverage": {"decision": "ABSTAIN", "reason": sc["S5"]["new_verdict"]["reason_codes"]},
          "regression_alone": "Documentation regression tests do not certify a repair independently (S1: ABSTAIN without mutation evidence; S5: ABSTAIN with an uncovered defect constraint).", "deterministic": e1["determinism_check"]["second_run_digest_equal"]}
    s8 = sc["S8"]
    need(s8["eligible_denominator"] == 6 and s8["public_killed"]["count"] == 2 and s8["combined_killed"]["count"] == 5 and s8["additional_killed_by_documentation_tests"]["count"] == 3 and len(s8["excluded"]) == 2 and len(s8["survivors_of_combined"]) == 1, "S8")
    g4 = {"classification": "CONTROLLED SCRIPTED", "label": "Constructed fixtures with deliberately minimal public tests; not evidence of general real-world improvement", "mutants": {"constructed": 8, "predeclared_exclusions": 2, "eligible": 6}, "public_tests_detected": 2, "public_plus_documentation_detected": 5,
          "additional_detected": 3, "survivors": 1, "denominator": "6 eligible constructed mutants", "excluded": s8["excluded"]}
    # ---- Group 5
    e2 = J("evidence/finalist/phase9_2/e2_analysis.json")
    e2rows = e2["per_fixture_condition"]
    e2specs = sum(r["specs_generated"] for r in e2rows)
    e2mod = sum(r["rejection_codes"].get("MODULE_NOT_IN_SNAPSHOT", 0) for r in e2rows)
    e2usable = sum(r["usable_regression_oracles"] + r["usable_defect_covering_oracles"] for r in e2rows)
    need(e2specs == 12 and e2mod == 12 and e2usable == 0, "E2")
    e2r = J("evidence/finalist/phase9_2/e2r_analysis.json")
    e2r_req = J("evidence/finalist/phase9_2/e2r_raw.json")["budget"]["logical_generation"]
    need(e2r_req == 2 and sum(r["usable_regression_oracles"] + r["usable_defect_covering_oracles"] for r in e2r["per_fixture_condition"]) == 0, "E2-R")
    b = J("evidence/finalist/phase9_2b/model_results_analysis.json")
    rows = b["per_fixture_condition"]
    br = J("evidence/finalist/phase9_2b/model_results_raw.json")["budget"]
    pos = lambda g, c: [r for r in rows if r["group"] == g and r["condition"] == c]  # noqa: E731
    met = lambda rs: sum(1 for r in rs if r["expected_met"] and r["actual_classification"] != "none")  # noqa: E731
    specs = sum(r["specs_generated"] for r in rows)
    need(br["logical_generation"] == 18 and specs == 11 and sum(r["module_valid"] for r in rows) == 11 and sum(r["span_exact_match"] for r in rows) == 11, "9.2B totals")
    u = lambda c: sum(r["usable_regression_oracles"] + r["usable_defect_covering_oracles"] for r in rows if r["condition"] == c)  # noqa: E731
    need((u("P0"), u("P1")) == (2, 4) and sum(r["incorrect_or_unsupported_acceptance"] for r in rows) == 0 and sum(r["correction"]["newly_usable_after_correction"] for r in rows if r["group"] != "C") == 0, "9.2B usable/negatives/correction")
    g5 = {"classification": "CONTROLLED LIVE MODEL", "label": "Live model on newly constructed benign fixtures; not a benchmark; not real repositories",
          "experiments": {"E2": {"role": "original (compromised input contract)", "requests": 16, "specifications": e2specs, "failed_module_validation": e2mod, "usable_oracles": e2usable, "note": "No fixture told the generator the module path."},
                          "E2R": {"role": "post-hoc amendment (one fixture, no correction)", "requests": e2r_req, "usable_oracles": 0, "note": "POST-HOC: frozen before its requests but motivated by E2 outcomes."},
                          "E2B": {"role": "corrected controlled experiment", "fixtures": 6, "fixture_conditions": 12, "requests": br["logical_generation"], "authorized_requests": 24, "specifications": specs, "module_valid": 11, "exact_span": 11, "usable_oracles": {"v03": u("P0"), "v04": u("P1")},
                                  "shared_grammar_positive": {"v03": {"met": met(pos("A", "P0")), "of": 2}, "v04": {"met": met(pos("A", "P1")), "of": 2}}, "documentation_positive": {"v03": {"met": met(pos("B", "P0")), "of": 2}, "v04": {"met": met(pos("B", "P1")), "of": 2}},
                                  "negative_controls": {"v03": {"correct": sum(1 for r in rows if r["group"] == "C" and r["condition"] == "P0" and r["expected_met"]), "of": 2}, "v04": {"correct": sum(1 for r in rows if r["group"] == "C" and r["condition"] == "P1" and r["expected_met"]), "of": 2}},
                                  "incorrect_acceptances": {"count": 0, "of": 12}, "positive_correction_recovery": 0}},
          "limitations": ["Corrected factual context supplied module identity and evidence offsets; span computation was not evaluated.", "No demonstrated improvement in shared-grammar generation (identical specifications under both versions).",
                          "Documentation results reflect expanded grammar and generation guidance together.", "The constructed defect oracle is not verification of a real repair.", "Six constructed fixtures, one run, one model: no significance, no generalization."]}
    need((g5["experiments"]["E2B"]["shared_grammar_positive"]["v03"]["met"], g5["experiments"]["E2B"]["shared_grammar_positive"]["v04"]["met"], g5["experiments"]["E2B"]["documentation_positive"]["v03"]["met"], g5["experiments"]["E2B"]["documentation_positive"]["v04"]["met"]) == (2, 2, 0, 2), "9.2B groups")
    need(g5["experiments"]["E2B"]["negative_controls"] == {"v03": {"correct": 2, "of": 2}, "v04": {"correct": 2, "of": 2}}, "9.2B negatives")
    # ---- Group 6
    ra = J("evidence/finalist/phase9_3/analysis.json")
    cm = J("evidence/finalist/phase9_3/corpus_manifest.json")
    m = ra["main"]
    need(cm["corpus_chunks"] == 1269 and cm["corpus_files"] == 73 and m["n_attempted"] == 24 and m["candidate_pool_target_available"] == 24, "retrieval corpus")
    need(round(m["B0"]["mrr_all_query"], 3) == 0.823 and round(m["B1"]["mrr_all_query"], 3) == 0.882 and round(m["B2"]["mrr_all_query"], 3) == 0.803, "retrieval MRR")
    def cond(c):  # noqa: ANN202, ANN001
        d = m[c]
        return {"recall5": round(d["recall@5_all_query"], 3), "recall10": round(d["recall@10_all_query"], 3), "precision5": round(d["precision@5_all_query"], 3), "mrr": round(d["mrr_all_query"], 3), "ndcg10": round(d["ndcg@10_all_query"], 3),
                "median_latency_ms": round(d["median_latency_ms_completed"], 1), "mean_context_tokens": round(d["mean_context_tokens"]), "target_in_top12": d["target_in_top12"]}
    paired = {k: {mm: {kk: vv for kk, vv in v.items() if kk in ("improved", "unchanged", "worsened")} | {"mean_difference": round(v["mean_difference"], 3)} for mm, v in d.items()} for k, d in m["paired"].items()}
    cats = {c: {"n": ra["by_category"][c]["n_attempted"], **{k: {"recall5": round(ra["by_category"][c][k]["recall@5_all_query"], 3), "mrr": round(ra["by_category"][c][k]["mrr_all_query"], 3)} for k in ("B0", "B1", "B2")}} for c in "AB"}
    rk1 = sum(1 for q in ra["per_query"] if q["target_bm25_pool_rank"] == 1)
    need(rk1 == 18, "BM25 rank-one count")
    rt = ra["resources"]["total"]
    g6 = {"classification": "RETRIEVAL PROXY", "label": "Exact-target retrieval of a public function definition from a masked documentation sentence; not retrieval of all evidence needed for a repair", "corpus": {"chunks": cm["corpus_chunks"], "files": cm["corpus_files"], "scope": "sympy/ntheory + sympy/combinatorics (budget-scoped)"},
          "queries": {"main_paired": 24, "pilot_separate": 3, "category_A": 15, "category_B": 9}, "conditions": {"B0": cond("B0"), "B1": cond("B1"), "B2": cond("B2")}, "paired_mrr_recall5_ndcg": paired, "by_category": cats,
          "candidate_pool": {"target_in_pool": 24, "of": 24, "bm25_rank_one": rk1, "note": "Strong ceiling effect: queries are verbatim docstring sentences with identifiers masked."},
          "resources": {"embedding_requests": rt["logical_embedding"], "rerank_requests": rt["logical_rerank"], "http_attempts": rt["http_attempts"], "reported_credits": rt["credits_reported"], "shared_note": "B1 and B2 share the same embedding calls; B2 adds one rerank call per query. Corpus embeddings are cached and reused."},
          "limitations": ["Cold-cache single-run latency; no production latency claim.", "Exact-target labels only: precision@5 cannot exceed 0.2; recall@k equals target hit rate@k.", "B2 is the full production pipeline (reranker plus evidence selector); their effects are not separable.",
                          "24 queries, point estimates, no significance test; scoped corpus."], "not_claimed": ["The full SIE pipeline outperformed BM25", "SIE improves repair success"]}
    # ---- Group 7 + resources
    sec = lab["security"]["summary"]
    need(sec["total_tests"] == 37 and sec["prohibited_operations_executed"] == 0, "security")
    pe1 = J("evidence/provenance_exceptions.json")["exceptions"][0]
    c92 = J("evidence/finalist/phase9_2/e2_raw.json")["budget"]["credits_reported"] + J("evidence/finalist/phase9_2/e2r_raw.json")["budget"]["credits_reported"]
    c93, c92b = rt["credits_reported"], br["credits_reported"]
    inc = J("evidence/finalist/phase9_2b/incident/accidental_phase9_2_rerun_budget_ledger.json")["summary"]
    need((c92, c93, c92b, inc["credits_reported"]) == (1417.0, 1866.0, 1346.0, 1263.0), "credits")
    auth = c92 + c93 + c92b
    g7 = {"classification": "HISTORICAL", "security_validation": {"expected_outcomes_met": sec["total_tests"], "of": sec["total_tests"], "prohibited_blocked": sec["prohibited_correctly_denied_or_blocked"], "prohibited_attempted": sec["prohibited_attempted"], "prohibited_executed": sec["prohibited_operations_executed"]},
          "security_source_digest_exception": {"id": pe1["id"], "derivative": pe1["derivative_verification_status"], "source": pe1["original_source_verification_status"], "distinction": pe1["distinction"]},
          "controls": ["Published derivative verified against its manifest digest", "Fail-closed oracle behavior (23 of 23 controls; 0 of 12 incorrect acceptances in the live-model controlled experiment)", "Frozen protocol and evidence preservation (manifest-verified)", "Human approval and explicit abstention (ABSTAIN is a first-class outcome)",
                       "No further paid execution authorized"], "incident": {"label": "UNAUTHORIZED EXPERIMENT INCIDENT (test-isolation failure; not part of any result)", "requests": inc["logical_generation"], "reported_credits": inc["credits_reported"], "report": "docs/PHASE9_INCIDENT_REPORT.md"}}
    resources = {"label": "Provider-reported credits (not verified financial charges)", "authorized": [{"phase": "Phase 9.2", "credits": c92}, {"phase": "Phase 9.3", "credits": c93}, {"phase": "Phase 9.2B", "credits": c92b}], "authorized_total": auth, "unauthorized_incident": inc["credits_reported"],
                 "total_including_incident": auth + inc["credits_reported"], "approximate": True}
    need(auth == 4629.0 and auth + 1263.0 == 5892.0, "resource totals")
    # ---- recorded replay (job_5bfd5d5ac54fdca5): allowlisted fields only
    jb = "product_data/jobs/job_5bfd5d5ac54fdca5/"
    rep, aj, ap, ev, ecv = J(jb + "report/product_report.json"), J(jb + "api_job.json"), J(jb + "approval_state.json"), J(jb + "runs/product-run-1/evidence.json"), J(jb + "report/diagnostics/ecv_prepare.json")
    from patchproof.audit import verify_chain

    chain_ok = bool(verify_chain(REPO / jb / "audit/product.jsonl"))
    diff = (REPO / jb / "runs/product-run-1/candidate.patch").read_text()
    approval = [json.loads(x) for x in (REPO / jb / "approvals.jsonl").read_text().splitlines() if x]
    ing = J(jb + "meta/ingest.json")
    need(rep["job_id"] == "job_5bfd5d5ac54fdca5" and rep["ecv_verification"]["decision"] == "ABSTAIN" and rep["mutation"]["killed"] == 3 and rep["mutation"]["eligible"] == 3 and ap["expires_at"] < "2026-12-11", "replay job")
    items = [{"evidence_id": i["evidence_id"], "path": i["source"]["path"], "lines": [i["source"]["start_line"], i["source"]["end_line"]], "selection": i["selection_reason"], "rerank_score": round(float(i["rerank_score"]), 4) if i.get("rerank_score") is not None else None} for i in ev["items"]]
    replay = {"classification": "RECORDED REPLAY", "label": "RECORDED REPLAY of a historical local job on a tiny controlled fixture. Nothing runs live; no new approval or export occurred.", "job_id": rep["job_id"], "repository": rep["repository_source"].removesuffix(".git"), "resolved_commit": rep["resolved_commit"], "snapshot_sha256": rep["snapshot_sha256"],
              "import": {"files": ing["file_count"], "source_bytes": ing["source_bytes"]}, "defect_description": rep["defect_description"], "stages": rep["stages"], "retrieval": {"items": items, "models": lab["stable_demo"]["models"]},
              "constraints": [{"constraint_id": c["constraint_id"], "evidence_ids": c["evidence_ids"], "required_preconditions": c["required_preconditions"]} for c in ecv["constraints"]], "candidate_diff": diff, "candidate_sha256": rep["candidate_sha256"], "public_tests": rep["public_tests"],
              "verification": {"decision": rep["ecv_verification"]["decision"], "reasons": rep["ecv_verification"]["reasons"], "frozen_suite_sha256": rep["frozen_suite_digest"], "frozen_regression_tests": lab["stable_demo"]["ecv"]["frozen_regression_tests"], "frozen_bug_reproducing_tests": lab["stable_demo"]["ecv"]["frozen_bug_reproducing_tests"]},
              "mutation": {k: rep["mutation"][k] for k in ("attempted", "eligible", "killed", "survived", "killed_by_public", "killed_by_ecv", "additional_ecv_kills", "operator_set")}, "independent_fixture_check": J(jb + "report/independent_validation.json")["passed"],
              "safety": {"events": rep["safety_events"], "audit_chain_verified": chain_ok}, "usage": {k: rep["api_usage"][k] for k in ("requests", "input_tokens", "output_tokens", "credits")}, "duration_s": rep["duration_s"],
              "approval": {"action": ap["action"], "risk_acknowledged": ap["risk_acknowledged"], "approved_at": ap["approved_at"], "expires_at": ap["expires_at"], "status": "EXPIRED (historical record; not renewed; no new export)", "approver": approval[0]["approver"], "candidate_sha256": ap["candidate_sha256"]},
              "state_transitions": [t["to"] for t in aj["transitions"]]}
    return {"schema": "finalist-evidence-1", "builder": BUILDER_VERSION, "classifications": CLASSES, "tagline": "Green tests don't always mean correct code", "groups": {"g1": g1, "g2": g2, "g3": g3, "g4": g4, "g5": g5, "g6": g6, "g7": g7}, "resources": resources, "replay": replay,
            "experimental_campaign": "CLOSED: zero further paid inference, embedding, reranking, repair or grading runs authorized"}


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "dashboard/public/data"
    data = build()
    body = json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False)
    for bad in ("/Users/", "/private/", "/home/", "api_key", "Bearer"):
        if bad in body:
            raise SystemExit(f"publication check failed: {bad!r} present")
    srcs = {}
    for rel in sorted(ALLOW):
        srcs[rel] = sha((REPO / rel).read_bytes())
    manifest = {"manifest": "patchproof-finalist-publication-1", "finalist_json_sha256": sha(body.encode()), "builder": BUILDER_VERSION, "builder_sha256": sha(Path(__file__).read_bytes()), "sources_sha256": srcs, "source_roles": ALLOW,
                "preserved_parents": {"original_evidence_manifest_sha256": sha((REPO / "evidence/MANIFEST.json").read_bytes()), "phase9_1": (P / "MANIFEST.sha256").read_text().strip(), "phase9_2": (P / "phase9_2/MANIFEST.sha256").read_text().strip(),
                                      "phase9_2b": (P / "phase9_2b/MANIFEST.sha256").read_text().strip(), "phase9_3": (P / "phase9_3/MANIFEST.sha256").read_text().strip()},
                "note": "separate from evidence/MANIFEST.json and the frozen Phase 9 manifests; none of them is modified"}
    out.mkdir(parents=True, exist_ok=True)
    (out / "finalist.json").write_text(body)
    (out / "finalist_manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True))
    print("finalist.json", len(body), sha(body.encode())[:16])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
