"""End-to-end repair on a SYNTHETIC fixture using real Docker sandboxing and a SCRIPTED (mock) LLM.
Proves controller/tool/verification plumbing only. Not evidence of model repair ability."""

import json

import pytest

from patchproof.agent.controller import Limits
from patchproof.prepare import snapshot_checksum
from tests.agent_fixture import (
    BAD_EDIT,
    CASE_ID,
    GOOD_EDIT,
    REPRO,
    A,
    create_repro,
    make_env,
    propose,
)

pytestmark = [pytest.mark.docker, pytest.mark.integration]


def test_happy_path_reproduce_patch_verify_freeze(tmp_path):
    env = make_env(tmp_path, [create_repro(), propose(GOOD_EDIT)])
    before = snapshot_checksum(env.prep.snapshot_dir(CASE_ID))[0]
    m = env.agent.run()
    assert (
        m.final_state == "COMPLETE" and m.termination_reason == "verified" and m.publicly_verified
    )
    assert m.reproduction_status == "reproduced" and m.public_test_status == "verified"
    assert m.baseline_test_outcome == "passed" and m.candidate_test_outcome == "passed"
    assert m.repair_attempts == 1 and m.llm_requests == 2 and m.patch_sha256 and m.patch_size_bytes
    assert m.state_trace == ["INITIALIZE", "RETRIEVE", "INSPECT", "REPRODUCE", "PROPOSE_PATCH", "POLICY_CHECK",
                             "APPLY_PATCH", "RUN_PUBLIC_TESTS", "FREEZE", "COMPLETE"]  # fmt: skip
    patch = (env.store.dir / "candidate.patch").read_text()
    assert (
        "+    return a + b" in patch and "repro" not in patch
    )  # reproducer is not part of the patch
    frozen = env.store.read_json("frozen.json")
    assert frozen["patch_sha256"] == m.patch_sha256 and frozen["publicly_verified"] is True
    assert snapshot_checksum(env.prep.snapshot_dir(CASE_ID))[0] == before  # immutable baseline
    assert env.store.read_json("reproduction.json")["status"] == "reproduced"
    assert not (env.prep.candidate_dir(CASE_ID) / "repro.py").exists()
    assert json.loads((env.store.dir / "metrics.json").read_text())["final_state"] == "COMPLETE"


def test_revision_after_failed_attempt_keeps_reproducer_frozen(tmp_path):
    env = make_env(
        tmp_path,
        [create_repro(), propose(BAD_EDIT), create_repro("assert True\n"), propose(GOOD_EDIT)],
    )
    m = env.agent.run()
    assert m.final_state == "COMPLETE" and m.publicly_verified and m.repair_attempts == 2
    assert (
        m.blocked_actions >= 1
    )  # create_reproducer after freeze is not an allowed action in this state
    assert env.agent.repro_sha == __import__("hashlib").sha256(REPRO.encode()).hexdigest()
    assert (env.store.repro_dir / "repro.py").read_text() == REPRO
    assert "REVISE" in m.state_trace


def test_attempts_exhausted_freezes_unverified(tmp_path):
    env = make_env(
        tmp_path, [create_repro(), propose(BAD_EDIT), propose(BAD_EDIT), propose(BAD_EDIT)]
    )
    m = env.agent.run()
    assert m.final_state == "COMPLETE" and m.termination_reason == "attempts_exhausted_unverified"
    assert m.publicly_verified is False and m.repair_attempts == 3
    assert env.store.read_json("frozen.json")["publicly_verified"] is False


def test_cannot_reproduce_abstains(tmp_path):
    env = make_env(tmp_path, [create_repro("assert 1 == 1\n")] * 3)
    m = env.agent.run()
    assert m.final_state == "ABSTAIN" and "cannot_reproduce" in m.termination_reason
    assert not (env.store.dir / "candidate.patch").exists()


