"""ecv-next-grounding-0.2: typed expressions, structured grounding, rules, runner. Scripted responses and synthetic fixtures only."""

import json
import shutil

import pytest
from pydantic import TypeAdapter

from patchproof.ecv_next.coverage import constraint_coverage
from patchproof.ecv_next2 import protocol2
from patchproof.ecv_next2.analyze2 import analyze_round2
from patchproof.ecv_next2.execute import compile_payload, run_typed
from patchproof.ecv_next2.grounding import independent_source_count, validate_spec2
from patchproof.ecv_next2.rules import RULES
from patchproof.ecv_next2.spec2 import Spec2
from patchproof.ecv_next2.typed import (
    MAX_DEPTH,
    MAX_NODES,
    Expr,
    ExprError,
    evaluate,
    validate_tree,
)
from patchproof.evidence.constraints import ConfidenceCategory, Constraint, ExecutableStatus
from patchproof.tools.docker_backend import DockerBackend, docker_available, image_present
from patchproof.verification.models import sha256_text
from tests.unit.test_phase31 import CASE, SHA, evid

T = TypeAdapter(Expr)
EVEN = "For an even-length sorted sequence, the median is the arithmetic mean of the two middle elements."
ODD = "For an odd-length sequence, the median is the middle element."
E_EVEN = evid("docs/stats.md", EVEN, "documentation", "g_doc")
E_ODD = evid("docs/odd.md", ODD, "documentation", "g_doc2")
E_IMPL = evid("pkg/stats.py", "def median(x):\n    return x[len(x) // 2]\n", "type_definition", "g_impl")
EVID = {e.evidence_id: e for e in (E_EVEN, E_ODD, E_IMPL)}


def lst(xs):
    return {"op": "list", "items": [{"op": "int", "value": x} for x in xs]}


def pre(op):
    return {"op": op, "arg": {"op": "arg", "index": 0}}


def con(*evs, cat=ConfidenceCategory.EXPLICIT_DOCUMENTED):
    return Constraint(constraint_id="con_1", behavioral_statement="stmt", expected_behavior="expected behaviour", evidence_ids=tuple(e.evidence_id for e in evs), confidence_category=cat, executable_status=ExecutableStatus.EXECUTABLE)


def grounding(ev=E_EVEN, rule="median_even", text=None, start=0, end=None, digest=None):
    t = text if text is not None else ev.text
    return {"evidence_id": ev.evidence_id, "evidence_sha256": digest or sha256_text(ev.text), "span_start": start, "span_end": end or len(t), "constraint_id": "con_1", "rule_id": rule, "rule_params": {}}


def spec(xs=(1, 2, 3, 4), pres=("nonempty", "all_numeric", "even_length", "sorted"), **kw):
    d = {"spec_version": "ecv-spec-2", "test_id": "t1_median", "constraint_id": "con_1", "approved_module": "pkg.stats", "approved_symbol": "median", "inputs": [lst(xs)], "preconditions": [pre(p) for p in pres],
         "assertion": {"relation": "eq", "actual": {"op": "result"}}, "grounding": [grounding()]}
    d.update(kw)
    return d


