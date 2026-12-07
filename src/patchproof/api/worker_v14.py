"""api-1.4 worker entry: `python -m patchproof.api.worker_v14 <job_id>`. Reads the job's PERSISTED engine selection, verifies the implementation digest, then dispatches to the stable
worker (unchanged) or the successor runtime. A job never changes engine; a digest mismatch fails the job before any execution."""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path
from typing import Any

from patchproof.api import worker as w
from patchproof.api.store import Store, atomic_write
from patchproof.config import Settings
from patchproof.product.case_factory import ProductCase
from patchproof.product.config import ProductConfig
from patchproof.product.jobs import JobPaths
from patchproof.product_next import selector

# Successor progress events come from REAL audit events emitted by the successor runtime at the moment they occur (only if they occur).
w.AUDIT_EVENT.update({("successor", "structural_expansion"): "structural_expansion_completed", ("successor", "ecv_verified"): "ecv_verification_completed", ("successor", "revision_requested"): "revision_requested",
                      ("successor", "mutation_verified"): "mutation_verification_completed", ("successor", "final_decision"): "final_decision", ("ecv", "verification_correction"): "verification_correction"})  # fmt: skip


class EngineBindingError(RuntimeError):
    pass


def check_binding(job_dir: Path) -> dict[str, str]:
    rec = selector.load(job_dir)
    if rec["selector"] not in selector.SELECTORS or rec["implementation_digest"] != selector.implementation_digest(rec["selector"]):
        raise EngineBindingError("ENGINE_DIGEST_MISMATCH")
    return rec


def run_job_v14(job_id: str, cfg: ProductConfig, settings: Settings | None = None, runtime_factory: Any = None) -> int:
    store = Store(cfg)
    try:
        sel = check_binding(cfg.jobs_dir / job_id)
    except EngineBindingError as exc:
        store.transition(job_id, "PREPARING", reason="worker started")
        store.transition(job_id, "FAILED", reason=str(exc), failure="ENGINE_DIGEST_MISMATCH")
        store.emit(job_id, "job_failed", reason="engine implementation digest mismatch; nothing executed")
        return 1
    if sel["selector"] == selector.STABLE:
        return w.run_job(job_id, cfg, settings, runtime_factory)
    paths = JobPaths(cfg, job_id)
    case = ProductCase.model_validate_json((paths.meta / "case.json").read_text())
    from patchproof.product_next.job_runtime import SuccessorProductRuntime

    factory = runtime_factory or (lambda: SuccessorProductRuntime(paths, case, settings or Settings(), mode="sie", live=True, max_output_tokens=15_000, max_requests=40, max_seconds=600, max_credits=8000))
    store.emit(job_id, "engine_selected", engine=sel["selector"], protocol=sel["protocol"], implementation_digest=sel["implementation_digest"][:16])
    return w.run_job(job_id, cfg, settings, factory)


def main(argv: list[str]) -> int:
    job_id = argv[1]
    cfg = ProductConfig(storage_root=Path(os.environ["PATCHPROOF_PRODUCT_DIR"]))
    try:
        return run_job_v14(job_id, cfg)
    except BaseException as exc:  # noqa: BLE001
        store = Store(cfg)
        with contextlib.suppress(Exception):
            if store.read_job(job_id)["state"] not in ("CANCELLING", "CANCELLED", "COMPLETED", "FAILED"):
                store.transition(job_id, "FAILED", reason=type(exc).__name__, failure="WORKER_ERROR")
                store.emit(job_id, "job_failed", reason=f"worker error: {type(exc).__name__}")
        atomic_write(cfg.jobs_dir / job_id / "worker_error.json", {"error": type(exc).__name__, "detail": str(exc)[:300]})
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
