"""Staged validation for ecv-next-expressibility-0.4.

Legacy rules are delegated UNCHANGED to the frozen `validate_spec2`. The new `doc_example` rule runs the same independent stages
(expression, module, evidence_identity, span, rule, derivation, preconditions, advisory_type) with stricter requirements:
documentation evidence only, exact span of one doctest call plus one literal output line, call and arguments identical to the specification,
constraint applicability, and an expected value that comes from the evidence span only (never from the baseline, never from the model)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from patchproof.ecv_next2.grounding import EXPR, MAX_SPAN, Staged, canon, validate_spec2
from patchproof.ecv_next2.spec2 import LITERAL_OPS, Spec2
from patchproof.ecv_next2.typed import ExprError, evaluate, validate_tree
from patchproof.ecv_next4 import registry4 as R
from patchproof.ecv_next4.docexample import DocExample, Reject, analyze, lit_node, strict_equal
from patchproof.evidence.constraints import Constraint, ExecutableStatus
from patchproof.verification.counterexamples import module_defines, module_file
from patchproof.verification.models import sha256_text

STAGES = ("expression", "module", "evidence_identity", "span", "rule", "derivation", "preconditions", "advisory_type")


def _literal_only(n: Any) -> bool:
    return n.op in LITERAL_OPS and all(_literal_only(c) for c in getattr(n, "items", []))


def _has_tuple(n: Any) -> bool:
    return n.op == "tuple" or any(_has_tuple(c) for c in getattr(n, "items", []))


def validate_spec4(spec: Spec2, con: Constraint, evidence: dict[str, Any], snapshot: Path, *, case_id: str, base_commit: str) -> Staged:  # noqa: PLR0911, PLR0912
    if not spec.grounding or spec.grounding[0].rule_id != R.DOC_RULE:
        return validate_spec2(spec, con, evidence, snapshot, case_id=case_id, base_commit=base_commit)
    st = Staged()
    for s in STAGES:
        st.stages[s] = "NOT_RUN"
    # ---- expression (static, before any evaluation)
    if len(spec.grounding) != 1:
        return st.fail("expression", "DOC_EXAMPLE_SINGLE_GROUNDING_REQUIRED")
    try:
        for n in spec.inputs:
            validate_tree(n, allow_result=False)
            if not _literal_only(n):
                raise ExprError("UNSUPPORTED_OPERATOR", "inputs must be literals")
            if _has_tuple(n):
                raise ExprError("DOC_EXAMPLE_TUPLE_INPUT_UNSUPPORTED")
        for n in spec.preconditions:
            validate_tree(n, allow_result=False)
        validate_tree(spec.assertion.actual, allow_result=True)
        if spec.assertion.expected is not None:
            validate_tree(spec.assertion.expected, allow_result=False)
        st.inputs = [evaluate(n, []) for n in spec.inputs]
        st.stages["expression"] = "OK"
    except ExprError as e:
        return st.fail("expression", e.code)
    if con.executable_status != ExecutableStatus.EXECUTABLE or con.conflict_status.value != "none":
        return st.fail("expression", "CONSTRAINT_NOT_EXECUTABLE")
    # ---- module / symbol resolution (frozen static helpers)
    mf = module_file(snapshot, spec.approved_module)
    if mf is None:
        return st.fail("module", "MODULE_NOT_IN_SNAPSHOT")
    if not module_defines(mf, spec.approved_symbol):
        return st.fail("module", "SYMBOL_NOT_DEFINED_IN_MODULE")
    st.stages["module"] = "OK"
    # ---- evidence identity: documentation only (issue text may show the buggy behavior; tests and code are not documentation)
    rec = spec.grounding[0]
    ev = evidence.get(rec.evidence_id)
    if ev is None or ev.item.case_id != case_id or ev.item.source.repo_commit != base_commit:
        return st.fail("evidence_identity", "EVIDENCE_NOT_FOUND")
    if rec.constraint_id != spec.constraint_id or rec.evidence_id not in con.evidence_ids:
        return st.fail("evidence_identity", "EVIDENCE_NOT_CITED_BY_CONSTRAINT")
    if sha256_text(ev.text) != rec.evidence_sha256:
        return st.fail("evidence_identity", "EVIDENCE_DIGEST_MISMATCH")
    if ev.trust != "documentation":
        return st.fail("evidence_identity", "DOC_EXAMPLE_REQUIRES_DOCUMENTATION_EVIDENCE" if ev.trust in ("public_issue", "public_test") else "IMPLEMENTATION_ONLY_EVIDENCE")
    st.stages["evidence_identity"] = "OK"
    # ---- span: extracted by the validator from the original evidence; the model's quote is never accepted
    if not (0 <= rec.span_start < rec.span_end <= len(ev.text)) or rec.span_end - rec.span_start > MAX_SPAN:
        return st.fail("span", "INVALID_EVIDENCE_SPAN")
    span = ev.text[rec.span_start : rec.span_end]
    if not span.strip():
        return st.fail("span", "INVALID_EVIDENCE_SPAN")
    st.stages["span"] = "OK"
    # ---- rule: strict static parse + applicability conditions
    parsed = analyze(span)
    if isinstance(parsed, Reject):
        return st.fail("rule", parsed.code)
    if not con.applicable_symbols:
        return st.fail("rule", "DOC_EXAMPLE_APPLICABILITY_MISSING")
    if spec.approved_symbol not in con.applicable_symbols:
        return st.fail("rule", "DOC_EXAMPLE_NOT_APPLICABLE_TO_CONSTRAINT")
    st.stages["rule"] = "OK"
    # ---- derivation: expected comes from the evidence span only; the call must be exactly the specified call
    return _derive(st, spec, parsed, evidence, rec)


def _derive(st: Staged, spec: Spec2, parsed: DocExample, evidence: dict[str, Any], rec: Any) -> Staged:  # noqa: PLR0911
    if parsed.symbol != spec.approved_symbol or not strict_equal(parsed.args, st.inputs):
        return st.fail("derivation", "DOC_EXAMPLE_CALL_MISMATCH")
    a = spec.assertion
    tree = lit_node(parsed.expected)
    if a.actual.op != "result" or a.relation != "eq":
        return st.fail("derivation", "DERIVATION_RULE_MISMATCH")
    if a.expected is not None and canon(a.expected) != json.dumps(EXPR.dump_python(EXPR.validate_python(tree), exclude_none=True), sort_keys=True):
        return st.fail("derivation", "DERIVATION_RULE_MISMATCH")
    try:
        st.expected_value = evaluate(EXPR.validate_python(tree), st.inputs)
    except ExprError as e:
        return st.fail("derivation", e.code)
    st.expected_tree = tree
    st.stages["derivation"] = "OK"
    # ---- executable preconditions: the rule requires none; any the model added must still be true
    try:
        for p in spec.preconditions:
            if evaluate(p, st.inputs) is not True:
                return st.fail("preconditions", "PRECONDITION_VIOLATED")
    except ExprError as e:
        return st.fail("preconditions", e.code)
    st.stages["preconditions"] = "OK"
    if spec.declared_result_type == "object":
        return st.fail("advisory_type", "EXPRESSION_TYPE_MISMATCH")
    st.stages["advisory_type"] = "OK"
    st.sources = len({getattr(evidence[rec.evidence_id].item, "provenance_group", rec.evidence_id)})
    return st

