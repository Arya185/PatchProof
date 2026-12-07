"""Validated request/response models. Users never supply model names, commands, paths or budgets."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from patchproof.product.case_factory import MAX_DESCRIPTION_CHARS

ID_RE = re.compile(r"^job_[0-9a-f]{16}$")

EXEC_STATES = ("QUEUED", "PREPARING", "RETRIEVING", "EXTRACTING_CONSTRAINTS", "PREPARING_VERIFICATION", "REPAIRING", "TESTING", "VERIFYING",
               "AWAITING_APPROVAL", "COMPLETED", "FAILED", "CANCELLING", "CANCELLED")  # fmt: skip
TERMINAL = frozenset({"COMPLETED", "FAILED", "CANCELLED"})
ACTIVE = frozenset(set(EXEC_STATES) - TERMINAL - {"QUEUED"})
RUNNING_ORDER = ["PREPARING", "RETRIEVING", "EXTRACTING_CONSTRAINTS", "PREPARING_VERIFICATION", "REPAIRING", "TESTING", "VERIFYING"]
TRANSITIONS: dict[str, frozenset[str]] = {
    "QUEUED": frozenset({"PREPARING", "CANCELLED", "FAILED"}),
    **{s: frozenset({*RUNNING_ORDER, "AWAITING_APPROVAL", "COMPLETED", "FAILED", "CANCELLING"}) - {s} for s in RUNNING_ORDER},
    "AWAITING_APPROVAL": frozenset({"COMPLETED", "CANCELLING", "FAILED"}),
    "CANCELLING": frozenset({"CANCELLED", "FAILED"}),
    "COMPLETED": frozenset(), "FAILED": frozenset(), "CANCELLED": frozenset(),
}  # fmt: skip


class _Req(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RepoRequest(_Req):
    url: str = Field(min_length=10, max_length=200)
    ref: str | None = Field(default=None, max_length=200)


class JobRequest(_Req):
    repo_id: str
    description: str = Field(min_length=3, max_length=MAX_DESCRIPTION_CHARS)

    @field_validator("repo_id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.fullmatch(v):
            raise ValueError("invalid repository id")
        return v

    @field_validator("description")
    @classmethod
    def _desc(cls, v: str) -> str:
        if not v.strip() or "\x00" in v:
            raise ValueError("invalid description")
        return v


class ApprovalInfo(BaseModel):
    approval_required: bool
    approval_eligibility: str  # ELIGIBLE | ELIGIBLE_WITH_RISK_ACKNOWLEDGEMENT | NOT_ELIGIBLE | BLOCKED
    risk_acknowledgement_required: bool
    verification_status: str
    candidate_sha256: str | None
    snapshot_sha256: str | None
    export_available: bool = False  # approval and download are not implemented in this phase
    reason: str


def err(code: str, detail: str = "") -> dict[str, Any]:
    return {"error": code, "detail": detail[:300]}
