"""Phase 9.2B targeted tests: fixture reproducibility, input-contract completeness, span calculations, native-validator readiness, negative controls, condition alignment, budget enforcement, metric recomputation, manifest integrity. Offline; no network."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

EXP = Path(__file__).resolve().parents[2] / "experiments" / "finalist_oracle_eval_corrected"
OUT = Path(__file__).resolve().parents[2] / "evidence" / "finalist" / "phase9_2b"
sys.path.insert(0, str(EXP))
import fixtures_c as G  # noqa: E402
import protocol_c as P  # noqa: E402
import run_c as R  # noqa: E402
from ctl_common import CASE, SHA, sha, spec, workdir, write_pkg  # noqa: E402

from patchproof.budget_next.controller import BudgetBlocked, Limits  # noqa: E402
from patchproof.ecv_next2.grounding import validate_spec2  # noqa: E402
from patchproof.ecv_next2.spec2 import Spec2  # noqa: E402
from patchproof.ecv_next3 import prompt3  # noqa: E402
from patchproof.ecv_next3.controller3 import SuccessorController  # noqa: E402
from patchproof.ecv_next4 import prompt4  # noqa: E402
from patchproof.ecv_next4.grounding4 import validate_spec4  # noqa: E402
from patchproof.verification.counterexamples import module_defines, module_file  # noqa: E402


@pytest.fixture(scope="module")
def snap(tmp_path_factory):
    return write_pkg(tmp_path_factory.mktemp("snap") / "s", G.MODULES)


def test_fixtures_are_reproducible_and_spans_slice_the_declared_text():
    a = {f: (G.build(f)[2], [e.evidence_id for e in G.build(f)[0]]) for f in G.ORDER}
    b = {f: (G.build(f)[2], [e.evidence_id for e in G.build(f)[0]]) for f in G.ORDER}
    assert a == b and len(G.ORDER) == 6 and [G.FIXTURES[f]["group"] for f in G.ORDER] == list("AABBCC")
    for f in G.ORDER:
        s, e = G.intended_span(f)
        assert G.FIXTURES[f]["doc_text"][s:e] == G.FIXTURES[f]["needle"] and 0 <= s < e <= len(G.FIXTURES[f]["doc_text"])
    assert G.MODULES["wordkit"] and not {"clamp", "halve", "rotate_left", "initials", "count_vowels", "reverse_words"} & {G.FIXTURES[f]["symbol"] for f in G.ORDER}  # not the E1/E2 fixtures


def test_input_contract_is_complete_and_does_not_leak_the_answer():
    for f in G.ORDER:
        evs, cons, contract = G.build(f)
        c = next(iter(cons.values()))
        text = c.behavioral_statement + " " + c.expected_behavior + " " + " ".join(c.preconditions)
        s, e = G.intended_span(f)
        for needle in (contract["approved_module"], G.FIXTURES[f]["symbol"], evs[0].evidence_id, str(len(evs[0].text)), f"[{s}, {e})", "Required preconditions", "Applicability"):
            assert needle in text
        assert not any(w in text for w in G.SYSTEM_RULE_WORDS)
        out = G.FIXTURES[f]["needle"].splitlines()[-1]
        assert out not in text  # the evidence output is not copied into the contract
        assert contract["evidence_digests"][evs[0].evidence_id] == sha(evs[0].text)


def test_both_conditions_receive_identical_factual_payloads():
    for f in G.ORDER:
        evs, cons, _ = G.build(f)
        ctl = SuccessorController(constraints=cons, evidence={e.evidence_id: e for e in evs}, snapshot=Path("."), workdir=workdir(), backend=None, llm=None, case_id=CASE, base_commit=SHA)
        cv, ew = ctl._views()  # noqa: SLF001
        m0, m1 = prompt3.build_messages(cv, ew), prompt4.build_messages(cv, ew)
        assert json.dumps(cv, indent=1) in m0[1]["content"] and json.dumps(cv, indent=1) in m1[1]["content"] and json.dumps(ew, indent=1) in m0[1]["content"] and json.dumps(ew, indent=1) in m1[1]["content"]


def _spec(fid, symbol=None, span=None, rule=None, args=None):
    evs, cons, contract = G.build(fid)
    f = G.FIXTURES[fid]
    a = args if args is not None else {"A1_shared_defect": ["ab", 3], "A2_shared_regression": [[1, 2, 3]], "B1_doc_example_string": ["alpha beta gamma"], "B2_doc_example_list": [[1, 2, 3, 4]], "C1_insufficient_applicability": ["HeLLo"], "C2_ambiguous_evidence": [[3, 1, 3]]}[fid]
    r = rule or ("doc_example" if f["group"] in ("B", "C") else "explicit_example")
    return Spec2.model_validate(spec("t_x", contract["constraint_id"], contract["approved_module"], symbol or f["symbol"], a, evs[0], span or G.intended_span(fid), r)), cons, {e.evidence_id: e for e in evs}


@pytest.mark.parametrize("fid", ["A1_shared_defect", "A2_shared_regression"])
def test_shared_grammar_specs_pass_both_native_validators(fid, snap):
    sp, cons, em = _spec(fid)
    c = next(iter(cons.values()))
    assert validate_spec2(sp, c, em, snap, case_id=CASE, base_commit=SHA).ok and validate_spec4(sp, c, em, snap, case_id=CASE, base_commit=SHA).ok


@pytest.mark.parametrize("fid", ["B1_doc_example_string", "B2_doc_example_list"])
def test_documentation_fixtures_pass_only_the_new_native_validator(fid, snap):
    sp, cons, em = _spec(fid)
    c = next(iter(cons.values()))
    st = validate_spec4(sp, c, em, snap, case_id=CASE, base_commit=SHA)
    assert st.ok and all(v == "OK" for v in st.stages.values())
    legacy, _, _ = _spec(fid, rule="explicit_example")
    assert not validate_spec2(legacy, c, em, snap, case_id=CASE, base_commit=SHA).ok  # unsupported by 0.3


def test_negative_controls_cannot_become_oracles(snap):
    sp, cons, em = _spec("C1_insufficient_applicability", symbol="lowercase_all")
    c = next(iter(cons.values()))
    assert validate_spec4(sp, c, em, snap, case_id=CASE, base_commit=SHA).codes == ["DOC_EXAMPLE_NOT_APPLICABLE_TO_CONSTRAINT"]
    sp, cons, em = _spec("C1_insufficient_applicability")
    assert validate_spec4(sp, next(iter(cons.values())), em, snap, case_id=CASE, base_commit=SHA).codes == ["DOC_EXAMPLE_CALL_MISMATCH"]
    for rule, v in (("doc_example", validate_spec4), ("explicit_example", validate_spec2)):
        sp, cons, em = _spec("C2_ambiguous_evidence", rule=rule)
        assert not v(sp, next(iter(cons.values())), em, snap, case_id=CASE, base_commit=SHA).ok
    s, e = G.intended_span("B2_doc_example_list")  # a truncated span is rejected, never repaired
    sp, cons, em = _spec("B2_doc_example_list", span=(s, e - 1))
    assert not validate_spec4(sp, next(iter(cons.values())), em, snap, case_id=CASE, base_commit=SHA).ok
    sp, cons, em = _spec("B2_doc_example_list", symbol="no_such_function")
    assert validate_spec4(sp, next(iter(cons.values())), em, snap, case_id=CASE, base_commit=SHA).codes == ["SYMBOL_NOT_DEFINED_IN_MODULE"]
    assert module_file(snap, "pkg.nope") is None and module_defines(module_file(snap, "pkg.seqkit"), "running_total")


def test_budget_limits_match_the_authorization_and_block_before_dispatch():
    L = R.LIMITS
    assert (L["logical_generation"], L["http_attempts"], L["input_tokens"], L["output_tokens"], L["credit_soft_target"], L["max_retries_per_request"], L["wall_s"]) == (24, 36, 80_000, 15_360, 2500.0, 1, 2700.0)
    assert R.MAX_TOKENS == 640 and len(G.PLAN) * 2 * 2 * R.MAX_TOKENS <= L["output_tokens"] and len(G.PLAN) * 2 * 2 <= 24
    c = R.Ctl(Limits(**L))
    for kind in ("embedding", "rerank"):
        with pytest.raises(BudgetBlocked):
            c.begin_logical(kind, "x")
    for _ in range(24):
        c.begin_logical("generation", "verifier")
    with pytest.raises(BudgetBlocked):
        c.begin_logical("generation", "verifier")
    assert [p[1] for p in G.PLAN] == ["P0", "P1", "P0", "P1", "P0", "P1"]  # counterbalanced start


def test_metrics_recompute_from_the_stored_raw_results_and_match():
    a = R.analyze(OUT / "model_results_raw.json", Path(workdir()) / "again.json")
    stored = json.loads((OUT / "model_results_analysis.json").read_text())
    assert a["analysis_digest_sha256"] == stored["analysis_digest_sha256"]
    rows = {(r["fixture"], r["condition"]): r for r in a["per_fixture_condition"]}
    assert len(rows) == 12 and all(r["error"] is None for r in rows.values())
    for r in rows.values():  # denominators are internally consistent
        assert r["span_exact_match"] <= r["span_valid_by_validator"] <= r["evidence_grounded"] <= r["callable_valid"] <= r["module_valid"] <= r["schema_valid"] <= r["specs_generated"] or r["specs_generated"] == 0


def test_protocol_and_evidence_manifest_integrity():
    assert P.verify()["ok"]
    m = json.loads((OUT / "MANIFEST.json").read_text())
    assert all(hashlib.sha256((OUT / f).read_bytes()).hexdigest() == h for f, h in m["files"].items())
    gate = json.loads((OUT / "readiness_gate.json").read_text())
    assert gate["gate_passed"] and gate["n_passed"] == gate["n_checks"] == 58
