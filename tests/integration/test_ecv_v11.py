"""Phase 3.1 end-to-end tests: REAL Docker sandbox, freeze, mutation and decisions; SCRIPTED (mock) verifier models.
Synthetic fixtures only (a generic declarative class-attribute patch); no historical data is used or tuned on."""

import json
import shutil
import stat
from dataclasses import replace

import pytest

from patchproof.prepare import snapshot_checksum
from patchproof.verification.decision import POLICY_V10, POLICY_V11, DecisionConfig
from patchproof.verification.models import DecisionState
from patchproof.verification.synthetic_v11 import (
    WIDGET_FILES,
    WIDGET_ISSUE,
    widget_constraints,
    widget_patch,
    widget_specs,
)
from tests.ecv_fixture import make_env

pytestmark = [pytest.mark.docker, pytest.mark.integration]
V11 = DecisionConfig(policy_version=POLICY_V11)
TARGETS = ("numlib/tests/test_shapes.py",)


def wenv(tmp_path, *, specs=widget_specs, extraction=widget_constraints, cfg=V11):
    return make_env(
        tmp_path,
        issue=WIDGET_ISSUE,
        extraction=extraction,
        specs=specs,
        files=WIDGET_FILES,
        cfg=cfg,
    )


def vr(env, suite="w1", vid="v1", patch=None):
    return env.verify(
        None, suite_id=suite, patch=patch or widget_patch(env.snapshot), targets=TARGETS, vid=vid
    )


def reasons(rep):
    return [r.value for r in rep.decision.reasons]


def test_declarative_patch_gets_eligible_mutants_under_v11_and_is_accepted(tmp_path):
    env = wenv(tmp_path)
    m = env.prepare("w1")
    assert (
        m["policy"]["decision_policy_version"] == POLICY_V11
        and m["prompt_versions"]["specs"] == "ecv-spec-v4"
    )
    assert "ORACLE FIELDS" in env.ver_llm.seen[0][0]["content"]
    rep = vr(env)
    mu = rep.mutation
    assert (
        rep.decision.state == DecisionState.ACCEPT
        and mu["eligible"] >= 2
        and mu["operator_set"] in ("v1.0", "v1.1")
    )
    ops = {x["mutation_operator"] for x in mu["mutants"]}
    assert "class_attr_omission" in ops
    ecv_only = next(x for x in mu["mutants"] if x["mutation_operator"] == "class_attr_omission")
    assert (
        ecv_only["execution_status"] == "KILLED" and ecv_only["killed_by"] == "ecv"
    )  # public tests cannot see the missing __slots__
    assert (
        mu["additional_ecv_kills"] >= 1
        and mu["combined_mutation_score"] > mu["public_mutation_score"]
        and mu["mutation_score_delta"] > 0
    )
    assert all(x["original_span"] and x["operator_version"] for x in mu["mutants"])
    invalid = [
        x for x in mu["mutants"] if x["execution_status"] == "INVALID"
    ]  # e.g. an empty-string slot name breaks class creation
    assert mu["eligible"] == mu["killed"] + mu["survived"] and all(
        x["execution_status"] != "KILLED" for x in invalid
    )


def test_same_declarative_patch_under_legacy_v10_has_no_eligible_mutants(tmp_path):
    env = wenv(tmp_path, cfg=DecisionConfig(policy_version=POLICY_V10))
    m = env.prepare("w1")
    assert "policy" not in m  # v1.0 manifests carry no v1.1 policy block
    rep = vr(env)
    assert rep.mutation["eligible"] == 0 and rep.mutation["mutation_score"] is None
    assert rep.decision.state == DecisionState.ABSTAIN and reasons(rep) == [
        "ADEQUACY_UNAVAILABLE"
    ]  # legacy behaviour reproduced


def test_a_v10_suite_is_always_judged_under_v10_even_by_a_v11_configured_controller(tmp_path):
    env = wenv(tmp_path, cfg=DecisionConfig(policy_version=POLICY_V10))
    env.prepare("w1")
    env.ctl.cfg = replace(
        env.ctl.cfg, policy_version=POLICY_V11
    )  # operator upgrades the controller; the frozen suite must not be reinterpreted
    rep = vr(env)
    assert reasons(rep) == ["ADEQUACY_UNAVAILABLE"] and rep.mutation["eligible"] == 0


