"""ecv-next-expressibility-0.4, Workstream B: strict documentation-example oracle. Newly constructed benign fixtures; real restricted Docker backend where
execution semantics matter; scripted model (never live); no grading, no inference, no historical data."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from patchproof.config import Settings
from patchproof.ecv_next2.spec2 import Spec2
from patchproof.ecv_next3 import decision3
from patchproof.ecv_next3 import fixtures as fx
from patchproof.ecv_next3.controller3 import USABLE
from patchproof.ecv_next4 import VERSION_4, prompt4, select_verifier
from patchproof.ecv_next4 import registry4 as R
from patchproof.ecv_next4.controller4 import (
    DOC_BASELINE_DIVERGENCE,
    SuccessorController4,
    classify_doc_baseline,
)
from patchproof.ecv_next4.docexample import (
    MAX_ARGS,
    DocExample,
    Reject,
    analyze,
    lit_node,
    strict_equal,
)
from patchproof.ecv_next4.execute4 import compile_payload4, run_typed4
from patchproof.ecv_next4.grounding4 import validate_spec4
from patchproof.evidence.constraints import ConfidenceCategory, Constraint, ExecutableStatus
from patchproof.tools.docker_backend import DockerBackend, docker_available, image_present

DOCKER = pytest.mark.skipif(not docker_available()[0] or not image_present(Settings(_env_file=None).sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")
GOOD = ">>> clamp(15, 0, 10)\n10"


def _con(cid: str, ev_ids: tuple[str, ...], symbols: tuple[str, ...] = ("clamp",)) -> Constraint:
    return Constraint(constraint_id=cid, behavioral_statement="documented behavior statement", expected_behavior="documented expected behavior", evidence_ids=ev_ids, applicable_symbols=symbols,
                      confidence_category=ConfidenceCategory.EXPLICIT_DOCUMENTED, executable_status=ExecutableStatus.EXECUTABLE)


def _snap(root: Path, clamp_src: str = "def clamp(v, lo, hi):\n    return max(lo, min(hi, v))\n") -> Path:
    (root / "pkg").mkdir(parents=True, exist_ok=True)
    (root / "pkg" / "__init__.py").write_text("")
    (root / "pkg" / "numutil.py").write_text(clamp_src + "def halve(x):\n    return x / 2\ndef pair(x):\n    return [x, True]\ndef flag(x):\n    return True\n")
    return root


def _spec(text: str, *, symbol: str = "clamp", inputs: list | None = None, span: tuple[int, int] | None = None, digest: str | None = None, ev_id: str = "ev_doc", expected: dict | None = None, tid: str = "t_one") -> dict:
    s, e = span or (0, len(text))
    d = {"spec_version": "ecv-spec-2", "test_id": tid, "constraint_id": "con_doc", "approved_module": "pkg.numutil", "approved_symbol": symbol,
         "inputs": inputs if inputs is not None else [{"op": "int", "value": v} for v in (15, 0, 10)], "preconditions": [], "assertion": {"relation": "eq", "actual": {"op": "result"}},
         "grounding": [{"evidence_id": ev_id, "evidence_sha256": digest or hashlib.sha256(text.encode()).hexdigest(), "span_start": s, "span_end": e, "constraint_id": "con_doc", "rule_id": R.DOC_RULE, "rule_params": {}}]}
    if expected is not None:
        d["assertion"]["expected"] = expected
    return d


def _validate(tmp_path: Path, text: str, trust: str = "documentation", symbols: tuple[str, ...] = ("clamp",), **kw):
    snap = _snap(tmp_path)
    ev = fx._ev("docs/num.md", text, trust, "g_doc")
    spec = Spec2.model_validate(_spec(text, ev_id=ev.evidence_id, **kw))
    return validate_spec4(spec, _con("con_doc", (ev.evidence_id,), symbols), {ev.evidence_id: ev}, snap, case_id=fx.CASE, base_commit=fx.SHA)


# ------------------------------------------------------------------ static parser: accepted shapes
@pytest.mark.parametrize("text,args,expected", [
    (">>> clamp(15, 0, 10)\n10", [15, 0, 10], 10), ('>>> slugify("Hello World")\n\'hello-world\'', ["Hello World"], "hello-world"), (">>> halve(5)\n2.5", [5], 2.5),
    (">>> flag(1)\nTrue", [1], True), (">>> pair(-3)\n[-3, True]", [-3], [-3, True]), (">>> total([1, 2, [3]])\n6", [[1, 2, [3]]], 6), ("  >>> clamp(1, 0, 2)  \n  1  \n", [1, 0, 2], 1),
])
def test_valid_examples_parse(text, args, expected):
    r = analyze(text)
    assert isinstance(r, DocExample) and r.args == args and strict_equal(r.expected, expected)


# ------------------------------------------------------------------ static parser: fail-closed rejections (negative controls)
@pytest.mark.parametrize("text,code", [
    ("clamp(15, 0, 10)\n10", "NOT_A_DOCTEST_PROMPT"), (">>> clamp(15, 0, 10)", "NO_EXPLICIT_OUTPUT"), (">>> clamp(15, 0, 10)\n10\n11", "MULTILINE_OR_EXTRA_TEXT"), (">>> clamp(15, 0, 10)\n... 10", "CONTINUATION_OR_ELLIPSIS"),
    (">>> a = clamp(1, 0, 2)\n1", "NOT_A_SINGLE_EXPRESSION"), (">>> clamp(1, 0, 2); clamp(3, 0, 2)\n2", "NOT_A_SINGLE_EXPRESSION"), (">>> import os\n", "NO_EXPLICIT_OUTPUT"), (">>> clamp(1, 0, 2)\n>>> clamp(3, 0, 2)\n2", "MULTIPLE_PROMPTS"),
    (">>> clamp(1, 0, 2)  # doctest: +SKIP\n1", "COMMENT_OR_DIRECTIVE"), (">>> x\n1", "NOT_A_CALL"), (">>> os.system('x')\n0", "ATTRIBUTE_OR_DYNAMIC_CALLABLE"), (">>> eval('1')\n1", "UNSUPPORTED_CALLABLE"),
    (">>> _hidden(1)\n1", "UNSUPPORTED_CALLABLE"), (">>> random(1)\n1", "UNSUPPORTED_CALLABLE"), (">>> clamp(v=1)\n1", "KEYWORD_ARGUMENTS_UNSUPPORTED"), (">>> clamp(*a)\n1", "STARRED_ARGUMENT_UNSUPPORTED"),
    (">>> clamp(1, 2, 3, 4, 5)\n1", "TOO_MANY_ARGUMENTS"), (">>> clamp(1 + 2, 0, 9)\n3", "UNSUPPORTED_ARGUMENT"), (">>> clamp(x, 0, 9)\n3", "UNSUPPORTED_ARGUMENT"), (">>> clamp((1, 2), 0, 9)\n3", "UNSUPPORTED_ARGUMENT"),
    (">>> clamp({1: 2}, 0, 9)\n3", "UNSUPPORTED_ARGUMENT"), (">>> clamp([i for i in range(3)], 0, 9)\n3", "UNSUPPORTED_ARGUMENT"), (">>> clamp(lambda: 1, 0, 9)\n3", "UNSUPPORTED_ARGUMENT"), (">>> clamp(__import__('os'), 0, 9)\n3", "UNSUPPORTED_ARGUMENT"),
    (">>> clamp(b'x', 0, 9)\n3", "UNSUPPORTED_ARGUMENT"), (">>> clamp(1j, 0, 9)\n3", "UNSUPPORTED_ARGUMENT"), (">>> clamp(10000000000000, 0, 9)\n3", "UNSUPPORTED_ARGUMENT"), (">>> clamp([1,2,3,4,5,6,7,8,9], 0, 9)\n3", "UNSUPPORTED_ARGUMENT"),
    (">>> clamp([[[1]]], 0, 9)\n3", "UNSUPPORTED_ARGUMENT"), (">>> clamp('" + "a" * 200 + "', 0, 9)\n3", "UNSUPPORTED_ARGUMENT"), (">>> clamp('" + "a" * 300 + "', 0, 9)\n3", "OVERSIZED"), (">>> clamp(1, 0, 9)\n" + "9" * 300, "OVERSIZED"),
    (">>> clamp(1, 0, 9)\n...", "CONTINUATION_OR_ELLIPSIS"), (">>> clamp(1, 0, 9)\n[1, ..., 3]", "ELLIPSIS_OUTPUT"), (">>> clamp(1, 0, 9)\nValueError: bad", "EXCEPTION_OUTPUT_UNSUPPORTED"), (">>> clamp(1, 0, 9)\nTraceback (most recent call last):", "EXCEPTION_OUTPUT_UNSUPPORTED"),
    (">>> clamp(1, 0, 9)\n<object object at 0x7f3a>", "UNSTABLE_REPRESENTATION"), (">>> clamp(1, 0, 9)\n0x7f3a9c", "UNSTABLE_REPRESENTATION"), (">>> clamp(1, 0, 9)\n1/2", "UNSUPPORTED_OUTPUT_TYPE"),
    (">>> clamp(1, 0, 9)\nFraction(1, 2)", "UNSUPPORTED_OUTPUT_TYPE"), (">>> clamp(1, 0, 9)\n(1, 2)", "UNSUPPORTED_OUTPUT_TYPE"), (">>> clamp(1, 0, 9)\n{1: 2}", "UNSUPPORTED_OUTPUT_TYPE"), (">>> clamp(1, 0, 9)\nnan", "UNSUPPORTED_OUTPUT_TYPE"),
    (">>> clamp(1, 0, 9)\nsome words here", "UNSUPPORTED_OUTPUT_REPRESENTATION"), (">>> clamp(1, 0, 9)\nNone", "OUTPUT_NONE_AMBIGUOUS"),
])
def test_unsupported_examples_fail_closed(text, code):
    r = analyze(text)
    assert isinstance(r, Reject) and r.code == "DOC_EXAMPLE_" + code, (text, r)


def test_rejection_stage_order_is_reported():
    assert analyze(">>> x = 1\n1").stage == "expression" and analyze(">>> f(1+1)\n2").stage == "arguments" and analyze(">>> f(1)\nFraction(1,2)").stage == "output"
    assert MAX_ARGS == 4


def test_parser_never_executes_or_imports(tmp_path):
    canary = tmp_path / "canary"
    analyze(f">>> __import__('os').system('touch {canary}')\n0")
    analyze(f">>> open('{canary}', 'w')\n0")
    analyze(f">>> clamp(__import__('os').system('touch {canary}'), 0, 1)\n0")
    assert not canary.exists()
    src = (Path(__file__).resolve().parents[2] / "src/patchproof/ecv_next4/docexample.py").read_text()
    code_lines = [ln for ln in src.splitlines() if not ln.lstrip().startswith(("#", '"""')) and "DENY" not in ln]
    joined = "\n".join(code_lines)
    assert "eval(" not in joined.replace("literal_eval", "") and "exec(" not in joined and "compile(" not in joined.replace("compile(r", "") and "__import__(" not in joined


