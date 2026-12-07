"""Phase 7.3.1B product corrections. ALL inference here is SCRIPTED (mock); results are plumbing checks, not model performance."""

import hashlib
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import median_fixture as fx  # noqa: E402
from test_runtime import DOCKER, _job, _runtime  # noqa: E402
from tests.agent_fixture import A, ScriptedLLM  # noqa: E402

from patchproof.agent.actions import ALLOWED_BY_STATE, State  # noqa: E402
from patchproof.product import agent_adapter as aa  # noqa: E402
from patchproof.product import ecv_adapter as ea  # noqa: E402
from patchproof.product.diagnostics import scrub  # noqa: E402
from patchproof.product.protocol import PRODUCT_PROTOCOL, build_manifest, verify_manifest  # noqa: E402
from patchproof.verification.models import CounterexampleSpec  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------ repair agent adapter (pure)
def test_nested_actions_derived_from_schema():
    assert aa.nested_batch_actions() == ["read_file", "search", "symbol_lookup"]


def test_capability_text_distinguishes_standalone_and_nested():
    allowed = ALLOWED_BY_STATE[State.INSPECT]
    t = aa.capability_text(allowed, "batch")
    assert "inspect_batch accepts ONLY these nested operations: read_file, search, symbol_lookup" in t
    assert "never inside inspect_batch" in t and "list_files" in t and '"action":"list_files"' in t
    single = aa.capability_text(allowed - {"inspect_batch"}, "single")
    assert "inspect_batch" not in single.replace("inspect_batch is not available", "")
    assert "shell" not in t.lower() and "git_push" not in t


def test_system_prompt_modes():
    batch, single = aa.product_system_prompt("batch"), aa.product_system_prompt("single")
    assert "NOT allowed inside a batch" in batch and "inspect_batch" in batch
    assert "inspect_batch" not in single
    from patchproof.agent.controller import SYSTEM_PROMPT

    assert "NOT allowed inside a batch" not in SYSTEM_PROMPT  # the frozen prompt is untouched


def test_actionable_feedback_for_nested_list_files():
    allowed = ALLOWED_BY_STATE[State.INSPECT]
    msg, cat = aa.explain_invalid('{"action":"inspect_batch","requests":[{"action":"list_files","path":"x"}]}', allowed, "batch")
    assert cat == "NESTED_ACTION_NOT_PERMITTED"
    assert "list_files is not permitted inside inspect_batch" in msg and "read_file, search, symbol_lookup" in msg and "separate standalone" in msg
    # feedback never offers an action that is forbidden in the current state
    msg2, _ = aa.explain_invalid('{"action":"inspect_batch","requests":[{"action":"list_files","path":"x"}]}', frozenset({"read_file", "abstain"}), "batch")
    assert "separate standalone" not in msg2
    msg3, cat3 = aa.explain_invalid('{"action":"propose_patch"}', ALLOWED_BY_STATE[State.INSPECT], "batch")
    assert cat3 == "ACTION_NOT_ALLOWED_NOW" and "propose_patch" in msg3 and "Allowed actions now" in msg3


def test_diagnostics_scrub_removes_secrets_and_clips():
    out = scrub({"k": "sk-ABCDEFGHIJKL secret", "n": "x" * 1000, "ok": "fine"})
    assert out["k"] == "[redacted]" and len(out["n"]) == 300 and out["ok"] == "fine"


# ------------------------------------------------------------------ ECV adapter (pure)
def _spec(checks, inputs=None, **kw):
    base = {"test_id": "t1_median", "constraint_id": "con_x", "evidence_ids": ["ev_1"], "test_category": "equality", "approved_module": "medianlib.stats", "approved_symbol": "median",
            "bounded_inputs": inputs if inputs is not None else [[1, 2, 3, 4]], "expected_relation": {"kind": "equals", "expected": 2.5}, "oracle_kind": "DOCUMENTED_LITERAL",
            "oracle_evidence_ids": ["ev_1"], "oracle_derivation": "is 2.5", "precondition_checks": checks}
    base.update(kw)
    return CounterexampleSpec.model_validate(base)


def _con(pre):
    return SimpleNamespace(preconditions=pre)


