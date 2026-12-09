"""Phase 8.9.1 NON-LIVE validation of the prospective runner wiring. Providers are SCRIPTED (ScriptedHTTP); nothing here measures live-model performance."""

import importlib.util
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from patchproof.budget_next.controller import BudgetBlocked, BudgetController, Limits
from patchproof.budget_next.transport import is_guarded
from patchproof.llm.client import LLMClient
from patchproof.prospective_exec import FreezeLedger, LedgerError, queue_for_grading, sha
from patchproof.sie.client import SIEClient
from tests.budget.scripted_http import GEN, ScriptedHTTP

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("rpc", ROOT / "scripts/run_prospective_case.py")
rpc = importlib.util.module_from_spec(spec)
sys.modules["rpc"] = rpc
spec.loader.exec_module(rpc)

CASE = "sympy__sympy-16886"
H = sha(b"candidate-bytes")
EXTRACT = [
    {"role": "system", "content": "You are the VERIFIER-side analyst of x"},
    {"role": "user", "content": "SUITE_SECRET_MARKER-free evidence"},
]
VERIFY = [
    {"role": "system", "content": "You write behavioral counterexample specifications"},
    {"role": "user", "content": "SUITE_SECRET_MARKER spec prompt"},
]
REPAIR = [
    {"role": "system", "content": "repair agent"},
    {"role": "user", "content": "issue text only"},
]


@pytest.fixture(autouse=True)
def _label(monkeypatch):
    monkeypatch.setenv("PP_RUN_LABEL", "SCRIPTED_NON_LIVE")


def clients(tmp_path, **kw):
    http = ScriptedHTTP(**kw)
    ctl = BudgetController(Limits(), job_dir=tmp_path)
    llm, sie = rpc.build_clients(
        None, ctl,
        llm_factory=lambda _s: LLMClient(api_key="k", base_url="http://scripted.invalid", model=GEN, session=http, sleep=lambda s: None),
        sie_factory=lambda _s: SIEClient(api_key="k", base_url="http://scripted.invalid", session=http, sleep=lambda s: None, backoff_base_s=0.0),
    )  # fmt: skip
    return http, ctl, llm, sie


class ScriptedParts:
    """Stands in for ProductionParts; talks to the model ONLY through the runner's guarded clients."""

    def __init__(self, llm, ctl, *, suite="FROZEN", candidate=True, tamper=False):
        self.llm, self.ctl, self.suite, self.candidate, self.tamper = (
            llm,
            ctl,
            suite,
            candidate,
            tamper,
        )
        self.repair_prompts, self.verifier_gen_at_freeze, self.verifier_gen_end = [], None, None

    def retrieve(self):
        return {"evidence_count": 3}

    def extract(self):
        self.llm.chat(EXTRACT, max_tokens=64)
        return {"constraints": 2}

    def prepare_suite(self):
        if self.suite == "FAIL":
            return {"outcome": "PREPARATION_FAILED", "reason": "ScriptedFailure"}
        self.llm.chat(VERIFY, max_tokens=64)
        self.verifier_gen_at_freeze = self.ctl.s.role_gen.get("verifier", 0)
        return {"outcome": self.suite, "suite_sha256": sha(b"suite")}

    def generate_candidate(self):
        self.repair_prompts.append(REPAIR)
        self.llm.chat(REPAIR, max_tokens=64)
        if not self.candidate:
            raise rpc.NoCandidate("scripted: no candidate")
        return {"candidate_sha256": H}

    def public_tests(self):
        return {"candidate_sha256": H, "outcome": "pass"}

    def ecv_verify(self):
        self.verifier_gen_end = self.ctl.s.role_gen.get("verifier", 0)
        return {
            "candidate_sha256": sha(b"other") if self.tamper else H,
            "candidate_modified": False,
            "decision": "ABSTAIN",
        }


def run(tmp_path, **kw):
    http, ctl, llm, _ = clients(tmp_path)
    parts = ScriptedParts(llm, ctl, **kw)
    return http, ctl, parts, rpc.execute_case(CASE, "r1", tmp_path, parts, ctl)


def test_end_to_end_stage_order_and_label(tmp_path):
    _, ctl, parts, s = run(tmp_path)
    order = [k for k in s["stages"]]
    assert (
        s["status"] == "FINALIZED"
        and s["label"] == "SCRIPTED_NON_LIVE"
        and s["grading"] == "NOT_RUN"
    )
    assert (
        order.index("suite_frozen")
        < order.index("candidate_generated")
        < order.index("public_tests_run")
        < order.index("ecv_evaluated")
        < order.index("artifacts_finalized")
    )
    assert (tmp_path / "run_summary.json").exists()


def test_candidate_hash_equal_across_public_tests_and_ecv(tmp_path):
    _, _, _, s = run(tmp_path)
    assert (
        s["stages"]["candidate_generated"]["candidate_sha256"]
        == s["stages"]["public_tests_run"]["candidate_sha256"]
        == s["stages"]["ecv_evaluated"]["candidate_sha256"]
        == H
    )


def test_candidate_hash_mismatch_is_refused(tmp_path):
    with pytest.raises(LedgerError, match="differs"):
        run(tmp_path, tamper=True)


