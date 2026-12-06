"""Strict structured action protocol (JSON) validated with Pydantic.

The model proposes; the controller decides. Unknown fields, unknown actions, and actions not
allowed in the current state are rejected before any tool runs.
"""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError


class State(StrEnum):
    INITIALIZE = "INITIALIZE"
    RETRIEVE = "RETRIEVE"
    INSPECT = "INSPECT"
    REPRODUCE = "REPRODUCE"
    PROPOSE_PATCH = "PROPOSE_PATCH"
    POLICY_CHECK = "POLICY_CHECK"
    APPLY_PATCH = "APPLY_PATCH"
    RUN_PUBLIC_TESTS = "RUN_PUBLIC_TESTS"
    REVISE = "REVISE"
    FREEZE = "FREEZE"
    COMPLETE = "COMPLETE"
    ABSTAIN = "ABSTAIN"
    FAILED = "FAILED"


TERMINAL = frozenset({State.COMPLETE, State.ABSTAIN, State.FAILED})
S = State
TRANSITIONS: dict[State, frozenset[State]] = {
    S.INITIALIZE: frozenset({S.RETRIEVE, S.FAILED}),
    S.RETRIEVE: frozenset({S.INSPECT, S.FAILED}),
    S.INSPECT: frozenset({S.INSPECT, S.REPRODUCE, S.ABSTAIN, S.FAILED}),
    S.REPRODUCE: frozenset({S.INSPECT, S.REPRODUCE, S.PROPOSE_PATCH, S.ABSTAIN, S.FAILED}),
    S.PROPOSE_PATCH: frozenset({S.PROPOSE_PATCH, S.POLICY_CHECK, S.FREEZE, S.ABSTAIN, S.FAILED}),
    S.POLICY_CHECK: frozenset({S.APPLY_PATCH, S.REVISE, S.FAILED}),
    S.APPLY_PATCH: frozenset({S.RUN_PUBLIC_TESTS, S.REVISE, S.FAILED}),
    S.RUN_PUBLIC_TESTS: frozenset({S.FREEZE, S.REVISE, S.FAILED}),
    S.REVISE: frozenset({S.PROPOSE_PATCH, S.FREEZE, S.ABSTAIN, S.FAILED}),
    S.FREEZE: frozenset({S.COMPLETE, S.FAILED}),
    S.COMPLETE: frozenset(),
    S.ABSTAIN: frozenset(),
    S.FAILED: frozenset(),
}


class _A(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Optional brief reasoning, logged but never executed or trusted by the controller.
    thought: str | None = Field(default=None, max_length=2000)


class ReadFile(_A):
    action: Literal["read_file"]
    path: str = Field(max_length=300)
    start: int = Field(default=1, ge=1)
    end: int | None = Field(default=None, ge=1)


class ListFiles(_A):
    action: Literal["list_files"]
    path: str = Field(default=".", max_length=300)


class Search(_A):
    action: Literal["search"]
    pattern: str = Field(min_length=1, max_length=200)
    path: str = Field(default=".", max_length=300)


class RetrieveEvidence(_A):
    action: Literal["retrieve_evidence"]
    query: str = Field(min_length=3, max_length=1500)


class SymbolLookup(_A):
    action: Literal["symbol_lookup"]
    symbol: str = Field(min_length=2, max_length=120)


class _Sub(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SubRead(_Sub):
    action: Literal["read_file"]
    path: str = Field(max_length=300)
    start: int = Field(default=1, ge=1)
    end: int | None = Field(default=None, ge=1)


class SubSearch(_Sub):
    action: Literal["search"]
    pattern: str = Field(min_length=1, max_length=200)
    path: str = Field(default=".", max_length=300)


class SubSymbol(_Sub):
    action: Literal["symbol_lookup"]
    symbol: str = Field(min_length=2, max_length=120)


class InspectBatch(_A):
    """Up to 4 read-only lookups in ONE model request (saves generations)."""

    action: Literal["inspect_batch"]
    requests: list[Annotated[SubRead | SubSearch | SubSymbol, Field(discriminator="action")]] = (
        Field(min_length=1, max_length=4)
    )


class InspectDiff(_A):
    action: Literal["inspect_diff"]


class CreateReproducer(_A):
    action: Literal["create_reproducer"]
    code: str = Field(min_length=1, max_length=20_000)
    expected_behavior: str = Field(max_length=500)
    observed_on_bug: str = Field(max_length=500)
    evidence_ids: list[str] = Field(default_factory=list, max_length=12)


class EditSpec(_A):
    path: str = Field(max_length=300)
    old_text: str = Field(max_length=50_000)
    new_text: str = Field(max_length=50_000)


class ProposePatch(_A):
    action: Literal["propose_patch"]
    edits: list[EditSpec] = Field(min_length=1, max_length=20)
    rationale: str = Field(max_length=1500)
    public_test_targets: list[str] = Field(default_factory=list, max_length=3)
    evidence_ids: list[str] = Field(default_factory=list, max_length=12)


class FinalizeCandidate(_A):
    action: Literal["finalize_candidate"]


class Abstain(_A):
    action: Literal["abstain"]
    reason: str = Field(max_length=500)


Action = Annotated[
    ReadFile | ListFiles | Search | RetrieveEvidence | SymbolLookup | InspectBatch | InspectDiff
    | CreateReproducer | ProposePatch | FinalizeCandidate | Abstain,
    Field(discriminator="action"),
]  # fmt: skip
_ADAPTER: TypeAdapter[Action] = TypeAdapter(Action)

READ_TOOLS = {
    "read_file", "list_files", "search", "retrieve_evidence", "symbol_lookup", "inspect_batch", "inspect_diff",
}  # fmt: skip
ALLOWED_BY_STATE: dict[State, frozenset[str]] = {
    S.INSPECT: frozenset(READ_TOOLS | {"create_reproducer", "abstain"}),
    S.REPRODUCE: frozenset(READ_TOOLS | {"create_reproducer", "abstain"}),
    S.PROPOSE_PATCH: frozenset(READ_TOOLS | {"propose_patch", "finalize_candidate", "abstain"}),
    S.REVISE: frozenset(READ_TOOLS | {"propose_patch", "finalize_candidate", "abstain"}),
}


class ActionParseError(ValueError):
    pass


def extract_json(text: str) -> object:
    """First JSON object in the text (tolerates ``` fences / leading prose)."""
    start = text.find("{")
    if start < 0:
        raise ActionParseError("no JSON object found")
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
    except json.JSONDecodeError as exc:
        raise ActionParseError(f"invalid JSON: {exc.msg}") from None
    return obj


def parse_action(text: str) -> Action:
    obj = extract_json(text)
    if not isinstance(obj, dict):
        raise ActionParseError("action must be a JSON object")
    try:
        return _ADAPTER.validate_python(obj)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise ActionParseError(
            f"schema violation at {'.'.join(map(str, first['loc'])) or 'action'}: {first['msg']}"
        ) from None