def test_invalid_oracle_is_excluded_before_freeze_and_required_constraint_stays_uncovered(tmp_path):
    def bad_oracle(messages):
        body = json.loads(widget_specs(messages))
        body["tests"][0]["derived_from_implementation"] = (
            True  # copies observed base behaviour: not an oracle
        )
        return json.dumps(body)

    env = wenv(tmp_path, specs=bad_oracle)
    m = env.prepare("w1")
    assert [t["spec"]["test_id"] for t in m["tests"]] == [
        "t2_size"
    ]  # the invalid spec never entered the executable suite
    q = m["policy"]["quarantine"]
    assert (
        q[0]["test_id"] == "t1_no_dict"
        and q[0]["status"] == "INVALID"
        and "IMPLEMENTATION_DERIVED_ORACLE" in q[0]["reason_codes"]
    )
    c = m["policy"]["quarantine_counts"]
    assert (c["generated"], c["valid_frozen"], c["invalid"], c["quarantined"]) == (2, 1, 1, 1)
    assert (
        len(m["policy"]["uncovered_required_at_freeze"]) == 1
    )  # the denominator keeps the constraint that lost its test
    rep = vr(env)
    assert rep.decision.state == DecisionState.ABSTAIN and reasons(rep) == [
        "REQUIRED_CONSTRAINT_UNVERIFIED"
    ]


def test_uncertain_specs_are_quarantined_and_cannot_reject(tmp_path):
    def uncertain(messages):
        body = json.loads(widget_specs(messages))
        body["tests"][0]["oracle_derivation"] = (
            "instances must have no __dict__ at all"  # snippet absent from evidence => INVALID support
        )
        body["tests"][0]["oracle_kind"] = "STRUCTURAL_PROPERTY"
        body["tests"][0].pop("oracle_derivation")
        return json.dumps(body)

    env = wenv(tmp_path, specs=uncertain)
    m = env.prepare("w1")
    assert any(
        q["status"] == "UNCERTAIN" and "DERIVATION_MISSING" in q["reason_codes"]
        for q in m["policy"]["quarantine"]
    )
    rep = vr(env, patch=widget_patch(env.snapshot, "    # no-op, does not fix anything\n"))
    assert (
        rep.decision.state == DecisionState.ABSTAIN
    )  # the only test that could have caught the defect was quarantined: no REJECT from it


def test_defective_candidate_is_rejected_by_a_valid_definitive_invariant(tmp_path):
    env = wenv(tmp_path)
    env.prepare("w1")
    rep = vr(env, patch=widget_patch(env.snapshot, "    # no-op, does not fix anything\n"))
    assert rep.public["candidate_outcome"] == "passed"
    assert rep.decision.state == DecisionState.REJECT and reasons(rep) == ["BUG_NOT_FIXED"]


def test_material_advisory_failure_causes_abstention(tmp_path):
    def with_advisory(messages):
        d = json.loads(widget_constraints(messages))
        issue_id = d["constraints"][0]["evidence_ids"][0]
        d["constraints"].append({"behavioral_statement": "Widget currently keeps a per-instance __dict__", "expected_behavior": "hasattr(widget, '__dict__')",
                                 "applicable_symbols": ["Widget"], "evidence_ids": [issue_id], "confidence_category": "inferred_from_implementation",
                                 "conflict_status": "none", "executable_status": "executable"})  # fmt: skip
        return json.dumps(d)

    def specs(messages):
        body = json.loads(widget_specs(messages))
        adv = next(
            c
            for c in json.loads(
                messages[-1]["content"][
                    messages[-1]["content"].index("[") : messages[-1]["content"].index(
                        "\n\n## Known"
                    )
                ]
            )
            if c["category"] == "inferred_from_implementation"
        )
        body["tests"].append({**body["tests"][0], "test_id": "t3_adv_has_dict", "constraint_id": adv["constraint_id"], "evidence_ids": adv["evidence_ids"][:1],
                              "expected_relation": {"kind": "has_attribute", "name": "__dict__"}, "oracle_kind": "STRUCTURAL_PROPERTY", "oracle_evidence_ids": adv["evidence_ids"][:1],
                              "oracle_derivation": "have a per-instance __dict__"})  # fmt: skip
        return json.dumps(body)

    env = wenv(tmp_path, extraction=with_advisory, specs=specs)
    m = env.prepare("w1")
    cls = {t["spec"]["test_id"]: (t["evidence_class"], t["material"]) for t in m["tests"]}
    assert (
        cls["t3_adv_has_dict"] == ("advisory", True) and cls["t1_no_dict"][0] == "definitive"
    )  # classified and frozen BEFORE any candidate
    rep = vr(env)  # the correct fix makes the advisory test fail
    assert rep.decision.state == DecisionState.ABSTAIN and reasons(rep) == [
        "MATERIAL_ADVISORY_FAILURE"
    ]
    assert rep.decision.details["material_failed"] == ["t3_adv_has_dict"]


