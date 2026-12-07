"""Job/repo persistence, state machine, events, outcome classification, recorded-job reads and per-job container cleanup."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import signal
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from patchproof.api.schemas import ACTIVE, ID_RE, TRANSITIONS, ApprovalInfo
from patchproof.product.config import ProductConfig
from patchproof.product.jobs import JobPaths

MAX_DIFF_BYTES = 100_000
MAX_EVENTS = 2000
MAX_QUEUE = 3
_SECRET = re.compile(r"(sk-[A-Za-z0-9]{8,}|Bearer\s+[A-Za-z0-9._-]{8,}|api[_-]?key\s*[:=]\s*\S+)", re.I)


def now() -> str:
    return datetime.now(UTC).isoformat()


def atomic_write(path: Path, obj: Any) -> None:
    tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.{os.urandom(4).hex()}.tmp")
    tmp.write_text(json.dumps(obj, indent=1, sort_keys=True))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def clean(obj: Any, depth: int = 0) -> Any:
    """Strip secret-looking values, absolute host paths and over-long strings from anything returned to a browser."""
    if depth > 8:
        return None
    if isinstance(obj, str):
        if _SECRET.search(obj):
            return "[redacted]"
        return re.sub(r"(/Users|/home|/private|/var|/tmp)/[^\s\"']+", "[path]", obj)[:2000]  # noqa: S108
    if isinstance(obj, dict):
        return {str(k)[:80]: clean(v, depth + 1) for k, v in list(obj.items())[:200]}
    if isinstance(obj, (list, tuple)):
        return [clean(v, depth + 1) for v in list(obj)[:200]]
    return obj


class InvalidTransition(ValueError):
    pass


class ActiveLock:
    """Process-safe single-active-job lock (flock) plus a record of which job holds it."""

    def __init__(self, path: Path) -> None:
        self.path, self.fd = path, None

    def try_acquire(self, job_id: str) -> bool:
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        os.ftruncate(fd, 0)
        os.write(fd, job_id.encode())
        self.fd = fd
        return True

    def release(self) -> None:
        if self.fd is not None:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            finally:
                os.close(self.fd)
                self.fd = None


class Store:
    def __init__(self, cfg: ProductConfig) -> None:
        self.cfg = cfg
        self.repos_dir = cfg.storage_root / "repo_store"
        self.status_dir = cfg.storage_root / "repo_status"
        for d in (cfg.storage_root, cfg.jobs_dir, self.status_dir):
            d.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.repo_cfg = cfg.model_copy(update={"storage_root": self.repos_dir})
        self.repo_cfg.jobs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._lock = threading.RLock()

    @contextlib.contextmanager
    def _locked(self, job_id: str):  # noqa: ANN202
        """Process-safe (flock) plus thread-safe critical section for read-modify-write of a job's state and events."""
        with self._lock:
            fd = os.open(self.job_dir(job_id) / ".state.lock", os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

    # ------------------------------------------------------------ ids / paths
    def job_dir(self, job_id: str) -> Path:
        if not ID_RE.fullmatch(job_id):
            raise ValueError("invalid job id")
        p = (self.cfg.jobs_dir / job_id).resolve()
        if not p.is_relative_to(self.cfg.jobs_dir.resolve()):
            raise ValueError("path escapes jobs directory")
        return p

    def paths(self, job_id: str) -> JobPaths:
        return JobPaths(self.cfg, job_id)

    # ------------------------------------------------------------ repos
    def repo_status_path(self, repo_id: str) -> Path:
        if not ID_RE.fullmatch(repo_id):
            raise ValueError("invalid repository id")
        return self.status_dir / f"{repo_id}.json"

    def get_repo(self, repo_id: str) -> dict[str, Any] | None:
        p = self.repo_status_path(repo_id)
        return json.loads(p.read_text()) if p.exists() else None

    def put_repo(self, repo_id: str, rec: dict[str, Any]) -> None:
        with self._lock:
            atomic_write(self.repo_status_path(repo_id), {**rec, "repo_id": repo_id, "updated_at": now()})

    # ------------------------------------------------------------ jobs
    def state_path(self, job_id: str) -> Path:
        return self.job_dir(job_id) / "api_job.json"

    def is_recorded(self, job_id: str) -> bool:
        d = self.job_dir(job_id)
        return d.is_dir() and not (d / "api_job.json").exists() and (d / "report" / "product_report.json").exists()

    def read_job(self, job_id: str) -> dict[str, Any] | None:
        p = self.state_path(job_id)
        if p.exists():
            return json.loads(p.read_text())
        if self.is_recorded(job_id):
            return self._recorded(job_id)
        return None

    def _recorded(self, job_id: str) -> dict[str, Any]:
        d = self.job_dir(job_id)
        rep = json.loads((d / "report/product_report.json").read_text())
        ts = datetime.fromtimestamp((d / "report/product_report.json").stat().st_mtime, UTC).isoformat()
        return {"job_id": job_id, "recorded": True, "source": "RECORDED (read-only; not a new execution)", "state": "COMPLETED", "created_at": ts, "updated_at": ts,
                "repo_id": None, "description": rep.get("defect_description"), "transitions": []}  # fmt: skip

    def create_job(self, job_id: str, repo_id: str, description: str) -> dict[str, Any]:
        rec = {"job_id": job_id, "repo_id": repo_id, "description": description, "state": "QUEUED", "recorded": False, "created_at": now(), "updated_at": now(),
               "transitions": [{"to": "QUEUED", "at": now()}], "cancel_requested": False, "worker_pid": None, "failure": None}  # fmt: skip
        with self._locked(job_id):
            atomic_write(self.state_path(job_id), rec)
        return rec

    def transition(self, job_id: str, to: str, *, reason: str | None = None, **extra: Any) -> dict[str, Any]:
        with self._locked(job_id):
            rec = json.loads(self.state_path(job_id).read_text())
            cur = rec["state"]
            if to == cur and to in ACTIVE:
                return rec
            if to not in TRANSITIONS.get(cur, frozenset()):
                raise InvalidTransition(f"{cur} -> {to}")
            rec.update(extra)
            rec["state"], rec["updated_at"] = to, now()
            rec["transitions"].append({"from": cur, "to": to, "at": now(), "reason": reason})
            atomic_write(self.state_path(job_id), rec)
            return rec

    def update(self, job_id: str, **fields: Any) -> dict[str, Any]:
        with self._locked(job_id):
            rec = json.loads(self.state_path(job_id).read_text())
            rec.update(fields)
            rec["updated_at"] = now()
            atomic_write(self.state_path(job_id), rec)
            return rec

    def list_jobs(self, offset: int, limit: int) -> tuple[list[dict[str, Any]], int]:
        ids = sorted((p.name for p in self.cfg.jobs_dir.iterdir() if p.is_dir() and ID_RE.fullmatch(p.name)), key=lambda i: self._created(i), reverse=True)
        rows = [r for r in (self.read_job(i) for i in ids[offset : offset + limit]) if r]
        return rows, len(ids)

    def _created(self, job_id: str) -> str:
        r = self.read_job(job_id)
        return (r or {}).get("created_at", "")

    def queued(self) -> list[str]:
        out = []
        for p in self.cfg.jobs_dir.iterdir():
            if p.is_dir() and (p / "api_job.json").exists():
                r = json.loads((p / "api_job.json").read_text())
                if r["state"] == "QUEUED":
                    out.append((r["created_at"], r["job_id"]))
        return [j for _, j in sorted(out)]

    def active_jobs(self) -> list[str]:
        return [j for j in self._api_job_ids() if json.loads(self.state_path(j).read_text())["state"] in ACTIVE | {"CANCELLING"}]

    def _api_job_ids(self) -> list[str]:
        return [p.name for p in self.cfg.jobs_dir.iterdir() if p.is_dir() and ID_RE.fullmatch(p.name) and (p / "api_job.json").exists()]

    # ------------------------------------------------------------ events (append-only, sequence numbered)
    def events_path(self, job_id: str) -> Path:
        return self.job_dir(job_id) / "api_events.jsonl"

    def emit(self, job_id: str, type_: str, **data: Any) -> dict[str, Any]:
        with self._locked(job_id):
            p = self.events_path(job_id)
            seq = sum(1 for _ in p.open()) + 1 if p.exists() else 1
            ev = {"seq": seq, "type": type_, "at": now(), "data": clean(data)}
            with p.open("a") as fh:
                fh.write(json.dumps(ev, sort_keys=True) + "\n")
            os.chmod(p, 0o600)
            return ev

    def events_after(self, job_id: str, after: int = 0) -> list[dict[str, Any]]:
        p = self.events_path(job_id)
        if not p.exists():
            return []
        out = []
        for line in p.read_text().splitlines()[-MAX_EVENTS:]:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e["seq"] > after:
                out.append(e)
        return out

    # ------------------------------------------------------------ restart recovery (never resumes paid inference)
    def recover(self) -> list[str]:
        changed = []
        for jid in self._api_job_ids():
            rec = json.loads(self.state_path(jid).read_text())
            if rec["state"] == "QUEUED":
                self.transition(jid, "CANCELLED", reason="RESTART_NOT_RESUMED: queued jobs are never auto-started after a restart")
                self.emit(jid, "job_cancelled", reason="not resumed after API restart")
                changed.append(jid)
            elif rec["state"] in ACTIVE | {"CANCELLING"}:
                pid = rec.get("worker_pid")
                if pid and pid_alive(pid):
                    kill_group(pid)
                stop_job_containers(self.job_dir(jid))
                self.transition(jid, "FAILED", reason="INTERRUPTED_BY_RESTART", failure="INTERRUPTED_BY_RESTART")
                self.emit(jid, "job_failed", reason="interrupted by API restart; not resumed")
                changed.append(jid)
        return changed


# ---------------------------------------------------------------- processes and containers
def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.strip()  # noqa: S603, S607
        return bool(out) and not out.startswith("Z")
    except Exception:  # noqa: BLE001
        return True


def kill_group(pid: int, grace_s: float = 3.0) -> bool:
    """SIGTERM then SIGKILL the worker's own process group only; returns True once it is gone."""
    try:
        pgid = os.getpgid(pid)
    except OSError:
        return True
    if pgid == os.getpgrp():
        return False  # never signal our own group
    for sig, wait in ((signal.SIGTERM, grace_s), (signal.SIGKILL, 2.0)):
        try:
            os.killpg(pgid, sig)
        except OSError:
            return True
        t0 = time.monotonic()
        while time.monotonic() - t0 < wait:
            if not pid_alive(pid):
                return True
            time.sleep(0.1)
    return not pid_alive(pid)


def job_containers(job_root: Path) -> list[str]:
    """Container IDs whose bind mounts live under THIS job's directory (no broad docker cleanup)."""
    try:
        ids = subprocess.run(["docker", "ps", "-q"], capture_output=True, text=True, timeout=15).stdout.split()  # noqa: S603, S607
        if not ids:
            return []
        fmt = "{{.Id}} {{range .Mounts}}{{.Source}} {{end}}"
        out = subprocess.run(["docker", "inspect", "-f", fmt, *ids], capture_output=True, text=True, timeout=30).stdout.splitlines()  # noqa: S603, S607
    except Exception:  # noqa: BLE001
        return []
    root = str(job_root.resolve())
    return [ln.split()[0] for ln in out if ln.split() and any(s == root or s.startswith(root + os.sep) for s in ln.split()[1:])]


def stop_job_containers(job_root: Path) -> list[str]:
    ids = job_containers(job_root)
    for cid in ids:
        subprocess.run(["docker", "stop", "-t", "2", cid], capture_output=True, timeout=30, check=False)  # noqa: S603, S607
    return ids


# ---------------------------------------------------------------- results
def read_json(p: Path) -> Any:
    return json.loads(p.read_text()) if p.exists() else None


def repair_outcome(report: dict[str, Any] | None, independent: dict[str, Any] | None) -> str | None:
    """Repair outcome is separate from execution state and from the ECV decision."""
    if not report:
        return None
    st, cand = report.get("final_status"), report.get("candidate_sha256")
    pub = (report.get("public_tests") or {}).get("publicly_verified")
    if st in ("UNSUPPORTED_ENVIRONMENT", "PROVIDER_FAILURE", "BUDGET_EXHAUSTED", "INFRASTRUCTURE_FAILURE", "NO_CANDIDATE", "PUBLIC_TESTS_FAILED"):
        return st
    if not cand:
        return "NO_CANDIDATE"
    if st == "REJECT":
        return "VERIFICATION_REJECTED"
    if independent is not None:
        if not independent.get("passed"):
            return "INCORRECT_CANDIDATE"
        return "FULL_PIPELINE_SUCCESS" if st == "ACCEPT" else "REPAIR_SUCCESS_UNCERTIFIED"
    if st == "ACCEPT":
        return "CANDIDATE_VERIFIED_BY_ECV"  # no independent oracle exists for arbitrary repositories
    return "CANDIDATE_UNCERTIFIED" if pub else "CANDIDATE_UNVERIFIED"


def approval_info(report: dict[str, Any] | None, integrity_ok: bool, snapshot: str | None) -> ApprovalInfo:
    st = (report or {}).get("final_status")
    cand = (report or {}).get("candidate_sha256")
    pub = ((report or {}).get("public_tests") or {}).get("publicly_verified") is True
    base = {"candidate_sha256": cand, "snapshot_sha256": snapshot, "verification_status": st or "UNAVAILABLE", "export_available": False}
    if st == "ACCEPT" and cand and integrity_ok:
        return ApprovalInfo(approval_required=True, approval_eligibility="ELIGIBLE", risk_acknowledgement_required=False, reason="ECV ACCEPT; ordinary human approval", **base)
    if st == "ABSTAIN" and cand and pub and integrity_ok:
        return ApprovalInfo(approval_required=True, approval_eligibility="ELIGIBLE_WITH_RISK_ACKNOWLEDGEMENT", risk_acknowledgement_required=True,
                            reason="uncertified candidate (ECV ABSTAIN); public tests passed; explicit risk acknowledgement required", **base)  # fmt: skip
    if st == "REJECT":
        return ApprovalInfo(approval_required=False, approval_eligibility="NOT_ELIGIBLE", risk_acknowledgement_required=False, reason="ECV REJECT: not eligible for export", **base)
    if st == "NOT_RUN":
        return ApprovalInfo(approval_required=False, approval_eligibility="BLOCKED", risk_acknowledgement_required=False, reason="verification not run: blocked by default", **base)
    return ApprovalInfo(approval_required=False, approval_eligibility="NOT_ELIGIBLE", risk_acknowledgement_required=False, reason="no eligible candidate", **base)


def sha256_text(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()
