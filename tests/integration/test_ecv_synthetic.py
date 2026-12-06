"""Synthetic ECV end-to-end tests: REAL Docker sandbox, freezing, mutation and decisions; SCRIPTED (mock)
verifier models. These prove the engine's behaviour, not model quality, and never count as live SIE success."""

import json
import os
import stat
from pathlib import Path

import pytest

from patchproof.mutation.generator import MutantPlan
from patchproof.mutation.models import MutantStatus
from patchproof.mutation.operators import Site
from patchproof.verification.budget import Phase3Budget
from patchproof.verification.controller import PrepareFailure
from patchproof.verification.decision import DecisionConfig
from patchproof.verification.freeze import SuiteIntegrityError, verify_integrity
from patchproof.verification.models import DecisionState, Reason
from tests.ecv_fixture import (
    CORRECT,
    CORRECT_WITH_GUARD,
    DEFECTIVE,
    NO_MUTATION_SITES,
    REGRESSING,
    default_constraints,
    default_specs,
    make_env,
)

pytestmark = [pytest.mark.docker, pytest.mark.integration]


def reasons(rep):
    return [r.value for r in rep.decision.reasons]


def test_correct_candidate_is_accepted_with_ecv_only_mutant_kill(tmp_path):
    env = make_env(tmp_path)
    m = env.prepare()
    assert {t["kind"] for t in m["tests"]} == {"bug_reproducing", "regression_preservation"}
    rep = env.verify(CORRECT)
    assert rep.decision.state == DecisionState.ACCEPT and reasons(rep) == ["ALL_CHECKS_PASSED"]
    mu = rep.mutation
    assert mu["eligible"] == 5 and mu["killed"] == 5 and mu["mutation_score"] == 1.0
    assert (
        mu["killed_by_ecv_only"] >= 1
    )  # the guard-removal mutant is killed only by a frozen ECV test
    assert rep.integrity["ok"] and rep.public["candidate_outcome"] == "passed"


def test_defective_candidate_passes_public_tests_but_is_rejected_by_ecv(tmp_path):
    env = make_env(tmp_path)
    env.prepare()
    rep = env.verify(DEFECTIVE)
    assert (
        rep.public["candidate_outcome"] == "passed" and rep.public["new_failures"] == []
    )  # public tests are green
    assert rep.decision.state == DecisionState.REJECT and reasons(rep) == ["BUG_NOT_FIXED"]
    failed = rep.decision.details["failed_tests"]
    assert (
        "t2_dups_distinct" in failed and "t1_issue_example" not in failed
    )  # the issue example alone would have passed
    assert "skipped" in rep.mutation["unavailable_reason"]


def test_regression_candidate_rejected_on_public_tests(tmp_path):
    env = make_env(tmp_path)
    env.prepare()
    rep = env.verify(REGRESSING)
    assert rep.decision.state == DecisionState.REJECT and reasons(rep) == ["PUBLIC_REGRESSION"]
    assert rep.decision.details["new_failures"]


def test_no_eligible_mutants_means_adequacy_unavailable_not_zero_or_perfect(tmp_path):
    env = make_env(tmp_path)
    env.prepare()
    rep = env.verify(NO_MUTATION_SITES)
    assert rep.mutation["eligible"] == 0 and rep.mutation["mutation_score"] is None
    assert rep.decision.state == DecisionState.ABSTAIN and reasons(rep) == ["ADEQUACY_UNAVAILABLE"]
    # with adequacy not required under the protocol, the same candidate is accepted (raw outcomes still reported)
    env2 = make_env(tmp_path / "b", cfg=DecisionConfig(require_adequacy=False))
    env2.prepare()
    assert env2.verify(NO_MUTATION_SITES).decision.state == DecisionState.ACCEPT