@pytest.fixture
def snap(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg/__init__.py").write_text("")
    (tmp_path / "pkg/stats.py").write_text("def median(x):\n    return x[len(x) // 2]\n")
    return tmp_path


def validate(snap, d, c=None):
    s = Spec2.model_validate(d)
    return validate_spec2(s, c or con(E_EVEN, E_ODD, E_IMPL), EVID, snap, case_id=CASE, base_commit=SHA)


# ---- 1-12 expression language
def test_01_valid_typed_expressions():
    assert evaluate(T.validate_python({"op": "div", "left": {"op": "add", "left": {"op": "int", "value": 2}, "right": {"op": "int", "value": 3}}, "right": {"op": "int", "value": 2}}), []) == 2.5
    assert evaluate(T.validate_python({"op": "mean", "arg": lst([1, 2, 3, 4])}), []) == 2.5
    assert evaluate(T.validate_python({"op": "approx", "left": {"op": "float", "value": 0.1}, "right": {"op": "float", "value": 0.1000000001}}), []) is True
    assert evaluate(T.validate_python({"op": "and", "args": [pre("even_length"), pre("sorted")]}), [[1, 2]]) is True
    assert evaluate(T.validate_python({"op": "index", "seq": lst([5, 6, 7]), "idx": {"op": "int", "value": -1}}), []) == 7


@pytest.mark.parametrize("node,code", [
    ({"op": "add", "left": {"op": "int", "value": 1}, "right": {"op": "str", "value": "a"}}, "EXPRESSION_TYPE_MISMATCH"),
    ({"op": "add", "left": {"op": "bool", "value": True}, "right": {"op": "int", "value": 1}}, "EXPRESSION_TYPE_MISMATCH"),
    ({"op": "div", "left": {"op": "int", "value": 1}, "right": {"op": "int", "value": 0}}, "DIVISION_BY_ZERO"),
    ({"op": "index", "seq": lst([1]), "idx": {"op": "int", "value": 5}}, "INVALID_INDEX"),
    ({"op": "mean", "arg": lst([])}, "EMPTY_AGGREGATION"),
    ({"op": "mul", "left": {"op": "int", "value": 10**9}, "right": {"op": "int", "value": 10**9}}, "EXPRESSION_LIMIT_EXCEEDED"),
])
def test_02_08_09_10_runtime_errors_fail_closed(node, code):
    with pytest.raises(ExprError) as e:
        evaluate(T.validate_python(node), [])
    assert e.value.code == code


def test_09_nonfinite_numbers_rejected():
    from patchproof.ecv_next2.typed import Float

    with pytest.raises(ExprError) as e:
        evaluate(Float(op="float", value=float("inf")), [])
    assert e.value.code == "NONFINITE_NUMBER"


def test_03_04_unknown_operators_and_fields_rejected(snap):
    for bad in ({"op": "eval", "value": "1+1"}, {"op": "import", "name": "os"}, {"op": "exec"}, {"op": "int", "value": 1, "extra": 1}):
        with pytest.raises(Exception):  # noqa: B017, PT011
            T.validate_python(bad)
    raw = json.dumps({"tests": [spec(inputs=[{"op": "eval", "value": "__import__('os')"}])]})
    r = analyze_round2(raw, round_no=1, constraints={"con_1": con(E_EVEN)}, evidence=EVID, snapshot=snap, case_id=CASE, base_commit=SHA)
    assert r.diagnostics[0].rejection_kind == "unsupported_capability" and "UNSUPPORTED_OPERATOR" in r.diagnostics[0].reason_codes and not r.validated
    r = analyze_round2(json.dumps({"tests": [{**spec(), "surprise": 1}]}), round_no=1, constraints={"con_1": con(E_EVEN)}, evidence=EVID, snapshot=snap, case_id=CASE, base_commit=SHA)
    assert r.diagnostics[0].rejection_kind == "schema"


def test_05_06_limits():
    deep = {"op": "int", "value": 1}
    for _ in range(MAX_DEPTH + 1):
        deep = {"op": "add", "left": deep, "right": {"op": "int", "value": 1}}
    with pytest.raises(ExprError) as e:
        validate_tree(T.validate_python(deep), allow_result=False)
    assert e.value.code == "EXPRESSION_LIMIT_EXCEEDED"
    wide = {"op": "list", "items": [{"op": "list", "items": [{"op": "int", "value": i} for i in range(20)]} for _ in range(4)]}
    assert MAX_NODES < 1 + 4 * 21
    with pytest.raises(ExprError):
        validate_tree(T.validate_python(wide), allow_result=False)


def test_07_oversized_collection_rejected_by_schema():
    with pytest.raises(Exception):  # noqa: B017, PT011
        T.validate_python(lst(range(200)))


def test_11_arbitrary_member_access_rejected():
    for name in ("__class__", "__dict__", "real", "__import__"):
        with pytest.raises(ExprError) as e:
            validate_tree(T.validate_python({"op": "member", "obj": {"op": "result"}, "name": name}), allow_result=True)
        assert e.value.code == "UNSUPPORTED_OPERATOR"
    with pytest.raises(ExprError):
        validate_tree(T.validate_python({"op": "member", "obj": lst([1]), "name": "name"}), allow_result=True)


def test_12_code_text_in_data_is_inert():
    node = T.validate_python({"op": "eq", "left": {"op": "str", "value": "__import__('os').system('x')"}, "right": {"op": "str", "value": "__import__('os').system('x')"}})
    assert evaluate(node, []) is True  # it is just a string


def test_13_circular_oracle_rejected(snap):
    d = spec()
    d["assertion"]["expected"] = {"op": "result"}
    with pytest.raises(ExprError):
        validate_tree(Spec2.model_validate(d).assertion.expected, allow_result=False)
    s = validate(snap, d) if False else None
    assert s is None
    st = validate_spec2(Spec2.model_validate(d), con(E_EVEN), EVID, snap, case_id=CASE, base_commit=SHA)
    assert st.codes == ["CIRCULAR_ORACLE"] and st.stages["expression"] == "FAIL"


# ---- 14-21 grounding
def test_14_20_valid_grounded_derivation_expected_not_in_evidence(snap):
    st = validate(snap, spec())
    assert st.ok and st.expected_value == 2.5 and "2.5" not in EVEN
    assert all(v == "OK" for v in st.stages.values())
    # model may supply the expression, but only if structurally identical to the trusted rule construction
    d = spec()
    d["assertion"]["expected"] = st.expected_tree
    assert validate(snap, d).ok


def test_15_16_invalid_span_and_digest(snap):
    assert validate(snap, spec(grounding=[grounding(start=5, end=5)])).codes == ["INVALID_EVIDENCE_SPAN"]
    assert validate(snap, spec(grounding=[grounding(end=len(EVEN) + 50)])).codes == ["INVALID_EVIDENCE_SPAN"]
    assert validate(snap, spec(grounding=[grounding(digest="0" * 64)])).codes == ["EVIDENCE_DIGEST_MISMATCH"]
    s = validate(snap, spec(grounding=[grounding(start=len(EVEN) - 12, end=len(EVEN))]))  # span that does not contain the rule
    assert s.codes == ["RULE_NOT_SUPPORTED_BY_EVIDENCE"] and s.stages["span"] == "OK" and s.stages["rule"] == "FAIL"


def test_17_unsupported_rule_and_evidence_identity(snap):
    assert validate(snap, spec(grounding=[grounding(rule="geometric_mean")])).codes == ["RULE_NOT_SUPPORTED_BY_EVIDENCE"]
    assert validate(snap, spec(grounding=[grounding(ev=E_IMPL)])).codes == ["IMPLEMENTATION_ONLY_EVIDENCE"]
    other = con(E_ODD)
    assert validate(snap, spec(), other).codes == ["EVIDENCE_NOT_CITED_BY_CONSTRAINT"]
    assert validate(snap, spec(grounding=[{**grounding(), "evidence_id": "ev_missing"}])).codes == ["EVIDENCE_NOT_FOUND"]


@pytest.mark.parametrize("text", [
    "For an even-length sorted sequence, the median is NOT the arithmetic mean of the two middle elements.",
    "For an even-length sequence, the median is the larger of the two middle elements.",
    "The median of an even-length sequence was incorrectly computed as the arithmetic mean of the two middle elements.",
])
def test_18_negated_or_contradictory_evidence_is_uncertain(snap, text):
    ev = evid("docs/x.md", text, "documentation", "g_x")
    evm = {**EVID, ev.evidence_id: ev}
    s = Spec2.model_validate(spec(grounding=[grounding(ev=ev)]))
    st = validate_spec2(s, con(ev), evm, snap, case_id=CASE, base_commit=SHA)
    assert st.codes == ["RULE_GROUNDING_UNCERTAIN"]


def test_19_unrelated_evidence_with_valid_arithmetic_fails(snap):
    ev = evid("docs/y.md", "This module provides helper functions for statistics.", "documentation", "g_y")
    evm = {**EVID, ev.evidence_id: ev}
    st = validate_spec2(Spec2.model_validate(spec(grounding=[grounding(ev=ev)])), con(ev), evm, snap, case_id=CASE, base_commit=SHA)
    assert st.codes == ["RULE_NOT_SUPPORTED_BY_EVIDENCE"]


def test_21_incorrect_or_laundered_derivation_fails(snap):
    d = spec()
    d["assertion"]["expected"] = {"op": "int", "value": 3}  # the (wrong) value the buggy code returns
    assert validate(snap, d).codes == ["DERIVATION_RULE_MISMATCH"]
    d["assertion"]["expected"] = {"op": "div", "left": {"op": "int", "value": 5}, "right": {"op": "int", "value": 2}}  # equal value, different construction
    assert validate(snap, d).codes == ["DERIVATION_RULE_MISMATCH"]
    # odd-length rule cited for an even-length example: rule/input mismatch fails closed
    d2 = spec(grounding=[grounding(ev=E_ODD, rule="median_odd")])
    assert validate(snap, d2).codes == ["RULE_PRECONDITION_VIOLATED"] or validate(snap, d2).codes == ["DERIVATION_RULE_MISMATCH"]
    # a valid rule cannot carry an unrelated actual-side shape
    d3 = spec()
    d3["assertion"]["actual"] = {"op": "len", "arg": {"op": "result"}}
    assert validate(snap, d3).codes == ["DERIVATION_RULE_MISMATCH"]


def test_22_missing_and_violated_preconditions(snap):
    assert validate(snap, spec(pres=("nonempty", "all_numeric", "even_length"))).codes == ["PRECONDITIONS_MISSING_FOR_RULE"]  # sorted required by the cited text
    assert validate(snap, spec(xs=(1, 2, 3), pres=("nonempty", "all_numeric", "even_length", "sorted"))).codes in (["RULE_PRECONDITION_VIOLATED"], ["DERIVATION_RULE_MISMATCH"], ["RULE_PRECONDITION_VIOLATED"])
    assert validate(snap, spec(xs=(4, 3, 2, 1))).codes in (["RULE_PRECONDITION_VIOLATED"], ["PRECONDITION_VIOLATED"])


def test_23_24_advisory_object_comparison_and_registered_member(snap):
    sym_ev = evid("docs/sym.md", "Symbol('s').name is 's'.", "documentation", "g_sym")
    evm = {**EVID, sym_ev.evidence_id: sym_ev}
    (snap / "pkg/sym.py").write_text("class Symbol:\n    pass\n")
    base = {"spec_version": "ecv-spec-2", "test_id": "t2_name", "constraint_id": "con_1", "approved_module": "pkg.sym", "approved_symbol": "Symbol", "inputs": [{"op": "str", "value": "s"}], "preconditions": [],
            "assertion": {"relation": "eq", "actual": {"op": "member", "obj": {"op": "result"}, "name": "name"}}, "grounding": [grounding(ev=sym_ev, rule="member_value")], "declared_result_type": "object"}
    c = con(sym_ev)
    assert validate_spec2(Spec2.model_validate(base), c, evm, snap, case_id=CASE, base_commit=SHA).ok  # registered member compared with the grounded value
    bad = {**base, "assertion": {"relation": "eq", "actual": {"op": "result"}}}  # object compared directly with a string
    st = validate_spec2(Spec2.model_validate(bad), c, evm, snap, case_id=CASE, base_commit=SHA)
    assert st.codes in (["EXPRESSION_TYPE_MISMATCH"], ["DERIVATION_RULE_MISMATCH"])  # never silently rewritten
    unreg = {**base, "assertion": {"relation": "eq", "actual": {"op": "member", "obj": {"op": "result"}, "name": "__class__"}}}
    assert validate_spec2(Spec2.model_validate(unreg), c, evm, snap, case_id=CASE, base_commit=SHA).codes == ["UNSUPPORTED_OPERATOR"]


def test_independent_sources_are_provenance_groups_not_paraphrases(snap):
    para = evid("docs/para.md", EVEN + " ", "documentation", "g_doc")  # same provenance group
    evm = {**EVID, para.evidence_id: para}
    s = Spec2.model_validate(spec(grounding=[grounding(), grounding(ev=para)]))
    assert independent_source_count(s, evm) == 1


def test_rule_registry_is_narrow():
    assert set(RULES) == {"median_even", "median_odd", "mean_all", "explicit_example", "member_value", "length_equals"}
    ex = RULES["explicit_example"].match("for example, f([1, 2]) returns 3.", {})
    assert ex.status == "SUPPORTED" and ex.parsed["args"] == [[1, 2]] and ex.parsed["value"] == 3
    assert RULES["explicit_example"].match("f([1, 2]) usually returns three", {}).status == "UNSUPPORTED"


# ---- diagnostics / coverage integration (8.2A)
def test_diagnostics_stage_outcomes_and_coverage_requirements(snap):
    raw = json.dumps({"tests": [spec(), {**spec(), "test_id": "t3_bad", "grounding": [grounding(digest="1" * 64)]}]})
    r = analyze_round2(raw, round_no=1, constraints={"con_1": con(E_EVEN)}, evidence=EVID, snapshot=snap, case_id=CASE, base_commit=SHA)
    ok, bad = r.diagnostics
    assert ok.outcome == "ACCEPTED_FOR_BASELINE" and ok.expression_outcome == "OK" and ok.evidence_identity_outcome == "OK" and ok.baseline_ok is None and len(r.validated) == 1  # not baseline-executable, not frozen
    assert bad.reason_codes == ["EVIDENCE_DIGEST_MISMATCH"] and bad.evidence_identity_outcome == "FAIL" and bad.span_outcome == "NOT_RUN" and bad.rejection_kind == "oracle" and bad.quarantine_reason == "EVIDENCE_DIGEST_MISMATCH"
    cov = constraint_coverage({"con_1": con(E_EVEN)}, r.diagnostics)[0]
    assert cov["classification"] == "Uncovered" and "BASELINE_NOT_EXECUTED" in cov["reasons"][0]  # validation alone is not coverage
    ok.baseline_ok = True
    assert constraint_coverage({"con_1": con(E_EVEN)}, r.diagnostics)[0]["classification"] == "Covered"


def test_25_historical_behaviour_preserved():
    from patchproof.verification.counterexamples import (
        CounterexampleSpec,  # frozen schema untouched
    )

    assert "expected_relation" in CounterexampleSpec.model_fields and "assertion" not in CounterexampleSpec.model_fields


def test_protocol_manifest():
    v = protocol2.verify()
    assert v["ok"], v
    m = json.loads(protocol2.PATH.read_text())
    assert m["protocol"] == "ecv-next-grounding-0.2" and "DEVELOPMENT-ONLY" in m["classification"] and m["parent"]["protocol"] == "ecv-next-diagnostics-0.1" and m["limits"]["max_depth"] == 8


# ---- real restricted sandbox execution of validated typed specs (synthetic fixtures; scripted, not a live repair)
DOCKER = pytest.mark.skipif(not docker_available()[0] or not image_present(__import__("patchproof.config", fromlist=["Settings"]).Settings(_env_file=None).sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")


@DOCKER
def test_typed_spec_runs_in_sandbox_baseline_fails_candidate_passes(snap, tmp_path):
    from patchproof.config import Settings

    be = DockerBackend(Settings(_env_file=None).sandbox_image, workspace_root=tmp_path, forbidden_roots=[], extra_mount_root=tmp_path)
    ws = {n: tmp_path / n for n in ("buggy", "fixed", "wrong")}
    code = {"buggy": "def median(x):\n    return sorted(x)[len(x) // 2]\n", "fixed": "def median(x):\n    s = sorted(x)\n    n = len(s)\n    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2\n", "wrong": "def median(x):\n    return max(x)\n"}
    for n, p in ws.items():
        (p / "pkg").mkdir(parents=True)
        (p / "pkg/__init__.py").write_text("")
        (p / "pkg/stats.py").write_text(code[n])
    st = validate(snap, spec())
    payload = compile_payload(Spec2.model_validate(spec()), st)
    res = {n: run_typed(payload, p, tmp_path / f"w_{n}", be) for n, p in ws.items()}
    assert payload["expected"] == 2.5 and res["buggy"]["passed"] is False and res["fixed"]["passed"] is True and res["wrong"]["passed"] is False
    # regression behaviour (odd length) stays distinguishable: passes on the buggy baseline AND the fixed candidate
    odd = spec(xs=(1, 2, 3), pres=("nonempty", "all_numeric", "odd_length"), grounding=[grounding(ev=E_ODD, rule="median_odd")])
    st2 = validate(snap, odd)
    assert st2.ok and st2.expected_value == 2
    p2 = compile_payload(Spec2.model_validate(odd), st2)
    assert run_typed(p2, ws["buggy"], tmp_path / "wo1", be)["passed"] is True and run_typed(p2, ws["fixed"], tmp_path / "wo2", be)["passed"] is True
    with pytest.raises(ValueError):  # an unvalidated specification cannot be compiled
        compile_payload(Spec2.model_validate(spec(grounding=[grounding(digest="0" * 64)])), validate(snap, spec(grounding=[grounding(digest="0" * 64)])))
    shutil.rmtree(tmp_path, ignore_errors=True)