def test_strict_equality_semantics():
    assert strict_equal(1, 1) and not strict_equal(True, 1) and not strict_equal(1, 1.0) and not strict_equal([1, True], [1, 1]) and strict_equal([1, [2.5]], [1, [2.5]]) and not strict_equal((1,), [1])
    assert lit_node([1, "a", [True]]) == {"op": "list", "items": [{"op": "int", "value": 1}, {"op": "str", "value": "a"}, {"op": "list", "items": [{"op": "bool", "value": True}]}]}


# ------------------------------------------------------------------ validator: stages and negative controls
def test_valid_doc_example_passes_every_stage_and_expected_comes_from_the_span(tmp_path):
    st = _validate(tmp_path, GOOD)
    assert st.ok and st.expected_value == 10 and st.inputs == [15, 0, 10] and all(v == "OK" for v in st.stages.values())


def test_prompt_documentation_example_passes_the_real_validator(tmp_path):
    ev = fx._ev("docs/num.md", R.GENERIC_DOC_EVIDENCE, "documentation", "g_doc")
    snap = _snap(tmp_path)
    spec = prompt4.example_spec("doc", evidence_id=ev.evidence_id, constraint_id="con_doc")
    st = validate_spec4(Spec2.model_validate(spec), _con("con_doc", (ev.evidence_id,)), {ev.evidence_id: ev}, snap, case_id=fx.CASE, base_commit=fx.SHA)
    assert st.ok, st.codes


