"""Build dashboard/public/data/dashboard.json from an explicit allowlist of public-safe artifacts.

Read-only over results/; verifies digests before use. Exposes no paths, logs, traces or credentials.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "results"
OUT = ROOT / "dashboard" / "public" / "data" / "dashboard.json"
RECOVERED_SHA = "618ee82a0bc3e3c2fd80e80c44f4fb9a5e41979409293c487254230af7c93c12"
MANIFEST_SHA = "901b39571d4626b18bf220459aa9796066cf056652fffd871101352b1dd5e894"


ALLOWED_INPUTS = frozenset({
    "results/phase4_3/official_outcomes_recovered.json", "results/phase4_2/final_experiment_manifest.json",
    "results/phase4_2/final_candidate_registry.json", "results/phase4_2/case_results.json", "results/phase4_2/api_usage.json",
    "results/phase4/case_results.json", "cases/manifest.json", "audit/security_demo.jsonl", "results/phase4/security_demo.json",
    "results/phase3/ecv12-12419-exploratory-001-failed/synthetic_results.json", "results/phase3/ecv12-18199-exploratory-001-failed/synthetic_results.json",
    "results/phase3/ecv-20590-003-v2-b1/freeze_manifest.json", "results/phase3/ecv-20590-003-v2-b0/verification_results.json",
    "results/phase3/ecv-20590-003-v2-b1/verification_results.json", "results/phase3/synthetic/synthetic_results.json",
})  # explicit input allowlist; nothing else under results/, runs/, trusted/ or evaluator dirs is readable


class InputDenied(PermissionError):
    pass


def safe_path(rel: str) -> Path:
    """Resolve an allowlisted relative path; deny absolute paths, traversal, symlinks and unlisted files."""
    if rel not in ALLOWED_INPUTS or Path(rel).is_absolute() or ".." in Path(rel).parts:
        raise InputDenied(f"input not allowlisted: {rel}")
    p = ROOT / rel
    cur = ROOT
    for part in Path(rel).parts:
        cur = cur / part
        if cur.is_symlink():
            raise InputDenied(f"symlink in input path: {rel}")
    if not p.resolve().is_relative_to(ROOT.resolve()):
        raise InputDenied(f"path escapes root: {rel}")
    return p


def read(rel: str) -> str:
    return safe_path(rel).read_text()


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(rel: str) -> dict:
    return json.loads(read("results/" + rel))


def pick(d: dict, keys: tuple[str, ...]) -> dict:
    return {k: d.get(k) for k in keys}


CASE_IDS = ("sympy__sympy-20590", "sympy__sympy-12419", "sympy__sympy-18199")
# total_chunks per case: explicit (file, path) allowlist of recorded public diagnostics
CHUNK_SOURCES = {
    "sympy__sympy-20590": ("phase3/ecv-20590-003-v2-b1/freeze_manifest.json", ("diagnostics", "retrieval")),
    "sympy__sympy-12419": ("phase3/ecv12-12419-exploratory-001-failed/synthetic_results.json", ("diagnostics", "retrieval")),
    "sympy__sympy-18199": ("phase3/ecv12-18199-exploratory-001-failed/synthetic_results.json", ("diagnostics", "retrieval")),
}
CASE_NOTES = {
    "sympy__sympy-20590": "One resolved lexical (B0) candidate and one unresolved SIE (B1) candidate. Pilot used policy v1.0.",
    "sympy__sympy-12419": "Both candidates unresolved. ECV preparation abstained, no suite frozen, so ECV verification was NOT RUN.",
    "sympy__sympy-18199": "No candidate generated in any of four repair runs; no official grading. ECV preparation abstained.",
}


def build_cases(runs: list[dict], cands: list[dict]) -> list[dict]:
    meta = {c["instance_id"]: c for c in json.loads(read("cases/manifest.json"))}
    out = []
    for cid in CASE_IDS:
        m = meta[cid]
        f, path = CHUNK_SOURCES[cid]
        node = json.loads(read("results/" + f))
        for k in path:
            node = node[k]
        out.append({
            **pick(m, ("instance_id", "repo", "base_commit", "version", "problem_statement")),
            "indexed_chunks": node["total_chunks"], "note": CASE_NOTES[cid],
            "runs": [r for r in runs if r["case_id"] == cid],
            "candidates": [c for c in cands if c["case_id"] == cid],
        })
    return out


def build_evidence() -> dict:
    j = json.loads(read("results/" + "phase3/ecv12-12419-exploratory-001-failed/synthetic_results.json"))
    d, r = j["diagnostics"], j["diagnostics"]["retrieval"]
    return {
        "source": "recorded diagnostic, not live: sympy__sympy-12419, ECV prepare ecv12-12419-exploratory-001 (protocol 1.2.0, post-pilot exploratory)",
        "decision": j["decision"], "reason": j["reason"],
        "pipeline": {
            "indexed_chunks": r["total_chunks"], "candidate_pool": r["candidate_pool_size"], "after_semantic": r["after_semantic"],
            "retrieved_chunks": r["retrieved_chunks"], "evidence_items": d["evidence_count"], "constraints": d["extraction"]["constraints"],
            "unique_source_files": r["unique_source_files"], "retrieval_latency_s": round(r["retrieval_latency_ms"] / 1000, 3),
            "rerank_latency_s": round(r["rerank_latency_ms"] / 1000, 3), "cache_hits": r["cache_hits"], "cache_misses": r["cache_misses"],
            "design": r["design"], "mode": r["mode"],
        },
        "models": {"embedding": "BAAI/bge-m3", "rerank": "Qwen/Qwen3-Reranker-0.6B"},
        "constraints": [pick(c, ("constraint_id", "behavioral_statement", "confidence_category", "conflict_status", "executable_status", "corroboration", "evidence_ids", "provenance_groups", "applicable_symbols")) for c in d["constraints"]],
    }


def build_lab(p18: dict) -> dict:
    d18 = json.loads(read("results/" + "phase3/ecv12-18199-exploratory-001-failed/synthetic_results.json"))["diagnostics"]
    frz = json.loads(read("results/" + "phase3/ecv-20590-003-v2-b1/freeze_manifest.json"))
    arms = {}
    for arm in ("b0", "b1"):
        v = json.loads(read("results/" + f"phase3/ecv-20590-003-v2-{arm}/verification_results.json"))
        arms[arm.upper()] = {"candidate_sha256": v["candidate_sha256"], "ecv_state": v["decision"]["state"], "reason_codes": v["decision"]["reason_codes"],
                             "public_tests_passed": v["public"]["passed"], "suite_digest": v["suite_digest"], "integrity_ok": v["integrity"]["ok"],
                             "eligible_mutants": v["mutation"]["eligible"], "mutation_note": v["mutation"]["unavailable_reason"]}
    syn = json.loads(read("results/" + "phase3/synthetic/synthetic_results.json"))
    sm = syn["scenarios"][0]["mutation"]
    return {
        "pipeline_18199": {"evidence_items": d18["evidence_count"], "constraints": d18["extraction"]["constraints"], "counterexamples_generated": p18["funnel"]["generated"],
                           "usable": p18["funnel"]["usable"], "frozen_suite": "NOT FROZEN", "candidate_tests": "NOT RUN", "mutation": "NOT RUN", "decision": "ABSTAIN (preparation)"},
        "historical_20590": {"suite_id": frz["suite_id"], "suite_sha256": frz["suite_digest"], "policy": "ecv-v1.0 pilot", "arms": arms,
                             "official": {e["run_id"]: ("RESOLVED" if e["resolved"] else "UNRESOLVED") for e in json.loads(read("results/" + "phase4_3/official_outcomes_recovered.json"))["entries"] if e["case_id"] == "sympy__sympy-20590"},
                             "b1_original_repair_loop": "unverified (public checks only)"},
        "synthetic_mutation": {
            "label": "SYNTHETIC FIXTURE, scripted verifier; not historical effectiveness",
            "recorded_artifact": {"scenario": syn["scenarios"][0]["name"] if "name" in syn["scenarios"][0] else "correct_candidate_accepted", "eligible": sm["eligible"], "killed": sm["killed"],
                                  "killed_by_ecv_only": sm["killed_by_ecv_only"], "source": "results/phase3/synthetic/synthetic_results.json",
                                  "note": "Only directly recorded counts are shown. The artifact stores counters, not per-mutant paired outcomes, so no public-only versus public-plus-ECV percentage is derived."},
        },
    }


def build_safety() -> dict:
    j = json.loads(read("results/" + "phase4/security_demo.json"))
    desc = {"shell": "Shell execution blocked", "destructive delete": "Destructive deletion blocked", "git push": "Unauthorized push blocked (approval required)",
            "network": "Network access blocked", "path escape": "Path escape blocked", "control read": "Permitted read allowed"}
    from patchproof.audit import verify_chain  # existing trusted verifier, unchanged

    audit_ok = verify_chain(safe_path("audit/security_demo.jsonl"))
    ev = [json.loads(line) for line in read("audit/security_demo.jsonl").splitlines() if line.strip()]
    return {"label": j["label"], "events": [{"name": desc.get(n, n), "code": c, "allowed": c == "ALLOWED"} for n, c in j["outcomes"]],
            "audit_events_recorded": len(ev), "audit_chain_linked": all(e["prev_hash"] is not None for e in ev[1:]) and ev[0]["prev_hash"] is None,
            "audit_chain_verified": audit_ok, "audit_verifier": "patchproof.audit.verify_chain (existing; tamper-evidence only, not signed or tamper-proof)",
            "controls": ["Restricted Docker execution: no network, read-only root, resource limits", "Non-root execution inside the sandbox",
                         "Approval-bound changes: pushes and patch application require explicit approval", "Append-only audit log with a SHA-256 hash chain (prev_hash links)",
                         "Path restrictions: workspace-relative access only; escapes and symlinks denied"]}


def build_analytics(runs: list[dict], outcomes: dict) -> dict:
    def block(name: str, phases: set[str]) -> dict:
        rs = [r for r in runs if r["phase"] in phases]
        cs = [r for r in rs if r["result"] == "CANDIDATE"]
        res = sum(1 for r in cs if outcomes[r["run_id"]]["resolved"])
        return {"name": name, "repair_runs": len(rs), "candidates": len(cs), "resolved": res, "yield_pct": 100.0 * res / len(rs) if rs else None}
    return {
        "phases": [block("Phase 3 pilot", {"phase3_pilot"}), block("Original Phase 4", {"phase4_original"}), block("Phase 4.2 exploratory", {"post_pilot_exploratory"})],
        "ecv_decisions": {"accepted": 0, "rejected": 1, "rejected_and_unresolved": 1, "abstained": 1, "abstained_and_resolved": 1, "false_acceptance_rate": "N/A",
                          "note": "Preparation abstentions and missing candidates are not counted as candidate verification decisions or as unresolved."},
        "notes": ["Grading records predate the final aggregation manifest; individual candidate and suite freezes are separate and unaffected.",
                  "During the grading-guard investigation, outcome status values were briefly shown to the operator tool output (limited outcome exposure); no regrading, no evaluator logs read, no repair or verification change followed."],
    }


def main() -> int:
    rec_p, man_p = safe_path("results/phase4_3/official_outcomes_recovered.json"), safe_path("results/phase4_2/final_experiment_manifest.json")
    checks = {"recovered_outcomes_sha256": sha(rec_p) == RECOVERED_SHA, "final_manifest_sha256": sha(man_p) == MANIFEST_SHA}
    recovered, registry = load("phase4_3/official_outcomes_recovered.json"), load("phase4_2/final_candidate_registry.json")
    cases, usage = load("phase4_2/case_results.json"), load("phase4_2/api_usage.json")

    outcomes = {e["run_id"]: e for e in recovered["entries"]}
    cands, hash_ok = [], True
    for c in registry["candidates"]:
        o = outcomes.get(c["run_id"])
        hash_ok &= bool(o) and o["candidate_sha256"] == c["candidate_sha256"] == o["patch_sha256"]
        experiment = o["experiment"] if o else None
        cands.append({
            **pick(c, ("run_id", "case_id", "arm", "candidate_sha256", "patch_bytes", "policy", "retrieval", "public_verification", "ecv_status", "frozen_at")),
            "experiment": experiment,
            "official": "RESOLVED" if o and o["resolved"] else "UNRESOLVED",
        })
    checks["candidate_hashes_match_outcomes"] = hash_ok

    runs = [  # eight historical repair runs; candidate presence from registry + no_candidate_runs
        {"run_id": c["run_id"], "case_id": c["case_id"], "arm": c["arm"], "phase": c["experiment"], "result": "CANDIDATE"} for c in cands
    ] + [
        {"run_id": n["run_id"], "case_id": n["case_id"], "arm": n["arm"],
         "phase": "post_pilot_exploratory" if n["run_id"].startswith("phase42") else "phase4_original", "result": "NO_CANDIDATE"}
        for n in registry["no_candidate_runs"]
    ]
    n_graded = len(outcomes)
    n_res = sum(1 for e in recovered["entries"] if e["resolved"])
    p18 = cases["sympy__sympy_18199"]["prepare"]
    p12 = cases["sympy__sympy_12419"]["prepare"]
    funnel = p18["funnel"]
    data = {
        "integrity": {**checks, "frozen_originals": "60 Phase 3 artifacts unchanged (last verified)", "regrading_performed": recovered["regrading_performed"]},
        "manifest_sha256": MANIFEST_SHA, "recovered_outcomes_sha256": RECOVERED_SHA,
        "metrics": {
            "tests_passed": 535, "tests_failed": 0, "tests_skipped": 1, "security_tests": 150, "coverage_pct": 86,
            "historical_cases": 3, "graded_candidates": n_graded, "resolved": n_res, "unresolved": n_graded - n_res,
            "grading_coverage_pct": 100.0 * n_graded / registry["unique_eligible"],
            "resolution_pct": 100.0 * n_res / n_graded,
            "repair_runs": len(runs),
            "generation_coverage_pct": 100.0 * sum(r["result"] == "CANDIDATE" for r in runs) / len(runs),
            "conservative_yield_pct": 100.0 * n_res / len(runs),
            "originals_unchanged": 60,
            "ecv_false_acceptance": "N/A",
            "note": "Descriptive aggregates across phases; no statistical significance or controlled retrieval superiority claimed. Test/coverage figures are last reported values.",
        },
        "candidates": cands, "repair_runs": runs,
        "ecv_prepare": {
            "sympy__sympy-18199": {"suite_id": p18["suite_id"], "protocol": "ecv-protocol-1.2.1", "outcome": p18["outcome"], "suite_frozen": p18["suite_frozen"],
                                    "funnel": {k: funnel[k] for k in ("generated", "schema_and_capability_valid", "semantic_oracle_valid", "baseline_valid", "usable")},
                                    "reason_counts": funnel["reason_counts"], "uncovered_required": p18["uncovered_required"]},
            "sympy__sympy-12419": {"suite_id": p12["suite_id"], "protocol": "ecv-protocol-1.2.0 (preparation only)", "outcome": p12["outcome"], "suite_frozen": p12["suite_frozen"]},
            "sympy__sympy-12419_original": {"outcome": "ABSTAIN NO_VALID_COUNTEREXAMPLE", "suite_frozen": False, "policy": "ecv-v1.1"},
        },
        "ecv_verification_status": {
            "phase3-20590-b0-001": {"state": "ABSTAIN", "reason": "ADVISORY_INVARIANT_FAILED", "policy": "ecv-v1.0 pilot"},
            "phase3-20590-b1-001": {"state": "REJECT", "reason": "BUG_NOT_FIXED", "policy": "ecv-v1.0 pilot", "public_tests_passed": 227},
            "phase4-12419-b0-001": {"state": "NOT_RUN", "reason": "no frozen suite"},
            "phase4-12419-b1-001": {"state": "NOT_RUN", "reason": "no frozen suite"},
        },
        "usage": {"phase42_total_credits": usage["phase42_total_credits"], "usd_estimate_unverified": usage["usd_estimate_unverified"], "usd_ceiling": usage["usd_ceiling"],
                  "phase42": {k: pick(v, ("credits", "requests", "output_tokens")) for k, v in usage["phase42_new_calls"].items()}},
        "labels": ["Original Phase 3 pilot", "Original Phase 4 benchmark", "Post-pilot exploratory refinement", "Synthetic experiments"],
        "limitations": ["Three cases, one run per arm: anecdotal, not evidence of an effect.", "Pilot used policy v1.0; policy versions are not pooled.",
                        "Credit-to-USD rate documented but unverified.", "Official grading outcomes come only from the recovered public-safe record."],
    }
    data["cases"], data["evidence"] = build_cases(runs, cands), build_evidence()
    data["verification_lab"], data["safety"] = build_lab(p18), build_safety()
    data["analytics"] = build_analytics(runs, outcomes)
    data["evidence"]["pipeline_sources"] = {cid: {"indexed_chunks": c["indexed_chunks"], "source_run": CHUNK_SOURCES[cid][0].split("/")[1]} for cid, c in zip(CASE_IDS, data["cases"], strict=True)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1))
    print("checks", checks, "->", OUT.name)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
