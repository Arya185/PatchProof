"""Generic product case model and a validated adapter to the runtime's CaseRecord.

`CaseRecord.datasets` must be a non-empty subset of {verified, lite} (benchmark membership). A product
case is not a benchmark case, so ProductCaseRecord subclasses CaseRecord and overrides only that one
validator (datasets == []). All other CaseRecord validation still runs; registry.py is untouched.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from patchproof.errors import PatchProofError
from patchproof.product.config import JOB_ID_RE
from patchproof.registry import CaseRecord

MAX_DESCRIPTION_CHARS = 8000
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class ProductCaseRecord(CaseRecord):
    """Runtime-compatible case for user repositories; never labelled as a benchmark dataset."""

    @field_validator("datasets", mode="before")
    @classmethod
    def _datasets(cls, v: list[str]) -> list[str]:  # overrides CaseRecord._datasets
        if v != []:
            raise ValueError("product cases carry no benchmark dataset labels")
        return v


class ProductCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    job_id: str
    repo_id: str
    source: str  # canonical remote, e.g. https://github.com/owner/name.git
    repo_name: str  # owner/name
    resolved_commit: str
    snapshot_sha256: str
    description: str
    test_profile: str
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())

    @field_validator("job_id")
    @classmethod
    def _job(cls, v: str) -> str:
        if not JOB_ID_RE.fullmatch(v):
            raise ValueError("invalid job id")
        return v

    @field_validator("snapshot_sha256")
    @classmethod
    def _snap(cls, v: str) -> str:
        if not _SHA256.fullmatch(v):
            raise ValueError("snapshot digest must be sha256 hex")
        return v

    @field_validator("description")
    @classmethod
    def _desc(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("defect description is empty")
        if len(v) > MAX_DESCRIPTION_CHARS:
            raise ValueError("defect description too long")
        return v

    def runtime_case(self) -> ProductCaseRecord:
        """Adapter for Preparer/RepairAgent/ECVController (they take CaseRecord)."""
        owner, name = self.repo_name.split("/", 1)
        number = int(self.job_id[4:12], 16)  # numeric suffix required by the instance-id syntax
        try:
            return ProductCaseRecord(
                instance_id=f"{owner}__{name}-{number}", repo=self.repo_name, base_commit=self.resolved_commit,
                version=self.test_profile, problem_statement=self.description, datasets=[],
            )  # fmt: skip
        except ValueError as exc:
            raise PatchProofError(f"cannot build runtime case: {exc}") from None