@pytest.mark.parametrize("trust,code", [("related_implementation", "IMPLEMENTATION_ONLY_EVIDENCE"), ("function_definition", "IMPLEMENTATION_ONLY_EVIDENCE"), ("public_issue", "DOC_EXAMPLE_REQUIRES_DOCUMENTATION_EVIDENCE"),
                                         ("public_test", "DOC_EXAMPLE_REQUIRES_DOCUMENTATION_EVIDENCE")])
def test_only_documentation_evidence_is_accepted(tmp_path, trust, code):
    st = _validate(tmp_path, GOOD, trust=trust)
    assert not st.ok and st.codes == [code] and st.stages["evidence_identity"] == "FAIL" and st.stages["rule"] == "NOT_RUN"


def test_evidence_digest_mismatch(tmp_path):
    assert _validate(tmp_path, GOOD, digest="0" * 64).codes == ["EVIDENCE_DIGEST_MISMATCH"]


@pytest.mark.parametrize("span,code", [((0, 21), "DOC_EXAMPLE_NO_EXPLICIT_OUTPUT"), ((5, len(GOOD)), "DOC_EXAMPLE_NOT_A_DOCTEST_PROMPT"), ((1, 2), "DOC_EXAMPLE_NOT_A_DOCTEST_PROMPT"), ((0, 9999), "INVALID_EVIDENCE_SPAN"), ((30, 40), "INVALID_EVIDENCE_SPAN")])
def test_wrong_evidence_span(tmp_path, span, code):
    assert _validate(tmp_path, GOOD, span=span).codes == [code]


