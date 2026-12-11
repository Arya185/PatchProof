"""ecv-next-expressibility-0.4 (Phase 9.1) targeted offline tests. Newly constructed benign fixtures only; no inference, no grading, no historical data.

Workstream A: registry/prompt/feedback consistency, explicit version selection, frozen-file integrity."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from patchproof.ecv_next import protocol as proto1
from patchproof.ecv_next.diagnostics import SpecDiagnostic
from patchproof.ecv_next2 import grounding, protocol2, rules, typed
from patchproof.ecv_next2.grounding import validate_spec2
from patchproof.ecv_next2.spec2 import Spec2
from patchproof.ecv_next3 import fixtures as fx
from patchproof.ecv_next3 import protocol3
from patchproof.ecv_next4 import VERSION_3, feedback4, prompt4, select_verifier
from patchproof.ecv_next4 import registry4 as R
from patchproof.evidence.constraints import ConfidenceCategory, Constraint, ExecutableStatus

ROOT = Path(__file__).resolve().parents[2]
PROSE_EVIDENCE_ID = "ev_prose"


def _constraint(cid: str, ev_ids: tuple[str, ...], symbols: tuple[str, ...] = ()) -> Constraint:
    return Constraint(constraint_id=cid, behavioral_statement="documented behavior statement", expected_behavior="documented expected behavior", evidence_ids=ev_ids, applicable_symbols=symbols,
                      confidence_category=ConfidenceCategory.EXPLICIT_DOCUMENTED, executable_status=ExecutableStatus.EXECUTABLE)


def _snapshot(tmp_path: Path) -> Path:
    (tmp_path / "pkg").mkdir(parents=True)
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "textutil.py").write_text("def slugify(s):\n    return s.lower().replace(' ', '-')\n")
    (tmp_path / "pkg" / "numutil.py").write_text("def clamp(v, lo, hi):\n    return max(lo, min(hi, v))\n")
    return tmp_path


# ------------------------------------------------------------------ registry / prompt consistency
def test_registry_descriptions_match_the_authoritative_matchers():
    assert R.consistency_errors() == []
    assert set(R.rule_ids()) == set(rules.RULES) | {R.DOC_RULE}


def test_prompt_is_generated_from_the_registry_and_typed_constants():
    t = prompt4.capability_text()
    for r in R.RULE_SPECS:
        assert r.rule_id in t and r.forms[0][:30] in t
    for op in (*typed.ARITH, *typed.AGG, *typed.CMP, *typed.PRED):
        assert op in t
    assert str(R.SPAN_LIMIT) in t and "unsupported_constraints" in t and "regression" in t.lower() and "abstains" in t
    assert "omit assertion.expected" in t and "never accepted as an oracle source" in t
    assert prompt4.capability_text() == t and prompt4.prompt_hash() == prompt4.prompt_hash()


def test_prompt_examples_are_generic_not_benchmark_cases():
    t = prompt4.capability_text().lower()
    for banned in ("sympy", "rational", "morse", "min()", "max()", "16886", "24562", "15809", "20590", "12419", "18199"):
        assert banned not in t


def test_prose_prompt_example_passes_the_real_validator(tmp_path):
    snap = _snapshot(tmp_path)
    ev = fx._ev("docs/text.md", R.GENERIC_PROSE_EVIDENCE, "documentation", "g_text")
    spec = prompt4.example_spec("prose", evidence_id=ev.evidence_id, constraint_id="con_p")
    spec["grounding"][0]["evidence_sha256"] = hashlib.sha256(ev.text.encode()).hexdigest()
    st = validate_spec2(Spec2.model_validate(spec), _constraint("con_p", (ev.evidence_id,)), {ev.evidence_id: ev}, snap, case_id=fx.CASE, base_commit=fx.SHA)
    assert st.ok, st.codes


def test_prompt_messages_hold_feedback_only_when_given():
    base = prompt4.build_messages([{"constraint_id": "c"}], [{"evidence_id": "e"}])
    assert "CORRECTION" not in base[1]["content"]
    with_fb = prompt4.build_messages([{"constraint_id": "c"}], [{"evidence_id": "e"}], {"format": "x"})
    assert "CORRECTION" in with_fb[1]["content"] and base[0] == with_fb[0]


# ------------------------------------------------------------------ structured feedback
RULE_STAGE_CODES = ["RULE_NOT_SUPPORTED_BY_EVIDENCE", "RULE_GROUNDING_UNCERTAIN", "INVALID_EVIDENCE_SPAN", "EVIDENCE_DIGEST_MISMATCH", "EVIDENCE_NOT_FOUND", "EVIDENCE_NOT_CITED_BY_CONSTRAINT", "IMPLEMENTATION_ONLY_EVIDENCE",
                    "PRECONDITIONS_MISSING_FOR_RULE", "RULE_PRECONDITION_VIOLATED", "DERIVATION_RULE_MISMATCH", "UNSUPPORTED_OPERATOR", "EXPRESSION_TYPE_MISMATCH", "MODULE_NOT_IN_SNAPSHOT", "SYMBOL_NOT_DEFINED_IN_MODULE",
                    "CONSTRAINT_NOT_EXECUTABLE", "DOC_EXAMPLE_UNSUPPORTED_ARGUMENT", "DUPLICATE_TEST_ID"]


def _diag(code: str, sid: str = "t1", kind: str = "oracle") -> SpecDiagnostic:
    return SpecDiagnostic(spec_id=sid, round=1, constraint_id="con_x", stage="oracle", outcome="REJECTED", rejection_kind=kind, reason_codes=[code], excerpt="SECRETEXPECTED42 never echoed", provider_output_sha256="0" * 64)


@pytest.mark.parametrize("code", RULE_STAGE_CODES)
def test_every_rule_stage_code_gets_guidance(code):
    assert feedback4.hints_for(code), code
    fb = feedback4.build_correction_feedback4([_diag(code)], [{"constraint_id": "con_x", "status": "required", "classification": "Invalid generated test", "reasons": [code]}], {"con_x": ["ev_1"]})
    assert fb["format"] == feedback4.FORMAT and fb["items"][0]["supported_alternatives"]
    assert len(fb["items"][0]["supported_alternatives"]) <= feedback4.MAX_HINTS


def test_the_frozen_feedback_has_no_guidance_for_rule_codes_but_the_new_one_does():
    from patchproof.ecv_next.feedback import build_correction_feedback

    old = build_correction_feedback([_diag("RULE_NOT_SUPPORTED_BY_EVIDENCE")], [], {"con_x": ["ev_1"]})
    assert old["items"][0]["supported_alternatives"] == []
    new = feedback4.build_correction_feedback4([_diag("RULE_NOT_SUPPORTED_BY_EVIDENCE")], [], {"con_x": ["ev_1"]})
    assert any("unsupported_constraints" in h for h in new["items"][0]["supported_alternatives"])


def test_feedback_is_diagnostic_only_and_never_manufactures_values():
    fb = feedback4.build_correction_feedback4([_diag(c, f"t{i}") for i, c in enumerate(RULE_STAGE_CODES)], [], {"con_x": ["ev_1"]})
    blob = json.dumps(fb)
    assert "SECRETEXPECTED42" not in blob and "expected_value" not in blob and '"tests"' not in blob
    assert len(fb["items"]) <= 8 and fb["truncated"] is True  # existing bound preserved (17 codes > 8 items)
    assert all(len(h) <= feedback4.MAX_HINT_CHARS for it in fb["items"] for h in it["supported_alternatives"])
    assert {f.split(":")[0] for f in fb["accepted_rule_forms"]} == set(R.rule_ids())


def test_feedback_does_not_add_model_calls_or_rounds():
    src = (ROOT / "src/patchproof/ecv_next4/feedback4.py").read_text()
    assert "llm" not in src.lower().replace("llm-free", "") and "chat(" not in src


# ------------------------------------------------------------------ explicit version selection and frozen integrity
def test_version_selection_is_explicit():
    with pytest.raises(ValueError):
        select_verifier("")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        select_verifier("ecv-next-controller-9.9")
    from patchproof.ecv_next3.controller3 import SuccessorController

    assert select_verifier(VERSION_3) is SuccessorController and SuccessorController.PROTOCOL == VERSION_3
    with pytest.raises(TypeError):
        select_verifier()  # type: ignore[call-arg]  # no implicit default


def test_frozen_verifier_protocol_manifests_still_verify():
    assert protocol2.verify()["ok"] and protocol3.verify()["ok"]
    assert hasattr(proto1, "PROTOCOL")


def test_stable_modules_do_not_import_the_new_package():
    for pkg in ("ecv_next", "ecv_next2", "ecv_next3", "compat_next", "budget_next", "product_next", "prospective_exec"):
        for p in (ROOT / "src/patchproof" / pkg).rglob("*.py"):
            assert "ecv_next4" not in p.read_text(), p


def test_registry_reuses_the_frozen_span_limit():
    assert R.SPAN_LIMIT == grounding.MAX_SPAN == 512
