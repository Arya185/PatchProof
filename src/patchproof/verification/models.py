"""Typed verification models. Deterministic serialisation via `canonical_json`."""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_JSON_DEPTH = 4
MAX_JSON_CHARS = 4000


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def digest_of(obj: Any) -> str:
    return sha256_text(canonical_json(obj))


class DecisionState(StrEnum):
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    ABSTAIN = "ABSTAIN"


class Reason(StrEnum):
    # REJECT
    SECURITY_POLICY_VIOLATION = "SECURITY_POLICY_VIOLATION"
    PUBLIC_REGRESSION = "PUBLIC_REGRESSION"
    BUG_NOT_FIXED = "BUG_NOT_FIXED"  # a definitive bug-reproducing counterexample still fails
    INVARIANT_VIOLATED = (
        "INVARIANT_VIOLATED"  # a definitive regression-preservation invariant fails
    )
    # ABSTAIN
    SUITE_INTEGRITY_FAILURE = "SUITE_INTEGRITY_FAILURE"
    EVIDENCE_CONFLICT = "EVIDENCE_CONFLICT"
    NO_VALID_COUNTEREXAMPLE = "NO_VALID_COUNTEREXAMPLE"
    INSUFFICIENT_EXECUTABLE_COVERAGE = "INSUFFICIENT_EXECUTABLE_COVERAGE"
    PUBLIC_TESTS_NOT_EXECUTED = "PUBLIC_TESTS_NOT_EXECUTED"
    ADVISORY_INVARIANT_FAILED = "ADVISORY_INVARIANT_FAILED"
    ADEQUACY_UNAVAILABLE = "ADEQUACY_UNAVAILABLE"
    INSUFFICIENT_ADEQUACY = "INSUFFICIENT_ADEQUACY"
    PROVIDER_FAILURE = "PROVIDER_FAILURE"
    INFRASTRUCTURE_FAILURE = "INFRASTRUCTURE_FAILURE"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    FROZEN_SUITE_NOT_EXECUTED = "FROZEN_SUITE_NOT_EXECUTED"
    # ACCEPT
    ALL_CHECKS_PASSED = "ALL_CHECKS_PASSED"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


RelationKind = Literal[
    "equals", "not_equals", "raises", "contains", "in_set", "no_attribute", "has_attribute", "type_is",
    "length_equals", "is_sorted", "all_distinct", "idempotent", "metamorphic", "bounded_oracle",
]  # fmt: skip
PostTransform = Literal[
    "identity", "len", "sorted_list", "sorted_set", "str", "repr", "type_name", "bool"
]
TestCategory = Literal[
    "equality", "exception", "membership", "structural", "consistency", "idempotence", "metamorphic",
    "bounded_exhaustive", "oracle",
]  # fmt: skip


class Relation(_M):
    kind: RelationKind
    expected: Any = None
    exception: str | None = None
    name: str | None = Field(default=None, max_length=60)
    post: PostTransform = "identity"
    transform: Literal["swap_first_two", "reverse_arg0", "sort_arg0"] | None = None
    vary_arg: int | None = Field(default=None, ge=0, le=8)
    lo: int | None = Field(default=None, ge=-10_000, le=10_000)
    hi: int | None = Field(default=None, ge=-10_000, le=10_000)
    oracle: Literal["identity", "negate", "abs", "square", "double", "is_even", "isqrt"] | None = (
        None
    )


class CounterexampleSpec(_M):
    """Declarative test description. The model supplies DATA only; trusted templates supply all code."""

    test_id: str = Field(pattern=r"^[A-Za-z0-9_\-]{3,60}$")
    constraint_id: str
    evidence_ids: tuple[str, ...] = Field(min_length=1, max_length=12)
    test_category: TestCategory
    approved_module: str = Field(max_length=120)
    approved_symbol: str = Field(max_length=80)
    bounded_inputs: list[Any] = Field(default_factory=list, max_length=12)
    kwargs: dict[str, Any] = Field(default_factory=dict)
    preconditions: tuple[str, ...] = Field(default=(), max_length=6)
    then_member: str | None = Field(default=None, max_length=60)
    then_args: list[Any] | None = Field(default=None, max_length=12)
    expected_relation: Relation
    deterministic_seed: int = Field(default=0, ge=0, le=2**31)
    execution_timeout: int = Field(default=10, ge=1, le=10)
    rationale: str = Field(default="", max_length=400)


class TestOutcome(_M):
    __test__ = False  # not a pytest test class
    test_id: str
    status: Literal["pass", "fail", "error", "timeout", "missing"]
    message: str = ""


class SuiteTest(_M):
    __test__ = False
    """A validated, baseline-classified, frozen test."""

    spec: CounterexampleSpec
    kind: Literal["bug_reproducing", "regression_preservation"]
    strength: Literal["definitive", "advisory"]
    baseline_status: str


class SuiteExecution(_M):
    outcomes: list[TestOutcome] = Field(default_factory=list)
    exit_code: int | None = None
    timed_out: bool = False
    infrastructure_error: str | None = None
    duration_s: float = 0.0