def test_evidence_span_with_surrounding_prose_is_rejected(tmp_path):
    assert _validate(tmp_path, "Example:\n" + GOOD + "\nSee also other things.").codes == ["DOC_EXAMPLE_NOT_A_DOCTEST_PROMPT"]


def test_unsupported_callable_and_unsupported_argument_through_the_validator(tmp_path):
    assert _validate(tmp_path, ">>> eval(1)\n1", symbol="eval", inputs=[{"op": "int", "value": 1}]).codes == ["SYMBOL_NOT_DEFINED_IN_MODULE"]
    assert _validate(tmp_path, ">>> clamp(1 + 2, 0, 10)\n3").codes == ["DOC_EXAMPLE_UNSUPPORTED_ARGUMENT"]


def test_call_must_match_the_specification_exactly(tmp_path):
    assert _validate(tmp_path, GOOD, inputs=[{"op": "int", "value": v} for v in (16, 0, 10)]).codes == ["DOC_EXAMPLE_CALL_MISMATCH"]
    assert _validate(tmp_path, GOOD, symbol="halve", symbols=("clamp", "halve"), inputs=[{"op": "int", "value": 15}]).codes == ["DOC_EXAMPLE_CALL_MISMATCH"]
    assert _validate(tmp_path, GOOD, inputs=[{"op": "float", "value": 15.0}, {"op": "int", "value": 0}, {"op": "int", "value": 10}]).codes == ["DOC_EXAMPLE_CALL_MISMATCH"]  # 15 vs 15.0: exact types
    assert _validate(tmp_path, GOOD, inputs=[{"op": "tuple", "items": [{"op": "int", "value": 15}]}]).codes == ["DOC_EXAMPLE_TUPLE_INPUT_UNSUPPORTED"]


def test_model_supplied_expected_value_must_equal_the_evidence(tmp_path):
    assert _validate(tmp_path, GOOD, expected={"op": "int", "value": 10}).ok
    assert _validate(tmp_path, GOOD, expected={"op": "int", "value": 11}).codes == ["DERIVATION_RULE_MISMATCH"]


@pytest.mark.parametrize("symbols,code", [((), "DOC_EXAMPLE_APPLICABILITY_MISSING"), (("halve",), "DOC_EXAMPLE_NOT_APPLICABLE_TO_CONSTRAINT")])
def test_missing_or_wrong_applicability_conditions(tmp_path, symbols, code):
    assert _validate(tmp_path, GOOD, symbols=symbols).codes == [code]


def test_non_executable_or_conflicting_constraint_is_rejected(tmp_path):
    snap = _snap(tmp_path)
    ev = fx._ev("docs/num.md", GOOD, "documentation", "g_doc")
    con = _con("con_doc", (ev.evidence_id,)).model_copy(update={"executable_status": ExecutableStatus.NON_EXECUTABLE})
    st = validate_spec4(Spec2.model_validate(_spec(GOOD, ev_id=ev.evidence_id)), con, {ev.evidence_id: ev}, snap, case_id=fx.CASE, base_commit=fx.SHA)
    assert st.codes == ["CONSTRAINT_NOT_EXECUTABLE"]