def test_import_error_is_not_counted_as_reproduction(tmp_path):
    env = make_env(tmp_path, [create_repro("import nonexistent_module_zz\nassert False\n")] * 3)
    m = env.agent.run()
    assert m.final_state == "ABSTAIN" and m.reproduction_status == "not_reproduced:import_error"


def test_agent_abstains_when_it_chooses_to(tmp_path):
    env = make_env(tmp_path, [A(action="abstain", reason="unsupported environment")])
    m = env.agent.run()
    assert m.final_state == "ABSTAIN" and "unsupported environment" in m.termination_reason


def test_patch_editing_tests_is_rejected_and_counts_as_attempt(tmp_path):
    weaken = {
        "path": "calc/tests/test_core.py",
        "old_text": "assert neg(2) == -2",
        "new_text": "assert True",
    }
    env = make_env(tmp_path, [create_repro(), propose(weaken), propose(GOOD_EDIT)])
    m = env.agent.run()
    assert (
        m.final_state == "COMPLETE"
        and m.publicly_verified
        and m.blocked_actions >= 1
        and m.repair_attempts == 2
    )
    assert (
        "assert True"
        not in (env.prep.candidate_dir(CASE_ID) / "calc/tests/test_core.py").read_text()
    )


def test_limits_tool_calls_generations_wall_clock(tmp_path):
    spam = [A(action="read_file", path="calc/core.py", start=i + 1, end=i + 1) for i in range(30)]
    m = make_env(tmp_path / "a", spam, limits=Limits(max_tool_calls=3)).agent.run()
    assert (
        m.final_state == "FAILED"
        and m.termination_reason == "limit:tool_call_limit"
        and m.tool_calls == 3
    )
    m = make_env(tmp_path / "b", spam, limits=Limits(max_generations=4), run_id="r2").agent.run()
    assert m.termination_reason == "limit:generation_limit" and m.llm_requests == 4
    m = make_env(tmp_path / "c", spam, limits=Limits(wall_clock_s=0), run_id="r3").agent.run()
    assert m.termination_reason == "limit:wall_clock_exceeded"


def test_stage_budgets_have_explicit_termination_reasons(tmp_path):
    spam = [A(action="read_file", path="calc/core.py", start=i + 1, end=i + 1) for i in range(30)]
    m = make_env(tmp_path / "a", spam, limits=Limits(max_inspect_generations=3)).agent.run()
    assert m.termination_reason == "limit:inspection_budget" and m.llm_requests == 3
    assert m.stage_usage["inspect"]["requests"] == 3
    no_repro = [create_repro("assert 1 == 1\n")] * 6
    m = make_env(
        tmp_path / "b",
        no_repro,
        limits=Limits(max_reproduction_generations=2, repro_tries=9),
        run_id="r2",
    ).agent.run()
    assert m.termination_reason == "limit:reproduction_budget"


def test_last_turn_of_inspection_stage_is_forced_to_reproduce_or_abstain(tmp_path):
    spam = [A(action="read_file", path="calc/core.py", start=i + 1, end=i + 1) for i in range(3)]
    env = make_env(
        tmp_path,
        spam + [create_repro(), propose(GOOD_EDIT)],
        limits=Limits(max_inspect_generations=4, max_attempts=3),
    )
    m = env.agent.run()
    last_inspect_prompt = env.llm.prompts[3][1]["content"]
    allowed = last_inspect_prompt.rsplit("## Allowed actions now", 1)[1]
    assert (
        "LAST inspect turn" in last_inspect_prompt
        and "read_file" not in allowed
        and "create_reproducer" in allowed
    )
    assert (
        m.final_state == "COMPLETE" and m.publicly_verified
    )  # the reserved patch budget was still available


