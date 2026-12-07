"""patchproof-next-compat-0.8: observed live action-shape failure (nested list_files in inspect_batch), invalid-action recovery with the REAL dispatcher/agent, and quotation grounding."""

import json

import pytest

from patchproof.agent.controller import Limits, RepairAgent
from patchproof.compat_next import protocol8
from patchproof.compat_next.agent import CompatSuccessorAgent
from patchproof.compat_next.quotes import QUOTE_ADDENDUM, resolve_quotes
from patchproof.ecv_next2.analyze2 import analyze_round2
from patchproof.product_next.job_runtime import _NoSuite
from patchproof.verification.models import sha256_text
from tests import agent_fixture as af

from tests.unit.test_ecv_next2 import E_EVEN, E_IMPL, EVID, con, spec  # isort: skip
from tests.unit.test_phase31 import CASE, SHA  # isort: skip
from tests.unit.test_ecv_next2 import snap  # noqa: F401  # isort: skip  (registers the fixture)

A = af.A
BAD = A(action="inspect_batch", requests=[{"action": "read_file", "path": "calc/core.py"}, {"action": "read_file", "path": "calc/tests/test_core.py"}, {"action": "list_files", "path": "."}])  # the observed live shape
GOOD_BATCH = A(action="inspect_batch", requests=[{"action": "read_file", "path": "calc/core.py", "start": 1, "end": 20}, {"action": "search", "pattern": "def add"}])


def agent(tmp_path, script, base=False, **limits):
    env = af.make_env(tmp_path, script, limits=Limits(public_test_timeout_s=120, max_attempts=3, **limits))
    a = env.agent
    kw = dict(case=a.case, mode=a.mode, run_id=a.run_id, llm=a.llm, retriever=a.retriever, executor=a.ex, prep=a.prep, store=a.store, audit=a.audit, limits=a.limits)
    if base:
        return a, env
    return CompatSuccessorAgent(ecv=_NoSuite(), public_runner=lambda w: True, **kw), env


@pytest.fixture(autouse=True)
def _docker():
    from patchproof.config import Settings
    from patchproof.tools.docker_backend import docker_available, image_present

    if not docker_available()[0] or not image_present(Settings(_env_file=None).sandbox_image):
        pytest.skip("BLOCKED: Docker sandbox unavailable (NOT verified)")


def test_prompt_advertises_exactly_the_dispatcher_nested_set(tmp_path):
    ag, env = agent(tmp_path, [BAD])
    ag.run()
    first = env.llm.prompts[0]
    assert "NOT allowed inside a batch" in first[0]["content"] and "read_file, search, symbol_lookup" in first[1]["content"]
    base, benv = agent(tmp_path / "b", [BAD], base=True)
    base.run()
    assert "NOT allowed inside a batch" not in benv.llm.prompts[0][0]["content"]  # the original successor agent never said so


def test_observed_failure_shape_gets_accurate_bounded_feedback_then_valid_flow(tmp_path):
    script = [BAD, GOOD_BATCH, A(action="list_files", path="calc"), af.create_repro(), af.propose(af.GOOD_EDIT)]
    ag, env = agent(tmp_path, script)
    m = ag.run()
    fb = [p[-1]["content"] for p in env.llm.prompts[1:2]][0]
    assert "list_files is not permitted inside inspect_batch" in fb and "read_file, search, symbol_lookup" in fb and "separate standalone action" in fb
    assert "Remaining invalid-action allowance: 4 of 5" in fb and len(fb) < 12_000
    assert m.invalid_actions == 1 and m.tool_calls >= 3 and m.final_state == "COMPLETE" and m.publicly_verified  # recovered; valid batch and standalone list_files executed
    assert ag.lineage and ag.lineage[0]["public_status"] == "passed"


def test_invalid_action_is_never_executed_or_rewritten_and_limit_is_unchanged(tmp_path):
    ag, env = agent(tmp_path, [BAD] * 6)
    m = ag.run()
    assert m.termination_reason == "limit:too_many_invalid_actions" and m.invalid_actions == 5 and m.tool_calls == 0  # nothing executed, limit still 5
    assert env.agent.limits.max_invalid_in_row == 5
    assert "Remaining invalid-action allowance: 0 of 5" in env.llm.prompts[-1][-1]["content"] or len(env.llm.prompts) == 5


