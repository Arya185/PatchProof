"""Behavioural constraint records (Phase 3). A constraint is a *claim with citations*, not a fact."""

from __future__ import annotations

import hashlib
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ConfidenceCategory(StrEnum):
    """How a constraint is supported. NOT a probability and not calibrated."""

    EXPLICIT_DOCUMENTED = (
        "explicit_documented"  # stated in the public issue / documentation / docstring
    )
    PUBLIC_TEST_SUPPORTED = "public_test_supported"  # asserted by an existing public test
    INFERRED_FROM_IMPLEMENTATION = (
        "inferred_from_implementation"  # existing code may itself be buggy
    )
    HYPOTHESIZED = "hypothesized"
    CONFLICTING_UNSUPPORTED = "conflicting_unsupported"


DEFINITIVE = frozenset(
    {ConfidenceCategory.EXPLICIT_DOCUMENTED, ConfidenceCategory.PUBLIC_TEST_SUPPORTED}
)


class ConflictStatus(StrEnum):
    NONE = "none"
    CONFLICTING = "conflicting"
    UNKNOWN = "unknown"


class ExecutableStatus(StrEnum):
    EXECUTABLE = "executable"
    NON_EXECUTABLE = "non_executable"


class Constraint(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    constraint_id: str
    behavioral_statement: str = Field(min_length=3, max_length=600)
    preconditions: tuple[str, ...] = Field(default=(), max_length=6)
    expected_behavior: str = Field(min_length=1, max_length=600)
    prohibited_behavior: str = Field(default="", max_length=600)
    applicable_symbols: tuple[str, ...] = Field(default=(), max_length=8)
    evidence_ids: tuple[str, ...] = Field(min_length=1, max_length=12)
    provenance_groups: tuple[str, ...] = ()  # set by the controller, never by the model
    confidence_category: ConfidenceCategory
    conflict_status: ConflictStatus = ConflictStatus.NONE
    executable_status: ExecutableStatus = ExecutableStatus.NON_EXECUTABLE
    rationale: str = Field(default="", max_length=600)
    corroboration: int = 0  # number of DISTINCT provenance groups among the cited evidence
    downgraded_from: str | None = None  # set when the controller lowered the claimed category

    @model_validator(mode="after")
    def _consistency(self) -> Constraint:
        if (
            self.conflict_status == ConflictStatus.CONFLICTING
            and self.confidence_category in DEFINITIVE
        ):
            raise ValueError("a conflicting constraint cannot be definitive")
        return self

    @property
    def definitive(self) -> bool:
        return (
            self.confidence_category in DEFINITIVE and self.conflict_status == ConflictStatus.NONE
        )


def constraint_id_for(statement: str, evidence_ids: list[str] | tuple[str, ...]) -> str:
    key = statement.strip() + "\0" + "\0".join(sorted(evidence_ids))
    return "con_" + hashlib.sha256(key.encode()).hexdigest()[:12]
