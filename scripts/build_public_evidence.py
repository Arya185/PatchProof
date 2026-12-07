"""Build the curated public evidence package (evidence/) from private originals using explicit field allowlists.

Originals are never modified. Hashes of private originals are provenance references, not public verification of their contents.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from patchproof.audit import verify_chain

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence"
JOB = "product_data/jobs/job_5bfd5d5ac54fdca5"
DEMO_FILE = "patchproof-job_5bfd5d5ac54fdca5-b4b277ab0bee.patch"
EXCLUDED = "raw model transcripts, session tokens, host paths, process IDs, private correctness-check code, raw approval-state files, held-out tests, gold patches, evaluator data, source snippets"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text())


def pick(d: dict, keys: tuple[str, ...]) -> dict:
    return {k: d.get(k) for k in keys}


manifest: list[dict] = []


def emit(rel: str, obj: dict, sources: list[str], fields: str, private: bool) -> None:
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, sort_keys=True) + "\n")
    manifest.append({"derivative": f"evidence/{rel}", "derivative_sha256": sha(p), "sources": [{"path": s, "sha256": sha(ROOT / s), "source_remains_private_or_unpublished": private} for s in sources],
                     "fields_retained": fields, "excluded_categories": EXCLUDED, "sources_inspected_in_this_phase": True,
                     "note": "source hashes are provenance references to originals that are not published; they are not independent public verification of the originals' contents"})  # fmt: skip


def main() -> None:
    rec_p, reg_p, cr_p, fm_p = "results/phase4_3/official_outcomes_recovered.json", "results/phase4_2/final_candidate_registry.json", "results/phase4_2/case_results.json", "results/phase4_2/final_experiment_manifest.json"
    rec, reg, cr = load(rec_p), load(reg_p), load(cr_p)
    ents, cands, nc = rec["entries"], reg["candidates"], reg["no_candidate_runs"]
    res = sum(1 for e in ents if e["resolved"])
    decisions = [c["ecv_status"].split()[0] for c in cands]
    verified = [d for d in decisions if d in ("ACCEPT", "REJECT", "ABSTAIN")]
    emit("historical/benchmark_summary.json", {
        "label": "Historical research: three SWE-bench Verified/Lite SymPy cases. Not pooled with synthetic or live product results.", "cases": len({e["case_id"] for e in ents} | {n["case_id"] for n in nc}),
        "repair_attempts": len(cands) + len(nc), "candidates_generated": len(cands), "candidates_officially_graded": len(ents), "resolved": res, "unresolved": len(ents) - res,
        "conservative_descriptive_yield": f"{res} resolved of {len(cands) + len(nc)} repair attempts", "ecv_candidate_verification": {"candidates_verified": len(verified), "of_candidates": len(cands), "REJECT": decisions.count("REJECT"),
        "ABSTAIN": decisions.count("ABSTAIN"), "ACCEPT": decisions.count("ACCEPT")}, "historical_false_acceptance_rate": "unavailable (no candidate was ECV-accepted); not zero",
        "caveats": ["one run per arm; no significance or retrieval-superiority claim", "pilot used ECV policy v1.0; later cases v1.1; not pooled for inference", "official grading outcomes were recovered from existing records after the aggregation manifest was frozen",
                    "limited outcome exposure occurred once during a grading-guard investigation"]}, [rec_p, reg_p, fm_p], "computed counts only", True)  # fmt: skip
    emit("historical/case_outcomes.json", {"graded_candidates": [{**pick(e, ("case_id", "run_id", "condition", "experiment", "candidate_sha256", "status", "resolved")), **{k: c[k] for k in ("public_verification", "ecv_status", "policy", "retrieval", "patch_bytes")}}
        for e in ents for c in cands if c["run_id"] == e["run_id"]], "no_candidate_runs": [pick(n, ("run_id", "case_id", "arm", "protocol", "status", "reason")) for n in nc]}, [rec_p, reg_p], "run ids, hashes, outcomes, statuses", True)  # fmt: skip
    emit("historical/official_grading_summary.json", {"source": "recovered public-safe outcome record (existing grading records; no regrading)", "entries": [pick(e, ("case_id", "run_id", "condition", "experiment", "candidate_sha256", "status", "resolved")) for e in ents]}, [rec_p], "case, run, hash, status, resolved", True)  # fmt: skip
    p18 = cr["sympy__sympy_18199"]["prepare"]
    emit("historical/verification_summary.json", {"candidate_verification": {c["run_id"]: c["ecv_status"] for c in cands}, "preparation_18199_protocol_1_2_1": {"outcome": p18["outcome"], "suite_frozen": p18["suite_frozen"],
        "funnel": p18["funnel"], "uncovered_required": p18["uncovered_required"]}, "preparation_12419": cr["sympy__sympy_12419"]["prepare"]["outcome"], "note": "NOT RUN means no frozen suite existed; it is not a rejection"}, [cr_p, reg_p], "decisions, funnel counts, reason counts", True)  # fmt: skip
    syn_p = "results/phase3/synthetic/synthetic_results.json"
    m = load(syn_p)["scenarios"][0]["mutation"]
    emit("synthetic/mutation_summary.json", {"label": "SYNTHETIC fixture with a scripted verifier; not an autonomous or historical result", "scenario": "correct_candidate_accepted", "eligible": m["eligible"], "killed": m["killed"],
        "killed_exclusively_by_ecv_tests": m["killed_by_ecv_only"], "note": "counters only; no per-mutant paired outcomes, so no improvement percentage is derived"}, [syn_p], "mutation counters", True)  # fmt: skip
    # ---- live product job
    rep_p, ap_p, ind_p, fz_p = f"{JOB}/report/product_report.json", f"{JOB}/approval_state.json", f"{JOB}/report/independent_validation.json", f"{JOB}/runs/product-run-1/frozen.json"
    rep, ap, ind = load(rep_p), load(ap_p), load(ind_p)
    suite = next((ROOT / JOB / "runs/ecv").glob("*/freeze_manifest.json"))
    fm = json.loads(suite.read_text())
    mt = load(f"{JOB}/runs/product-run-1/metrics.json")
    ev = [json.loads(x) for x in (ROOT / JOB / "api_events.jsonl").read_text().splitlines()]
    dl = Path.home() / "Downloads" / DEMO_FILE
    rows = [json.loads(x) for x in (ROOT / JOB / "audit/api.jsonl").read_text().splitlines()]
    prod_rows = [json.loads(x) for x in (ROOT / JOB / "audit/product.jsonl").read_text().splitlines()]
    mut = rep["mutation"]
    emit("product/live_validation.json", {
        "label": "Live product validation on ONE controlled toy fixture (not a benchmark, not a large-repository case)", "classification": "FULL_WORKFLOW_VALIDATED_UNCERTIFIED", "job_id": rep["job_id"],
        "repository": "https://github.com/Arya185/medianlib-demo", "commit": rep["resolved_commit"], "snapshot_sha256": rep["snapshot_sha256"], "candidate_sha256": rep["candidate_sha256"], "duration_s": rep["duration_s"],
        "sie": {"requests": rep["api_usage"]["requests"], "input_tokens": rep["api_usage"]["input_tokens"], "output_tokens": rep["api_usage"]["output_tokens"], "credits": rep["api_usage"]["credits"], "dollar_cost": "not reported (rate unverified)"},
        "models": {"generation": "deepseek-ai/DeepSeek-V4.1-Flash-1017", "embedding": "BAAI/bge-m3", "rerank": "Qwen/Qwen3-Reranker-0.6B"},
        "repair_agent": {"requests": mt["llm_requests"], "authorized_tool_executions": mt["tool_calls"], "invalid_actions": mt["invalid_actions"], "blocked_actions": mt["blocked_actions"], "repair_attempts": mt["repair_attempts"]},
        "public_tests": rep["public_tests"]["publicly_verified"], "independent_fixture_correctness": {"passed": ind["passed"], "scope": "fixture-specific check run after the job; never shown to the agent"},
        "ecv": {"decision": rep["ecv_verification"]["decision"], "reasons": rep["ecv_verification"]["reasons"], "preparation": rep["ecv_preparation"]["status"], "frozen_suite_sha256": fm["suite_digest"],
                "frozen_regression_tests": sum(t["kind"] == "regression_preservation" for t in fm["tests"]), "frozen_bug_reproducing_tests": sum(t["kind"] == "bug_reproducing" for t in fm["tests"])},
        "mutation": {k: mut.get(k) for k in ("attempted", "eligible", "killed", "survived", "invalid", "errors", "killed_by_public", "killed_by_ecv", "additional_ecv_kills")},
        "events": [e["type"] for e in ev], "classification_note": "ECV abstained: the candidate is uncertified; correctness for this example comes from the separate fixture check"},
        [rep_p, ind_p, f"{JOB}/runs/product-run-1/metrics.json", str(suite.relative_to(ROOT)), f"{JOB}/api_events.jsonl"], "selected report, metrics and suite counts", True)  # fmt: skip
    emit("product/approval_export_summary.json", {"approval": {"action": ap["action"], "ecv_decision_bound": ap["ecv_decision"], "risk_acknowledged": ap["risk_acknowledged"], "candidate_sha256": ap["candidate_sha256"], "snapshot_sha256": ap["snapshot_sha256"],
        "approved_at": ap["approved_at"], "expires_at": ap["expires_at"], "revoked": ap["revoked_at"] is not None}, "audit_actions_in_order": [r["action"] for r in rows],
        "downloaded_file": {"filename": DEMO_FILE, "sha256_equals_frozen_candidate": sha(dl) == rep["candidate_sha256"] if dl.exists() else "not checked in this run", "byte_identical_to_frozen_candidate": (dl.read_bytes() == (ROOT / JOB / "runs/product-run-1/candidate.patch").read_bytes()) if dl.exists() else "not checked in this run"},
        "approval_changed_ecv_decision": False, "note": "authorization of an export does not prove where the browser saved the file; the approval state file is unsigned"}, [ap_p, f"{JOB}/audit/api.jsonl", fz_p], "binding fields, timestamps, audit action names", True)  # fmt: skip
    emit("product/safety_summary.json", {"runtime_audit_chain_valid": verify_chain(ROOT / JOB / "audit/product.jsonl"), "api_audit_chain_valid": verify_chain(ROOT / JOB / "audit/api.jsonl"), "audit_chain_caveat": "tamper-evident only; not independently anchored",
        "audit_events": {"runtime": len(prod_rows), "api": len(rows)}, "denied_operations": sum(r.get("decision") == "deny" for r in prod_rows), "policy_violations": sum(str(r.get("reason_code", "")).startswith("VIOLATION") for r in prod_rows),
        "sandbox_preflight_recorded": any(e.get("event") == "SANDBOX_PREFLIGHT" for e in rep["safety_events"]), "sandbox": "no network, read-only root, non-root, capabilities dropped, job-only mounts", "original_repository_modified": False,
        "protected_files_modified": False}, [f"{JOB}/audit/product.jsonl", f"{JOB}/audit/api.jsonl", rep_p], "chain validity, counts", True)  # fmt: skip
    (OUT / "MANIFEST.json").write_text(json.dumps({"package": "PatchProof public evidence", "files": manifest}, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
