"""Compile a VALIDATED ecv-spec-2 specification into the trusted runner's payload and execute it in the restricted sandbox backend."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from patchproof.ecv_next2.grounding import Staged
from patchproof.ecv_next2.spec2 import Spec2

RUNNER = Path(__file__).with_name("typed_runner.py")


def compile_payload(spec: Spec2, staged: Staged) -> dict[str, Any]:
    if not staged.ok:
        raise ValueError("only fully validated specifications may be compiled")
    a = spec.assertion
    return {"module": spec.approved_module, "symbol": spec.approved_symbol, "inputs": staged.inputs, "actual": a.actual.model_dump(exclude_none=True), "relation": a.relation, "expected": staged.expected_value,
            "rel_tol": a.rel_tol or 1e-9, "abs_tol": a.abs_tol or 0.0}  # fmt: skip


def run_typed(payload: dict[str, Any], workspace: Path, work: Path, backend: Any, timeout_s: int = 60) -> dict[str, Any]:
    extra = work / "typed_spec"
    if extra.exists():
        shutil.rmtree(extra)
    extra.mkdir(parents=True)
    (extra / "spec.json").write_text(json.dumps(payload))
    shutil.copy(RUNNER, extra / "typed_runner.py")
    r = backend.run(["python", "/repro/typed_runner.py"], mount_dir=workspace, writable=False, timeout_s=timeout_s, extra_ro_mount=extra)
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        out = {"passed": False, "error": "NO_RESULT"}
    return {"exit_code": r.exit_code, "timed_out": r.timed_out, **out}
