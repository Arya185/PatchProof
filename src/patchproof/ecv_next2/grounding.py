"""Staged validation of an ecv-spec-2 specification. Every stage is independent: passing one never implies another passed.
Stages: expression, module, evidence_identity, span, rule, derivation, preconditions, advisory_type."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from patchproof.ecv_next2.rules import ACTUAL_SHAPE, RULES, SUPPORTED, UNCERTAIN
from patchproof.ecv_next2.spec2 import LITERAL_OPS, Spec2
from patchproof.ecv_next2.typed import (
    MEMBER_REGISTRY,
    Expr,
    ExprError,
    evaluate,
    is_num,
    validate_tree,
)
from patchproof.evidence.constraints import Constraint, ExecutableStatus
from patchproof.verification.counterexamples import module_defines, module_file
from patchproof.verification.models import sha256_text
from patchproof.verification.oracle_validation import DOC_TRUST

EXPR = TypeAdapter(Expr)
MAX_SPAN = 512


@dataclass
class Staged:
    stages: dict[str, str] = field(default_factory=dict)  # stage -> OK | FAIL | NOT_RUN
    codes: list[str] = field(default_factory=list)
    inputs: list[Any] | None = None
    expected_value: Any = None
    expected_tree: dict[str, Any] | None = None
    sources: int = 0

    def fail(self, stage: str, code: str) -> Staged:
        self.stages[stage] = "FAIL"
        self.codes.append(code)
        return self

    @property
    def ok(self) -> bool:
        return not self.codes and all(v == "OK" for v in self.stages.values())


def canon(node: Any) -> str:
    d = node.model_dump(exclude_none=True) if hasattr(node, "model_dump") else node
    return json.dumps(EXPR.dump_python(EXPR.validate_python(d), exclude_none=True), sort_keys=True)


def _literal_only(n: Any) -> bool:
    return n.op in LITERAL_OPS and all(_literal_only(c) for c in getattr(n, "items", []))


def validate_spec2(spec: Spec2, con: Constraint, evidence: dict[str, Any], snapshot: Path, *, case_id: str, base_commit: str) -> Staged:  # noqa: PLR0911, PLR0912
    st = Staged()
    for s in ("expression", "module", "evidence_identity", "span", "rule", "derivation", "preconditions", "advisory_type"):
        st.stages[s] = "NOT_RUN"
    # ---- expression stage (static, before any evaluation)
    try:
        for n in spec.inputs:
            validate_tree(n, allow_result=False)
            if not _literal_only(n):
                raise ExprError("UNSUPPORTED_OPERATOR", "inputs must be literals")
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
    # ---- evidence identity
    recs = spec.grounding
    rec = recs[0]
    ev = evidence.get(rec.evidence_id)
    if ev is None or ev.item.case_id != case_id or ev.item.source.repo_commit != base_commit:
        return st.fail("evidence_identity", "EVIDENCE_NOT_FOUND")
    if rec.constraint_id != spec.constraint_id or rec.evidence_id not in con.evidence_ids:
        return st.fail("evidence_identity", "EVIDENCE_NOT_CITED_BY_CONSTRAINT")
    if sha256_text(ev.text) != rec.evidence_sha256:
        return st.fail("evidence_identity", "EVIDENCE_DIGEST_MISMATCH")
    if ev.trust not in (DOC_TRUST | {"public_test"}):
        return st.fail("evidence_identity", "IMPLEMENTATION_ONLY_EVIDENCE")
    st.stages["evidence_identity"] = "OK"
    # ---- span (trusted extraction from the ORIGINAL evidence text; model quote text is never accepted)
    if not (0 <= rec.span_start < rec.span_end <= len(ev.text)) or rec.span_end - rec.span_start > MAX_SPAN:
        return st.fail("span", "INVALID_EVIDENCE_SPAN")
    span = ev.text[rec.span_start : rec.span_end]
    if not span.strip():
        return st.fail("span", "INVALID_EVIDENCE_SPAN")
    st.stages["span"] = "OK"
    # ---- behavioral rule vs the extracted span
    rule = RULES.get(rec.rule_id)
    if rule is None:
        return st.fail("rule", "RULE_NOT_SUPPORTED_BY_EVIDENCE")
    m = rule.match(re.sub(r"\s+", " ", span).strip(), rec.rule_params)  # whitespace collapsed, case preserved for literal rules
    if m.status == UNCERTAIN:
        return st.fail("rule", "RULE_GROUNDING_UNCERTAIN")
    if m.status != SUPPORTED:
        return st.fail("rule", "RULE_NOT_SUPPORTED_BY_EVIDENCE")
    st.stages["rule"] = "OK"
    # ---- derivation: expected value comes from trusted rule semantics; a model expression must equal it structurally
    try:
        tree = EXPR.dump_python(EXPR.validate_python(rule.expected(m.parsed or {}, st.inputs, spec.approved_symbol)), exclude_none=True)
    except ValueError as e:
        return st.fail("derivation", str(e) if str(e).isupper() else "DERIVATION_RULE_MISMATCH")
    except Exception:  # noqa: BLE001
        return st.fail("derivation", "DERIVATION_RULE_MISMATCH")
    if spec.assertion.expected is not None and canon(spec.assertion.expected) != json.dumps(tree, sort_keys=True):
        return st.fail("derivation", "DERIVATION_RULE_MISMATCH")
    shape = ACTUAL_SHAPE[rec.rule_id]
    a = spec.assertion.actual
    ok_shape = (shape == "result" and a.op == "result") or (shape == "member" and a.op == "member" and getattr(a, "name", "") in MEMBER_REGISTRY) or (shape == "len" and a.op == "len" and getattr(a.arg, "op", "") == "result")
    if not ok_shape or spec.assertion.relation not in ("eq", "approx"):
        return st.fail("derivation", "DERIVATION_RULE_MISMATCH")
    try:
        st.expected_value = evaluate(EXPR.validate_python(tree), st.inputs)
    except ExprError as e:
        return st.fail("derivation", e.code)
    st.expected_tree = tree
    st.stages["derivation"] = "OK"
    # ---- executable preconditions: those the rule requires must be present, evaluated and true; others must be true too
    have = {canon(p) for p in spec.preconditions}
    for req in rule.required_preconditions(m.parsed or {}):
        try:
            if not evaluate(EXPR.validate_python(req), st.inputs):
                return st.fail("preconditions", "RULE_PRECONDITION_VIOLATED")
        except ExprError as e:
            return st.fail("preconditions", e.code)
        if canon(req) not in have:
            return st.fail("preconditions", "PRECONDITIONS_MISSING_FOR_RULE")
    try:
        for p in spec.preconditions:
            if evaluate(p, st.inputs) is not True:
                return st.fail("preconditions", "PRECONDITION_VIOLATED")
    except ExprError as e:
        return st.fail("preconditions", e.code)
    st.stages["preconditions"] = "OK"
    # ---- advisory type check (never rewrites): a bare object result compared with a plain literal is a type mismatch
    if spec.declared_result_type == "object" and a.op == "result":
        return st.fail("advisory_type", "EXPRESSION_TYPE_MISMATCH")
    if shape == "member" and not is_num(st.expected_value) and not isinstance(st.expected_value, (str, bool)):
        return st.fail("advisory_type", "EXPRESSION_TYPE_MISMATCH")
    st.stages["advisory_type"] = "OK"
    st.sources = len({getattr(evidence[r.evidence_id].item, "provenance_group", r.evidence_id) for r in recs if r.evidence_id in evidence})
    return st


def independent_source_count(spec: Spec2, evidence: dict[str, Any]) -> int:
    """Distinct provenance groups: paraphrases of one source are not independent corroboration."""
    return len({getattr(evidence[r.evidence_id].item, "provenance_group", r.evidence_id) for r in spec.grounding if r.evidence_id in evidence})
