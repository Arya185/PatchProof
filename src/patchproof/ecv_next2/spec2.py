"""ecv-spec-2 specification model. Separates invocation, concrete inputs, executable preconditions, expected-value expression,
assertion relation, evidence grounding and the constraint id."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from patchproof.ecv_next2.typed import SPEC_VERSION, Expr

LITERAL_OPS = {"int", "float", "bool", "str", "null", "list", "tuple"}


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GroundingRecord(_M):
    evidence_id: str = Field(max_length=40)
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    span_start: int = Field(ge=0)
    span_end: int = Field(ge=1)
    coordinates: Literal["unicode_codepoints_half_open"] = "unicode_codepoints_half_open"
    constraint_id: str = Field(max_length=40)
    rule_id: str = Field(max_length=40)
    rule_params: dict[str, int | float | str | bool] = Field(default_factory=dict, max_length=4)


class Assertion(_M):
    relation: Literal["eq", "ne", "lt", "le", "gt", "ge", "approx"]
    actual: Expr
    expected: Expr | None = None  # normally omitted: the trusted rule constructs it
    rel_tol: float | None = Field(default=None, gt=0, le=1e-3)
    abs_tol: float | None = Field(default=None, ge=0, le=1e-3)


class Spec2(_M):
    spec_version: Literal["ecv-spec-2"] = SPEC_VERSION
    test_id: str = Field(pattern=r"^[A-Za-z0-9_\-]{3,60}$")
    constraint_id: str = Field(max_length=40)
    approved_module: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,6}$")
    approved_symbol: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,60}$")
    inputs: list[Expr] = Field(max_length=8)
    preconditions: list[Expr] = Field(default_factory=list, max_length=8)
    assertion: Assertion
    grounding: list[GroundingRecord] = Field(min_length=1, max_length=2)
    declared_result_type: Literal["int", "float", "bool", "str", "list", "object"] | None = None
