"""repair-next-0.4: policy, feedback and one real-agent end-to-end scenario (scripted models, real Docker)."""

import importlib.util
from pathlib import Path

import pytest

from patchproof.config import Settings
from patchproof.repair_next import feedback, policy, protocol4
from patchproof.tools.docker_backend import docker_available, image_present

DOCKER = pytest.mark.skipif(not docker_available()[0] or not image_present(Settings(_env_file=None).sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")


def test_policy_allows_only_grounded_rejections_and_respects_budget():
    for c in policy.ALLOWED:
        assert policy.revision_trigger("REJECT", [c], 1, 3)[0]
        assert not policy.revision_trigger("REJECT", [c], 3, 3)[0]
    for c in policy.PROHIBITED:
        assert not policy.revision_trigger("REJECT", [c], 1, 3)[0]
    assert not policy.revision_trigger("ABSTAIN", ["BUG_NOT_FIXED"], 1, 3)[0]
    assert not policy.revision_trigger("ACCEPT", [], 1, 3)[0]
    assert not policy.revision_trigger("REJECT", ["BUG_NOT_FIXED", "INTEGRITY_FAILURE"], 1, 3)[0]


def test_feedback_redacts_planted_secrets_and_hides_suite():
    class C:
        expected_behavior = "mean of middle elements sk-test-0000000000000000 api_key=abc12345678 /Users/x/s"

    fb = feedback.build({"decision": "REJECT", "reason_codes": ["BUG_NOT_FIXED"], "frozen_tests": {"t": {"result": "fail"}}}, {"tests": [{"test_id": "t", "constraint_id": "c", "inputs": [[1, 2]], "trusted_expected_value": 1.5, "spec": "SECRET_SPEC"}]}, {"c": C}, {"attempts_remaining": 1})
    r = feedback.render(fb)
    assert "sk-test" not in r and "/Users" not in r and "abc12345678" not in r and "SECRET_SPEC" not in r and "spec_digest" not in r
    assert set(fb) == set(feedback.FIELDS)


def test_protocol_manifest():
    assert protocol4.build() == protocol4.build()
    if protocol4.PATH.exists():
        assert protocol4.verify()["ok"]


@DOCKER
def test_end_to_end_revise_to_accept(tmp_path):
    spec = importlib.util.spec_from_file_location("demo83", Path(__file__).parents[2] / "scripts/run_repair_next_demo.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.OUT = tmp_path / "out"
    fx = m.fx
    r = m.scenario("S1", "t", [m.af.create_repro(m.REPRO), m.af.propose(m.DEFECT_A, m.T), m.af.propose(m.CORRECT, m.T)], [fx.reply(fx.build_env()["even"], fx.build_env()["odd"])], {}, tmp_path)
    assert (r["verification_decision_initial"], r["verification_decision_final"]) == ("REJECT", "ACCEPT")
    assert r["candidate_count"] == 2 and r["feedback_count"] == 1 and r["ecv_generation_calls_after_freeze"] == 0
    assert r["independent_correctness_final_workspace"] and r["original_snapshot_unchanged"] and r["suite_digest_consistent"]
    assert not r["agent_prompt_leak_check"]["suite_specs_visible"] and r["agent_prompt_leak_check"]["feedback_prompts"] >= 1
    assert r["lineage"][1]["parent_candidate_sha256"] == r["lineage"][0]["candidate_sha256"] != r["lineage"][1]["candidate_sha256"]
