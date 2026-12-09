"""Phase 8.8: build the frozen prospective-evaluation protocol, public-safe case registry and feasibility report.

Offline and deterministic. Reads ONLY public SWE-bench columns (SAFE_COLUMNS); evaluator-only columns (patch, test_patch,
FAIL_TO_PASS, PASS_TO_PASS, hints_text) are never loaded. Every output is written write-once (mode "x").
No inference, no Docker, no grading, no network.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "prospective"
PROTOCOL_VERSION = "prospective-eval-0.9"
SAFE_COLUMNS = ["instance_id", "repo", "base_commit", "version", "problem_statement", "created_at", "environment_setup_commit"]
FORBIDDEN_COLUMNS = ["patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS", "hints_text"]

# Measured in Phase 8.8 by shallow-fetching exactly the baseline commit (no history) and counting *.py lines.
LOC = {
    "sympy__sympy-16886": (612215, 1311), "sympy__sympy-24562": (685411, 1505), "sympy__sympy-15809": (596822, 1308),
    "sympy__sympy-24661": (687372, 1511), "sympy__sympy-19637": (685164, 1411), "sympy__sympy-12481": (453069, 1115),
}  # fmt: skip

# Decided from issue text + grammar capabilities BEFORE any candidate exists. rating = predicted fit with the frozen ECV grammar.
SELECTED = [
    ("PRIMARY", 1, "sympy__sympy-16886", "HIGH", "string-literal mapping; issue states the correct value literally", "equals on a call returning a str; DOCUMENTED_LITERAL oracle"),
    ("PRIMARY", 2, "sympy__sympy-24562", "HIGH", "numeric constructor from string literals; issue states the correct value 1/200", "equals on str(result) via the `str` post transform"),
    ("PRIMARY", 3, "sympy__sympy-15809", "HIGH", "zero-argument call; issue states oo and -oo literally", "equals on str(result) for Min() and Max() with no arguments"),
    ("RESERVE", 1, "sympy__sympy-24661", "MEDIUM", "string input to parse_expr; issue states the unevaluated rendering '1 < 2'", "equals on str(result) with a literal keyword argument"),
    ("RESERVE", 2, "sympy__sympy-19637", "MEDIUM_LOW", "string input; issue states only the absence of an exception, no expected value", "limited: no 'does not raise' relation in the grammar"),
    ("RESERVE", 3, "sympy__sympy-12481", "MEDIUM_LOW", "list-of-list literal input; expectation is an identity permutation object", "needs then_member or str(result) with an evidence-stated literal"),
]  # fmt: skip

EXCLUDED_AFTER_REVIEW = [
    ("sympy__sympy-20154", "iterator result (generator) cannot be materialised by the runner; no copy-vs-reuse relation"),
    ("sympy__sympy-18835", "defect needs mutation of an argument during iteration (global/state setup unsupported)"),
    ("sympy__sympy-11618", "needs constructing Point objects (inputs must be JSON literals)"),
]

PREVIOUSLY_EVALUATED = ["sympy__sympy-20590", "sympy__sympy-18199", "sympy__sympy-12419"]


def canon(obj: object) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def write_once(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as fh:
        fh.write(data)


def pretty(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def load_public_metadata() -> dict[str, dict]:
    os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
    from datasets import load_dataset

    rows: dict[str, dict] = {}
    for name, did in (("verified", "SWE-bench/SWE-bench_Verified"), ("lite", "SWE-bench/SWE-bench_Lite")):
        ds = load_dataset(did, split="test").select_columns(SAFE_COLUMNS)
        assert not set(FORBIDDEN_COLUMNS) & set(ds.column_names), "evaluator-only column loaded"
        for r in ds:
            rows.setdefault(r["instance_id"], dict(r, sets=[]))["sets"].append(name)
    return rows


def file_digest(rel: str) -> str:
    return (ROOT / rel).read_text().split()[0]


def main() -> int:
    meta = load_public_metadata()
    cases = []
    for role, rank, iid, rating, why, relation in SELECTED:
        m = meta[iid]
        assert iid not in PREVIOUSLY_EVALUATED and m["repo"] == "sympy/sympy"
        loc, files = LOC[iid]
        assert loc > 50_000
        cases.append({
            "instance_id": iid, "role": role, "rank": rank, "repo": m["repo"], "base_commit": m["base_commit"], "version": m["version"],
            "environment_setup_commit": m["environment_setup_commit"], "created_at": m["created_at"][:10], "swebench_sets": sorted(m["sets"]),
            "issue_title": m["problem_statement"].splitlines()[0][:120], "issue_sha256": sha(m["problem_statement"].encode()),
            "baseline_python_lines": loc, "baseline_python_files": files, "environment_image_group": "sympy-py3.9-mpmath1.3.0-flake8",
            "grammar_fit_rating": rating, "selection_reason": why, "intended_primary_relation": relation, "status": "UNEXECUTED",
        })  # fmt: skip
    registry = {
        "registry_version": "prospective-case-registry-1", "protocol_version": PROTOCOL_VERSION, "public_safe": True,
        "evaluator_only_fields_absent": FORBIDDEN_COLUMNS, "cases": cases,
        "excluded_after_review": [{"instance_id": i, "reason": r} for i, r in EXCLUDED_AFTER_REVIEW],
        "previously_evaluated_excluded": PREVIOUSLY_EVALUATED,
    }  # fmt: skip
    reg_bytes = pretty(registry)

    budget = {"max_candidates": 3, "max_verifier_generations": 2, "max_logical_generations": 20, "max_http_attempts": 60, "max_input_tokens_heuristic": 100_000,
              "max_output_tokens": 12_000, "max_wall_seconds": 600, "max_retries_per_request": 2, "job_retries": 0, "soft_credit_target": 15_000,
              "source": "patchproof-next-budget-0.7 defaults (unchanged)"}  # fmt: skip
    manifest = {
        "protocol_version": PROTOCOL_VERSION, "phase": "8.8", "status": "FROZEN_BEFORE_ANY_PROSPECTIVE_CANDIDATE", "claims": "exploratory; no causal or general claims",
        "linked_protocols": {
            "historical_ecv": {"version": "ecv-protocol-1.2.1", "manifest_sha256": json.loads((ROOT / "results/active_protocol.json").read_text())["manifest_sha256"]},
            "successor_compat": {"version": "patchproof-next-compat-0.8", "manifest_sha256": file_digest("src/patchproof/compat_next/protocol_manifest_0_8.sha256")},
            "successor_budget": {"version": "patchproof-next-budget-0.7", "manifest_sha256": file_digest("src/patchproof/budget_next/protocol_manifest_0_7.sha256")},
            "capability_registry": "capabilities-1.0 digest 50866cc2956a6f6a (prefix)",
        },  # fmt: skip
        "case_selection": {
            "criteria": ["real Python repository with > 50,000 lines at the baseline commit", "existing reproducible SWE-bench environment image (sympy py3.9 group already built locally)",
                         "not previously evaluated by PatchProof", "defect expressible with JSON-literal inputs and the typed relation grammar",
                         "deterministic numeric / string / boundary behaviour; no symbolic-object construction, no matrices, no I/O, no nondeterminism"],
            "permitted_inputs": SAFE_COLUMNS, "forbidden_inputs": FORBIDDEN_COLUMNS + ["gold patch", "held-out tests", "future commits", "official outcomes", "observed repair success"],
            "dataset_pool": "SWE-bench Lite union Verified (cached, 707 instances); sympy subset reviewed by public issue text and grammar fit only",
            "primary": [c["instance_id"] for c in cases if c["role"] == "PRIMARY"],
            "reserve_order": [c["instance_id"] for c in sorted(cases, key=lambda c: c["rank"]) if c["role"] == "RESERVE"],
            "base_commits": {c["instance_id"]: c["base_commit"] for c in cases}, "registry_sha256": sha(reg_bytes),
            "known_limitation": "all six cases are from one repository (sympy) because only its environment image exists locally; no cross-repository claim is possible",
        },  # fmt: skip
        "conditions": {
            "B0": "lexical retrieval + autonomous repair (stable engine) + existing public tests",
            "B1": "Superlinked SIE retrieval and reranking + autonomous repair (stable engine) + existing public tests",
            "ECV": "SIE retrieval + evidence-grounded frozen verification (successor compat-0.8) + bounded repair revision",
            "comparisons": {
                "C1_retrieval": "B0 vs B1: independent end-to-end runs, each with its own candidate (descriptive)",
                "C2_verification_matched": "B1 candidate hash verified by ECV without regenerating it (matched candidate; isolates verification)",
                "C3_successor_end_to_end": "ECV repair-revision run: independent candidates, descriptive only, NOT matched",
            },  # fmt: skip
            "consistency": "same model, budgets, repository snapshot and Docker image for every condition of a case; one run per cell",
        },  # fmt: skip
        "model_configuration": {"generation": "deepseek-ai/DeepSeek-V4.1-Flash-1017", "embedding": "BAAI/bge-m3", "rerank": "Qwen/Qwen3-Reranker-0.6B", "provider": "Superlinked SIE", "seed": "unsupported by provider"},
        "execution_budgets": {"per_job": budget, "per_case_conditions": 3, "campaign_credit_soft_cap": 60_000, "campaign_hard_stop": "any job reaching the budget gate halts that job; no job retries"},
        "metrics": [
            "repository_size", "candidate_generation_success", "defect_reproduction_success", "public_test_outcome", "independent_evaluator_outcome", "ecv_decision",
            "required_constraint_coverage", "grounded_spec_count", "verification_rejection_reasons", "mutation_outcomes", "candidate_revision_count", "invalid_engineering_actions",
            "http_attempts", "provider_reported_usage", "execution_duration", "safety_policy_violations", "human_approval_and_export_status",
        ],  # fmt: skip
        "metric_rules": "unavailable/unexecuted values are NOT_RUN or UNKNOWN, never zero; ABSTAIN is never ACCEPT; all failed runs and abstentions are preserved and reported",
        "exclusion_and_replacement": {
            "replacement_allowed_only_for": ["environment image cannot be built or started", "repository snapshot cannot be fetched", "evaluator infrastructure error before any candidate exists", "predeclared grammar-incompatibility discovered at baseline reproduction BEFORE any repair run"],
            "replacement_forbidden_for": ["model failed to repair", "ECV abstained or rejected", "low retrieval quality", "any observed outcome"],
            "procedure": "replace with the next reserve in declared order; log trigger, time and evidence; the replaced case stays in the report as EXCLUDED_INFRA",
        },  # fmt: skip
        "stopping_criteria": ["all cells of the executed tier finished or halted by budget", "campaign credit soft cap reached", "competition deadline", "any integrity or safety-policy failure"],
        "independent_grading": {"authority": "SWE-bench harness via patchproof.evaluation.harness on frozen candidates only", "evaluator_only_data_location": "trusted/ (outside agent workspace and sandbox)",
                                "timing": "after every candidate and ECV decision is frozen and hashed; outcomes never fed back to the agent", "not_performed_in_phase_8_8": True},  # fmt: skip
        "change_control": "any implementation change after this freeze requires a new protocol version and written disclosure before the first prospective run",
        "integrity": {"historical_manifests_modified": False, "evaluator_only_data_loaded": False},
    }  # fmt: skip
    digest = sha(canon(manifest))
    manifest_out = dict(manifest, digest_rule="sha256 of canonical JSON (sort_keys, compact) of this object without the digest field", sha256=digest)

    feas = {
        "report_version": "prospective-feasibility-1", "protocol_version": PROTOCOL_VERSION, "paid_inference_in_phase_8_8": 0,
        "basis": "Phase 8.4/8.4L-R2 recorded usage (R2: 13 HTTP attempts, 908 credits over 11 known calls, 2 unknown) plus Phase 4 (12,565 credits / 45 requests for 4 repair arms); estimates, not measurements",
        "per_job_expected": {"B0": {"http_attempts": "10-25", "credits": "2,000-5,000"}, "B1": {"http_attempts": "12-30", "credits": "2,500-6,000"},
                             "ECV_matched_verification": {"http_attempts": "5-15", "credits": "1,000-4,000"}, "ECV_end_to_end": {"http_attempts": "15-45", "credits": "3,000-12,000"}},  # fmt: skip
        "per_job_hard_cap": {"http_attempts": 60, "credits_soft_target": 15_000, "wall_seconds": 600},
        "full_campaign_3_cases_x_3_conditions": {"jobs": 9, "http_attempts_expected": "100-270", "http_attempts_hard_cap": 540, "credits_expected": "20,000-60,000", "usd_at_unverified_0.00001_per_credit": "0.20-0.60",
                                                 "repair_wall_clock_min": "20-90", "grading_wall_clock_min": "20-45"},  # fmt: skip
        "local_resources": {"cpus": 8, "ram_gib": 8, "docker_memory_gib": 3.8, "free_disk_gib": 29, "disk_use_pct": 85, "docker_env_image": "sweb.env.py.arm64.c795f4b88616b8462021ed (2.29 GB, shared by all six cases)",
                            "instance_images_built": 0, "instance_image_build_estimate_min_per_case": "3-8"},  # fmt: skip
        "minimum_viable_evaluation": {
            "tier_1": "3 primary cases: B1 candidate + ECV matched verification on the identical hash (6 cells, ~3 repair jobs)",
            "tier_2": "add B0 independent runs (9 jobs total)", "tier_3": "add ECV end-to-end revision runs and reserve cases only on declared infrastructure failure",
            "recommendation": "run tier 1 first; escalate only if time and credits allow; deadline time-of-day is unknown and must be confirmed",
        },  # fmt: skip
    }  # fmt: skip

    write_once(OUT / "registry/case_registry.json", reg_bytes)
    write_once(OUT / "protocol/prospective-eval-0.9.json", pretty(manifest_out))
    write_once(OUT / "protocol/prospective-eval-0.9.sha256", f"{digest}\n".encode())
    write_once(OUT / "feasibility_report.json", pretty(feas))
    print("manifest sha256", digest)
    print("registry sha256", sha(reg_bytes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