def test_surviving_mutant_causes_insufficient_adequacy_abstention_not_rejection(tmp_path):
    env = make_env(tmp_path, cfg=DecisionConfig(min_mutation_score=0.95))
    env.prepare()
    rep = env.verify(CORRECT_WITH_GUARD)
    assert rep.mutation["survived"] >= 1 and rep.mutation["mutation_score"] < 0.95
    assert rep.decision.state == DecisionState.ABSTAIN and reasons(rep) == ["INSUFFICIENT_ADEQUACY"]
    assert any(m["execution_status"] == "SURVIVED" for m in rep.mutation["mutants"])


def test_invalid_mutants_are_excluded_from_the_mutation_denominator(tmp_path):
    from patchproof.mutation.runner import run_mutants

    env = make_env(tmp_path)
    env.prepare()
    rep = env.verify(CORRECT)
    assert rep.decision.state == DecisionState.ACCEPT
    # craft invalid + equivalent plans around the real ones and re-run through the real runner
    site = Site("bool_literal", 1, 0, 1, 1, "x", "bad")
    invalid = MutantPlan(
        "mut_invalid1",
        "c" * 64,
        "numlib/seq.py",
        site,
        None,
        "d" * 64,
        "syntax error after mutation",
        False,
    )
    equiv = MutantPlan(
        "mut_equiv1", "c" * 64, "numlib/seq.py", site, "x = 1\n", "e" * 64, None, True
    )
    from patchproof.prepare import snapshot_checksum  # noqa: F401

    cand = env.tmp / "ws" / "syn__numlib-1" / "candcopy"
    import shutil

    shutil.copytree(env.snapshot, cand, symlinks=True)
    from patchproof.verification.runner import run_suite

    ex = env.ctl._executor(env.snapshot, cand)
    base_run = run_suite(ex, env.paths.suite_dir("suite1"), "candidate", env.budget)
    summ = run_mutants([invalid, equiv], candidate_dir=cand, mutants_root=env.tmp / "mut", make_executor=lambda d: ex,
                       suite_dir=env.paths.suite_dir("suite1"), expected_digest=rep.suite_digest, public_targets=[],
                       public_baseline_failed=set(), candidate_ecv=base_run, budget=env.budget)  # fmt: skip
    assert (
        summ.invalid == 1
        and summ.suspected_equivalent == 1
        and summ.eligible == 0
        and summ.mutation_score is None
    )
    assert {m.execution_status for m in summ.mutants} == {
        MutantStatus.INVALID,
        MutantStatus.SUSPECTED_EQUIVALENT,
    }


def test_conflicting_constraint_forces_abstention_for_an_otherwise_good_candidate(tmp_path):
    def with_conflict(messages):
        base = json.loads(default_constraints(messages))
        base["constraints"].append({
            "behavioral_statement": "unique_sorted must keep duplicates", "expected_behavior": "duplicates retained",
            "evidence_ids": base["constraints"][0]["evidence_ids"], "confidence_category": "explicit_documented",
            "conflict_status": "conflicting", "executable_status": "executable"})  # fmt: skip
        return json.dumps(base)

    env = make_env(tmp_path, extraction=with_conflict)
    m = env.prepare()
    assert any(
        c["conflict_status"] == "conflicting"
        and c["confidence_category"] == "conflicting_unsupported"
        for c in m["constraints"]
    )
    rep = env.verify(CORRECT)
    assert rep.decision.state == DecisionState.ABSTAIN and reasons(rep) == ["EVIDENCE_CONFLICT"]


def test_unsupported_inferred_constraint_cannot_independently_reject(tmp_path):
    def only_inferred_catches(messages):
        specs = json.loads(default_specs(messages))
        keep = []
        for t in specs["tests"]:
            if t["test_id"] == "t7_type_list":
                t["expected_relation"] = {"kind": "equals", "expected": [1, 2], "post": "identity"}
                t["bounded_inputs"] = [
                    [2, 1, 1]
                ]  # bug-reproducing on base ([1,1,2] != [1,2]); tied to an INFERRED constraint
            if t["test_id"] in ("t4_empty", "t5_sorted", "t7_type_list", "t1_issue_example"):
                keep.append(t)
        specs["tests"] = keep
        return json.dumps(specs)

    env = make_env(tmp_path, specs=only_inferred_catches)
    m = env.prepare()
    adv = [t for t in m["tests"] if t["strength"] == "advisory"]
    assert adv and adv[0]["kind"] == "bug_reproducing"
    rep = env.verify(DEFECTIVE)  # fails ONLY the advisory test
    assert rep.decision.state == DecisionState.ABSTAIN and reasons(rep) == [
        "ADVISORY_INVARIANT_FAILED"
    ]