def test_patch_and_verification_budgets_freeze_unverified_candidate(tmp_path):
    env = make_env(tmp_path, [create_repro(), propose(BAD_EDIT), propose(BAD_EDIT), propose(BAD_EDIT)],
                   limits=Limits(max_attempts=9, max_patch_generations=1, max_verify_generations=1))  # fmt: skip
    m = env.agent.run()
    assert (
        m.termination_reason == "limit:verification_budget:unverified"
        and m.candidate_status == "reproducer_failure"
    )
    assert m.stage_usage["patch"]["requests"] == 1 and m.stage_usage["verify"]["requests"] == 1


def test_duplicate_reads_are_answered_from_context_without_tool_calls(tmp_path):
    same = A(action="read_file", path="calc/core.py", start=1, end=20)
    env = make_env(tmp_path, [same, same, same, create_repro(), propose(GOOD_EDIT)])
    m = env.agent.run()
    assert m.tool_calls >= 1 and m.duplicate_actions == 2 and m.publicly_verified
    first_reads = [e for e in env.audit.read() if e.action == "read_file"]
    assert len(first_reads) == 1  # the file was read once; the repeats cost no tool call


def test_invalid_output_limit(tmp_path):
    env = make_env(
        tmp_path, ["not json", "{broken", A(action="rm_rf")], limits=Limits(max_invalid_in_row=3)
    )
    m = env.agent.run()
    assert (
        m.final_state == "FAILED"
        and m.termination_reason == "limit:too_many_invalid_actions"
        and m.invalid_actions >= 2
    )


def test_limit_hit_after_candidate_freezes_unverified(tmp_path):
    env = make_env(tmp_path, [create_repro(), propose(BAD_EDIT)] + [A(action="read_file", path="calc/core.py")] * 5,
                   limits=Limits(max_attempts=5, max_generations=4))  # fmt: skip
    m = env.agent.run()
    assert (
        m.final_state == "COMPLETE"
        and m.termination_reason.startswith("limit:")
        and m.termination_reason.endswith("unverified")
    )
    assert m.publicly_verified is False


def test_agent_never_calls_heldout_evaluation(tmp_path):
    env = make_env(tmp_path, [create_repro(), propose(GOOD_EDIT)])
    env.agent.run()
    events = env.audit.read()
    assert not any("heldout" in e.action or "gold" in e.action for e in events)
    assert not (env.store.dir / "evaluation.json").exists()
    assert (
        json.loads((env.store.dir / "metrics.json").read_text())["independent_evaluation_status"]
        == "not_run"
    )


def test_reproducer_tampering_is_detected(tmp_path):
    def tamper(messages):
        f = env.store.repro_dir / "repro.py"
        f.parent.chmod(0o755)
        f.chmod(0o644)
        f.write_text("assert True\n")
        return propose(GOOD_EDIT)

    env = make_env(tmp_path, [create_repro(), tamper])
    m = env.agent.run()
    assert "reproducer_tampered" in m.termination_reason
    assert m.publicly_verified is False


# ---------------------------------------------------------------- Phase 2.1
def batch(*reqs):
    return A(action="inspect_batch", requests=list(reqs))


def test_inspect_batch_and_symbol_lookup_save_generations(tmp_path):
    b = batch({"action": "read_file", "path": "calc/core.py"}, {"action": "search", "pattern": "def add", "path": "."},
              {"action": "symbol_lookup", "symbol": "add"})  # fmt: skip
    env = make_env(tmp_path, [b, create_repro(), propose(GOOD_EDIT)])
    m = env.agent.run()
    assert m.publicly_verified and m.llm_requests == 3
    assert m.stage_usage["inspect"]["requests"] == 2 and m.stage_usage["patch"]["requests"] == 1
    rendered = env.agent.ledger.render()
    assert "def add" in rendered and 'symbol name="add"' in rendered


