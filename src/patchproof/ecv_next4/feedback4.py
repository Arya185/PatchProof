"""Structured, bounded correction feedback (ecv-next-feedback-4) for ecv-next-expressibility-0.4.

It extends the frozen ecv_next feedback with guidance for the codes that feedback never covered (RULE_*, EVIDENCE_*, span, derivation, expression and
doc-example codes). It is DIAGNOSTIC only: hints contain code-derived templates and registry form placeholders, never expected outputs, never evidence
text, never model text and never a rewritten specification. The single correction round and every other limit are unchanged; no model call happens here."""

from __future__ import annotations

from typing import Any

from patchproof.ecv_next.diagnostics import SpecDiagnostic
from patchproof.ecv_next.feedback import build_correction_feedback
from patchproof.ecv_next2 import typed
from patchproof.ecv_next4 import registry4 as R

FORMAT = "ecv-next-feedback-4"
MAX_HINTS = 6
MAX_HINT_CHARS = 420


def _forms() -> list[str]:
    return [f"{r.rule_id}: {r.forms[0]}" for r in R.RULE_SPECS]


def hints_for(code: str) -> list[str]:  # noqa: PLR0911, PLR0912
    c = code.upper()
    if c == "RULE_NOT_SUPPORTED_BY_EVIDENCE":
        return ["the span you cited does not match the form of the rule_id you named, or that rule_id is not registered; shorten the span to ONE statement or example that matches exactly one registered form (see accepted_rule_forms) or name a different registered rule_id",
                "if no registered form fits this constraint's cited evidence, do not resend it: list the constraint under unsupported_constraints with a reason"]
    if c == "RULE_GROUNDING_UNCERTAIN":
        return ["the span contains negated, contradictory or alternative-definition wording (for example 'not', 'instead of', 'upper', 'either'); choose a span that states the behavior positively and unambiguously, or list the constraint as unsupported"]
    if c == "INVALID_EVIDENCE_SPAN":
        return ["span_start/span_end are Unicode code points, half-open [start,end), inside the evidence text, and at most " + str(R.SPAN_LIMIT) + " long; the span must not be empty or whitespace only"]
    if c == "EVIDENCE_DIGEST_MISMATCH":
        return ["copy evidence_sha256 exactly from the evidence block you cite"]
    if c in ("EVIDENCE_NOT_FOUND", "EVIDENCE_NOT_CITED_BY_CONSTRAINT"):
        return ["cite only evidence ids listed for that constraint in the constraints section"]
    if c == "IMPLEMENTATION_ONLY_EVIDENCE":
        return ["this evidence is implementation-derived and can never be an oracle source; cite documentation, public-issue or public-test evidence (documentation only for doc_example), or list the constraint as unsupported"]
    if c in ("PRECONDITIONS_MISSING_FOR_RULE", "RULE_PRECONDITION_VIOLATED", "PRECONDITION_VIOLATED"):
        return ["the cited rule requires specific executable preconditions (see accepted_rule_forms) and they must be true for your literal inputs; add the missing preconditions or change the inputs"]
    if c in ("DERIVATION_RULE_MISMATCH", "DERIVATION_MISSING"):
        return ["omit assertion.expected (the trusted rule builds it), keep the arguments identical to those named in the cited span, and use the actual-side shape the rule requires"]
    if c in ("UNSUPPORTED_OPERATOR", "EXPRESSION_LIMIT_EXCEEDED", "EXPRESSION_TYPE_MISMATCH", "CIRCULAR_ORACLE") or c.startswith("INVALID_SPEC"):
        return ["use only the expression nodes listed in the grammar (" + ", ".join(sorted({*typed.ARITH, *typed.AGG, *typed.CMP, *typed.PRED})) + ", list, tuple, arg, result on the actual side only); inputs are literals; the expected side never references result"]
    if c in ("MODULE_NOT_IN_SNAPSHOT", "SYMBOL_NOT_DEFINED_IN_MODULE"):
        return ["approved_module and approved_symbol must name a module file and a top-level definition that exist in the snapshot"]
    if c == "CONSTRAINT_NOT_EXECUTABLE":
        return ["this constraint is not executable under the supported capabilities; list it as unsupported instead of emitting a specification"]
    if c.startswith("DOC_EXAMPLE_"):
        return ["doc_example accepts a span that is exactly one doctest call line '>>> symbol(literal, ...)' plus exactly one output line (documentation evidence only); " + R.BY_ID[R.DOC_RULE].forms[1],
                R.BY_ID[R.DOC_RULE].forms[2], "reason code " + c + " names the first unsupported element; remove it, or list the constraint as unsupported"]
    if c in ("UNKNOWN_CONSTRAINT", "DUPLICATE_TEST_ID", "DUPLICATE_OF_RETAINED_SPEC"):
        return ["use only constraint ids from the constraints section and a new unique test_id"]
    return []


def build_correction_feedback4(diags: list[SpecDiagnostic], coverage: list[dict[str, Any]], evidence_by_constraint: dict[str, list[str]]) -> dict[str, Any]:
    fb = build_correction_feedback(diags, coverage, evidence_by_constraint)
    fb["format"] = FORMAT
    for item in fb["items"]:
        extra: list[str] = []
        for code in item["reason_codes"]:
            for h in hints_for(code):
                if h not in extra:
                    extra.append(h)
        merged = [*item.get("supported_alternatives", []), *extra]
        item["supported_alternatives"] = [h[:MAX_HINT_CHARS] for h in merged][:MAX_HINTS]
    fb["accepted_rule_forms"] = [f[:MAX_HINT_CHARS] for f in _forms()]
    fb["unsupported_reporting"] = "constraints whose cited evidence matches no registered rule form should be listed under unsupported_constraints with a reason; the verifier abstains on them rather than guessing"
    fb["note"] = "bounded diagnostic codes and registry templates only; no expected values, evidence text or model text; one correction round at most, before suite freezing"
    return fb
