"""Deterministic constraint coverage report. A schema-valid spec is never counted as verified coverage; an advisory test never covers
another constraint; thresholds are NOT changed (the frozen decision policy still decides)."""

from __future__ import annotations

from typing import Any

from patchproof.ecv_next.diagnostics import SpecDiagnostic
from patchproof.evidence.constraints import Constraint, ExecutableStatus

COVERED, UNCOVERED, UNSUPPORTED, INVALID, INSUFFICIENT = "Covered", "Uncovered", "Unsupported", "Invalid generated test", "Insufficient evidence"
INSUFFICIENT_CODES = ("EVIDENCE_NOT_DOCUMENTATION", "IMPLEMENTATION_ONLY_EVIDENCE", "EVIDENCE_NOT_PUBLIC_TEST", "DERIVATION_MISSING")


def constraint_coverage(constraints: dict[str, Constraint], diags: list[SpecDiagnostic], unsupported_reported: list[dict[str, str]] | None = None) -> list[dict[str, Any]]:
    rep_unsup = {u["constraint_id"] for u in (unsupported_reported or [])}
    rows = []
    for cid, c in constraints.items():
        mine = [d for d in diags if d.constraint_id == cid]
        required = bool(c.definitive and c.executable_status == ExecutableStatus.EXECUTABLE)
        gen = [d.spec_id for d in mine]
        sch = [d.spec_id for d in mine if d.schema_ok]
        sem = [d.spec_id for d in mine if d.semantic_ok]
        ora = [d.spec_id for d in mine if d.oracle_ok]
        base = [d.spec_id for d in mine if d.baseline_ok is True]
        # a spec counts only if it cites evidence the constraint itself cites (no borrowed support)
        genuine = [d for d in mine if d.baseline_ok is True and d.oracle_ok and d.semantic_ok and set(d.evidence_ids) <= set(c.evidence_ids)]
        reasons: list[str] = []
        if genuine:
            cls = COVERED
        elif c.executable_status != ExecutableStatus.EXECUTABLE:
            cls, reasons = UNSUPPORTED, ["constraint is not executable under the supported capabilities"]
        elif cid in rep_unsup or (mine and all(d.rejection_kind == "unsupported_capability" for d in mine)):
            cls, reasons = UNSUPPORTED, sorted({u for d in mine for u in d.unsupported_capabilities})[:6] or ["reported unsupported by the generator"]
        elif not c.evidence_ids:
            cls, reasons = INSUFFICIENT, ["constraint cites no evidence"]
        elif not mine:
            cls, reasons = UNCOVERED, ["no specification generated"]
        elif any(code.startswith(INSUFFICIENT_CODES) for d in mine for code in d.reason_codes) and not any(d.semantic_ok and d.oracle_ok for d in mine):
            cls, reasons = INSUFFICIENT, sorted({code for d in mine for code in d.reason_codes})[:6]
        elif any(d.outcome == "ACCEPTED_FOR_BASELINE" and d.baseline_ok is None for d in mine):
            cls, reasons = UNCOVERED, ["BASELINE_NOT_EXECUTED (schema, semantic and oracle gates passed; not verified coverage yet)"]
        else:
            cls, reasons = INVALID, sorted({code for d in mine for code in d.reason_codes})[:6]
        rows.append({"constraint_id": cid, "status": "required" if required else "advisory", "evidence_ids": list(c.evidence_ids)[:8], "generated": gen, "schema_valid": sch, "semantically_valid": sem, "oracle_grounded": ora, "baseline_executable": base,
                     "classification": cls, "reasons": reasons})  # fmt: skip
    return rows