def test_candidate_status_classification(tmp_path):
    ok = make_env(tmp_path / "a", [create_repro(), propose(GOOD_EDIT)]).agent.run()
    assert ok.candidate_status == "publicly_verified"
    bad = make_env(
        tmp_path / "b",
        [create_repro(), propose(BAD_EDIT), propose(BAD_EDIT), propose(BAD_EDIT)],
        run_id="b",
    ).agent.run()
    assert bad.candidate_status == "reproducer_failure" and not bad.publicly_verified
    both = {
        "path": "calc/core.py",
        "old_text": "def neg(a):\n    return -a",
        "new_text": "def neg(a):\n    return a",
    }
    regress = [
        create_repro(),
        A(
            action="propose_patch",
            edits=[GOOD_EDIT, both],
            rationale="x",
            public_test_targets=["calc/tests/test_core.py"],
        ),
    ] * 1
    r = make_env(tmp_path / "c", regress + [A(action="finalize_candidate")], run_id="c").agent.run()
    assert (
        r.candidate_status == "public_regression_failure"
        and r.termination_reason == "finalized_by_agent_unverified"
    )
    assert r.publicly_verified is False
    weaken = {
        "path": "calc/tests/test_core.py",
        "old_text": "assert neg(2) == -2",
        "new_text": "assert True",
    }
    none = make_env(
        tmp_path / "d", [create_repro()] + [propose(weaken)] * 3, run_id="d"
    ).agent.run()
    assert none.candidate_status == "no_applicable_patch" and none.final_state == "ABSTAIN"
    ab = make_env(tmp_path / "e", [A(action="abstain", reason="cannot")], run_id="e").agent.run()
    assert ab.candidate_status == "agent_abstention"


def test_bogus_test_target_never_yields_verified(tmp_path):
    env = make_env(
        tmp_path,
        [
            create_repro(),
            propose(GOOD_EDIT, targets=("calc/tests/does_not_exist.py",)),
            A(action="finalize_candidate"),
        ],
    )
    m = env.agent.run()
    assert m.publicly_verified is False and m.candidate_status == "applicable_unverified"
    assert m.public_test_status == "tests_not_clean" and m.candidate_test_outcome == "blocked"


def test_provider_failure_is_infrastructure_failure_with_http_attempt_accounting(tmp_path):
    from patchproof.errors import SIEError

    class Flaky:
        model = "mock-flaky"

        def chat(self, messages, **kw):
            raise SIEError("down", kind="unavailable", status=503, attempts=7)

    env = make_env(tmp_path, [])
    env.agent.llm = Flaky()
    m = env.agent.run()
    assert (
        m.termination_reason == "infrastructure_failure:provider_unavailable"
        and m.candidate_status == "infrastructure_failure"
    )
    assert (
        m.llm_requests == 1 and m.llm_http_attempts == 7
    )  # one logical request, seven HTTP attempts


def test_run_artifacts_record_versioned_configuration_and_label(tmp_path):
    env = make_env(tmp_path, [create_repro(), propose(GOOD_EDIT)])
    m = env.agent.run()
    cfg = env.store.read_json("config.json")
    assert (
        cfg["controller_version"] == "phase2.1" and cfg["limits"]["max_inspect_generations"] == 12
    )
    frozen = env.store.read_json("frozen.json")
    assert (
        "NOT SWE-bench resolved" in frozen["label"] and frozen["controller_version"] == "phase2.1"
    )
    assert env.store.read_json("metrics.json")["controller_version"] == m.controller_version


def test_existing_run_ids_are_never_overwritten(tmp_path):
    env = make_env(tmp_path, [A(action="abstain", reason="x")])
    env.agent.run()
    from patchproof.agent.runs import RunStore

    with pytest.raises(FileExistsError):
        RunStore(env.runs, "r1").create()


def test_credit_budget_is_a_hard_stop(tmp_path):
    spam = [A(action="read_file", path="calc/core.py", start=i + 1, end=i + 1) for i in range(30)]
    # ScriptedLLM reports 1 credit per request
    m = make_env(tmp_path, spam, limits=Limits(max_credits=3.0)).agent.run()
    assert (
        m.termination_reason == "limit:credit_budget"
        and m.llm_requests == 3
        and m.llm_credits_charged == 3.0
    )