def test_legacy_rules_are_delegated_unchanged(tmp_path):
    ev = fx._ev("docs/stats.md", R.GENERIC_PROSE_EVIDENCE, "documentation", "g_text")
    snap = _snap(tmp_path)
    (snap / "pkg" / "textutil.py").write_text("def slugify(s):\n    return s.lower().replace(' ', '-')\n")
    spec = prompt4.example_spec("prose", evidence_id=ev.evidence_id, constraint_id="con_p")
    st = validate_spec4(Spec2.model_validate(spec), _con("con_p", (ev.evidence_id,), ("slugify",)), {ev.evidence_id: ev}, snap, case_id=fx.CASE, base_commit=fx.SHA)
    assert st.ok, st.codes


# ------------------------------------------------------------------ baseline classification (pure)
def _r(code: int, error: str | None = None) -> dict:
    return {"exit_code": code, "timed_out": False, **({"error": error} if error else {})}


def test_baseline_classification_is_conservative():
    assert classify_doc_baseline([_r(0), _r(0)], defect_linked=False)[0] == "regression_preservation"
    cls, why, info = classify_doc_baseline([_r(1), _r(1)], defect_linked=True)
    assert cls == "potential_defect_unconfirmed" and why == DOC_BASELINE_DIVERGENCE and info["usable_for_coverage"] is False and info["defect_linked_constraint"] is True
    assert cls not in USABLE  # never a bug reproducer: a baseline failure alone does not establish a defect
    assert classify_doc_baseline([_r(0), _r(1)], defect_linked=False)[:2] == ("uncertain", "BASELINE_UNSTABLE")  # nondeterministic output
    assert classify_doc_baseline([_r(2, "NameError"), _r(2, "NameError")], defect_linked=False)[:2] == ("invalid_generated_test", "BASELINE_SETUP_ERROR")
    assert classify_doc_baseline([_r(2, "ValueError"), _r(2, "ValueError")], defect_linked=False)[:2] == ("uncertain", "EXCEPTION_IN_REPOSITORY_UNCONFIRMED")
    assert classify_doc_baseline([{"exit_code": 1, "timed_out": True}, _r(1)], defect_linked=False)[0] == "infrastructure_failure"
    assert classify_doc_baseline([{"exit_code": 1, "timed_out": False, "error": "NO_RESULT"}, _r(1)], defect_linked=False)[0] == "infrastructure_failure"


# ------------------------------------------------------------------ runner semantics in the real restricted sandbox
def _backend(tmp_path: Path) -> DockerBackend:
    return DockerBackend(Settings(_env_file=None).sandbox_image, workspace_root=tmp_path, forbidden_roots=[], extra_mount_root=tmp_path)


@DOCKER
@pytest.mark.parametrize("text,symbol,inputs,expected_exit", [
    (GOOD, "clamp", [15, 0, 10], 0), (">>> clamp(15, 0, 10)\n11", "clamp", [15, 0, 10], 1), (">>> halve(5)\n2.5", "halve", [5], 0), (">>> halve(4)\n2", "halve", [4], 1),  # 2.0 is not 2
    (">>> flag(1)\nTrue", "flag", [1], 0), (">>> flag(1)\n1", "flag", [1], 1), (">>> pair(1)\n[1, True]", "pair", [1], 0), (">>> pair(1)\n[1, 1]", "pair", [1], 1),
])
def test_runner_uses_strict_literal_value_equality(tmp_path, text, symbol, inputs, expected_exit):
    snap = _snap(tmp_path / "snap")
    ev = fx._ev("docs/num.md", text, "documentation", "g_doc")
    spec = Spec2.model_validate(_spec(text, symbol=symbol, inputs=[{"op": "int", "value": v} for v in inputs], ev_id=ev.evidence_id))
    st = validate_spec4(spec, _con("con_doc", (ev.evidence_id,), (symbol,)), {ev.evidence_id: ev}, snap, case_id=fx.CASE, base_commit=fx.SHA)
    assert st.ok, st.codes
    payload = compile_payload4(spec, st)
    assert payload["compare"] == "strict_literal"
    r = run_typed4(payload, snap, tmp_path / "w", _backend(tmp_path))
    assert r["exit_code"] == expected_exit and not r["timed_out"], r


