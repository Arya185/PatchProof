from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MutantStatus(StrEnum):
    KILLED = "KILLED"
    SURVIVED = "SURVIVED"
    INVALID = "INVALID"
    TIMEOUT = "TIMEOUT"
    ERROR = "ERROR"
    SUSPECTED_EQUIVALENT = "SUSPECTED_EQUIVALENT"


class MutantRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mutant_id: str
    candidate_digest: str
    mutation_operator: str
    relative_path: str
    source_location: str  # "line:col"
    mutation_digest: str
    execution_status: MutantStatus
    public_test_outcome: str = "not_executed"
    frozen_test_outcome: str = "not_executed"
    killed_by: str | None = None  # public | ecv | both
    runtime_s: float = 0.0
    description: str = ""
    invalid_reason: str | None = None
    original_span: str | None = None  # "l1:c1-l2:c2" of the mutated AST node in the candidate
    operator_version: str | None = None


class MutationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempted: int = 0
    eligible: int = 0
    killed: int = 0
    survived: int = 0
    invalid: int = 0
    timeouts: int = 0
    errors: int = 0
    suspected_equivalent: int = 0
    killed_by_public: int = 0
    killed_by_ecv: int = 0
    killed_by_ecv_only: int = 0
    mutation_score: float | None = (
        None  # combined suite; None = unavailable (never 0 or 1 by default)
    )
    public_only_score: float | None = None
    ecv_only_score: float | None = None  # kills by the frozen ECV suite alone / eligible
    unavailable_reason: str | None = None
    # paired comparison over the SAME eligible mutant population (None = N/A when eligible == 0)
    public_mutation_score: float | None = None
    combined_mutation_score: float | None = None
    additional_ecv_kills: int | None = None
    mutation_score_delta: float | None = None
    paired_population_note: str = "public and combined scores use the identical eligible mutant set; invalid/timeout/error/equivalent mutants are excluded from BOTH"
    operator_set: str = "v1.0"
    mutants: list[MutantRecord] = Field(default_factory=list)

    def as_view(self) -> Any:
        from patchproof.verification.decision import MutationSummaryView

        return MutationSummaryView(
            self.attempted, self.eligible, self.killed, self.survived, self.mutation_score
        )