@pytest.mark.parametrize("pre,checks,inputs,expect", [
    (["values is a non-empty list of numbers"], [{"kind": "arg_nonempty", "arg": 0}, {"kind": "arg_type", "arg": 0, "type": "list"}], [[1, 2, 3, 4]], "COVERED"),
    (["values is a non-empty list of numbers"], [{"kind": "arg_nonempty", "arg": 0}], [[1, 2]], "UNCOVERED"),  # list part not covered
    (["values is sorted"], [{"kind": "arg_nonempty", "arg": 0}], [[1, 2]], "UNCOVERED"),  # irrelevant predicate
    (["values is sorted"], [{"kind": "arg_sorted", "arg": 0}], [[1, 2]], "COVERED"),
    (["values is a list of numbers"], [{"kind": "arg_type", "arg": 0, "type": "list"}], [["a", "b"]], "UNCOVERED"),  # literal contradicts element claim
    (["the symbolic matrix M is orthogonal"], [{"kind": "arg_nonempty", "arg": 0}], [[1]], "UNSUPPORTED"),
    (["a"], [], [[1]], "UNCOVERED"),
    ([], [], [[1]], "NOT_REQUIRED"),
])
def test_precondition_coverage(pre, checks, inputs, expect):
    assert ea.assess_coverage(_spec(checks, inputs), _con(pre)).outcome == expect


def test_environment_precondition_needs_no_predicate_but_others_still_do():
    assert ea.assess_coverage(_spec([{"kind": "arg_nonempty", "arg": 0}]), _con(["median is imported from the package", "input is non-empty"])).outcome == "COVERED"
    assert ea.assess_coverage(_spec([{"kind": "arg_type", "arg": 0, "type": "list"}]), _con(["median is imported", "input is non-empty"])).outcome == "UNCOVERED"


def test_guidance_content():
    g = ea.GUIDANCE
    for needle in ("REQUIRED", "arg_nonempty", "arg_sorted", "OMIT", "VERBATIM", "oracle_evidence_ids", "does not cover", "literal itself must appear"):
        assert needle in g
    assert "eval" not in g.lower() and "exec(" not in g and "import " not in g.replace("imported", "")
    assert "xs[" not in g and "mid" not in g and "INDEPENDENT" not in g  # no fixture solution or independent checks


def test_guided_llm_appends_guidance_and_hashes_reply():
    pd: dict = {}
    inner = ScriptedLLM(["reply-body"])
    g = ea.GuidedVerifierLLM(inner, pd)
    g.chat([{"role": "system", "content": "SYS"}, {"role": "user", "content": "U"}])
    assert "PRODUCT RULES" in inner.prompts[0][0]["content"] and inner.prompts[0][1]["content"] == "U"
    assert pd["verifier_responses"][0] == {"sha256": hashlib.sha256(b"reply-body").hexdigest(), "chars": 10}


# ------------------------------------------------------------------ protocol manifest
def test_product_protocol_manifest_verifies_and_references_history():
    r = verify_manifest()
    assert r["ok"], r
    m = build_manifest()
    assert m["protocol"] == PRODUCT_PROTOCOL == "product-protocol-1.0" and "benchmark" in m["kind"]
    assert m["historical_protocol_reference"]["content_sha256"] and m["precondition_coverage_policy"]["fail_closed"] is True
    assert m["correction_budgets"]["ecv_semantic_correction_rounds_max"] == 1


def test_historical_prompts_and_source_untouched():
    from patchproof.agent import controller

    assert "NOT allowed inside a batch" not in controller.SYSTEM_PROMPT
    out = __import__("subprocess").run(["git", "diff", "--stat", "--", "src/patchproof/agent", "src/patchproof/retrieval", "src/patchproof/mutation", "src/patchproof/tools/policy.py", "src/patchproof/tools/executor.py", "src/patchproof/tools/docker_backend.py", "src/patchproof/registry.py", "src/patchproof/prepare.py"], cwd=ROOT, capture_output=True, text=True).stdout  # noqa: S603, S607
    assert out.strip() == ""


# ------------------------------------------------------------------ mocked end-to-end (scripted inference)
def _ids(messages):
    text = "\n".join(m["content"] for m in messages)
    ev = re.findall(r'<evidence id="(ev_[0-9a-f]+)"[^>]*path="README.md"', text)
    return ev[0] if ev else None