# ------------------------------------------------------------------ controller (scripted model, real Docker, no inference)
def _env(text: str = GOOD, *, trust: str = "documentation", defect: bool = False):
    ev = fx._ev("docs/num.md", text, trust, "g_doc")
    evs = {ev.evidence_id: ev}
    cons = {"con_doc": _con("con_doc", (ev.evidence_id,))}
    if defect:
        issue = fx._ev("ISSUE", "clamp() mishandles values above the upper bound.", "public_issue", "g_issue")
        evs[issue.evidence_id] = issue
        cons = {"con_doc": _con("con_doc", (ev.evidence_id, issue.evidence_id))}
    return ev, evs, cons


def _ctl(tmp_path: Path, replies: list[str], text: str = GOOD, snap_src: str | None = None, **kw):
    ev, evs, cons = _env(text, **kw)
    snap = _snap(tmp_path / "snap") if snap_src is None else _snap(tmp_path / "snap", snap_src)
    be = _backend(tmp_path)
    llm = fx.Scripted(replies)
    c = SuccessorController4(constraints=cons, evidence=evs, snapshot=snap, workdir=tmp_path / "w", backend=be, llm=llm, case_id=fx.CASE, base_commit=fx.SHA)
    return c, ev, llm, be


def _reply(spec: dict) -> str:
    return fx.reply(spec)


def test_explicit_selection_of_the_new_controller():
    assert select_verifier(VERSION_4) is SuccessorController4 and SuccessorController4.PROTOCOL == VERSION_4


@DOCKER
def test_documented_example_gives_regression_coverage_and_a_frozen_suite(tmp_path):
    ev = _env()[0]
    c, _, llm, be = _ctl(tmp_path, [_reply(_spec(GOOD, ev_id=ev.evidence_id))])
    out = c.prepare()
    assert out["status"] == "FROZEN" and c.requests == 1 and c.manifest["protocol"] == VERSION_4
    assert c.manifest["tests"][0]["classification"] == "regression_preservation" and c.manifest["tests"][0]["trusted_expected_value"] == 10
    assert c.manifest["typed_runner4_sha256"] and c.manifest["rule_registry4_sha256"] == R.registry_digest()
    assert c.coverage()["rows"][0]["regression_covered"] and not c.coverage()["rows"][0]["bug_reproduction_covered"]
    # a candidate that violates the documented example is REJECTED by the frozen suite; one that keeps it passes it (mutation not run here)
    bad, _ = fx.candidate_dir(tmp_path / "bad", fx.FIXED), None
    _snap(tmp_path / "badc", "def clamp(v, lo, hi):\n    return v\n")
    patch_bad = "patch-bad"
    rep = c.verify(tmp_path / "badc", patch_bad, hashlib.sha256(patch_bad.encode()).hexdigest(), lambda ws: True)
    assert rep["decision"] == "REJECT" and rep["reason_codes"] == ["INVARIANT_VIOLATED"] and rep["generation_calls_after_freeze"] == 0
    good = _snap(tmp_path / "goodc")
    rep2 = c.verify(good, "p", hashlib.sha256(b"p").hexdigest(), lambda ws: True, run_mutation=False)
    assert rep2["frozen_tests"]["t_one"]["result"] == "pass" and rep2["decision"] == "ABSTAIN" and rep2["reason_codes"] == ["MUTATION_EVIDENCE_MISSING"]
    assert len(llm.seen) == 1 and bad is not None and be is not None


@DOCKER
def test_stale_documented_example_is_quarantined_not_a_defect_reproducer(tmp_path):
    stale = ">>> clamp(15, 0, 10)\n11"  # documentation contradicts the baseline: unconfirmed divergence, never an oracle for a defect
    ev = _env(stale, defect=True)[0]
    c, _, _, _ = _ctl(tmp_path, [_reply(_spec(stale, ev_id=ev.evidence_id)), _reply(_spec(stale, ev_id=ev.evidence_id))], stale, defect=True)
    out = c.prepare()
    assert out["status"] == "ABSTAIN" and out["reason"] == "NO_USABLE_SPECIFICATION" and not c.retained
    d = c.diags[0]
    assert d.outcome == "QUARANTINED" and d.reason_codes == [DOC_BASELINE_DIVERGENCE] and d.oracle_ok and d.semantic_ok
    assert c.doc_divergences and c.doc_divergences[0]["usable_for_coverage"] is False and c.doc_divergences[0]["defect_linked_constraint"] is True
    assert decision3.decide(decision3.Inputs(suite_frozen=False))[0] == "NOT_RUN"


