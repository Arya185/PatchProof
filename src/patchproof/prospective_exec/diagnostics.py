"""Sanitized, write-once diagnostic persistence for the prospective evaluation (prospective-diagnostics-1).

Verifier diagnostics are built from the controller's existing in-memory records (`diags`, `correction`, `coverage()`) with explicit
allowlists. Nothing is inferred: values that cannot be derived are recorded as null / "UNAVAILABLE". Raw model output and the
model-derived `excerpt` field are never serialized (only the provider-output SHA-256 is kept). Persistence is atomic and write-once;
a failure to persist raises DiagnosticError, which callers must treat as an infrastructure/integrity problem.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "prospective-diagnostics-1"
MAX_BYTES = 262_144
MAX_SPECS = 64
MAX_IDS = 32
_NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,60}\.json$")
_ABS = re.compile(r"(?:/Users/|/home/|/private/|/var/folders/|/tmp/|[A-Za-z]:\\)")
_SECRET = re.compile(r"(?i)(sk-[A-Za-z0-9_-]{8,}|bearer\s+[A-Za-z0-9._-]{8,}|api[_-]?key\s*[:=]\s*\S+)")
STAGE_FIELDS = ("schema_outcome", "expression_outcome", "evidence_identity_outcome", "span_outcome", "rule_outcome", "derivation_outcome", "precondition_outcome")
# The controller records ONE placeholder diagnostic for a whole provider response that is not parseable JSON or has no tests list.
# That placeholder is a response-level failure, NOT a generated specification.
RESPONSE_LEVEL_CODES = frozenset({"INVALID_JSON", "INVALID_SCHEMA_MISSING_TESTS_LIST"})
ROW_KEYS = ("constraint_id", "classification", "status", "required", "spec_count", "specs", "covered", "unsupported", "bug_reproduction_covered", "regression_covered")


class DiagnosticError(RuntimeError):
    pass


def _s(v: Any, n: int = 80) -> str | None:
    if v is None:
        return None
    t = "".join(ch for ch in str(v) if ch.isprintable())[:n]
    return _SECRET.sub("[redacted]", t)


def _ids(xs: Any) -> list[str]:
    return [_s(x, 64) or "" for x in list(xs or [])[:MAX_IDS]]


def _row(r: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in ROW_KEYS:
        v = r.get(k)
        if isinstance(v, (bool, int)) or v is None:
            if k in r:
                out[k] = v
        elif isinstance(v, str):
            out[k] = _s(v, 64)
        elif isinstance(v, (list, tuple)):
            out[k] = [_s(x, 64) for x in v[:MAX_IDS] if isinstance(x, (str, int))]
    return out


def spec_record(d: Any) -> dict[str, Any]:
    """Explicit allowlist over a Spec2Diagnostic. `excerpt` (model-derived text) is deliberately excluded."""
    g = lambda name, default=None: getattr(d, name, default)  # noqa: E731
    return {
        "spec_id": _s(g("spec_id"), 64), "round": g("round"), "constraint_id": _s(g("constraint_id"), 64), "evidence_ids": _ids(g("evidence_ids")), "classification": _s(g("classification"), 24),
        "stages": {f: _s(g(f, "NOT_RUN"), 12) for f in STAGE_FIELDS}, "stage": _s(g("stage"), 32), "outcome": _s(g("outcome"), 32), "rejection_kind": _s(g("rejection_kind"), 40),
        "reason_codes": [_s(x, 64) for x in list(g("reason_codes", []) or [])[:6]], "unsupported_capabilities": [_s(x, 40) for x in list(g("unsupported_capabilities", []) or [])[:6]],
        "missing_preconditions": [_s(x, 40) for x in list(g("missing_preconditions", []) or [])[:6]], "oracle_grounding_failure": _s(g("oracle_grounding_failure"), 60),
        "schema_ok": g("schema_ok"), "semantic_ok": g("semantic_ok"), "oracle_ok": g("oracle_ok"), "baseline_ok": g("baseline_ok"), "quarantine_reason": _s(g("quarantine_reason"), 60),
        "correction_attempted": g("correction_attempted"), "correction_outcome": _s(g("correction_outcome"), 24), "spec_digest": _s(g("spec_digest"), 64), "provider_output_sha256": _s(g("provider_output_sha256"), 64),
        "response_level_failure": bool(set(list(g("reason_codes", []) or [])) & RESPONSE_LEVEL_CODES),
    }  # fmt: skip


def classify_funnel(specs: list[dict[str, Any]], freeze_status: str) -> dict[str, int]:
    """Distinguishes the failure classes the evaluation must tell apart. Counts only what the per-spec records support."""
    c = {"specification_validation_failure": 0, "grounding_failure": 0, "unsupported_capability": 0, "precondition_failure": 0, "baseline_infrastructure_failure": 0, "baseline_reproduction_failure": 0, "usable": 0}
    c["unparseable_or_invalid_response"] = 0
    for s in specs:
        codes = " ".join(s["reason_codes"]) + " " + (s["quarantine_reason"] or "")
        st = s["stages"]
        if s["response_level_failure"]:
            c["unparseable_or_invalid_response"] += 1
        elif s["baseline_ok"] is True:
            c["usable"] += 1
        elif s["unsupported_capabilities"] or s["rejection_kind"] == "unsupported_capability":
            c["unsupported_capability"] += 1
        elif "BASELINE_INFRASTRUCTURE_FAILURE" in codes:
            c["baseline_infrastructure_failure"] += 1
        elif s["outcome"] == "QUARANTINED":
            c["baseline_reproduction_failure"] += 1
        elif st["precondition_outcome"] == "FAIL" or s["missing_preconditions"]:
            c["precondition_failure"] += 1
        elif "FAIL" in (st["evidence_identity_outcome"], st["span_outcome"]) or s["oracle_grounding_failure"]:
            c["grounding_failure"] += 1
        elif s["outcome"] == "REJECTED":
            c["specification_validation_failure"] += 1
    c["incomplete_required_coverage"] = 1 if freeze_status == "FROZEN_INCOMPLETE_COVERAGE" else 0
    c["successful_freeze"] = 1 if freeze_status == "FROZEN" else 0
    return c


def build_verifier_diagnostics(ctl: Any, prep: dict[str, Any] | None, *, run_id: str, case_id: str, freeze: dict[str, Any]) -> dict[str, Any]:  # noqa: ANN401
    diags = list(getattr(ctl, "diags", []) or [])
    specs = [spec_record(d) for d in diags[:MAX_SPECS]]
    rounds: dict[int, dict[str, int]] = {}
    for s in specs:
        r = rounds.setdefault(int(s["round"] or 0), {"diagnostic_records": 0, "response_level_failures": 0, "specifications_generated": 0, "schema_valid": 0, "semantic_valid": 0, "grounded": 0, "usable": 0})
        r["diagnostic_records"] += 1
        r["response_level_failures"] += s["response_level_failure"]
        r["specifications_generated"] += not s["response_level_failure"]
        r["schema_valid"] += s["stages"]["schema_outcome"] == "OK"
        r["semantic_valid"] += s["semantic_ok"] is True
        r["grounded"] += s["stages"]["evidence_identity_outcome"] == "OK" and s["stages"]["span_outcome"] == "OK"
        r["usable"] += s["baseline_ok"] is True
    corr = getattr(ctl, "correction", {}) or {}
    cov = (prep or {}).get("coverage") or {}
    status = str(freeze.get("status"))
    out: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "protocol": _s(getattr(ctl, "PROTOCOL", None), 40), "run_id": _s(run_id, 60), "case_id": _s(case_id, 60), "label": "SANITIZED_VERIFIER_DIAGNOSTICS_NOT_MODEL_OUTPUT",
        "generation_requests": getattr(ctl, "requests", None), "correction_rounds": corr.get("requests"), "rounds": {str(k): v for k, v in sorted(rounds.items())},
        "totals": {"generation_responses": getattr(ctl, "requests", None), "diagnostic_records": len(diags), "response_level_failures": sum(r["response_level_failures"] for r in rounds.values()),
                   "specifications_generated": sum(r["specifications_generated"] for r in rounds.values()), "recorded_specs": len(specs), "specs_truncated": len(diags) > MAX_SPECS, "schema_valid": sum(r["schema_valid"] for r in rounds.values()),
                   "semantic_valid": sum(r["semantic_valid"] for r in rounds.values()), "grounded": sum(r["grounded"] for r in rounds.values()), "usable": sum(r["usable"] for r in rounds.values())},
        "correction_note": "counts below are the controller's own diagnostic-record counts (a response-level failure counts as one record); see totals for specification counts",
        "correction": {k: (corr.get(k) if not isinstance(corr.get(k), list) else _ids(corr.get(k))) for k in ("requests", "initial_generated", "initial_usable", "corrected_generated", "newly_usable", "final_usable", "remaining_uncovered") if k in corr},
        "specs": specs, "failure_classes": classify_funnel(specs, status),
        "coverage": {"required": _ids(cov.get("required")), "defect_required": _ids(cov.get("defect_required")), "required_uncovered": _ids(cov.get("required_uncovered")), "defect_uncovered": _ids(cov.get("defect_uncovered")),
                     "rows": [_row(r) for r in list(cov.get("rows", []))[:MAX_IDS]]} if cov else "UNAVAILABLE",
        "unsupported_reported": [{"constraint_id": _s(u.get("constraint_id"), 64)} for u in list(getattr(ctl, "unsupported", []) or [])[:MAX_IDS] if isinstance(u, dict)],
        "freeze": {"status": _s(status, 40), "reason": _s(freeze.get("reason"), 60), "suite_digest": _s(freeze.get("suite_digest"), 64)},
    }  # fmt: skip
    return out


def _check_dest(run_root: Path, name: str) -> Path:
    if not _NAME.fullmatch(name):
        raise DiagnosticError("illegal diagnostic file name")
    root = Path(run_root)
    if root.is_symlink():
        raise DiagnosticError("run root is a symlink")
    ddir = root / "diagnostics"
    if ddir.is_symlink():
        raise DiagnosticError("diagnostics directory is a symlink")
    try:
        ddir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise DiagnosticError(f"diagnostics directory unavailable: {type(exc).__name__}") from exc
    real = ddir.resolve()
    if root.resolve() not in real.parents:
        raise DiagnosticError("diagnostics directory escapes the run root")
    dest = real / name
    if dest.is_symlink() or dest.exists():
        raise DiagnosticError(f"diagnostic artifact already exists (write-once): {name}")
    return dest


def write_once(run_root: Path, name: str, obj: dict[str, Any]) -> dict[str, Any]:
    """Atomic write-once persistence. Returns {name, sha256, bytes}. Raises DiagnosticError on any problem (never silently skips)."""
    try:
        text = json.dumps(obj, indent=1, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise DiagnosticError(f"diagnostic not serializable: {type(exc).__name__}") from exc
    if _ABS.search(text):
        raise DiagnosticError("absolute host path in diagnostic")
    if _SECRET.search(text):
        raise DiagnosticError("credential-like text in diagnostic")
    data = text.encode()
    if len(data) > MAX_BYTES:
        raise DiagnosticError("diagnostic exceeds size limit")
    dest = _check_dest(Path(run_root), name)
    tmp = dest.with_name(f".{name}.{os.getpid()}.tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.link(tmp, dest)  # fails if dest exists: atomic write-once
        os.chmod(dest, 0o444)
    except FileExistsError as exc:
        raise DiagnosticError(f"diagnostic artifact already exists (write-once): {name}") from exc
    except OSError as exc:
        raise DiagnosticError(f"diagnostic persistence failed: {type(exc).__name__}") from exc
    finally:
        with __import__("contextlib").suppress(OSError):
            os.unlink(tmp)
    return {"name": name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def build_test_diagnostics(records: list[dict[str, Any]], *, run_id: str, profile: dict[str, Any]) -> dict[str, Any]:
    keep = ("label", "runner", "profile_sha256", "adapter_version", "targets", "classification", "detail", "duration_s", "output_sha256", "output_chars", "truncated", "parsed", "excerpt")
    return {"schema_version": SCHEMA_VERSION, "kind": "test_execution", "run_id": _s(run_id, 60), "profile": profile, "label": "UNTRUSTED_REPOSITORY_OUTPUT_SANITIZED_AND_BOUNDED_NOT_FED_BACK",
            "executions": [{k: r.get(k) for k in keep if k in r} for r in records[:64]], "executions_truncated": len(records) > 64}  # fmt: skip