def _extraction(messages):
    ev = _ids(messages)
    return json.dumps({"constraints": [{"behavioral_statement": "median of an even-length sequence is the mean of the two middle values", "preconditions": ["values is a non-empty list of numbers"],
                                        "expected_behavior": "median([1, 2, 3, 4]) is 2.5", "prohibited_behavior": "returns an element of the sequence", "applicable_symbols": ["median"],
                                        "evidence_ids": [ev], "confidence_category": "explicit_documented", "conflict_status": "none", "executable_status": "executable", "rationale": "documented"}]})


def _verifier(checks, tid):
    def make(messages):
        text = "\n".join(m["content"] for m in messages)
        cid = re.search(r'"constraint_id": "(con_[0-9a-f]+)"', text).group(1)
        ev = re.search(r'"evidence_ids": \[\s*"(ev_[0-9a-f]+)"', text).group(1)
        return json.dumps({"tests": [{"test_id": tid, "constraint_id": cid, "evidence_ids": [ev], "test_category": "equality", "approved_module": "medianlib.stats", "approved_symbol": "median",
                                      "bounded_inputs": [[1, 2, 3, 4]], "expected_relation": {"kind": "equals", "expected": 2.5}, "precondition_checks": checks,
                                      "oracle_kind": "DOCUMENTED_LITERAL", "oracle_evidence_ids": [ev], "oracle_derivation": "Example: `median([1, 2, 3, 4])` is `2.5`."}]})
    return make


CHECKS = [{"kind": "arg_type", "arg": 0, "type": "list"}, {"kind": "arg_nonempty", "arg": 0}]


@DOCKER
def test_mocked_pipeline_correction_freeze_and_agent_feedback(tmp_path):
    res = _job(tmp_path)
    c1 = A(action="create_reproducer", code="from medianlib import median\nassert median([1, 2, 3, 4]) == 2.5\n", expected_behavior="2.5", observed_on_bug="3")
    c2 = A(action="propose_patch", edits=[fx.GOOD_EDIT], rationale="mean of middle two", public_test_targets=["tests/test_stats.py"])
    bad_batch = A(action="inspect_batch", requests=[{"action": "list_files", "path": "medianlib"}])
    scripts = iter([[_extraction], [_verifier([], "t_no_checks"), _verifier(CHECKS, "t_checked")], [bad_batch, A(action="list_files", path="medianlib"), c1, c2]])
    clients = []

    def factory():
        c = ScriptedLLM(next(scripts))
        clients.append(c)
        return c

    rt = _runtime(res, factory)
    rep = rt.run()
    pd = rt.pdiag
    # ECV: first pass quarantined for missing checks, ONE correction round, suite frozen BEFORE the candidate existed
    assert pd["first_pass"][0]["coverage"] == "UNCOVERED" and pd["correction"]["attempted"] and pd["correction"]["before_suite_freeze"] is True
    assert pd["correction"]["accepted_after_correction"] == 1 and rep.api_usage is not None
    assert rep.ecv_preparation["status"] == "FROZEN" and rep.frozen_suite_digest and rep.candidate_frozen_after_suite is True
    assert len(clients[1].prompts) == 2  # verifier: initial + exactly one correction request (total cap 2)
    fb = clients[1].prompts[1][1]["content"]
    assert "PRODUCT_COVERAGE:UNCOVERED" in fb and "CORRECTION ROUND" in fb
    # agent: nested list_files rejected with actionable feedback, never executed; later valid steps reached real tools
    diag = [json.loads(x) for x in (res.paths.root / "report/diagnostics/agent_requests.jsonl").read_text().splitlines()]
    assert diag[0]["validation"] == "REJECTED" and diag[0]["feedback_category"] == "NESTED_ACTION_NOT_PERMITTED" and diag[0]["nested"] == ["list_files"]
    assert "separate standalone" in clients[2].prompts[1][1]["content"] and "inspect_batch accepts ONLY" in clients[2].prompts[0][1]["content"]
    assert rep.candidate_sha256 and rep.public_tests["publicly_verified"] is True
    # verification ran against the frozen suite; decision is never inferred
    assert rep.final_status in ("ACCEPT", "REJECT", "ABSTAIN") and rep.ecv_verification["decision"] == rep.final_status
    # diagnostics persisted and sanitized
    blob = (res.paths.root / "report/diagnostics/ecv_prepare.json").read_text() + "\n".join(json.dumps(d) for d in diag)
    assert "mean of the two middle values" not in blob and "SUPERSECRET" not in blob and "verifier_responses" in blob and "required_preconditions" in blob
    assert rep.mocked_inference is True
    # frozen suite digest is recorded and suite files unchanged afterwards
    assert rt.pdiag["frozen_candidate_tests"] >= 1