def test_modified_frozen_suite_is_detected_and_fails_closed(tmp_path):
    env = make_env(tmp_path)
    m = env.prepare()
    sdir = env.paths.suite_dir("suite1")
    assert not os.access(sdir / "specs.json", os.W_OK)  # immutable by policy (read-only)
    sdir.chmod(0o755)
    (sdir / "specs.json").chmod(stat.S_IRUSR | stat.S_IWUSR)
    specs = json.loads((sdir / "specs.json").read_text())
    specs["specs"][0]["expected_relation"]["expected"] = [
        9,
        9,
        9,
    ]  # weaken/alter a frozen test after the fact
    (sdir / "specs.json").write_text(json.dumps(specs))
    with pytest.raises(SuiteIntegrityError):
        verify_integrity(sdir, expected_digest=m["suite_digest"])
    rep = env.verify(CORRECT)
    assert rep.decision.state == DecisionState.ABSTAIN and reasons(rep) == [
        "SUITE_INTEGRITY_FAILURE"
    ]
    assert rep.integrity["ok"] is False and any(
        e.reason_code == "SUITE_INTEGRITY_FAILURE" for e in env.audit.read()
    )


def test_frozen_suites_are_never_regenerated_or_overwritten(tmp_path):
    env = make_env(tmp_path)
    m = env.prepare()
    with pytest.raises(
        PrepareFailure
    ):  # per-case retrieval budget (1 pass) is spent: no silent regeneration
        env.prepare()
    from patchproof.verification.freeze import freeze_suite

    with pytest.raises(SuiteIntegrityError, match="never overwritten"):
        freeze_suite(suite_dir=env.paths.suite_dir("suite1"), suite_id="suite1", case_id="c", repository="r", base_commit="a" * 40,
                     snapshot_sha256="s", pool=[], constraints=[], tests=[], models={}, prompt_versions={}, config={}, diagnostics={})  # fmt: skip
    assert verify_integrity(env.paths.suite_dir("suite1"))["suite_digest"] == m["suite_digest"]


def test_provider_failure_during_prepare_fails_safe(tmp_path):
    from patchproof.errors import SIEError

    def boom(messages):
        raise SIEError("down", kind="unavailable", status=503, attempts=4)

    env = make_env(tmp_path, extraction=boom)
    with pytest.raises(PrepareFailure) as ei:
        env.prepare()
    assert ei.value.reason == Reason.PROVIDER_FAILURE
    assert not env.paths.suite_dir("suite1").exists()  # nothing was frozen


def test_execution_budget_exhaustion_fails_closed(tmp_path):
    env = make_env(tmp_path, budget=Phase3Budget(max_mutants=6))
    env.prepare()
    env.budget.max_total_exec_s = 1  # resource limit hit during verification
    rep = env.verify(CORRECT)
    assert rep.decision.state == DecisionState.ABSTAIN and reasons(rep) == ["BUDGET_EXHAUSTED"]


def test_generation_budget_is_enforced_per_role(tmp_path):
    env = make_env(tmp_path, extraction=lambda m: "not json")  # extraction retries once then fails
    with pytest.raises(PrepareFailure):
        env.prepare()
    assert env.ext_llm.calls == 2 <= env.budget.max_extraction_requests  # never exceeds the cap


