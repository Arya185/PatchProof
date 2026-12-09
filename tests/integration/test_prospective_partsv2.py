"""Phase 8.10E: the ACTUAL v2 execution pipeline (PartsV2 + execute_case_v2 + ledger + guarded clients + diagnostics + matched public evaluation)
driven with SCRIPTED providers on the generic medianlib fixture and the real Docker sandbox. NON-LIVE validation: nothing here measures live-model
performance, no prospective case is executed, and no ACCEPT is forced."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from tests.api.helpers import fx  # isort: skip  (registers the fixture path)
from tests.agent_fixture import A  # isort: skip
from tests.api import scripted_successor as ss  # isort: skip
from tests.budget.scripted_http import GEN, ScriptedHTTP  # isort: skip
from tests.compat.test_integrated import QuoteRouter  # isort: skip

from patchproof.audit import verify_chain
from patchproof.budget_next.controller import BudgetController, Limits
from patchproof.config import Settings
from patchproof.llm.client import LLMClient
from patchproof.prepare import Preparer, snapshot_checksum
from patchproof.registry import CaseRecord
from patchproof.sie.client import SIEClient
from patchproof.tools.docker_backend import docker_available, image_present

ROOT = Path(__file__).resolve().parents[2]
DOCKER = pytest.mark.skipif(not docker_available()[0] or not image_present(Settings(_env_file=None).sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")
_spec = importlib.util.spec_from_file_location("rpc2e", ROOT / "scripts/run_prospective_case_v2.py")
v2 = importlib.util.module_from_spec(_spec)
sys.modules["rpc2e"] = v2
_spec.loader.exec_module(v2)
CASE_ID = "syn__medianlib-1"
REPRO = ss.REPRO


def unverified_script():
    """After an unverifiable public-test run the stable agent may finalize the candidate as UNVERIFIED (observed in the live run)."""
    return [*good_script(), A(action="finalize_candidate")]


def good_script():
    return [A(action="create_reproducer", code=REPRO, expected_behavior="median([1,2,3,4]) is 2.5", observed_on_bug="returns 3"), ss.propose(fx.GOOD_EDIT)]


def build(tmp_path, monkeypatch, *, script, no_constraints=False, extra_files=None, pre_diag=False):
    root = tmp_path / "run"
    ws, trusted = tmp_path / "ws", tmp_path / "trusted"
    snap = ws / CASE_ID / "snapshot"
    for rel, text in {**fx.REPO_FILES, **(extra_files or {})}.items():
        p = snap / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    for k, v in {"PATCHPROOF_RUNS_DIR": root / "runs", "PATCHPROOF_INDEX_DIR": root / "index", "PATCHPROOF_CACHE_PATH": root / "cache/c.sqlite", "PATCHPROOF_WORKSPACE_DIR": ws, "PATCHPROOF_TRUSTED_DIR": trusted, "PATCHPROOF_AUDIT_DIR": root / "audit"}.items():
        monkeypatch.setenv(k, str(v))
    settings = Settings(_env_file=None)
    prep = Preparer(trusted, ws)
    prep.reset_candidate(CASE_ID)
    case = CaseRecord(instance_id=CASE_ID, repo="syn/medianlib", base_commit="a" * 40, version="1", problem_statement=fx.DEFECT, datasets=["verified"])
    router = QuoteRouter(script, no_constraints=no_constraints)
    http = ScriptedHTTP(chat_handler=router.chat)
    root.mkdir(parents=True, exist_ok=True)
    if pre_diag:
        (root / "diagnostics").mkdir()
        (root / "diagnostics/verifier_diagnostics.json").write_text("{}")
    ctl = BudgetController(Limits(), job_dir=root)
    llm, sie = v2.base.build_clients(
        settings, ctl,
        llm_factory=lambda _s: LLMClient(api_key="k", base_url="http://scripted.invalid", model=GEN, session=http, sleep=lambda s: None),
        sie_factory=lambda _s: SIEClient(api_key="k", base_url="http://scripted.invalid", session=http, sleep=lambda s: None, backoff_base_s=0.0),
    )  # fmt: skip
    parts = v2.PartsV2(settings, case, prep, {"snapshot_sha256": snapshot_checksum(snap)[0]}, root, "run1", llm, sie, reference_targets={CASE_ID: "tests/test_stats.py"})
    return root, parts, ctl, router, http


def execute(root, parts, ctl):
    return v2.execute_case_v2(CASE_ID, "run1", root, parts, ctl, classification="SCRIPTED_NON_LIVE_VALIDATION", verify=lambda _c: v2.base.verify_frozen(None))


@pytest.fixture(autouse=True)
def _label(monkeypatch):
    monkeypatch.setenv("PP_RUN_LABEL", "SCRIPTED_NON_LIVE")


def ledger_rows(root):
    return [json.loads(x) for x in (root / "ledger.jsonl").read_text().splitlines()]


def art(root, name):
    return json.loads((root / "diagnostics" / name).read_text())


@DOCKER
def test_s1_success_with_frozen_suite_end_to_end(tmp_path, monkeypatch):
    root, parts, ctl, router, http = build(tmp_path, monkeypatch, script=good_script())
    s = execute(root, parts, ctl)
    st = s["stages"]
    assert s["status"] == "FINALIZED" and s["label"] == "SCRIPTED_NON_LIVE" and s["grading"] == "NOT_RUN"
    assert [k for k in st] == ["protocol_verified", "evidence_retrieved", "constraints_extracted", "suite_frozen", "candidate_generated", "public_tests_run", "ecv_evaluated", "artifacts_finalized"]
    # profile frozen before repair; verifier suite frozen before the candidate
    assert st["evidence_retrieved"]["runner"] == "pytest" and (root / "diagnostics/runner_profile.json").exists()
    assert st["suite_frozen"]["outcome"] == "FROZEN" and st["suite_frozen"]["diagnostics_sha256"] == art_sha(root, "verifier_diagnostics.json")
    rows = ledger_rows(root)
    assert [r["stage"] for r in rows].index("suite_frozen") < [r["stage"] for r in rows].index("candidate_generated")
    # candidate identity across generation, matched public evaluation and ECV; ECV did not modify it
    h = st["candidate_generated"]["candidate_sha256"]
    assert len(h) == 64 and st["public_tests_run"]["candidate_sha256"] == st["ecv_evaluated"]["candidate_sha256"] == h and st["ecv_evaluated"]["candidate_modified"] is False
    # matched evaluation: plan written first, fixed targets, identical configuration for baseline and candidate
    plan, res = art(root, "matched_public_evaluation_plan.json"), art(root, "matched_public_evaluation_result.json")
    assert plan["fixed_targets"] == ["tests/test_stats.py"] and plan["candidate_sha256"] == h and res["plan_sha256"] == art_sha(root, "matched_public_evaluation_plan.json") and res["identical_configuration"] is True
    assert (root / "diagnostics/matched_public_evaluation_plan.json").stat().st_mtime_ns <= (root / "diagnostics/matched_public_evaluation_result.json").stat().st_mtime_ns
    assert res["baseline"]["targets_seen"] is None and res["candidate"]["passed_known"] is True  # pytest -q cannot name files: unknown, not empty
    # ECV decision is whatever the controller decided (never forced) and no verifier generation happened after the freeze
    assert st["ecv_evaluated"]["decision"] in ("ACCEPT", "REJECT", "ABSTAIN") and st["ecv_evaluated"]["verifier_generations_after_freeze"] == 0
    assert parts.ecv.requests == router.calls["verifier"] == st["suite_frozen"]["verifier_generations"]
    assert s["interpretation"]["verified_repair"] == "NOT_ESTABLISHED" and s["interpretation"]["correctness"] == "UNKNOWN_GRADING_NOT_RUN" and s["interpretation"]["runner_completed"] is True
    # the repair agent never saw verifier specifications or the frozen suite
    repair_bodies = [json.dumps(b) for b in http.bodies if b and "messages" in b and "counterexample specifications" not in json.dumps(b) and "VERIFIER-side analyst" not in json.dumps(b)]
    assert repair_bodies and all(not any(tok in b for tok in ("t_even", "ecv-spec", "spec_version", "grounding", st["suite_frozen"]["suite_sha256"])) for b in repair_bodies)
    # audit and ledger integrity; budget accounting through the guarded transport only
    assert verify_chain(root / "audit/run1.jsonl")
    assert all(b["prev"] == a["row_sha256"] for a, b in zip(rows, rows[1:], strict=False))
    snap = ctl.snapshot()
    assert snap["http_attempts"] == len(http.calls) and snap["blocked_requests"] == 0 and snap["role_generation"].get("verifier") == st["suite_frozen"]["verifier_generations"]
    d = art(root, "verifier_diagnostics.json")
    assert d["freeze"]["status"] == "FROZEN" and d["freeze"]["suite_digest"] == st["suite_frozen"]["suite_sha256"] and d["totals"]["usable"] >= 1 and d["totals"]["response_level_failures"] == 0


@DOCKER
def test_s2_verifier_abstention_before_freeze_still_generates_candidate(tmp_path, monkeypatch):
    root, parts, ctl, router, http = build(tmp_path, monkeypatch, script=good_script(), no_constraints=True)
    s = execute(root, parts, ctl)
    st = s["stages"]
    assert s["status"] == "FINALIZED" and st["suite_frozen"]["outcome"] == "ABSTAIN" and st["suite_frozen"]["reason"] == "NO_CONSTRAINTS" and "suite_sha256" not in st["suite_frozen"]
    assert st["candidate_generated"]["status"] == "OK" and st["ecv_evaluated"]["decision"] == "NOT_RUN" and st["ecv_evaluated"]["candidate_modified"] is False
    d = art(root, "verifier_diagnostics.json")
    assert d["freeze"] == {"status": "ABSTAIN", "reason": "NO_CONSTRAINTS", "suite_digest": None} and d["coverage"] == "UNAVAILABLE" and d["totals"]["generation_responses"] == 0
    assert router.calls["verifier"] == 0 and s["interpretation"]["ecv_decision"] == "NOT_RUN" and s["interpretation"]["suite_outcome"] == "ABSTAIN"  # abstention is not infrastructure failure
    assert st["public_tests_run"]["matched_public_verified"] in (True, False) and s["interpretation"]["verified_repair"] == "NOT_ESTABLISHED"


@DOCKER
def test_s3_public_test_infrastructure_failure_is_not_reported_as_verified(tmp_path, monkeypatch):
    root, parts, ctl, router, http = build(tmp_path, monkeypatch, script=unverified_script(), extra_files={"tests/conftest.py": "raise RuntimeError('collection infrastructure broken')\n"})
    s = execute(root, parts, ctl)
    st = s["stages"]
    res = art(root, "matched_public_evaluation_result.json")
    assert st["public_tests_run"]["matched_public_verified"] is False and res["baseline_classification"] == "infrastructure_failure" and res["candidate_classification"] == "infrastructure_failure"
    assert res["baseline"]["outcome"] == "environment_error" and res["candidate"]["passed_known"] is False  # unknown count, not zero
    assert s["interpretation"]["matched_public_verified"] is False and s["interpretation"]["verified_repair"] == "NOT_ESTABLISHED"
    prof = art(root, "runner_profile.json")
    assert prof["profile"]["kind"] == "pytest" and prof["profile"]["infra_sha256"] == {}  # no native marker: fail closed to pytest, no fallback
    td = art(root, "test_execution_diagnostics.json")
    assert td["executions"] and all(e["classification"] in ("infrastructure_failure", "pass", "test_failure", "unverifiable") for e in td["executions"])


@DOCKER
def test_s4_diagnostic_persistence_failure_is_a_recorded_failed_stage(tmp_path, monkeypatch):
    root, parts, ctl, router, http = build(tmp_path, monkeypatch, script=good_script(), pre_diag=True)
    s = execute(root, parts, ctl)
    assert s["status"] == "FAILED_suite_frozen" and s["stages"]["suite_frozen"]["status"] == "FAILED" and s["stages"]["suite_frozen"]["reason"] == "DiagnosticError"
    assert "candidate_generated" not in s["stages"] and s["interpretation"]["candidate_generated"] is False and s["interpretation"]["runner_completed"] is False
    assert (root / "diagnostics/verifier_diagnostics.json").read_text() == "{}"  # the pre-existing artifact was never overwritten
    assert (root / "run_summary.json").exists() and ctl.snapshot()["blocked_requests"] == 0


def art_sha(root, name):
    import hashlib

    return hashlib.sha256((root / "diagnostics" / name).read_bytes()).hexdigest()


def test_active_manifest_chain_verifies_when_frozen():
    out = v2.verify_frozen_v2()
    assert out["exec_chain"] != "NOT_FROZEN" and out["active_manifest"]["version"].startswith("prospective-exec-0.9.")


@DOCKER
def test_s5_matched_target_set_is_fixed_and_independent_of_agent_exploration(tmp_path, monkeypatch):
    script = [A(action="create_reproducer", code=REPRO, expected_behavior="x", observed_on_bug="y"), A(action="propose_patch", edits=[fx.GOOD_EDIT], rationale="x", public_test_targets=["tests/test_extra.py"])]
    root, parts, ctl, router, http = build(tmp_path, monkeypatch, script=script, extra_files={"tests/test_extra.py": "def test_extra():\n    assert True\n"})
    s = execute(root, parts, ctl)
    plan, res = art(root, "matched_public_evaluation_plan.json"), art(root, "matched_public_evaluation_result.json")
    assert plan["agent_exploratory_targets"] == ["tests/test_extra.py"] and plan["fixed_targets"] == ["tests/test_stats.py"]  # exploration and the matched set are distinct, recorded facts
    assert res["identical_configuration"] is True and res["baseline"]["executed"] == res["candidate"]["executed"] and s["stages"]["public_tests_run"]["matched_public_verified"] is True
    ecv_diag = art(root, "ecv_public_test_diagnostics.json") if (root / "diagnostics/ecv_public_test_diagnostics.json").exists() else {"executions": []}
    assert all(e["targets"] == ["tests/test_stats.py"] and e["profile_sha256"] == plan["profile_sha256"] for e in ecv_diag["executions"])  # ECV mutation checks use the same fixed set and profile
