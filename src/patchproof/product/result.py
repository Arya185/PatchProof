"""Structured product result. `None` means unavailable (never zero); statuses are not conflated."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

FinalStatus = Literal[
    "NO_CANDIDATE", "PUBLIC_TESTS_FAILED", "ACCEPT", "REJECT", "ABSTAIN", "NOT_RUN",
    "UNSUPPORTED_ENVIRONMENT", "PROVIDER_FAILURE", "BUDGET_EXHAUSTED", "INFRASTRUCTURE_FAILURE",
]  # fmt: skip


class Stage(BaseModel):
    name: str
    status: Literal["OK", "FAILED", "SKIPPED", "NOT_RUN"]
    duration_s: float | None = None
    detail: str | None = None


class ProductReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = "PRODUCT RUN (controlled fixture or user repository); not a historical benchmark"
    mocked_inference: bool = False  # True for deterministic integration tests; never live model performance
    job_id: str
    repository_source: str
    resolved_commit: str
    snapshot_sha256: str
    defect_description: str
    environment: dict[str, Any] | None = None
    stages: list[Stage] = Field(default_factory=list)
    retrieval: dict[str, Any] | None = None
    evidence_ids: list[str] | None = None
    constraints: list[dict[str, Any]] | None = None
    ecv_preparation: dict[str, Any] | None = None  # status, reason, funnel (when exposed)
    frozen_suite_digest: str | None = None
    candidate_sha256: str | None = None
    candidate_frozen_after_suite: bool | None = None
    public_tests: dict[str, Any] | None = None
    ecv_verification: dict[str, Any] | None = None  # decision, reasons; None = NOT RUN
    mutation: dict[str, Any] | None = None
    api_usage: dict[str, Any] | None = None
    duration_s: float | None = None
    safety_events: list[dict[str, Any]] = Field(default_factory=list)
    final_status: FinalStatus
    status_detail: str | None = None
