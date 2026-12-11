"""Round analysis for ecv-next-expressibility-0.4: one diagnostic per generated specification, validated by `validate_spec4`.

This mirrors the frozen `ecv_next2.analyze2.analyze_round2` (which hard-wires `validate_spec2` and cannot be parameterized without editing a frozen
file); the only behavioral difference is the validator. It reuses the frozen diagnostic model and view helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from patchproof.agent.actions import extract_json
from patchproof.ecv_next.diagnostics import sanitize, sha256_text
from patchproof.ecv_next2.analyze2 import (
    MAX_TESTS,
    ORACLE_STAGES,
    SEMANTIC_STAGES,
    Round2,
    Spec2Diagnostic,
    _view,
)
from patchproof.ecv_next2.spec2 import Spec2
from patchproof.ecv_next4.grounding4 import validate_spec4
from patchproof.evidence.constraints import Constraint


def analyze_round4(raw: str, *, round_no: int, constraints: dict[str, Constraint], evidence: dict[str, Any], snapshot: Path, case_id: str, base_commit: str) -> Round2:  # noqa: PLR0912
    r = Round2(provider_output_sha256=sha256_text(raw))
    seen: set[str] = set()

    def diag(t: Any, **kw: Any) -> Spec2Diagnostic:
        v = _view(t)
        cid = v.get("constraint_id") if isinstance(v.get("constraint_id"), str) else None
        c = constraints.get(cid or "")
        d = Spec2Diagnostic(spec_id=str(v.get("test_id", "?")) or "?", round=round_no, constraint_id=cid, classification="required" if c is not None and c.definitive else "advisory" if c is not None else "unknown",
                            excerpt=sanitize(json.dumps(v, sort_keys=True)), spec_digest=sha256_text(json.dumps(v, sort_keys=True)), provider_output_sha256=r.provider_output_sha256, **kw)  # fmt: skip
        r.diagnostics.append(d)
        return d

    try:
        obj = extract_json(raw)
    except Exception:  # noqa: BLE001
        diag({}, stage="invalid_json", outcome="REJECTED", rejection_kind="invalid_json", reason_codes=["INVALID_JSON"], schema_outcome="FAIL")
        return r
    tests = obj.get("tests") if isinstance(obj, dict) else None
    if not isinstance(tests, list):
        diag({}, stage="schema", outcome="REJECTED", rejection_kind="schema", reason_codes=["INVALID_SCHEMA_MISSING_TESTS_LIST"], schema_outcome="FAIL")
        return r
    for t in tests[:MAX_TESTS]:
        try:
            spec = Spec2.model_validate(t)
        except ValidationError as exc:
            e = exc.errors()[0]
            unsup = e["type"] in ("union_tag_invalid", "union_tag_not_found") or "op" in e["loc"]
            diag(t, stage="capability" if unsup else "schema", outcome="REJECTED", rejection_kind="unsupported_capability" if unsup else "schema",
                 reason_codes=["UNSUPPORTED_OPERATOR" if unsup else f"INVALID_SPEC:{'.'.join(map(str, e['loc']))}"[:60]], unsupported_capabilities=[sanitize(".".join(map(str, e["loc"])), 60)] if unsup else [], schema_outcome="FAIL")  # fmt: skip
            continue
        if spec.test_id in seen:
            diag(t, stage="duplicate", outcome="REJECTED", rejection_kind="duplicate", reason_codes=["DUPLICATE_TEST_ID"], schema_ok=True, schema_outcome="OK")
            continue
        seen.add(spec.test_id)
        con = constraints.get(spec.constraint_id)
        if con is None:
            diag(t, stage="semantic", outcome="REJECTED", rejection_kind="semantic", reason_codes=["UNKNOWN_CONSTRAINT"], schema_ok=True, schema_outcome="OK")
            continue
        st = validate_spec4(spec, con, evidence, snapshot, case_id=case_id, base_commit=base_commit)
        s = st.stages
        sem_ok = all(s[x] == "OK" for x in SEMANTIC_STAGES)
        ora_ok = all(s[x] == "OK" for x in ORACLE_STAGES)
        failed = next((k for k, v in s.items() if v == "FAIL"), None)
        kw: dict[str, Any] = dict(evidence_ids=[g.evidence_id for g in spec.grounding], schema_ok=True, schema_outcome="OK", semantic_ok=sem_ok if failed else True, oracle_ok=ora_ok if failed else True,
                                  expression_outcome=s["expression"], evidence_identity_outcome=s["evidence_identity"], span_outcome=s["span"], rule_outcome=s["rule"], derivation_outcome=s["derivation"], precondition_outcome=s["preconditions"])  # fmt: skip
        if st.ok:
            diag(t, stage="accepted", outcome="ACCEPTED_FOR_BASELINE", **kw)
            r.validated.append((spec, st))
        else:
            orc = failed in ORACLE_STAGES
            diag(t, stage="oracle" if orc else "semantic", outcome="REJECTED", rejection_kind="oracle" if orc else "semantic", reason_codes=st.codes[:8], oracle_grounding_failure=st.codes[0] if orc else None,
                 quarantine_reason=st.codes[0], missing_preconditions=[st.codes[0]] if failed == "preconditions" else [], **kw)  # fmt: skip
    return r
