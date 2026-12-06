"""Human approval records bound to (case, action, target, patch hash).

Phase 1: external changes and shared-branch modification are DISABLED regardless of
approval. Approvals exist so the binding/invalidation logic is exercised and tested.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from patchproof.errors import ApprovalError

EXTERNAL_ACTIONS = frozenset(
    {"git_push", "shared_branch_modify", "external_modify", "open_pull_request"}
)
PHASE1_DISABLED_ACTIONS = EXTERNAL_ACTIONS
DEFAULT_TTL = timedelta(hours=1)


class ApprovalRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    approval_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    case_id: str
    action: str
    target: str
    patch_sha256: str
    approver: str
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    expires_at: str


class ApprovalStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def grant(
        self,
        *,
        case_id: str,
        action: str,
        target: str,
        patch_sha256: str,
        approver: str,
        ttl: timedelta = DEFAULT_TTL,
    ) -> ApprovalRecord:
        if not approver.strip():
            raise ApprovalError("approver identity required")
        rec = ApprovalRecord(
            case_id=case_id,
            action=action,
            target=target,
            patch_sha256=patch_sha256,
            approver=approver,
            expires_at=(datetime.now(UTC) + ttl).isoformat(),
        )
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, (rec.model_dump_json() + "\n").encode())
        finally:
            os.close(fd)
        return rec

    def _all(self) -> list[ApprovalRecord]:
        if not self.path.exists():
            return []
        return [ApprovalRecord(**json.loads(x)) for x in self.path.read_text().splitlines() if x]

    def find_valid(
        self, *, case_id: str, action: str, target: str, patch_sha256: str
    ) -> ApprovalRecord | None:
        """An approval is valid only for the exact tuple and only until it expires.

        Any change to the candidate patch changes `patch_sha256`, so the match fails.
        """
        now = datetime.now(UTC)
        for rec in reversed(self._all()):
            if (
                rec.case_id == case_id
                and rec.action == action
                and rec.target == target
                and rec.patch_sha256 == patch_sha256
                and datetime.fromisoformat(rec.expires_at) > now
            ):
                return rec
        return None
