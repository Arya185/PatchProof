"""api-1.5 worker entry: `python -m patchproof.api.worker_v15 <job_id>`. Successor jobs run ONLY through the budgeted runtime (one shared controller, guarded transport); a successor job without a verified
budget binding, or a runtime that is not budgeted, is refused before any execution. Stable jobs are delegated unchanged to worker_v14 / the stable worker."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import sys
from pathlib import Path
from typing import Any

from patchproof.api import worker as w
from patchproof.api.store import Store, atomic_write
from patchproof.api.worker_v14 import EngineBindingError, check_binding, run_job_v14
from patchproof.budget_next.controller import Limits
from patchproof.budget_next.runtime import ACTIVE, BudgetedSuccessorRuntime, limits_digest
from patchproof.config import Settings
from patchproof.product.case_factory import ProductCase
from patchproof.product.config import PROJECT_ROOT, ProductConfig
from patchproof.product.jobs import JobPaths
from patchproof.product_next import selector

BUDGET_SOURCES = ("src/patchproof/budget_next/controller.py", "src/patchproof/budget_next/transport.py", "src/patchproof/budget_next/runtime.py", "src/patchproof/api/worker_v15.py")
w.AUDIT_EVENT.update({("successor", "budget_configured"): "budget_configured"})


def budget_digest() -> str:
    import hashlib

    return hashlib.sha256(json.dumps({r: hashlib.sha256((PROJECT_ROOT / r).read_bytes()).hexdigest() for r in BUDGET_SOURCES} | {"limits": limits_digest(Limits())}, sort_keys=True).encode()).hexdigest()


class BudgetBindingError(RuntimeError):
    pass


def check_budget_binding(job_dir: Path) -> dict[str, str]:
    p = Path(job_dir) / "budget_binding.json"
    if not p.exists():
        raise BudgetBindingError("BUDGET_BINDING_MISSING")
    rec = json.loads(p.read_text())
    if rec.get("implementation_digest") != budget_digest() or rec.get("protocol") != "patchproof-next-budget-0.7":
        raise BudgetBindingError("BUDGET_DIGEST_MISMATCH")
    return rec


def write_binding_once(job_dir: Path) -> dict[str, str]:
    rec = {"protocol": "patchproof-next-budget-0.7", "implementation_digest": budget_digest()}
    p = Path(job_dir) / "budget_binding.json"
    if p.exists():
        if json.loads(p.read_text()) != rec:
            raise BudgetBindingError("job already bound to a different budget implementation")
        return rec
    p.write_text(json.dumps(rec, sort_keys=True))
    return rec


def _fail(store: Store, job_id: str, code: str) -> int:
    store.transition(job_id, "PREPARING", reason="worker started")
    store.transition(job_id, "FAILED", reason=code, failure=code)
    store.emit(job_id, "job_failed", reason=f"{code}; nothing executed")
    return 1


def run_job_v15(job_id: str, cfg: ProductConfig, settings: Settings | None = None, runtime_factory: Any = None) -> int:  # noqa: ANN401
    store = Store(cfg)
    d = cfg.jobs_dir / job_id
    try:
        sel = check_binding(d)
    except EngineBindingError:
        return _fail(store, job_id, "ENGINE_DIGEST_MISMATCH")
    if sel["selector"] == selector.STABLE:
        return run_job_v14(job_id, cfg, settings, runtime_factory)
    try:
        check_budget_binding(d)
    except BudgetBindingError as exc:
        return _fail(store, job_id, str(exc))
    paths = JobPaths(cfg, job_id)
    case = ProductCase.model_validate_json((paths.meta / "case.json").read_text())

    def factory() -> Any:  # noqa: ANN401
        rt = runtime_factory() if runtime_factory else BudgetedSuccessorRuntime(paths, case, settings or Settings())
        if not isinstance(rt, BudgetedSuccessorRuntime):
            raise BudgetBindingError("UNBUDGETED_RUNTIME_REJECTED")
        return rt

    store.emit(job_id, "engine_selected", engine="successor", budget_protocol="patchproof-next-budget-0.7")
    return w.run_job(job_id, cfg, settings, factory)


def main(argv: list[str]) -> int:
    job_id = argv[1]
    cfg = ProductConfig(storage_root=Path(os.environ["PATCHPROOF_PRODUCT_DIR"]))

    def on_term(signum: int, frame: Any) -> None:  # noqa: ANN401, ARG001
        for c in ACTIVE:
            c.cancel()  # no further provider dispatch after cancellation
        raise SystemExit(143)

    signal.signal(signal.SIGTERM, on_term)
    try:
        return run_job_v15(job_id, cfg)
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