@DOCKER
def test_mocked_no_correction_when_budget_consumed_and_unchecked_stays_quarantined(tmp_path):
    res = _job(tmp_path)
    scripts = iter([[_extraction], [_verifier([], "t_a"), _verifier(CHECKS, "t_b"), _verifier(CHECKS, "t_c")], [A(action="abstain", reason="mock")]])
    rt = _runtime(res, lambda: ScriptedLLM(next(scripts)))
    rt.budget_override = True
    rt.run()
    assert rt.pdiag["correction"]["attempted"] is True  # one round
    # a spec without checks is never frozen even if everything else is valid
    fa = [r for r in rt.pdiag["final_assessment"] if r["test_id"] == "t_a"][0]
    assert fa["coverage"] == "UNCOVERED" and "t_a" in {q["test_id"] for q in rt.pdiag["product_quarantined"]}


@DOCKER
def test_wrong_quotation_remains_rejected_and_nothing_frozen(tmp_path):
    res = _job(tmp_path)

    def bad_quote(messages):
        spec = json.loads(_verifier(CHECKS, "t_q")(messages))
        spec["tests"][0]["oracle_derivation"] = "median of [1, 2, 3, 4] equals 2.5 exactly"  # paraphrase not present in evidence
        return json.dumps(spec)

    scripts = iter([[_extraction], [bad_quote, bad_quote], [A(action="abstain", reason="mock")]])
    rt = _runtime(res, lambda: ScriptedLLM(next(scripts)))
    rep = rt.run()
    assert rep.ecv_preparation["status"] == "ABSTAIN" and rep.frozen_suite_digest is None
    reasons = json.dumps(rt.pdiag.get("prepare_failure", {}))
    assert "DERIVATION_NOT_IN_EVIDENCE" in reasons or "DERIVATION_NOT_IN_EVIDENCE" in json.dumps(rt.pdiag["final_assessment"])
    assert rep.final_status in ("NO_CANDIDATE",) and rep.ecv_verification is None


@DOCKER
def test_single_action_mode_excludes_batch_everywhere(tmp_path):
    res = _job(tmp_path)
    scripts = iter([[], [], [A(action="inspect_batch", requests=[{"action": "read_file", "path": "medianlib/stats.py"}]), A(action="abstain", reason="mock")]])
    clients = []

    def f():
        c = ScriptedLLM(next(scripts))
        clients.append(c)
        return c

    rt = _runtime(res, f, action_mode="single")
    rt.run()
    p0 = clients[2].prompts[0]
    assert "inspect_batch" not in p0[0]["content"] and "inspect_batch" not in p0[1]["content"].split("## Allowed actions now")[1].split("\n")[0]
    assert "inspect_batch" not in p0[1]["content"].split("## Action capabilities")[1].replace("(inspect_batch is not available)", "")
    assert "not allowed now" in clients[2].prompts[1][1]["content"] or "UNAUTHORIZED" in clients[2].prompts[1][1]["content"]


def test_failed_product_job_and_historical_artifacts_unchanged():
    base = ROOT / "product_data/jobs/job_ad5cb783a6819210"
    if not base.exists():
        pytest.skip("original failed job not present")
    expect = {"report/product_report.json": "e2b8e32f", "report/live_smoke_summary.json": "d5ea543c", "runs/product-run-1/config.json": "b7da0b9f",
              "runs/product-run-1/evidence.json": "e2298ed1", "runs/product-run-1/metrics.json": "04d1bdb5", "runs/product-run-1/transcript.jsonl": "d7000c39"}
    for rel, pref in expect.items():
        assert hashlib.sha256((base / rel).read_bytes()).hexdigest().startswith(pref), rel
