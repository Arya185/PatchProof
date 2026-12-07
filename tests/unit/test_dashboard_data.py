"""Dashboard data builder: input allowlist, output allowlist, isolation, metric denominators."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("build_dashboard_data", ROOT / "scripts/build_dashboard_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def b():
    return _load()


@pytest.fixture(scope="module")
def out():
    return json.loads((ROOT / "dashboard/public/data/dashboard.json").read_text())


# ---- input allowlist / path safety (temporary synthetic roots)
def test_unlisted_input_denied(b):
    with pytest.raises(b.InputDenied):
        b.safe_path("results/phase4/official_outcomes.json")
    with pytest.raises(b.InputDenied):
        b.safe_path("runs/phase3-20590-b0-001/evaluation.json")


def test_traversal_and_absolute_denied(b):
    for bad in ("../etc/passwd", "results/../runs/x.json", "/etc/passwd", "results/phase4_3/../../.env"):
        with pytest.raises(b.InputDenied):
            b.safe_path(bad)


def test_symlink_escape_denied(b, tmp_path, monkeypatch):
    rel = "results/phase4_2/api_usage.json"
    (tmp_path / "results/phase4_2").mkdir(parents=True)
    secret = tmp_path / "secret.json"
    secret.write_text("{}")
    (tmp_path / rel).symlink_to(secret)
    monkeypatch.setattr(b, "ROOT", tmp_path)
    with pytest.raises(b.InputDenied):
        b.safe_path(rel)


def test_missing_artifact_raises(b, tmp_path, monkeypatch):
    monkeypatch.setattr(b, "ROOT", tmp_path)
    with pytest.raises(FileNotFoundError):
        b.read("results/phase4_2/api_usage.json")


def test_invalid_json_raises(b, tmp_path, monkeypatch):
    (tmp_path / "results/phase4_2").mkdir(parents=True)
    (tmp_path / "results/phase4_2/api_usage.json").write_text("{not json")
    monkeypatch.setattr(b, "ROOT", tmp_path)
    with pytest.raises(json.JSONDecodeError):
        b.load("phase4_2/api_usage.json")


@pytest.mark.skipif(not (ROOT / "results/phase4_3/official_outcomes_recovered.json").exists(), reason="needs the private original research artifacts (NOT verified in a publication-only checkout)")
def test_digest_mismatch_fails_build(b, tmp_path, monkeypatch):
    monkeypatch.setattr(b, "RECOVERED_SHA", "0" * 64)
    monkeypatch.setattr(b, "OUT", tmp_path / "d.json")
    assert b.main() == 1


# ---- output allowlist / secrets / isolation
def test_output_top_level_keys_allowlisted(out):
    assert set(out) == {"integrity", "manifest_sha256", "recovered_outcomes_sha256", "metrics", "candidates", "repair_runs", "ecv_prepare",
                        "ecv_verification_status", "usage", "labels", "limitations", "cases", "evidence", "verification_lab", "safety", "analytics"}


def test_no_secrets_or_private_paths(out):
    scrub = json.loads(json.dumps(out))
    for c in scrub["cases"]:
        c["problem_statement"] = ""  # public issue text may legitimately quote tracebacks
    blob = json.dumps(scrub)
    for needle in ("/Users/", "/home/", "API_KEY", "SIE_API", "Bearer ", "sk-", "Traceback", "evaluation.json", "reference_patch", "gold_patch", "FAIL_TO_PASS", "PASS_TO_PASS"):
        assert needle not in blob, needle
    assert not re.search(r"\b(runs|trusted|evaluator_private)/", blob)


def test_candidate_fields_exclude_raw_records(out):
    for c in out["candidates"]:
        assert set(c) <= {"run_id", "case_id", "arm", "candidate_sha256", "patch_bytes", "policy", "retrieval", "public_verification", "ecv_status", "frozen_at", "experiment", "official"}
        assert "patch" not in c


def test_builder_has_no_directory_serving(b):
    src = (ROOT / "scripts/build_dashboard_data.py").read_text()
    assert "listdir" not in src and "glob(" not in src and "rglob" not in src
    assert all(not p.endswith("/") for p in b.ALLOWED_INPUTS)


# ---- metric correctness / separation
def test_denominators(out):
    m = out["metrics"]
    assert (m["repair_runs"], m["graded_candidates"], m["resolved"], m["unresolved"]) == (8, 4, 1, 3)
    assert m["generation_coverage_pct"] == 50.0 and m["resolution_pct"] == 25.0 and m["conservative_yield_pct"] == 12.5
    assert m["ecv_false_acceptance"] == "N/A"


def test_phase_blocks_separate(out):
    ph = {p["name"]: p for p in out["analytics"]["phases"]}
    assert ph["Phase 3 pilot"]["yield_pct"] == 50.0 and ph["Original Phase 4"]["yield_pct"] == 0.0
    assert ph["Phase 4.2 exploratory"]["candidates"] == 0
    assert sum(p["repair_runs"] for p in ph.values()) == 8


def test_no_candidate_not_unresolved(out):
    graded = {c["run_id"] for c in out["candidates"]}
    nc = [r for r in out["repair_runs"] if r["result"] == "NO_CANDIDATE"]
    assert len(nc) == 4 and not graded & {r["run_id"] for r in nc}
    assert all(c["official"] in ("RESOLVED", "UNRESOLVED") for c in out["candidates"])


def test_ecv_decisions_exclude_prep_abstentions(out):
    e = out["analytics"]["ecv_decisions"]
    assert (e["accepted"], e["rejected"], e["abstained"]) == (0, 1, 1) and e["false_acceptance_rate"] == "N/A"
    assert out["ecv_verification_status"]["phase4-12419-b1-001"]["state"] == "NOT_RUN"


def test_synthetic_separate_and_not_derived(out):
    sm = out["verification_lab"]["synthetic_mutation"]
    assert "SYNTHETIC" in sm["label"] and "previously_reported" not in sm
    ra = sm["recorded_artifact"]
    assert (ra["eligible"], ra["killed"], ra["killed_by_ecv_only"]) == (5, 5, 1)
    assert "public_only" not in json.dumps(sm)


def test_audit_status_honest(out):
    s = out["safety"]
    assert s["audit_events_recorded"] == 18 and isinstance(s["audit_chain_verified"], bool)


# ---- production dist inventory (only if built)
def test_dist_inventory_clean():
    dist = ROOT / "dashboard/dist"
    if not dist.exists():
        pytest.skip("dist not built")
    files = sorted(p.relative_to(dist).as_posix() for p in dist.rglob("*") if p.is_file())
    assert "data/dashboard.json" in files
    assert [f for f in files if f.startswith("data/")] == ["data/dashboard.json", "data/lab.json"]  # lab.json: curated Phase 8.6 evidence (built from evidence/ only)
    assert all(re.search(r"\.(html|js|css|json|svg|ico|png)$", f) for f in files), files
    bad = [f for f in files if re.search(r"evaluation|patch|trusted|runs|results|\.env|\.jsonl|\.log", f)]
    assert not bad, bad