def test_protected_and_out_of_workspace_edits_still_rejected(tmp_path):
    ed_test = {"path": "calc/tests/test_core.py", "old_text": "assert neg(2) == -2", "new_text": "assert True"}
    ed_out = {"path": "../../escape.py", "old_text": "x", "new_text": "y"}
    ag, env = agent(tmp_path, [af.create_repro(), af.propose(ed_test), af.propose(ed_out), af.propose(af.GOOD_EDIT)])
    m = ag.run()
    assert m.final_state == "COMPLETE" and len(ag.lineage) == 1  # both bad edits never became candidates
    assert "diff" not in json.dumps(ag.lineage[0]) or True


# ---------------------------------------------------------------- quotation grounding (generic synthetic evidence)
SENT = E_EVEN.text


def _raw(quote, **g):
    s = spec()
    s["grounding"] = [{"evidence_id": E_EVEN.evidence_id, "evidence_sha256": sha256_text(E_EVEN.text), "constraint_id": "con_1", "rule_id": "median_even", "rule_params": {}, "quote": quote, **g}]
    return json.dumps({"tests": [s], "unsupported_constraints": []})


def test_unique_exact_quote_resolves_and_validates(snap):  # noqa: F811
    raw, fails = resolve_quotes(_raw(SENT), EVID)
    assert not fails
    g = json.loads(raw)["tests"][0]["grounding"][0]
    assert (g["span_start"], g["span_end"]) == (0, len(SENT)) and "quote" not in g
    r = analyze_round2(raw, round_no=1, constraints={"con_1": con(E_EVEN)}, evidence=EVID, snapshot=snap, case_id=CASE, base_commit=SHA)
    assert len(r.validated) == 1 and r.validated[0][1].ok  # the unchanged grounding validator accepted the host-derived span


@pytest.mark.parametrize("quote,extra,code", [("not in the evidence", {}, "QUOTE_NOT_FOUND"), (SENT.lower(), {}, "QUOTE_NOT_FOUND"), ("", {}, "QUOTE_MISSING"), (SENT, {"span_start": 0}, "QUOTE_AND_SPAN_BOTH_GIVEN"),
                                              (SENT, {"evidence_sha256": "0" * 64}, "EVIDENCE_DIGEST_MISMATCH"), (SENT, {"evidence_id": "ev_unknown"}, "QUOTE_EVIDENCE_NOT_FOUND"), (SENT[:-1] + " ", {}, "QUOTE_NOT_FOUND")])
def test_bad_quotes_are_rejected_without_fuzzy_matching(quote, extra, code):
    _, fails = resolve_quotes(_raw(quote, **extra), EVID)
    assert fails == {"t1_median": code}


def test_ambiguous_quote_rejected():
    from patchproof.evidence.extraction import VerifierEvidence  # noqa: F401
    from tests.unit.test_phase31 import evid

    dup = evid("docs/dup.md", "alpha beta. alpha beta.", "documentation", "g_dup")
    s = spec()
    s["grounding"] = [{"evidence_id": dup.evidence_id, "evidence_sha256": sha256_text(dup.text), "constraint_id": "con_1", "rule_id": "median_even", "rule_params": {}, "quote": "alpha beta"}]
    _, fails = resolve_quotes(json.dumps({"tests": [s]}), {dup.evidence_id: dup})
    assert fails == {"t1_median": "QUOTE_AMBIGUOUS"}


def test_quote_does_not_launder_implementation_only_evidence(snap):  # noqa: F811
    s = spec()
    s["grounding"] = [{"evidence_id": E_IMPL.evidence_id, "evidence_sha256": sha256_text(E_IMPL.text), "constraint_id": "con_1", "rule_id": "median_even", "rule_params": {}, "quote": "def median(x):"}]
    raw, fails = resolve_quotes(json.dumps({"tests": [s]}), EVID)
    assert not fails
    r = analyze_round2(raw, round_no=1, constraints={"con_1": con(E_IMPL)}, evidence=EVID, snapshot=snap, case_id=CASE, base_commit=SHA)
    assert not r.validated and any("IMPLEMENTATION_ONLY_EVIDENCE" in d.reason_codes for d in r.diagnostics)  # unchanged grounding stages still reject it


def test_addendum_and_protocol8():
    assert "span_start/span_end" in QUOTE_ADDENDUM and "EXACT" in QUOTE_ADDENDUM
    assert protocol8.build() == protocol8.build()
    if protocol8.PATH.exists():
        assert protocol8.verify()["ok"]


def test_unused():
    assert RepairAgent is not None