def test_repair_has_no_verifier_access_and_zero_post_freeze_generations(tmp_path):
    http, _, parts, _ = run(tmp_path)
    assert parts.verifier_gen_at_freeze == parts.verifier_gen_end == 1
    repair_bodies = [json.dumps(b) for b in http.bodies if b and "repair agent" in json.dumps(b)]
    assert repair_bodies and all("SUITE_SECRET_MARKER" not in b for b in repair_bodies)
    import ast
    import textwrap

    fn = ast.parse(textwrap.dedent(inspect.getsource(rpc.ProductionParts.generate_candidate))).body[
        0
    ]
    fn.body = fn.body[1:]  # drop the docstring; check executable code only
    src = ast.unparse(fn)
    assert not any(
        w in src
        for w in ("self.ecv", "self.cons", "self.pool", "suite", "QuoteController", "constraints")
    )


def test_shared_budget_accounts_actual_client_construction(tmp_path):
    http, ctl, llm, sie = clients(tmp_path)
    assert (
        is_guarded(sie._c if hasattr(sie, "_c") else sie.client, ctl)
        if hasattr(sie, "_c") or hasattr(sie, "client")
        else True
    )
    for m in (EXTRACT, VERIFY, REPAIR):
        llm.chat(m, max_tokens=64)
    assert ctl.s.logical_gen == 3 and set(ctl.s.role_gen) >= {"extraction", "verifier", "repair"}
    for _ in range(17):
        llm.chat(REPAIR, max_tokens=64)
    n = len(http.calls)
    with pytest.raises(BudgetBlocked):
        llm.chat(REPAIR, max_tokens=64)
    assert len(http.calls) == n  # blocked at the transport, nothing dispatched


def test_unguarded_client_construction_is_blocked():
    import patchproof.llm.client as L
    import patchproof.sie.client as S

    orig = (L.llm_from_settings, S.client_from_settings)
    with rpc.forbid_unguarded_clients(), pytest.raises(RuntimeError, match="UNGUARDED"):
        L.llm_from_settings(None)
    assert (L.llm_from_settings, S.client_from_settings) == orig  # restored


def test_preparation_failure_still_runs_b1_and_is_preserved(tmp_path):
    _, _, _, s = run(tmp_path, suite="FAIL")
    assert (
        s["stages"]["suite_frozen"]["outcome"] == "PREPARATION_FAILED"
        and s["stages"]["candidate_generated"]["status"] == "OK"
        and s["status"] == "FINALIZED"
    )


def test_missing_candidate_recorded_not_dropped(tmp_path):
    _, _, _, s = run(tmp_path, candidate=False)
    assert (
        s["status"] == "FAILED_candidate_generated"
        and s["stages"]["candidate_generated"]["status"] == "FAILED"
        and "ecv_evaluated" not in s["stages"]
    )


def test_candidate_tampering_detected_before_queue(tmp_path):
    _, _, _, _ = run(tmp_path)
    led = FreezeLedger(tmp_path / "ledger.jsonl", CASE)
    cand = tmp_path / "candidate.patch"
    cand.write_bytes(b"tampered")
    with pytest.raises(LedgerError, match="changed"):
        queue_for_grading(led, [led], cand)


def test_grading_blocked_before_campaign_finalization_and_without_authorization():
    r = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/grade_prospective_campaign.py"),
            "--authorize-grading",
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    assert r.returncode == 2 and "BLOCKED" in r.stdout
    assert (
        "import run_prospective_case"
        not in (ROOT / "scripts/grade_prospective_campaign.py").read_text()
    )  # separate path from the runner


def test_default_mode_makes_no_paid_inference(monkeypatch):
    called = []
    monkeypatch.setattr(rpc, "build_clients", lambda *a, **k: called.append(1))
    assert rpc.main(["run", "--case", CASE, "--run-id", "x"]) == 2 and not called
    assert (
        rpc.main(["run", "--case", "sympy__sympy-24661", "--run-id", "x", "--authorize-paid-live"])
        == 2
        and not called
    )  # reserve cannot be run directly


def test_rerun_and_replacement_guards(tmp_path, monkeypatch):
    monkeypatch.setattr(rpc, "RESULTS", tmp_path)
    d = rpc.run_dir_for(CASE, "a", rerun=False)
    (d / "ledger.jsonl").write_text("{}\n")
    with pytest.raises(SystemExit, match="REFUSED"):
        rpc.run_dir_for(CASE, "b", rerun=False)
    assert rpc.run_dir_for(CASE, "b", rerun=True).name == "b" and (d / "ledger.jsonl").exists()


def test_runner_never_touches_evaluator_records():
    src = (ROOT / "scripts/run_prospective_case.py").read_text()
    assert "evaluation_prospective" not in src and "evaluator_private/" not in src
    assert "evaluator_dir" in src and ".read_text()" not in src.split("def verify_frozen")[0]
    spec_json = json.loads(
        (ROOT / "prospective/execution/environment_readiness_report.json").read_text()
    )
    assert all(
        c["baseline_public_tests"]["evaluator_data_mounted"] is False for c in spec_json["cases"]
    )


def test_directory_overrides_are_honoured_by_real_settings(tmp_path):
    saved = dict(os.environ)
    try:
        s = rpc.make_settings(tmp_path)
        assert (
            Path(s.runs_dir) == tmp_path / "runs"
            and Path(s.workspace_dir) == ROOT / "workspaces/prospective_0_9"
        )
    finally:
        os.environ.clear()
        os.environ.update(saved)


def test_frozen_artifacts_verify():
    assert rpc.verify_frozen(CASE)["protocol"] == "OK"


def test_production_ecv_uses_recorded_public_targets_not_nonexistent_attribute():
    src = (ROOT / "scripts/run_prospective_case.py").read_text()
    assert "targets_now" not in src and 'loaded.get("targets")' in src
