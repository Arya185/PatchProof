"""ecv-next-diagnostics-0.1: scripted responses only, synthetic evidence, no inference, no held-out data."""

import json
from typing import get_args

import pytest

from patchproof.ecv_next import prompt as nprompt
from patchproof.ecv_next import protocol as nproto
from patchproof.ecv_next.analysis import analyze_round
from patchproof.ecv_next.coverage import constraint_coverage
from patchproof.ecv_next.diagnostics import MAX_EXCERPT, MAX_JSON_BYTES, DiagnosticSink, sanitize
from patchproof.ecv_next.feedback import build_correction_feedback
from patchproof.evidence.constraints import ConfidenceCategory
from patchproof.verification.capabilities import registry
from patchproof.verification.counterexamples import build_spec_messages, parse_specs
from patchproof.verification.models import PreconditionCheck
from tests.unit.test_phase31 import CASE, EVMAP, ISSUE, SHA, constraint, spec

NOSECRET = "sk-DUMMYSECRET1234567890"


@pytest.fixture
def snap(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg/__init__.py").write_text("")
    (tmp_path / "pkg/f.py").write_text("def f(x):\n    return sorted(x)\n")
    return tmp_path


def item(**kw):
    s = spec(**kw)
    return json.loads(s.model_dump_json(exclude_none=True)) if not kw.get("_raw") else kw


def run(snap, tests, constraints=None, unsupported=None, round_no=1, raw=None):
    cons = constraints or {"con_1": constraint()}
    body = raw if raw is not None else json.dumps({"tests": tests, **({"unsupported_constraints": unsupported} if unsupported else {})})
    return analyze_round(body, round_no=round_no, constraints=cons, evidence=EVMAP, snapshot=snap, case_id=CASE, base_commit=SHA)


def first(ra):
    return ra.diagnostics[0]


GOOD_PRE = [{"kind": "arg_type", "arg": 0, "type": "list"}, {"kind": "arg_nonempty", "arg": 0}]


def test_1_missing_required_precondition_is_rejected_with_reason(snap):
    c = {"con_1": constraint(preconditions=("input is a non-empty list",))}
    d = first(run(snap, [item()], c))
    assert d.outcome == "REJECTED" and "PRECONDITIONS_UNCHECKED_REQUIRED" in d.reason_codes and d.classification == "required" and d.missing_preconditions


def test_2_unrelated_executable_precondition_does_not_satisfy_requirement(snap):
    c = {"con_1": constraint(preconditions=("input is sorted",))}
    d = first(run(snap, [item(precondition_checks=[{"kind": "arg_nonempty", "arg": 0}])], c))
    assert d.outcome == "REJECTED" and d.stage == "coverage" and d.rejection_kind == "coverage_failure" and any("PRECONDITION_COVERAGE_UNCOVERED" in x for x in d.reason_codes)


def test_3_supported_and_mapped_precondition_passes(snap):
    c = {"con_1": constraint(preconditions=("input is a non-empty list",))}
    ra = run(snap, [item(precondition_checks=GOOD_PRE)], c)
    assert first(ra).outcome == "ACCEPTED_FOR_BASELINE" and first(ra).stage == "accepted" and len(ra.specs) == 1 and first(ra).baseline_ok is None


def test_4_unsupported_capability_is_classified(snap):
    bad = item()
    bad["expected_relation"] = {"kind": "symbolic_equivalence", "expected": 1}
    d = first(run(snap, [bad]))
    assert d.rejection_kind == "unsupported_capability" and d.stage == "capability" and d.unsupported_capabilities


def test_5_incorrect_evidence_reference_is_an_oracle_rejection(snap):
    d = first(run(snap, [item(oracle_evidence_ids=["ev_does_not_exist"])]))
    assert d.outcome == "REJECTED" and d.rejection_kind == "oracle" and "ORACLE_EVIDENCE_FABRICATED_OR_FOREIGN" in d.reason_codes


def test_6_unsupported_oracle_derivation_records_grounding_failure(snap):
    d = first(run(snap, [item(oracle_derivation="f of anything is magically sorted forever")]))
    assert d.rejection_kind == "oracle" and d.oracle_grounding_failure == "DERIVATION_NOT_IN_EVIDENCE" and d.oracle_ok is False


def test_7_advisory_classification_comes_from_constraint_not_model(snap):
    c = {"con_1": constraint(cat=ConfidenceCategory.INFERRED_FROM_IMPLEMENTATION)}
    d = first(run(snap, [item(oracle_derivation="not in evidence at all")], c))
    assert d.classification == "advisory" and d.outcome == "REJECTED"


def test_8_duplicate_specification(snap):
    ra = run(snap, [item(), item()])
    assert [x.rejection_kind for x in ra.diagnostics] == [None, "duplicate"] and ra.diagnostics[1].stage == "duplicate" and len(ra.specs) == 1


def test_9_required_constraint_coverage_classifications(snap):
    cons = {"con_1": constraint()}
    # no usable spec at all
    ra = run(snap, [])
    cov = constraint_coverage(cons, ra.diagnostics)[0]
    assert cov["status"] == "required" and cov["classification"] == "Uncovered"
    # schema-valid but oracle-invalid: NOT coverage
    ra = run(snap, [item(oracle_derivation="not stated anywhere in the evidence")])
    cov = constraint_coverage(cons, ra.diagnostics)[0]
    assert cov["classification"] == "Invalid generated test" and cov["schema_valid"] == ["t1_x"] and cov["oracle_grounded"] == []
    # accepted for baseline but baseline not executed: still not verified coverage
    ra = run(snap, [item()])
    assert constraint_coverage(cons, ra.diagnostics)[0]["classification"] == "Uncovered" and "BASELINE_NOT_EXECUTED" in constraint_coverage(cons, ra.diagnostics)[0]["reasons"][0]
    ra.diagnostics[0].baseline_ok = True
    assert constraint_coverage(cons, ra.diagnostics)[0]["classification"] == "Covered"
    # reported unsupported
    assert constraint_coverage(cons, [], [{"constraint_id": "con_1", "reason": "needs symbolic matrices"}])[0]["classification"] == "Unsupported"
    # insufficient evidence (only implementation evidence for a documented literal)
    ra = run(snap, [item(evidence_ids=[ISSUE.evidence_id], oracle_evidence_ids=[ISSUE.evidence_id], oracle_derivation="")])
    assert constraint_coverage(cons, ra.diagnostics)[0]["classification"] in ("Insufficient evidence", "Invalid generated test")


def test_9b_borrowed_or_advisory_spec_does_not_cover_another_constraint(snap):
    other = constraint(cat=ConfidenceCategory.INFERRED_FROM_IMPLEMENTATION).model_copy(update={"constraint_id": "con_2"})
    cons = {"con_1": constraint(), "con_2": other}
    ra = run(snap, [item()], cons)
    ra.diagnostics[0].baseline_ok = True
    rows = {r["constraint_id"]: r for r in constraint_coverage(cons, ra.diagnostics)}
    assert rows["con_1"]["classification"] == "Covered" and rows["con_2"]["classification"] == "Uncovered" and rows["con_2"]["status"] == "advisory"


def test_10_diagnostics_contain_no_planted_secret_or_host_path(snap):
    bad = item(oracle_derivation=f"leak {NOSECRET} api_key=ZZZ /Users/someone/secret/file.txt HOME=/root")
    ra = run(snap, [bad])
    blob = json.dumps(ra.diagnostics[0].model_dump())
    assert NOSECRET not in blob and "/Users/someone" not in blob and "api_key=ZZZ" not in blob and "HOME=/root" not in blob
    assert len(ra.diagnostics[0].excerpt) <= MAX_EXCERPT and ra.diagnostics[0].provider_output_sha256 != ra.diagnostics[0].spec_digest
    assert sanitize("x" * 1000) == "x" * MAX_EXCERPT


def test_10b_invalid_json_and_schema_failures_are_distinguished(snap):
    assert first(run(snap, [], raw="not json")).rejection_kind == "invalid_json"
    assert first(run(snap, [], raw=json.dumps({"nope": 1}))).rejection_kind == "schema"
    d = first(run(snap, [], raw=json.dumps({"tests": [{"test_id": "t9_x"}]})))
    assert d.rejection_kind == "schema" and d.stage == "schema"


def test_11_diagnostics_are_bounded(snap):
    many = [{**item(), "test_id": f"t{i:03d}_x"} for i in range(40)]
    ra = run(snap, many)
    assert len(ra.diagnostics) == 12  # the frozen parser cap (MAX_TESTS) bounds a round
    sink = DiagnosticSink()
    for _ in range(10):  # more rounds of output than the sink keeps
        sink.add_round(ra.diagnostics, {"provider_output_sha256": ra.provider_output_sha256})
    out = sink.to_dict()
    assert len(out["specs"]) <= 64 and out["truncated"] is True and len(json.dumps(out)) <= MAX_JSON_BYTES and all(len(x["excerpt"]) <= MAX_EXCERPT for x in out["specs"])


def test_12_historical_behaviour_is_preserved(snap):
    # frozen prompt and parser are unchanged by the successor; the successor only adds
    base = build_spec_messages([constraint()], [], v11=True)
    assert "ECV SUCCESSOR RULES" not in base[0]["content"]
    res = parse_specs(json.dumps({"tests": [item()]}), snapshot=snap, constraints=[constraint()])
    assert len(res.specs) == 1 and not res.rejected
    assert len(run(snap, [item()]).specs) == 1  # same verdict through the successor analysis


def test_prompt_matches_validator_and_registry():
    g = nprompt.successor_guidance()
    r = registry()
    kinds = list(get_args(PreconditionCheck.model_fields["kind"].annotation))
    assert kinds == r["precondition_checks"] and all(k in g for k in kinds)
    assert "MANDATORY" in g and "unsupported_constraints" in g and "VERBATIM" in g and "REQUIRED vs ADVISORY" in g
    assert all(u in g for u in r["unsupported"]) and r["version"] and "is not optional" in g
    assert "optional" not in g.replace("is not optional", "").replace("(not optional", "")
    msgs = nprompt.build_successor_messages([constraint()], [], feedback={"format": "x"})
    assert "ECV SUCCESSOR RULES" in msgs[0]["content"] and "CORRECTION FEEDBACK" in msgs[1]["content"]


def test_correction_feedback_is_structured_bounded_and_model_text_free(snap):
    c = {"con_1": constraint(preconditions=("input is sorted",))}
    ra = run(snap, [item(precondition_checks=[{"kind": "arg_nonempty", "arg": 0}], oracle_derivation=f"SECRETTEXT {NOSECRET}")], c)
    fb = build_correction_feedback(ra.diagnostics, constraint_coverage(c, ra.diagnostics), {"con_1": list(c["con_1"].evidence_ids)})
    s = json.dumps(fb)
    assert fb["format"] == "ecv-next-feedback-1" and fb["items"][0]["supported_alternatives"] and "SECRETTEXT" not in s and NOSECRET not in s and "diff --git" not in s
    assert len(fb["items"]) <= 8 and fb["required_constraints_without_coverage"][0]["classification"] != "Covered"
    import inspect

    assert "patch" not in " ".join(inspect.signature(build_correction_feedback).parameters)  # no candidate content can enter


def test_successor_protocol_manifest():
    v = nproto.verify()
    assert v["ok"], v
    m = json.loads(nproto.PATH.read_text())
    assert m["protocol"] == "ecv-next-diagnostics-0.1" and "DEVELOPMENT-ONLY" in m["classification"] and m["historical_parent"]["protocol"] == "ecv-protocol-1.2.1"
