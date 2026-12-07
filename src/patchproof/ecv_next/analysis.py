"""Per-specification analysis built from the FROZEN validators (parse, validate_spec, validate_semantics) plus the existing product
precondition-coverage mapping. No parallel policy: every verdict below comes from an existing validator."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from patchproof.agent.actions import extract_json
from patchproof.ecv_next.diagnostics import SpecDiagnostic, sanitize, sha256_text
from patchproof.evidence.constraints import Constraint
from patchproof.product.ecv_adapter import assess_coverage
from patchproof.verification.counterexamples import (
    MAX_TESTS,
    CounterexampleSpec,
    SpecRejected,
    validate_spec,
)
from patchproof.verification.semantic_validation import validate_semantics

ORACLE_CODES = ("DERIVATION", "ORACLE", "EVIDENCE", "EXPECTED_LITERAL", "IMPLEMENTATION_ONLY", "ATTRIBUTE_NOT_IN", "PROPERTY_NOT_IN", "TYPE_NOT_IN", "INVARIANCE", "EXCEPTION_NOT_IN", "MATH_TEMPLATE")
CAPABILITY_CODES = ("EXCEPTION_NOT_ALLOWED", "MODULE_NOT_ALLOWED", "TYPE_NOT_ALLOWED", "INPUT_TYPE_NOT_ALLOWED", "METAMORPHIC_NEEDS", "RELATION_MISSING", "IN_SET_NEEDS", "LENGTH_NEEDS", "CONSTRAINT_NOT_EXECUTABLE")


@dataclass
class RoundAnalysis:
    round: int
    diagnostics: list[SpecDiagnostic] = field(default_factory=list)
    specs: list[CounterexampleSpec] = field(default_factory=list)  # passed every pre-baseline gate
    unsupported_reported: list[dict[str, str]] = field(default_factory=list)
    provider_output_sha256: str = ""


def _view(t: Any) -> dict[str, Any]:
    """Allowlisted view of a (possibly unparsed) spec item: short scalars only."""
    if not isinstance(t, dict):
        return {"item_type": type(t).__name__}
    rel = t.get("expected_relation") if isinstance(t.get("expected_relation"), dict) else {}
    return {"test_id": sanitize(t.get("test_id", "?"), 60), "constraint_id": sanitize(t.get("constraint_id", "?"), 40), "approved_symbol": sanitize(t.get("approved_symbol", "?"), 60), "test_category": sanitize(t.get("test_category", "?"), 30),
            "relation_kind": sanitize(rel.get("kind", "?"), 30), "oracle_kind": sanitize(t.get("oracle_kind", "?"), 40), "n_inputs": len(t["bounded_inputs"]) if isinstance(t.get("bounded_inputs"), list) else None,
            "n_precondition_checks": len(t["precondition_checks"]) if isinstance(t.get("precondition_checks"), list) else 0, "derivation_head": sanitize(t.get("oracle_derivation", ""), 100)}  # fmt: skip


def _digest(v: dict[str, Any]) -> str:
    return sha256_text(json.dumps(v, sort_keys=True))


def _kind(codes: list[str]) -> str:
    if any(c.startswith(ORACLE_CODES) for c in codes):
        return "oracle"
    return "semantic"


def analyze_round(raw: str, *, round_no: int, constraints: dict[str, Constraint], evidence: dict[str, Any], snapshot: Path, case_id: str, base_commit: str, seen_ids: set[str] | None = None) -> RoundAnalysis:
    ra = RoundAnalysis(round=round_no, provider_output_sha256=sha256_text(raw))
    seen = seen_ids if seen_ids is not None else set()
    out = ra.diagnostics

    def add(t: Any, *, stage: str, kind: str, codes: list[str], cid: str | None = None, **kw: Any) -> None:
        v = _view(t)
        c = constraints.get(cid or "")
        out.append(SpecDiagnostic(spec_id=str(v.get("test_id", "?"))[:60] or "?", round=round_no, constraint_id=cid, evidence_ids=[str(e)[:40] for e in (t.get("evidence_ids", []) if isinstance(t, dict) and isinstance(t.get("evidence_ids"), list) else [])][:8],
                                  classification=("required" if c is not None and c.definitive else "advisory" if c is not None else "unknown"), stage=stage, outcome="REJECTED" if stage != "accepted" else "ACCEPTED_FOR_BASELINE", rejection_kind=kind if stage != "accepted" else None,
                                  reason_codes=[sanitize(x, 60) for x in codes][:8], excerpt=sanitize(json.dumps(v, sort_keys=True)), spec_digest=_digest(v), provider_output_sha256=ra.provider_output_sha256, **kw))  # fmt: skip

    try:
        obj = extract_json(raw)
    except Exception:  # noqa: BLE001
        add({}, stage="invalid_json", kind="invalid_json", codes=["INVALID_JSON"])
        return ra
    tests = obj.get("tests") if isinstance(obj, dict) else None
    unsup = obj.get("unsupported_constraints") if isinstance(obj, dict) else None
    if isinstance(unsup, list):
        ra.unsupported_reported = [{"constraint_id": sanitize(u.get("constraint_id", "?"), 40), "reason": sanitize(u.get("reason", ""), 120)} for u in unsup[:8] if isinstance(u, dict)]
    if not isinstance(tests, list):
        add({}, stage="schema", kind="schema", codes=["INVALID_SCHEMA_MISSING_TESTS_LIST"])
        return ra
    for t in tests[:MAX_TESTS]:
        cid = t.get("constraint_id") if isinstance(t, dict) and isinstance(t.get("constraint_id"), str) else None
        try:
            spec = CounterexampleSpec.model_validate(t)
        except ValidationError as exc:
            e = exc.errors()[0]
            loc = ".".join(map(str, e["loc"]))
            cap = e["type"] in ("literal_error", "enum") and any(k in loc for k in ("expected_relation", "post", "transform", "oracle", "kind", "exception"))
            add(t, stage="capability" if cap else "schema", kind="unsupported_capability" if cap else "schema", codes=[f"INVALID_SPEC:{loc}"[:60]], cid=cid, unsupported_capabilities=[sanitize(loc, 60)] if cap else [])
            continue
        if spec.test_id in seen:
            add(t, stage="duplicate", kind="duplicate", codes=["DUPLICATE_TEST_ID"], cid=spec.constraint_id, schema_ok=True)
            continue
        seen.add(spec.test_id)
        try:
            validate_spec(spec, snapshot=snapshot, constraints=constraints)
        except SpecRejected as exc:
            cap = exc.code.startswith(CAPABILITY_CODES)
            add(t, stage="capability" if cap else _kind([exc.code]), kind="unsupported_capability" if cap else _kind([exc.code]), codes=[exc.code], cid=spec.constraint_id, schema_ok=True,
                unsupported_capabilities=[exc.code] if cap else [], oracle_grounding_failure=exc.code if exc.code.startswith(ORACLE_CODES) else None)  # fmt: skip
            continue
        con = constraints[spec.constraint_id]
        sem = validate_semantics(spec, con, evidence, case_id=case_id, base_commit=base_commit)
        codes = list(sem.reason_codes)
        cov = assess_coverage(spec, con)
        missing = [d.split(":", 1)[-1][:60] for d in cov.detail][:6] if cov.outcome in ("UNCOVERED", "UNSUPPORTED", "VIOLATED") else []
        if cov.outcome in ("UNCOVERED", "UNSUPPORTED", "VIOLATED"):
            codes.append(f"PRECONDITION_COVERAGE_{cov.outcome}")
        okc = sem.validation_status == "VALID" and cov.outcome in ("COVERED", "NOT_REQUIRED")
        if okc:
            add(t, stage="accepted", kind="", codes=[], cid=spec.constraint_id, schema_ok=True, semantic_ok=True, oracle_ok=True)
            ra.specs.append(spec)
            continue
        oracle_bad = any(c.startswith(ORACLE_CODES) for c in sem.reason_codes) or sem.oracle_validation_status != "VALID"
        stage = "oracle" if oracle_bad else ("coverage" if cov.outcome != "COVERED" and sem.validation_status == "VALID" else "semantic")
        kind = "oracle" if oracle_bad else "semantic"
        add(t, stage=stage, kind=kind if stage != "coverage" else "coverage_failure", codes=codes, cid=spec.constraint_id, schema_ok=True, semantic_ok=sem.validation_status == "VALID", oracle_ok=not oracle_bad, missing_preconditions=missing,
            unsupported_capabilities=(["precondition:" + m for m in missing] if cov.outcome == "UNSUPPORTED" else []), oracle_grounding_failure=next((c for c in sem.reason_codes if c.startswith(ORACLE_CODES)), None))  # fmt: skip
    return ra


def apply_baseline(diags: list[SpecDiagnostic], quarantine: list[dict[str, Any]], executed_ids: set[str]) -> None:
    """Fold the frozen parent's baseline results (policy_v11 quarantine entries with stage 'baseline') into the diagnostics."""
    bad = {q["test_id"]: q for q in quarantine if q.get("stage") == "baseline"}
    for d in diags:
        if d.outcome != "ACCEPTED_FOR_BASELINE":
            continue
        if d.spec_id in bad:
            d.baseline_ok, d.stage, d.outcome, d.rejection_kind = False, "baseline", "QUARANTINED", "baseline_failure"
            d.reason_codes = [sanitize(c, 60) for c in bad[d.spec_id].get("reason_codes", [])][:8]
        elif d.spec_id in executed_ids:
            d.baseline_ok = True
