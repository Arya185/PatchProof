"""Phase 4 prerequisite: explicit policy selection reaches the v1.1 pipeline; fail-closed policy resolution;
required-precondition safety. Synthetic fixtures + real sandbox; scripted mock verifier."""

import json
import stat

import pytest

from patchproof import cli
from patchproof.errors import PatchProofError
from patchproof.verification.controller import ECVController, resolve_frozen_policy
from patchproof.verification.decision import POLICY_V10, POLICY_V11, DecisionConfig
from patchproof.verification.freeze import SuiteIntegrityError
from patchproof.verification.models import DecisionState
from patchproof.verification.synthetic_v11 import (
    WIDGET_FILES,
    WIDGET_ISSUE,
    widget_constraints,
    widget_patch,
    widget_specs,
)
from tests.ecv_fixture import make_env

V11 = DecisionConfig(policy_version=POLICY_V11)
TARGETS = ("numlib/tests/test_shapes.py",)


def wenv(tmp_path, cfg=V11, **kw):
    return make_env(
        tmp_path,
        issue=WIDGET_ISSUE,
        extraction=kw.pop("extraction", widget_constraints),
        specs=kw.pop("specs", widget_specs),
        files=WIDGET_FILES,
        cfg=cfg,
    )


# ------------------------------------------------------------------ CLI selection
def parse(*a):
    return cli.build_parser().parse_args(["ecv", "prepare", "--case", "c", "--suite-id", "s", *a])


def test_cli_accepts_only_supported_policy_versions_and_defaults_to_legacy():
    assert (
        parse().policy == POLICY_V10
        and parse("--policy", "ecv-v1.1").policy == POLICY_V11
        and parse("--policy", "ecv-v1.0").policy == POLICY_V10
    )
    with pytest.raises(SystemExit):
        parse("--policy", "ecv-v9.9")
    with pytest.raises(SystemExit):
        parse("--policy", "v1.1")
    with pytest.raises(
        SystemExit
    ):  # verification has NO policy flag: it always uses the recorded policy
        cli.build_parser().parse_args(
            [
                "ecv",
                "verify",
                "--case",
                "c",
                "--suite-id",
                "s",
                "--verification-id",
                "v",
                "--run-id",
                "r",
                "--policy",
                "ecv-v1.1",
            ]
        )


