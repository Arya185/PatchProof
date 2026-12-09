"""Phase 8.14: the curated prospective evidence bundle (evidence/prospective/) and its lab.json block.

Checks the public derivatives, their manifest registration and digests, metric denominators, deduplication, original/exploratory separation, NOT_ESTIMABLE ECV metrics, no-candidate
representation, oracle-rejection totals and publication safety. Source-binding checks run only where the private originals exist (they are not published)."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "evidence" / "prospective"
FILES = ["campaign_summary", "original_attempts", "exploratory_attempts", "independent_grading", "verifier_diagnostics_summary", "resource_usage", "limitations"]
FORBIDDEN = re.compile(r"/Users/|/var/folders|sk-[A-Za-z0-9]{8,}|api[_-]?key|evaluator_private|PatchProof-Evaluator|diff --git|::test_|Bearer ", re.I)


def load(name: str) -> dict:
    return json.loads((EV / f"{name}.json").read_text())


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_all_seven_files_exist_and_are_registered_with_matching_digests():
    m = {e["derivative"]: e for e in json.loads((ROOT / "evidence/MANIFEST.json").read_text())["files"]}
    for n in FILES:
        e = m[f"evidence/prospective/{n}.json"]
        assert e["derivative_sha256"] == sha(EV / f"{n}.json")
        assert e["sources"] and all(len(s["sha256"]) == 64 and not s["path"].startswith("/") for s in e["sources"])
        assert "held-out test names" in e["excluded_categories"] and "absolute host paths" in e["excluded_categories"]


def test_existing_manifest_entries_were_not_displaced():
    paths = {e["derivative"] for e in json.loads((ROOT / "evidence/MANIFEST.json").read_text())["files"]}
    for p in ("evidence/historical/benchmark_summary.json", "evidence/successor/live_runs.json", "evidence/budget/budget_validation.json", "evidence/security/security_validation.json"):
        assert p in paths


def test_metric_denominators():
    m = load("campaign_summary")["metrics"]
    assert (m["distinct_cases"], m["original_attempts"], m["exploratory_attempts"], m["total_executions"]) == (3, 3, 1, 4)
    assert (m["unique_candidates_graded"], m["resolved"], m["unresolved"], m["no_candidate_cases"]) == (2, 1, 1, 1)
    got = {k: (m[k]["numerator"], m[k]["denominator"]) for k in m if isinstance(m[k], dict)}
    assert got["candidate_generation_coverage"] == (2, 3) and got["resolution_among_graded_unique"] == (1, 2) and got["conservative_resolution_yield"] == (1, 3)
    assert got["grading_infrastructure_failures"] == (0, 2) and got["matched_public_availability_original"] == (1, 3) and got["matched_public_availability_all"] == (2, 4)
    assert got["frozen_suite_coverage"] == (0, 4) and got["ecv_evaluation_coverage"] == (0, 4)
    assert all(v["value"] == f"{v['numerator']}/{v['denominator']}" for v in m.values() if isinstance(v, dict))


def test_identical_patch_is_graded_once_and_counted_once():
    g, o, x = load("independent_grading"), load("original_attempts")["attempts"], load("exploratory_attempts")
    graded = g["graded"]
    assert len(graded) == 2 and len({r["candidate_sha256"] for r in graded}) == 2
    g16 = next(r for r in graded if r["case_id"] == "sympy__sympy-16886")
    r1 = next(a for a in o if a["run_id"] == "p16886-r1")
    r2 = x["attempts"][0]
    assert r1["candidate_sha256"] == r2["candidate_sha256"] == g16["candidate_sha256"]
    assert g16["associated_attempts"] == ["p16886-r1", "p16886-r2"] and g16["counted_as_unique_graded_candidates"] == 1
    assert x["identical_patch_association"]["byte_identical"] is True and x["identical_patch_association"]["graded_once"] is True


def test_original_and_exploratory_are_separate():
    o, x = load("original_attempts")["attempts"], load("exploratory_attempts")["attempts"]
    assert [a["run_id"] for a in o] == ["p16886-r1", "p24562-r1", "p15809-r1"] and [a["run_id"] for a in x] == ["p16886-r2"]
    assert {a["classification"] for a in o} == {"ORIGINAL_PROSPECTIVE"} and x[0]["classification"] == "EXPLORATORY_POST_INFRASTRUCTURE_FIX_RERUN"


def test_grading_records_are_exact_and_aggregate_only():
    g = {r["case_id"]: r for r in load("independent_grading")["graded"]}
    a, b = g["sympy__sympy-16886"], g["sympy__sympy-24562"]
    assert (a["resolved"], a["patch_applied"], a["duration_s"], a["infrastructure_failure"]) == (True, True, 118.7, False)
    assert a["aggregate_test_counts"] == {"FAIL_TO_PASS": {"passed": 1, "failed": 0}, "PASS_TO_PASS": {"passed": 42, "failed": 0}}
    assert (b["resolved"], b["patch_applied"], b["duration_s"], b["infrastructure_failure"]) == (False, True, 126.4, False)
    assert b["aggregate_test_counts"] == {"FAIL_TO_PASS": {"passed": 0, "failed": 1}, "PASS_TO_PASS": {"passed": 103, "failed": 2}}
    assert set(a["aggregate_test_counts"]) == {"FAIL_TO_PASS", "PASS_TO_PASS"}  # allowlisted categories only; no test names


def test_no_candidate_representation():
    o = {a["run_id"]: a for a in load("original_attempts")["attempts"]}["p15809-r1"]
    assert (o["candidate_generated"], o["candidate_sha256"], o["outcome_state"], o["runner_completed"], o["runner_status"]) == (False, None, "NO_CANDIDATE", False, "FAILED_candidate_generated")
    assert o["matched_public"]["verified"] == "NOT_RUN" and o["ecv_decision"] == "NOT_RUN"
    nc = load("independent_grading")["no_candidate"]
    assert nc["independent_grading"] == "NOT_APPLICABLE_NO_CANDIDATE" and nc["finalized"] is False and nc["reproduction_status"] == "not_reproduced:other_error"


def test_ecv_metrics_not_estimable_and_no_ecv_verdicts():
    c = load("campaign_summary")
    assert set(c["not_estimable"].values()) == {"NOT_ESTIMABLE"} and len(c["not_estimable"]) == 5
    assert set(load("verifier_diagnostics_summary")["ecv_metrics"].values()) == {"NOT_ESTIMABLE"}
    for f in ("original_attempts", "exploratory_attempts"):
        assert all(a["ecv_decision"] == "NOT_RUN" and a["suite"]["suite_digest"] is None for a in load(f)["attempts"])
    assert any("ECV" in s for s in c["claims_not_made"])


def test_oracle_rejection_totals_and_p16886_r1_unavailable():
    v = load("verifier_diagnostics_summary")
    a = v["aggregate"]
    assert (a["specifications_generated"], a["schema_valid"], a["evidence_span_grounded"], a["semantically_valid"], a["baseline_executable"], a["usable"]) == (21, 21, 20, 0, 0, 0)
    assert a["oracle_rejections"] == {"RULE_NOT_SUPPORTED_BY_EVIDENCE": 20, "IMPLEMENTATION_ONLY_EVIDENCE": 1}
    assert a["required_constraints"] == {"total": 18, "covered": 0} and a["defect_constraints"] == {"total": 7, "covered": 0}
    assert [p["run_id"] for p in v["per_run"]] == ["p16886-r2", "p24562-r1", "p15809-r1"] and sum(p["specifications_generated"] for p in v["per_run"]) == 21
    assert v["unavailable"]["run_id"] == "p16886-r1" and "not assumed" in v["unavailable"]["reason"]
    assert "distinct" in v["interpretation"] and "oracle derivation" in v["interpretation"]


def test_resource_totals_and_separation_of_grading_duration():
    r = load("resource_usage")
    a = r["aggregate_four_attempts"]
    assert (a["http_attempts"], a["logical_generations"], a["input_tokens_committed"], a["output_tokens_committed"], a["credits_reported"]) == (79, 34, 184733, 18051, 9070.0)
    assert a["credits_unknown_calls"] == 8 and a["blocked_requests"] == 0 and a["usage_discrepancies"] == 0
    assert sum(x["http_attempts"] for x in r["per_run"]) == 79 and r["grading_duration_s"]["total"] == 245.1
    assert any("not verified financial charges" in n for n in r["notes"])


def test_limitations_present_and_complete():
    ids = [i["id"] for i in load("limitations")["items"]]
    assert ids == [f"L{n}" for n in range(1, 13)]
    text = json.dumps(load("limitations"))
    for needle in ("Small sample", "Single model", "Infrastructure amendment", "Exploratory rerun", "Missing original verifier diagnostics", "Oracle-rule", "Exception-aware", "15809", "No prospective ECV verdicts", "credit", "driver", "Git"):
        assert needle in text


def test_publication_safety():
    for n in FILES:
        t = (EV / f"{n}.json").read_text()
        assert not FORBIDDEN.search(t), n
        assert not re.search(r'"(model_patch|gold_patch|test_patch|raw_response|reply)"', t)


def test_static_demo_data_has_the_prospective_block():
    lab = json.loads((ROOT / "dashboard/public/data/lab.json").read_text())
    assert set(lab["prospective"]) == {"campaign", "original_attempts", "exploratory_attempts", "independent_grading", "verifier_diagnostics", "resources", "limitations"}
    assert lab["prospective"]["campaign"] == load("campaign_summary") and lab["prospective"]["verifier_diagnostics"] == load("verifier_diagnostics_summary")
    assert not FORBIDDEN.search(json.dumps(lab))
    assert lab["headline"]["prospective_resolved"] == 1 and lab["headline"]["prospective_ecv_verdicts"] == 0
    for k in ("historical", "live", "scripted", "budget", "stable_demo", "security"):  # existing views are retained
        assert lab[k]


def test_dist_carries_the_block_when_built():
    dist = ROOT / "dashboard/dist/data/lab.json"
    if not dist.exists():
        pytest.skip("dist not built")
    assert "prospective" in json.loads(dist.read_text())


def test_sources_bind_when_originals_exist():
    m = {e["derivative"]: e for e in json.loads((ROOT / "evidence/MANIFEST.json").read_text())["files"]}
    checked = 0
    for n in FILES:
        for s in m[f"evidence/prospective/{n}.json"]["sources"]:
            p = ROOT / s["path"]
            if p.exists():
                assert sha(p) == s["sha256"], s["path"]
                checked += 1
    if not checked:
        pytest.skip("private originals not present (expected on a fresh clone)")
