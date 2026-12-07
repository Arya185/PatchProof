"""Trusted job worker: `python -m patchproof.api.worker <job_id>` (own process group; allowlisted environment).

Runs the unmodified ProductRuntime. Progress events come from actual stage completions (observed through the report's stage list)
and from the job's real audit log; nothing is simulated. Never started automatically by API startup.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

from patchproof.api.store import Store, atomic_write
from patchproof.config import Settings
from patchproof.product.case_factory import ProductCase
from patchproof.product.config import ProductConfig
from patchproof.product.jobs import JobPaths
from patchproof.product.result import Stage
from patchproof.product.runtime import ProductRuntime

STAGE_EVENT = {"validate_snapshot": "snapshot_prepared", "environment": "repository_validated", "sandbox_preflight": "sandbox_preflight_passed",
               "build_index": "indexing_completed", "ecv_prepare": "ecv_preparation_completed", "repair_agent": "repair_agent_finished", "ecv_verify": "verification_completed"}  # fmt: skip
NEXT_STATE = {"validate_snapshot": "PREPARING", "environment": "PREPARING", "sandbox_preflight": "RETRIEVING", "build_index": "EXTRACTING_CONSTRAINTS",
              "ecv_prepare": "REPAIRING", "repair_agent": "TESTING"}  # fmt: skip
AUDIT_EVENT = {("agent", "reject_action"): "action_rejected", ("agent", "freeze_candidate"): "candidate_generated", ("agent", "create_reproducer"): "reproducer_created",
               ("agent", "apply_patch"): "patch_applied"}  # fmt: skip


class _Observed(list):
    def __init__(self, cb: Any) -> None:
        super().__init__()
        self._cb = cb

    def append(self, item: Any) -> None:  # called when a stage has really finished
        super().append(item)
        self._cb(item)


def allowlisted_env(src: dict[str, str], storage_root: Path) -> dict[str, str]:
    keep = ("PATH", "LANG", "LC_ALL", "HOME", "SIE_API_KEY", "SIE_BASE_URL", "SIE_EMBED_MODEL", "SIE_RERANK_MODEL", "LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_PROVIDER")
    env = {k: src[k] for k in keep if k in src}
    env["PATCHPROOF_PRODUCT_DIR"] = str(storage_root)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


class _AuditTailer(threading.Thread):
    def __init__(self, store: Store, job_id: str, path: Path) -> None:
        super().__init__(daemon=True)
        self.store, self.job_id, self.path, self.stop, self.pos = store, job_id, path, threading.Event(), 0

    def drain(self) -> None:
        if not self.path.exists():
            return
        with self.path.open() as fh:
            fh.seek(self.pos)
            for line in fh:
                if not line.endswith("\n"):
                    break
                self.pos += len(line.encode())
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                kind = AUDIT_EVENT.get((e.get("component"), e.get("action")))
                if e.get("component") == "ecv" and e.get("action") == "constraint_extraction":
                    kind = "constraints_extracted"
                    self.store.transition(self.job_id, "PREPARING_VERIFICATION", reason="constraints extracted")
                elif e.get("component") == "ecv" and "freeze" in str(e.get("action")) and e.get("outcome") == "success":
                    kind = "suite_frozen"
                if kind:
                    self.store.emit(self.job_id, kind, source="audit", reason_code=e.get("reason_code"), audit_event=str(e.get("event_id"))[:12])

    def run(self) -> None:
        while not self.stop.is_set():
            self.drain()
            time.sleep(0.3)


def run_job(job_id: str, cfg: ProductConfig, settings: Settings | None = None, runtime_factory: Any = None) -> int:
    store = Store(cfg)
    paths = JobPaths(cfg, job_id)
    case = ProductCase.model_validate_json((paths.meta / "case.json").read_text())
    store.transition(job_id, "PREPARING", reason="worker started", worker_pid=os.getpid())
    store.emit(job_id, "repair_started", worker="subprocess")
    rt = (runtime_factory or (lambda: ProductRuntime(paths, case, settings or Settings(), mode="sie", live=True, max_output_tokens=15_000, max_requests=40, max_seconds=600, max_credits=8000)))()
    tailer = _AuditTailer(store, job_id, paths.root / "audit" / "product.jsonl")
    tailer.start()

    def on_stage(stage: Stage) -> None:
        if stage.status == "OK" and stage.name in STAGE_EVENT:
            store.emit(job_id, STAGE_EVENT[stage.name], stage=stage.name, duration_s=stage.duration_s, detail=stage.detail)
            nxt = NEXT_STATE.get(stage.name)
            if nxt and store.read_job(job_id)["state"] != nxt:
                store.transition(job_id, nxt, reason=f"{stage.name} completed")
        elif stage.status == "FAILED":
            store.emit(job_id, "stage_failed", stage=stage.name, detail=stage.detail)

    orig = rt._pipeline

    def observed(rep: Any, stage_fn: Any, audit: Any, run_id: str, suite_id: str, t0: float) -> Any:
        rep.stages = _Observed(on_stage)
        return orig(rep, stage_fn, audit, run_id, suite_id, t0)

    rt._pipeline = observed
    rep = rt.run()
    time.sleep(0.4)
    tailer.stop.set()
    tailer.drain()
    # events that exist only because the final report confirms them
    if rep.ecv_verification:
        store.emit(job_id, "verification_decision", decision=rep.ecv_verification["decision"], reasons=rep.ecv_verification["reasons"])
    if rep.mutation:
        store.emit(job_id, "mutation_completed", eligible=rep.mutation.get("eligible"), killed=rep.mutation.get("killed"))
    if rep.public_tests:
        store.emit(job_id, "public_tests_completed", publicly_verified=rep.public_tests.get("publicly_verified"), status=rep.public_tests.get("public_test_status"))
    infra_fail = rep.final_status in ("INFRASTRUCTURE_FAILURE", "PROVIDER_FAILURE", "BUDGET_EXHAUSTED", "UNSUPPORTED_ENVIRONMENT")
    cur = store.read_job(job_id)["state"]
    if cur not in ("CANCELLING", "CANCELLED"):
        if infra_fail:
            store.transition(job_id, "FAILED", reason=rep.final_status, failure=rep.final_status)
            store.emit(job_id, "job_failed", reason=rep.final_status)
        else:
            # a candidate needing a human decision waits for approval (not implemented yet: stays COMPLETED with approval fields)
            store.transition(job_id, "COMPLETED", reason=f"final_status={rep.final_status}")
            store.emit(job_id, "job_completed", final_status=rep.final_status)
    return 0


def main(argv: list[str]) -> int:
    job_id = argv[1]
    cfg = ProductConfig(storage_root=Path(os.environ["PATCHPROOF_PRODUCT_DIR"]))
    try:
        return run_job(job_id, cfg)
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
