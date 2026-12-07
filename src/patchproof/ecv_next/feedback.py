"""Structured, bounded correction feedback (ecv-next-feedback-1). Built only from codes, ids and registry-derived alternatives:
it never echoes model-generated text or any candidate patch content. Correction must happen before suite freezing (8.2C)."""

from __future__ import annotations

from typing import Any

from patchproof.ecv_next.diagnostics import SpecDiagnostic, sanitize
from patchproof.verification.capabilities import registry

FORMAT = "ecv-next-feedback-1"
MAX_ITEMS = 8


def _alternatives(codes: list[str], kind: str | None, c_evidence: list[str]) -> list[str]:
    r = registry()
    alt: list[str] = []
    if any(c.startswith("PRECONDITIONS_UNCHECKED") or "PRECONDITION_COVERAGE" in c for c in codes):
        alt.append("add precondition_checks using kinds: " + ", ".join(r["precondition_checks"]) + "; each must match the stated precondition")
    if any(c.startswith("DERIVATION") for c in codes):
        alt.append("copy oracle_derivation verbatim from one of these evidence ids: " + ", ".join(c_evidence[:6]))
    if any(c.startswith(("EVIDENCE_NOT_DOCUMENTATION", "IMPLEMENTATION_ONLY")) for c in codes):
        alt.append("cite documentation or public-test evidence, or omit the test")
    if kind == "unsupported_capability":
        alt.append("use only relation kinds: " + ", ".join(r["relation_kinds"]) + "; otherwise omit and list the constraint under unsupported_constraints")
    if kind in ("schema", "invalid_json"):
        alt.append("reply with one JSON object {\"tests\": [...], \"unsupported_constraints\": [...]} matching the schema")
    if kind == "duplicate":
        alt.append("use a new unique test_id")
    return alt[:4]


def build_correction_feedback(diags: list[SpecDiagnostic], coverage: list[dict[str, Any]], evidence_by_constraint: dict[str, list[str]]) -> dict[str, Any]:
    items = []
    for d in diags:
        if d.outcome == "ACCEPTED_FOR_BASELINE" or d.baseline_ok is True:
            continue
        items.append({"spec_id": d.spec_id, "stage": d.stage, "rejection_kind": d.rejection_kind, "reason_codes": [sanitize(c, 60) for c in d.reason_codes][:6],
                      "supported_alternatives": _alternatives(d.reason_codes, d.rejection_kind, evidence_by_constraint.get(d.constraint_id or "", []))})  # fmt: skip
    gaps = [{"constraint_id": r["constraint_id"], "classification": r["classification"], "reasons": [sanitize(x, 80) for x in r["reasons"]][:4]} for r in coverage if r["status"] == "required" and r["classification"] != "Covered"]
    return {"format": FORMAT, "items": items[:MAX_ITEMS], "required_constraints_without_coverage": gaps[:MAX_ITEMS], "truncated": len(items) > MAX_ITEMS, "note": "bounded reason codes only; one correction round at most, before suite freezing"}