@DOCKER
def test_passing_documented_example_never_covers_a_defect_constraint(tmp_path):
    ev = _env(defect=True)[0]
    c, _, _, _ = _ctl(tmp_path, [_reply(_spec(GOOD, ev_id=ev.evidence_id)), _reply(_spec(GOOD, ev_id=ev.evidence_id, tid="t_two"))], defect=True)
    out = c.prepare()
    assert out["status"] == "FROZEN_INCOMPLETE_COVERAGE" and out["coverage"]["defect_uncovered"] == ["con_doc"] and c.manifest["accept_permitted"] is False


@DOCKER
def test_single_correction_round_uses_the_new_feedback_and_never_adds_calls(tmp_path):
    ev = _env()[0]
    bad = _spec(">>> clamp(15, 0, 10)", ev_id=ev.evidence_id, span=(0, 3), tid="t_bad")  # span too short -> INVALID_EVIDENCE_SPAN? (3 chars) rule stage
    c, _, llm, _ = _ctl(tmp_path, [_reply(bad), _reply(_spec(GOOD, ev_id=ev.evidence_id, tid="t_ok"))])
    out = c.prepare()
    assert out["status"] == "FROZEN" and c.requests == 2 and len(llm.seen) == 2
    user2 = llm.seen[1][1]["content"]
    assert "ecv-next-feedback-4" in user2 and "accepted_rule_forms" in user2 and "unsupported_constraints" in user2
    assert "ecv-next-prompt4-0.4" in llm.seen[1][0]["content"]


@DOCKER
def test_frozen_suite_and_runner_tampering_are_detected(tmp_path):
    ev = _env()[0]
    c, _, _, _ = _ctl(tmp_path, [_reply(_spec(GOOD, ev_id=ev.evidence_id))])
    c.prepare()
    good = _snap(tmp_path / "goodc")
    saved = dict(c.manifest)
    c.manifest["typed_runner4_sha256"] = "0" * 64  # in-memory manifest no longer matches the runner on disk
    assert c.verify(good, "p", hashlib.sha256(b"p").hexdigest(), lambda ws: True)["reason_codes"] == ["INTEGRITY_FAILURE"]
    c.manifest = saved
    mp = tmp_path / "w" / "frozen" / "manifest.json"
    mp.chmod(0o644)
    mp.write_text(mp.read_text().replace("trusted_expected_value", "trusted_expected_valuX"))
    assert c.verify(good, "p", hashlib.sha256(b"p").hexdigest(), lambda ws: True)["reason_codes"] == ["INTEGRITY_FAILURE"]
    with pytest.raises(Exception):  # noqa: B017, PT011
        c._chat([])  # generation is blocked after freezing


def test_provenance_of_the_new_version_is_disclosed():
    doc = (Path(__file__).resolve().parents[2] / "src/patchproof/ecv_next4/__init__.py").read_text()
    assert "informed by" in doc and "NOT used in the Phase 8 prospective campaign" in doc
    assert json.loads(json.dumps({"v": VERSION_4}))["v"] == "ecv-next-expressibility-0.4"


def test_version_manifest_verifies_and_pins_parents_and_frozen_files():
    from patchproof.ecv_next2 import protocol2
    from patchproof.ecv_next3 import protocol3
    from patchproof.ecv_next4 import protocol4

    assert protocol4.build() == protocol4.build() and protocol4.verify()["ok"]
    m = protocol4.build()
    assert m["parent_version"] == "ecv-next-controller-0.3" and set(m["parents"]) == {"ecv-next-diagnostics-0.1", "ecv-next-grounding-0.2", "ecv-next-controller-0.3"} and all(m["parents"].values())
    assert all(m["frozen_parent_file_sha256"].values()) and "doc_example" in m["rule_registry"]["rule_ids"] and m["rule_registry"]["consistency_errors"] == []
    assert "NOT used in the Phase 8 prospective campaign" in m["classification"] and "informed by the Phase 8 diagnostic failures" in m["design_provenance"]
    assert protocol2.verify()["ok"] and protocol3.verify()["ok"]  # parents unchanged