def test_post_freeze_reclassification_is_detected_and_fails_closed(tmp_path):
    env = wenv(tmp_path)
    env.prepare("w1")
    d = env.paths.suite_dir("w1")
    d.chmod(0o755)
    f = d / "freeze_manifest.json"
    f.chmod(stat.S_IRUSR | stat.S_IWUSR)
    mm = json.loads(f.read_text())
    mm["policy"]["evidence_classes"]["t2_size"] = {
        "class": "advisory",
        "material": False,
    }  # relabel a test after the fact
    f.write_text(json.dumps(mm))
    rep = vr(env)
    assert rep.decision.state == DecisionState.ABSTAIN and reasons(rep) == [
        "SUITE_INTEGRITY_FAILURE"
    ]


def test_mutation_never_alters_the_original_candidate_or_base(tmp_path):
    from patchproof.mutation.generator import plan_mutants
    from patchproof.mutation.runner import run_mutants
    from patchproof.verification.runner import run_suite

    env = wenv(tmp_path)
    env.prepare("w1")
    patch = widget_patch(env.snapshot)
    cand = tmp_path / "ws" / "syn__numlib-1" / "cand"
    shutil.copytree(env.snapshot, cand, symlinks=True)
    ex = env.ctl._executor(env.snapshot, cand)
    assert ex.apply_patch(patch).ok
    sd = env.paths.suite_dir("w1")
    ecv = run_suite(ex, sd, "candidate", env.budget)
    c0, b0 = snapshot_checksum(cand)[0], snapshot_checksum(env.snapshot)[0]
    plans = plan_mutants(cand, patch, max_attempts=8, operator_set="v1.1")
    s = run_mutants(plans, candidate_dir=cand, mutants_root=tmp_path / "ws" / "syn__numlib-1" / "mut", make_executor=lambda d: env.ctl._executor(env.snapshot, d), suite_dir=sd,
                    expected_digest=json.loads((sd / "freeze_manifest.json").read_text())["suite_digest"], public_targets=list(TARGETS),
                    public_baseline_failed=set(), candidate_ecv=ecv, budget=env.budget)  # fmt: skip
    assert s.eligible >= 2 and s.attempted >= s.eligible
    assert snapshot_checksum(cand)[0] == c0 and snapshot_checksum(env.snapshot)[0] == b0
    mroot = tmp_path / "ws" / "syn__numlib-1" / "mut"
    assert not mroot.exists() or not any(mroot.iterdir())


def test_private_sentinels_in_the_repository_never_reach_oracle_inputs_or_prompts(tmp_path):
    sentinel = "SENTINEL_PRIVATE_p31"
    files = {
        **WIDGET_FILES,
        "evaluator_private/gold.json": json.dumps({"patch": sentinel}),
        "numlib/evaluator_private/x.py": f"S='{sentinel}'\n",
    }
    env = make_env(
        tmp_path,
        issue=WIDGET_ISSUE,
        extraction=widget_constraints,
        specs=widget_specs,
        files=files,
        cfg=V11,
    )
    m = env.prepare("w1")
    assert sentinel not in json.dumps(m) + json.dumps(env.ext_llm.seen + env.ver_llm.seen)
