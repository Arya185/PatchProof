"""Compile a VALIDATED specification into the ecv-next-expressibility-0.4 runner payload and execute it in the restricted sandbox backend."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from patchproof.ecv_next2.grounding import Staged
from patchproof.ecv_next2.spec2 import Spec2
from patchproof.ecv_next4 import registry4 as R

RUNNER = Path(__file__).with_name("typed_runner4.py")


def is_doc(spec: Spec2) -> bool:
    return bool(spec.grounding) and spec.grounding[0].rule_id == R.DOC_RULE


def compile_payload4(spec: Spec2, staged: Staged) -> dict[str, Any]:
    if not staged.ok:
        raise ValueError("only fully validated specifications may be compiled")
    a = spec.assertion
    p = {"module": spec.approved_module, "symbol": spec.approved_symbol, "inputs": staged.inputs, "actual": a.actual.model_dump(exclude_none=True), "relation": a.relation, "expected": staged.expected_value,
         "rel_tol": a.rel_tol or 1e-9, "abs_tol": a.abs_tol or 0.0}  # fmt: skip
    if is_doc(spec):
        p["compare"] = "strict_literal"
    return p


def payload_from_frozen(spec: Spec2, inputs: list[Any], expected: Any) -> dict[str, Any]:
    """Payload for a test restored from a frozen manifest (inputs and trusted expected value were stored at freeze time)."""
    a = spec.assertion
    p = {"module": spec.approved_module, "symbol": spec.approved_symbol, "inputs": inputs, "actual": a.actual.model_dump(exclude_none=True), "relation": a.relation, "expected": expected,
         "rel_tol": a.rel_tol or 1e-9, "abs_tol": a.abs_tol or 0.0}  # fmt: skip
    if is_doc(spec):
        p["compare"] = "strict_literal"
    return p


def run_typed4(payload: dict[str, Any], workspace: Path, work: Path, backend: Any, timeout_s: int = 60) -> dict[str, Any]:  # noqa: ANN401
    extra = work / "typed_spec"
    if extra.exists():
        shutil.rmtree(extra)
    extra.mkdir(parents=True)
    (extra / "spec.json").write_text(json.dumps(payload))
    shutil.copy(RUNNER, extra / "typed_runner4.py")
    r = backend.run(["python", "/repro/typed_runner4.py"], mount_dir=workspace, writable=False, timeout_s=timeout_s, extra_ro_mount=extra)
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        out = {"passed": False, "error": "NO_RESULT"}
    return {"exit_code": r.exit_code, "timed_out": r.timed_out, **out}
