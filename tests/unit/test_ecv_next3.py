"""ecv-next-controller-0.3: scripted-model fixtures, real Docker backend. No inference."""

import hashlib
import json

import pytest

from patchproof.config import Settings
from patchproof.ecv_next3 import decision3, protocol3
from patchproof.ecv_next3 import fixtures as fx
from patchproof.ecv_next3.controller3 import BudgetExceeded, FrozenError, SuccessorController
from patchproof.tools.docker_backend import DockerBackend, docker_available, image_present

DOCKER = pytest.mark.skipif(not docker_available()[0] or not image_present(Settings(_env_file=None).sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")


def _ctl(tmp_path, replies, src=fx.BUGGY):
    env = fx.build_env()
    be = DockerBackend(Settings(_env_file=None).sandbox_image, workspace_root=tmp_path, forbidden_roots=[], extra_mount_root=tmp_path)
    llm = fx.Scripted(replies)
    c = SuccessorController(constraints=env["constraints"], evidence=env["evidence"], snapshot=fx.make_snapshot(tmp_path / "snap", src), workdir=tmp_path / "w", backend=be, llm=llm, case_id=fx.CASE, base_commit=fx.SHA)
    return c, env, llm, be


def test_decision_policy_order_and_not_run():
    assert decision3.decide(decision3.Inputs(suite_frozen=False))[0] == "NOT_RUN"
    i = decision3.Inputs(suite_frozen=True, public_tests_passed=True, mutation={"status": "NOT_RUN"})
    st, rs, _ = decision3.decide(i)
    assert st == "ABSTAIN" and rs == ["MUTATION_EVIDENCE_MISSING"]
    i.reproducer_failures = ["t"]
    assert decision3.decide(i)[0] == "REJECT"


def test_protocol_manifest_verifies_and_is_deterministic():
    assert protocol3.build() == protocol3.build()
    assert protocol3.verify()["ok"]


@DOCKER
def test_accept_path_and_no_post_freeze_generation(tmp_path):
    env = fx.build_env()
    c, _, llm, be = _ctl(tmp_path, [fx.reply(env["even"], env["odd"])])
    assert c.prepare()["status"] == "FROZEN" and c.requests == 1
    cand, patch = fx.candidate_dir(tmp_path / "cand", fx.FIXED)
    n = len(llm.seen)
    rep = c.verify(cand, patch, hashlib.sha256(patch.encode()).hexdigest(), fx.public_runner_for(be))
    assert rep["decision"] == "ACCEPT" and len(llm.seen) == n
    assert rep["mutation"]["eligible"] >= 2
    with pytest.raises(FrozenError):
        c._chat([])
    fb = c.feedback_for_repair(rep)
    assert "tests" not in json.dumps(fb) and fb["decision"] == "ACCEPT"


@DOCKER
def test_defect_uncovered_by_unrelated_regression_abstains(tmp_path):
    env = fx.build_env()
    c, *_ = _ctl(tmp_path, [fx.reply(env["odd"]), fx.reply(env["odd"])])
    r = c.prepare()
    assert r["status"] == "FROZEN_INCOMPLETE_COVERAGE" and r["coverage"]["defect_uncovered"] == ["con_bug"]
    assert c.requests == 2  # exactly one correction round
    c.frozen = False
    with pytest.raises(BudgetExceeded):
        c._chat([])


@DOCKER
def test_correction_feedback_has_no_candidate_or_raw_provider_text(tmp_path):
    env = fx.build_env()
    bad = fx.reply({**env["even"], "grounding": [env["g"](env["doc"], "con_bug", "median_even", (0, 5))]})
    c, _, llm, _ = _ctl(tmp_path, [bad, fx.reply(env["even"])])
    c.prepare()
    assert len(llm.seen) == 2
    second = json.dumps(llm.seen[1])
    assert "CORRECTION" in second and "def median" not in second


@DOCKER
def test_tampered_manifest_and_hash_mismatch_fail_closed(tmp_path):
    import os

    env = fx.build_env()
    c, _, _, be = _ctl(tmp_path, [fx.reply(env["even"], env["odd"])])
    c.prepare()
    cand, patch = fx.candidate_dir(tmp_path / "cand", fx.FIXED)
    assert c.verify(cand, patch, "0" * 64, fx.public_runner_for(be))["reason_codes"] == ["CANDIDATE_HASH_MISMATCH"]
    p = c.work / "frozen" / "manifest.json"
    os.chmod(p, 0o644)
    p.write_text(p.read_text() + " ")
    assert c.verify(cand, patch, hashlib.sha256(patch.encode()).hexdigest(), fx.public_runner_for(be))["reason_codes"] == ["INTEGRITY_FAILURE"]


def test_fixture_inventory():
    fs = fx.fixtures()
    assert len(fs) == 17 and len({f.fid for f in fs}) == 17