def test_cli_policy_reaches_the_controller_configuration(monkeypatch, tmp_path):
    """`ecv prepare --policy ecv-v1.1` -> _ecv_controller -> ECVController(decision_cfg.policy_version)."""
    captured = {}

    class Recorder:
        def __init__(self, **kw):
            captured.update(kw)
            self.cfg = kw["decision_cfg"]
            self.budget = type("B", (), {"snapshot": lambda s: {}})()

        def prepare(self, suite_id):
            from patchproof.verification.controller import PrepareFailure
            from patchproof.verification.models import Reason

            raise PrepareFailure(Reason.NO_VALID_COUNTEREXAMPLE, "stub")

    import patchproof.tools.docker_backend as dbk
    import patchproof.verification.controller as vc

    monkeypatch.setattr(vc, "ECVController", Recorder)
    monkeypatch.setattr(dbk, "docker_available", lambda: (True, "stub"))
    monkeypatch.setattr(dbk, "image_present", lambda image: True)
    monkeypatch.setattr(dbk, "DockerBackend", lambda *a, **k: object())
    monkeypatch.setattr(
        cli,
        "_case_and_prep",
        lambda settings, case_id: (
            type("C", (), {"instance_id": case_id})(),
            None,
            {"snapshot_sha256": "x"},
        ),
    )
    monkeypatch.setattr(
        cli, "_retriever", lambda *a, **k: type("R", (), {"load": lambda s: None})()
    )
    monkeypatch.setattr("patchproof.llm.client.llm_from_settings", lambda settings: object())
    monkeypatch.setattr(cli, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setenv("PATCHPROOF_AUDIT_DIR", str(tmp_path / "audit"))
    rc = cli.main(
        [
            "ecv",
            "prepare",
            "--case",
            "x__x-1",
            "--suite-id",
            "s1",
            "--mode",
            "lexical",
            "--policy",
            "ecv-v1.1",
        ]
    )
    assert (
        rc == 20 and captured["decision_cfg"].policy_version == POLICY_V11
    )  # prepare() runs under the SELECTED policy
    captured.clear()
    cli.main(["ecv", "prepare", "--case", "x__x-1", "--suite-id", "s2", "--mode", "lexical"])
    assert captured["decision_cfg"].policy_version == POLICY_V10  # backward compatible default


def test_unsupported_policy_is_rejected_by_the_controller(tmp_path):
    with pytest.raises(PatchProofError, match="unsupported ECV policy"):
        ECVController(
            case=None,
            prep=None,
            backend=None,
            audit=None,
            paths=None,
            evaluator_dir=None,
            budget=None,
            decision_cfg=DecisionConfig(policy_version="ecv-v9.9"),
        )


def test_frozen_policy_resolution_fails_closed():
    assert (
        resolve_frozen_policy({"config": {"decision": {}}}) == POLICY_V10
    )  # legacy manifests carry no policy_version
    assert (
        resolve_frozen_policy(
            {"config": {"decision": {"policy_version": POLICY_V11}}, "policy": {"x": 1}}
        )
        == POLICY_V11
    )
    for bad in (
        {"config": {"decision": {"policy_version": "ecv-v9.9"}}},
        {
            "config": {"decision": {"policy_version": POLICY_V11}}
        },  # v1.1 without its frozen policy block
        {"config": {"decision": {"policy_version": POLICY_V10}}, "policy": {"x": 1}},
    ):  # v1.0 carrying a v1.1 block
        with pytest.raises(SuiteIntegrityError):
            resolve_frozen_policy(bad)


# ------------------------------------------------------------------ real v1.1 pipeline (sandbox)
@pytest.mark.docker
@pytest.mark.integration
def test_v11_preparation_uses_validators_and_records_the_policy(tmp_path):
    env = wenv(tmp_path)
    m = env.prepare("w1")
    assert (
        m["config"]["decision"]["policy_version"] == POLICY_V11
        and m["policy"]["decision_policy_version"] == POLICY_V11
    )
    assert (
        m["policy"]["semantic_validator_version"] == "semantic-1.1.1"
        and m["policy"]["semantic_results"]
    )  # validators actually ran
    acts = {
        (e.action, json.dumps(e.details, sort_keys=True))
        for e in env.audit.read()
        if e.component == "ecv"
    }
    assert any(a == "semantic_validation" for a, _ in acts) and any(
        a == "suite_freeze" and POLICY_V11 in d for a, d in acts
    )
    rep = env.verify(
        None, suite_id="w1", patch=widget_patch(env.snapshot), targets=TARGETS, vid="v1"
    )
    assert (
        rep.policy_version == POLICY_V11
        and rep.as_dict()["policy_version"] == POLICY_V11
        and rep.decision.state == DecisionState.ACCEPT
    )
    assert any(
        e.action == "policy_resolved" and POLICY_V11 in json.dumps(e.details)
        for e in env.audit.read()
    )


@pytest.mark.docker
@pytest.mark.integration
def test_legacy_v10_suite_keeps_v10_semantics_even_if_the_controller_default_changes(tmp_path):
    from dataclasses import replace

    env = wenv(tmp_path, cfg=DecisionConfig(policy_version=POLICY_V10))
    m = env.prepare("w1")
    assert "policy" not in m and m["config"]["decision"]["policy_version"] == POLICY_V10
    env.ctl.cfg = replace(
        env.ctl.cfg, policy_version=POLICY_V11
    )  # an unrelated, newer default must not reinterpret the frozen suite
    rep = env.verify(
        None, suite_id="w1", patch=widget_patch(env.snapshot), targets=TARGETS, vid="v1"
    )
    assert rep.policy_version == POLICY_V10 and [r.value for r in rep.decision.reasons] == [
        "ADEQUACY_UNAVAILABLE"
    ]


@pytest.mark.docker
@pytest.mark.integration
def test_frozen_manifest_cannot_be_reinterpreted_under_another_policy(tmp_path):
    env = wenv(tmp_path)
    env.prepare("w1")
    d = env.paths.suite_dir("w1")
    d.chmod(0o755)
    f = d / "freeze_manifest.json"
    f.chmod(stat.S_IRUSR | stat.S_IWUSR)
    mm = json.loads(f.read_text())
    mm["config"]["decision"]["policy_version"] = POLICY_V10  # try to flip the frozen policy
    f.write_text(json.dumps(mm))
    rep = env.verify(
        None, suite_id="w1", patch=widget_patch(env.snapshot), targets=TARGETS, vid="v1"
    )
    assert rep.decision.state == DecisionState.ABSTAIN and [
        r.value for r in rep.decision.reasons
    ] == ["SUITE_INTEGRITY_FAILURE"]


@pytest.mark.docker
@pytest.mark.integration
def test_required_unchecked_precondition_cannot_authorise_accept(tmp_path):
    def with_pre(messages):
        d = json.loads(widget_constraints(messages))
        d["constraints"][1]["preconditions"] = [
            "size is a non-negative integer"
        ]  # a declared, REQUIRED precondition
        return json.dumps(d)

    env = wenv(tmp_path, extraction=with_pre)  # t2 carries no structured precondition_checks
    m = env.prepare("w1")
    q = {x["test_id"]: x for x in m["policy"]["quarantine"]}
    assert (
        q["t2_size"]["status"] == "UNCERTAIN"
        and "PRECONDITIONS_UNCHECKED_REQUIRED" in q["t2_size"]["reason_codes"]
    )
    rep = env.verify(
        None, suite_id="w1", patch=widget_patch(env.snapshot), targets=TARGETS, vid="v1"
    )
    assert rep.decision.state == DecisionState.ABSTAIN and [
        r.value for r in rep.decision.reasons
    ] == ["REQUIRED_CONSTRAINT_UNVERIFIED"]  # never ACCEPT

    def with_checks(
        messages,
    ):  # the same precondition, expressed with a trusted structured check, is verifiable
        body = json.loads(widget_specs(messages))
        for t in body["tests"]:
            t.setdefault(
                "precondition_checks", [{"kind": "arg_int_range", "arg": 0, "lo": 0, "hi": 100}]
            )
        return json.dumps(body)

    env2 = wenv(tmp_path / "b", extraction=with_pre, specs=with_checks)
    env2.prepare("w1")
    assert (
        env2.verify(
            None, suite_id="w1", patch=widget_patch(env2.snapshot), targets=TARGETS, vid="v1"
        ).decision.state
        == DecisionState.ACCEPT
    )


# ------------------------------------------------------------------ preservation
def test_original_phase3_and_phase31_artifacts_remain_unchanged_and_parent_protocol_intact():
    from patchproof.config import PROJECT_ROOT
    from patchproof.verification import protocol

    if not (PROJECT_ROOT / "results/phase3_1/original_artifacts_manifest.json").exists():
        pytest.skip("BLOCKED: original-artifact snapshot not present")
    assert protocol.verify_originals(PROJECT_ROOT)["ok"]
    r = protocol.verify(PROJECT_ROOT, PROJECT_ROOT / "results/phase3_1", manifest_only=True)
    assert (
        r["ok"]
        and r["manifest_sha256"]
        == "b8b03a5a641818474cfb950a3e95fd7477ea8bd1b860c2e7fd0b51389ed6ee41"
    )
