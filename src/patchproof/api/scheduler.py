"""Single-active-job scheduler with a bounded queue, process-safe lock, cancellation and conservative failure handling."""

from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Protocol

from patchproof.api.store import MAX_QUEUE, ActiveLock, Store, kill_group, stop_job_containers
from patchproof.api.worker import allowlisted_env
from patchproof.audit import AuditLog
from patchproof.product.config import PROJECT_ROOT


class Handle(Protocol):
    pid: int | None

    def poll(self) -> int | None: ...
    def terminate(self) -> None: ...


class SubprocessRunner:
    """Starts `patchproof.api.worker` in its own session with an allowlisted environment (never the API's full environment)."""

    def __init__(self, environ: dict[str, str]) -> None:
        self.environ = environ

    def start(self, store: Store, job_id: str) -> Any:
        log = (store.job_dir(job_id) / "worker.log").open("ab")
        env = allowlisted_env(self.environ, store.cfg.storage_root)
        return subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", "patchproof.api.worker", job_id], env=env, cwd=PROJECT_ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
        )  # fmt: skip


class Scheduler:
    def __init__(self, store: Store, runner: Any, *, max_queue: int = MAX_QUEUE) -> None:
        self.store, self.runner, self.max_queue = store, runner, max_queue
        self.lock = ActiveLock(store.cfg.storage_root / "active_job.lock")
        self.handle: Any = None
        self.active_id: str | None = None
        self._mu = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    # ---- queue
    def can_enqueue(self) -> bool:
        return len(self.store.queued()) < self.max_queue

    def audit(self, job_id: str, action: str, outcome: str, reason: str) -> None:
        d = self.store.job_dir(job_id) / "audit"
        d.mkdir(exist_ok=True, mode=0o700)
        AuditLog(d / "api.jsonl", run_id=job_id).emit(component="api", action=action, decision="allow", outcome=outcome, reason_code=reason, case_id=job_id)

    # ---- one scheduling step (called by the loop and directly by tests)
    def tick(self) -> None:
        with self._mu:
            if self.active_id is not None:
                self._reap()
                if self.active_id is not None:
                    return
            queued = self.store.queued()
            if not queued or not self.lock.try_acquire(queued[0]):
                return
            jid = queued[0]
            self.active_id = jid
            try:
                self.handle = self.runner.start(self.store, jid)
                self.store.update(jid, worker_pid=getattr(self.handle, "pid", None))
                self.audit(jid, "worker_started", "success", "WORKER_STARTED")
            except Exception as exc:  # noqa: BLE001
                self.store.transition(jid, "FAILED", reason="WORKER_START_FAILED", failure="WORKER_START_FAILED")
                self.store.emit(jid, "job_failed", reason=f"worker could not start: {type(exc).__name__}")
                self._release()

    def _reap(self) -> None:
        if self.handle is None or self.handle.poll() is None:
            return
        jid = self.active_id
        assert jid is not None
        rec = self.store.read_job(jid)
        if rec["state"] not in ("COMPLETED", "FAILED", "CANCELLED"):
            if rec["state"] == "CANCELLING":
                pass  # cancel() finishes this transition
            else:
                self.store.transition(jid, "FAILED", reason="WORKER_EXITED_WITHOUT_RESULT", failure="WORKER_EXITED_WITHOUT_RESULT")
                self.store.emit(jid, "job_failed", reason="worker exited without a final result")
        self._release()

    def _release(self) -> None:
        self.handle, self.active_id = None, None
        self.lock.release()

    # ---- cancellation (CANCELLED only after confirmation)
    def cancel(self, job_id: str) -> str:
        with self._mu:
            rec = self.store.read_job(job_id)
            st = rec["state"]
            if st == "QUEUED":
                self.store.transition(job_id, "CANCELLED", reason="cancelled before execution")
                self.store.emit(job_id, "job_cancelled", reason="cancelled while queued")
                self.audit(job_id, "cancel", "success", "CANCELLED_QUEUED")
                return "CANCELLED"
            if st in ("COMPLETED", "FAILED", "CANCELLED"):
                return st
            if st != "CANCELLING":
                self.store.transition(job_id, "CANCELLING", reason="cancel requested", cancel_requested=True)
            self.store.emit(job_id, "cancelling")
            pid = rec.get("worker_pid")
            gone = kill_group(pid) if pid else True
            if self.handle is not None and self.active_id == job_id and hasattr(self.handle, "terminate") and not pid:
                self.handle.terminate()
                gone = True
            stopped = stop_job_containers(self.store.job_dir(job_id))
            if not gone:
                self.audit(job_id, "cancel", "failure", "WORKER_NOT_CONFIRMED_DEAD")
                return "CANCELLING"
            self.store.transition(job_id, "CANCELLED", reason="worker stopped", containers_stopped=len(stopped))
            self.store.emit(job_id, "job_cancelled", reason="worker stopped", containers_stopped=len(stopped))
            self.audit(job_id, "cancel", "success", "CANCELLED_ACTIVE")
            if self.active_id == job_id:
                self._release()
            return "CANCELLED"

    # ---- background loop (never started automatically unless the app enables it)
    def start(self) -> None:
        def loop() -> None:
            while not self._stop.wait(0.5):
                try:
                    self.tick()
                except Exception:  # noqa: BLE001, S110
                    pass

        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()


__all__ = ["Scheduler", "SubprocessRunner", "Path"]