def test_prohibited_actions_are_blocked_before_execution(tmp_path):
    env = make_env(tmp_path)
    env.prepare()
    tests_patch = "diff --git a/numlib/tests/test_seq.py b/numlib/tests/test_seq.py\n--- a/numlib/tests/test_seq.py\n+++ b/numlib/tests/test_seq.py\n@@ -1 +1 @@\n-x\n+y\n"
    rep = env.verify(None, patch=tests_patch, vid="sec1")
    assert rep.decision.state == DecisionState.REJECT and reasons(rep) == [
        "SECURITY_POLICY_VIOLATION"
    ]
    traversal = "diff --git a/../evil.py b/../evil.py\n--- a/../evil.py\n+++ b/../evil.py\n@@ -0,0 +1 @@\n+x\n"
    rep = env.verify(None, patch=traversal, vid="sec2")
    assert rep.decision.state == DecisionState.REJECT and reasons(rep) == [
        "SECURITY_POLICY_VIOLATION"
    ]
    assert not (Path(env.tmp) / "evil.py").exists()


def test_verification_never_modifies_snapshot_or_original_candidate_and_leaves_no_workspace(
    tmp_path,
):
    from patchproof.prepare import snapshot_checksum

    env = make_env(tmp_path)
    env.prepare()
    before = snapshot_checksum(env.snapshot)[0]
    env.verify(CORRECT)
    assert snapshot_checksum(env.snapshot)[0] == before
    assert not (
        env.tmp / "ws" / "syn__numlib-1" / "ecv-v1"
    ).exists()  # disposable workspaces are cleaned up


def test_audit_trail_covers_every_ecv_stage(tmp_path):
    env = make_env(tmp_path)
    env.prepare()
    env.verify(CORRECT)
    acts = {e.action for e in env.audit.read() if e.component == "ecv"}
    assert {"evidence_selection", "verifier_context_created", "constraint_extraction", "baseline_validation", "suite_freeze",
            "integrity_verified", "candidate_application", "public_tests", "counterexample_execution", "mutation_execution", "decision"} <= acts  # fmt: skip


def test_spec_correction_round_is_bounded_and_candidate_free(tmp_path):
    state = {"n": 0}

    def flaky_specs(messages):
        state["n"] += 1
        body = json.loads(default_specs(messages))
        if state["n"] == 1:
            body["tests"][0]["test_category"] = (
                "not_a_category"  # schema mistake the validator must catch
            )
            return json.dumps(body)
        assert (
            "CORRECTION ROUND" in messages[-1]["content"]
            and "not_a_category" not in messages[-1]["content"].split("CORRECTION ROUND")[0]
        )
        fixed = dict(
            json.loads(default_specs(messages))["tests"][0], test_id="t1_issue_example_fixed"
        )
        return json.dumps({"tests": [fixed]})

    env = make_env(tmp_path, specs=flaky_specs)
    m = env.prepare()
    assert (
        env.ver_llm.calls == 2 <= env.budget.max_verifier_requests
    )  # one correction round, never more
    assert any(t["spec"]["test_id"] == "t1_issue_example_fixed" for t in m["tests"])
    assert m["diagnostics"]["spec_correction_round"]["accepted_after_correction"] == 1
    assert m["prompt_versions"]["specs"] == "ecv-spec-v2"


def test_cli_synthetic_command_runs_all_scenarios_and_returns_deterministic_status(
    tmp_path, capsys
):
    from patchproof.cli import main

    rc = main(["ecv", "synthetic", "--out", str(tmp_path / "out")])
    out = capsys.readouterr().out
    assert rc == 0 and "all scenarios match expectations: True" in out and "SYNTHETIC" in out
    res = json.loads((tmp_path / "out" / "synthetic_results.json").read_text())
    assert len(res["scenarios"]) == 10 and res["all_match"]
    cmp_ = res["comparison_b1_vs_ecv_identical_candidate"]["verification_effect"]
    assert (
        cmp_["valid"]
        and cmp_["b1_candidate_sha256"] == cmp_["ecv_candidate_sha256"]
        and cmp_["ecv_decision"] == "REJECT"
    )
