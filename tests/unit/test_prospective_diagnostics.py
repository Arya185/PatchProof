"""Phase 8.10D: sanitized write-once diagnostics, ECV abstention funnel and freeze, scripted. Real Docker backend for the ECV fixtures; NO inference."""

import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

from patchproof.config import Settings
from patchproof.ecv_next3 import fixtures as fx
from patchproof.ecv_next3.controller3 import SuccessorController
from patchproof.prospective_exec import FreezeLedger, run_case, sha
from patchproof.prospective_exec import diagnostics as dg
from patchproof.tools.docker_backend import DockerBackend, docker_available, image_present

ROOT = Path(__file__).resolve().parents[2]
DOCKER = pytest.mark.skipif(not docker_available()[0] or not image_present(Settings(_env_file=None).sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")
_spec = importlib.util.spec_from_file_location("rpc2", ROOT / "scripts/run_prospective_case_v2.py")
v2 = importlib.util.module_from_spec(_spec)
sys.modules["rpc2"] = v2
_spec.loader.exec_module(v2)


def _ctl(tmp_path, replies):
    env = fx.build_env()
    be = DockerBackend(Settings(_env_file=None).sandbox_image, workspace_root=tmp_path, forbidden_roots=[], extra_mount_root=tmp_path)
    c = SuccessorController(constraints=env["constraints"], evidence=env["evidence"], snapshot=fx.make_snapshot(tmp_path / "snap", fx.BUGGY), workdir=tmp_path / "w", backend=be, llm=fx.Scripted(replies), case_id=fx.CASE, base_commit=fx.SHA)
    return c, env


# ---------------------------------------------------------------- write-once, sanitization, persistence failure
def test_write_once_and_hash(tmp_path):
    meta = dg.write_once(tmp_path, "a.json", {"x": 1})
    assert meta["sha256"] == hashlib.sha256((tmp_path / "diagnostics/a.json").read_bytes()).hexdigest() and oct((tmp_path / "diagnostics/a.json").stat().st_mode & 0o777) == "0o444"
    with pytest.raises(dg.DiagnosticError, match="write-once"):
        dg.write_once(tmp_path, "a.json", {"x": 2})
    assert json.loads((tmp_path / "diagnostics/a.json").read_text()) == {"x": 1}
    assert not list((tmp_path / "diagnostics").glob(".*tmp"))


@pytest.mark.parametrize("obj", [{"p": "/Users/someone/repo"}, {"p": "/private/var/folders/x"}, {"k": "sk-abcdefghijklmnop"}, {"n": float("nan")}, {"big": "x" * 300_000}])
def test_unsafe_content_rejected(tmp_path, obj):
    with pytest.raises(dg.DiagnosticError):
        dg.write_once(tmp_path, "b.json", obj)
    assert not (tmp_path / "diagnostics/b.json").exists()


def test_persistence_failure_modes_are_explicit(tmp_path):
    with pytest.raises(dg.DiagnosticError):
        dg.write_once(tmp_path, "../escape.json", {})
    with pytest.raises(dg.DiagnosticError):
        dg.write_once(tmp_path, "Bad Name.json", {})
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "run").symlink_to(real)
    with pytest.raises(dg.DiagnosticError, match="symlink"):
        dg.write_once(tmp_path / "run", "c.json", {})
    run2 = tmp_path / "run2"
    (run2 / "diagnostics").mkdir(parents=True)
    (run2 / "diagnostics/d.json").symlink_to(real / "target")
    with pytest.raises(dg.DiagnosticError):
        dg.write_once(run2, "d.json", {})
    run3 = tmp_path / "run3"
    run3.mkdir()
    run3.chmod(0o555)
    try:
        with pytest.raises(dg.DiagnosticError):
            dg.write_once(run3, "e.json", {})
    finally:
        run3.chmod(0o755)


def test_test_diagnostics_allowlist():
    rec = {"label": "x", "runner": "sympy_native", "classification": "pass", "secret_extra": "nope", "targets": ["a.py"], "parsed": {"outcome": "passed"}, "excerpt": ""}
    out = dg.build_test_diagnostics([rec], run_id="r", profile={"kind": "sympy_native"})
    assert "secret_extra" not in json.dumps(out) and out["executions"][0]["runner"] == "sympy_native"


# ---------------------------------------------------------------- verifier diagnostics (real controller, scripted replies)
@DOCKER
def test_abstention_before_freeze_has_complete_funnel(tmp_path):
    c, _ = _ctl(tmp_path, ["not json at all", "{}"])
    p = c.prepare()
    assert p["status"] == "ABSTAIN" and p["reason"] == "NO_USABLE_SPECIFICATION" and not c.frozen
    d = dg.build_verifier_diagnostics(c, p, run_id="r1", case_id=fx.CASE, freeze={"status": "ABSTAIN", "reason": p["reason"]})
    assert d["generation_requests"] == 2 and d["totals"]["generation_responses"] == 2 and d["totals"]["diagnostic_records"] == len(c.diags) and d["totals"]["usable"] == 0
    assert d["totals"]["specifications_generated"] == 0 and d["totals"]["response_level_failures"] == 2  # unparseable responses are NOT generated specifications
    assert d["freeze"] == {"status": "ABSTAIN", "reason": "NO_USABLE_SPECIFICATION", "suite_digest": None}
    assert all(s["rejection_kind"] and s["reason_codes"] for s in d["specs"]) and d["failure_classes"]["unparseable_or_invalid_response"] == 2 and d["failure_classes"]["specification_validation_failure"] == 0
    assert d["coverage"] != "UNAVAILABLE" and "excerpt" not in json.dumps(d) and "not json" not in json.dumps(d)
    assert all(s["provider_output_sha256"] for s in d["specs"])
    meta = dg.write_once(tmp_path / "run", "verifier_diagnostics.json", d)
    assert meta["bytes"] > 100


@DOCKER
def test_successful_freeze_diagnostics_and_unchanged_decisions(tmp_path):
    env = fx.build_env()
    outs = []
    for k in ("a", "b"):
        (tmp_path / k).mkdir()
        c, _ = _ctl(tmp_path / k, [fx.reply(env["even"], env["odd"])])
        before = (c.prep_status, len(c.diags))
        p = c.prepare()
        snap_status, snap_diags = (c.prep_status, [d.model_dump() for d in c.diags])
        d = dg.build_verifier_diagnostics(c, p, run_id="r", case_id=fx.CASE, freeze={"status": p["status"], "suite_digest": c.suite_digest})
        assert (c.prep_status, [x.model_dump() for x in c.diags]) == (snap_status, snap_diags)  # persistence never mutates the controller
        outs.append((p["status"], c.suite_digest, d["totals"], d["failure_classes"]["successful_freeze"]))
        assert before[0] == "NOT_PREPARED" and p["status"] == "FROZEN" and d["totals"]["usable"] >= 2 and d["freeze"]["suite_digest"] == c.suite_digest
    assert outs[0] == outs[1]  # identical scripted inputs -> identical decisions and digests


@DOCKER
def test_incomplete_coverage_is_distinguished(tmp_path):
    env = fx.build_env()
    c, _ = _ctl(tmp_path, [fx.reply(env["odd"]), fx.reply(env["odd"])])
    p = c.prepare()
    d = dg.build_verifier_diagnostics(c, p, run_id="r", case_id=fx.CASE, freeze={"status": p["status"], "suite_digest": c.suite_digest})
    assert p["status"] == "FROZEN_INCOMPLETE_COVERAGE" and d["failure_classes"]["incomplete_required_coverage"] == 1 and d["coverage"]["defect_uncovered"] == ["con_bug"]
    assert d["correction_rounds"] == 1 and d["correction"]["remaining_uncovered"]


def test_missing_diagnostic_values_are_unavailable_not_inferred():
    from types import SimpleNamespace

    d = dg.build_verifier_diagnostics(SimpleNamespace(diags=[], correction={}, requests=0, PROTOCOL=None, unsupported=[]), None, run_id="r", case_id="c", freeze={"status": "ABSTAIN", "reason": "NO_CONSTRAINTS"})
    assert d["coverage"] == "UNAVAILABLE" and d["totals"]["diagnostic_records"] == 0 and d["totals"]["specifications_generated"] == 0 and d["correction_rounds"] is None


# ---------------------------------------------------------------- ledger binding and failure recording (actual v2 orchestration, scripted parts)
class Parts:
    def __init__(self, root, *, fail_persist=False):
        self.root, self.fail_persist, self.artifacts = root, fail_persist, {}
        self.h = sha(b"cand")

    def retrieve(self):
        return {"evidence_count": 1}

    def extract(self):
        return {"constraints": 1}

    def prepare_suite(self):
        if self.fail_persist:
            dg.write_once(self.root, "../bad.json", {})
        m = dg.write_once(self.root, "verifier_diagnostics.json", {"schema_version": dg.SCHEMA_VERSION})
        self.artifacts["verifier_diagnostics"] = m
        return {"outcome": "ABSTAIN", "reason": "NO_USABLE_SPECIFICATION", "diagnostics_sha256": m["sha256"]}

    def generate_candidate(self):
        return {"candidate_sha256": self.h}

    def public_tests(self):
        return {"candidate_sha256": self.h, "outcome": "x"}

    def ecv_verify(self):
        return {"candidate_sha256": self.h, "candidate_modified": False, "decision": "NOT_RUN"}


def test_diagnostics_bound_to_ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("PP_RUN_LABEL", "SCRIPTED_NON_LIVE")
    from patchproof.budget_next.controller import BudgetController, Limits

    ctl = BudgetController(Limits(), job_dir=tmp_path)
    s = v2.execute_case_v2("sympy__sympy-16886", "r", tmp_path, Parts(tmp_path), ctl, classification="SCRIPTED")
    row = s["stages"]["suite_frozen"]
    assert s["status"] == "FINALIZED" and row["diagnostics_sha256"] == sha((tmp_path / "diagnostics/verifier_diagnostics.json").read_bytes()) == s["diagnostic_artifacts"]["verifier_diagnostics"]["sha256"]
    assert s["execution_manifest"] == v2.verify_frozen_v2()["active_manifest"]["version"] and s["execution_manifest"].startswith("prospective-exec-0.9.")


def test_persistence_failure_is_recorded_as_failed_stage(tmp_path, monkeypatch):
    monkeypatch.setenv("PP_RUN_LABEL", "SCRIPTED_NON_LIVE")
    led = FreezeLedger(tmp_path / "ledger.jsonl", "c")
    status = run_case("c", led, {"protocol_verified": lambda: {}, "evidence_retrieved": lambda: {}, "constraints_extracted": lambda: {}, "suite_frozen": Parts(tmp_path, fail_persist=True).prepare_suite})
    assert status == "FAILED_suite_frozen" and led.rows[-1]["status"] == "FAILED" and led.rows[-1]["reason"] == "DiagnosticError"


def test_classification_distinguishes_rerun_from_first_attempt():
    assert v2.classification_for("sympy__sympy-24562") == "PROSPECTIVE_FIRST_ATTEMPT"
    assert v2.classification_for("sympy__sympy-16886") == "EXPLORATORY_POST_INFRASTRUCTURE_FIX_RERUN"
    assert v2.main(["run", "--case", "sympy__sympy-16886", "--run-id", "z"]) == 2
    assert v2.main(["run", "--case", "sympy__sympy-16886", "--run-id", "z", "--authorize-paid-live"]) == 2  # not frozen / needs exploratory flag
    _ = os


@DOCKER
def test_schema_rejected_item_counts_as_a_generated_specification_but_not_response_failure(tmp_path):
    bad = json.dumps({"tests": [{"test_id": "t_only_id"}], "unsupported_constraints": []})
    c, _ = _ctl(tmp_path, [bad, bad])
    p = c.prepare()
    d = dg.build_verifier_diagnostics(c, p, run_id="r", case_id=fx.CASE, freeze={"status": "ABSTAIN", "reason": p["reason"]})
    assert d["totals"]["response_level_failures"] == 0 and d["totals"]["specifications_generated"] == len(c.diags) >= 1
    assert d["failure_classes"]["specification_validation_failure"] >= 1 and d["failure_classes"]["unparseable_or_invalid_response"] == 0
    assert d["totals"]["schema_valid"] == 0 and d["totals"]["usable"] == 0
