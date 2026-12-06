"""Append-only JSONL audit log.

NOTE: application-level JSONL is NOT tamper-proof. Each event carries a hash of the
previous line, which makes casual edits detectable by `verify_chain`, but anyone with
write access to the file can rewrite the whole chain. Ship the file to an external
write-once store for real tamper resistance.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from patchproof.redact import redact, redact_obj

MAX_DETAIL_STR = 200
FORBIDDEN_DETAIL_KEYS = {"patch", "test_patch", "fail_to_pass", "pass_to_pass", "content", "source"}


class AuditEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    run_id: str
    case_id: str | None = None
    component: str
    action: str
    decision: str  # allow | deny | abstain | n/a
    duration_ms: float | None = None
    outcome: str  # success | failure | blocked | skipped | pending
    reason_code: str
    model_id: str | None = None
    sie_request_id: str | None = None
    candidate_patch_sha256: str | None = None
    test_exit_code: int | None = None
    approval_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    prev_hash: str | None = None

    @field_validator("decision")
    @classmethod
    def _decision(cls, v: str) -> str:
        if v not in {"allow", "deny", "abstain", "n/a"}:
            raise ValueError("invalid decision")
        return v

    @field_validator("outcome")
    @classmethod
    def _outcome(cls, v: str) -> str:
        if v not in {"success", "failure", "blocked", "skipped", "pending"}:
            raise ValueError("invalid outcome")
        return v

    @field_validator("details")
    @classmethod
    def _details(cls, v: dict[str, Any]) -> dict[str, Any]:
        clean: dict[str, Any] = {}
        for key, val in v.items():
            if key.lower() in FORBIDDEN_DETAIL_KEYS:
                raise ValueError(f"detail key {key!r} may carry private or bulk content")
            clean[key] = _truncate(redact_obj(val))
        return clean


def _truncate(obj: Any) -> Any:
    if isinstance(obj, str):
        return obj if len(obj) <= MAX_DETAIL_STR else obj[:MAX_DETAIL_STR] + "...[truncated]"
    if isinstance(obj, list):
        return [_truncate(x) for x in obj[:50]]
    if isinstance(obj, dict):
        return {k: _truncate(x) for k, x in obj.items()}
    return obj


class AuditLog:
    """Writes one JSON object per line using O_APPEND."""

    def __init__(self, path: Path, run_id: str | None = None) -> None:
        self.path = Path(path)
        self.run_id = run_id or f"run-{uuid.uuid4().hex[:12]}"
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._prev = self._last_hash()

    def _last_hash(self) -> str | None:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return None
        with self.path.open("rb") as fh:
            last = fh.read().splitlines()[-1]
        return hashlib.sha256(last).hexdigest()

    def emit(
        self,
        *,
        component: str,
        action: str,
        decision: str,
        outcome: str,
        reason_code: str,
        case_id: str | None = None,
        duration_ms: float | None = None,
        **extra: Any,
    ) -> AuditEvent:
        with self._lock:
            event = AuditEvent(
                run_id=self.run_id,
                case_id=case_id,
                component=component,
                action=action,
                decision=decision,
                outcome=outcome,
                reason_code=reason_code,
                duration_ms=duration_ms,
                prev_hash=self._prev,
                **extra,
            )
            line = redact(event.model_dump_json()).encode() + b"\n"
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, line)
            finally:
                os.close(fd)
            self._prev = hashlib.sha256(line.rstrip(b"\n")).hexdigest()
            return event

    def timer(self) -> _Timer:
        return _Timer()

    def read(self) -> list[AuditEvent]:
        return [AuditEvent.model_validate_json(x) for x in self.path.read_text().splitlines() if x]


def verify_chain(path: Path) -> bool:
    """Tamper-EVIDENCE only (see module docstring)."""
    prev: str | None = None
    for raw in Path(path).read_bytes().splitlines():
        if json.loads(raw).get("prev_hash") != prev:
            return False
        prev = hashlib.sha256(raw).hexdigest()
    return True


class _Timer:
    def __init__(self) -> None:
        self._t0 = time.perf_counter()

    def ms(self) -> float:
        return round((time.perf_counter() - self._t0) * 1000, 3)
