"""Bounded, allowlisted, sanitized per-specification diagnostics. Model-generated text is treated as untrusted data."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

DIAG_SCHEMA = "ecv-next-diag-1"
SPEC_SCHEMA = "ecv-spec-1"
STAGES = ("invalid_json", "schema", "capability", "duplicate", "semantic", "oracle", "baseline", "coverage", "accepted")
MAX_EXCERPT = 240
MAX_REASONS = 8
MAX_PER_ROUND = 16
MAX_TOTAL = 64
MAX_JSON_BYTES = 64 * 1024
_SECRET = re.compile(r"(sk-[A-Za-z0-9]{8,}|ghp_[A-Za-z0-9]{8,}|Bearer\s+[A-Za-z0-9._-]{8,}|(api[_-]?key|token|secret|password)\s*[:=]\s*\S+)", re.I)
_PATH = re.compile(r"(/Users|/home|/private|/var|/tmp|[A-Za-z]:\\)[^\s\"']*")  # noqa: S108
_ENV = re.compile(r"\b[A-Z][A-Z0-9_]{3,}=\S+")


def sanitize(text: Any, limit: int = MAX_EXCERPT) -> str:
    t = re.sub(r"\s+", " ", str(text))
    t = _SECRET.sub("[redacted]", t)
    t = _PATH.sub("[path]", t)
    t = _ENV.sub("[env]", t)
    t = "".join(ch for ch in t if ch.isprintable())
    return t[:limit]


def sha256_text(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


class SpecDiagnostic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spec_id: str
    round: int = Field(ge=1, le=3)
    spec_schema_version: str = SPEC_SCHEMA
    constraint_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list, max_length=8)
    classification: str = "unknown"  # required | advisory | unknown (from the constraint, never from the model)
    stage: str  # last stage reached or the stage that rejected it
    outcome: str  # ACCEPTED_FOR_BASELINE | REJECTED | QUARANTINED
    rejection_kind: str | None = None  # invalid_json | schema | semantic | oracle | unsupported_capability | duplicate | baseline_failure | coverage_failure
    reason_codes: list[str] = Field(default_factory=list, max_length=MAX_REASONS)
    excerpt: str = ""  # allowlisted fields only, sanitized, bounded; NOT the provider response
    unsupported_capabilities: list[str] = Field(default_factory=list, max_length=6)
    missing_preconditions: list[str] = Field(default_factory=list, max_length=6)
    oracle_grounding_failure: str | None = None
    schema_ok: bool = False
    semantic_ok: bool | None = None
    oracle_ok: bool | None = None
    baseline_ok: bool | None = None  # None = not executed yet
    correction_attempted: bool = False
    correction_outcome: str | None = None  # None | ACCEPTED | STILL_REJECTED | NOT_ATTEMPTED
    spec_digest: str | None = None  # sha256 of the canonical allowlisted spec view (or of the sanitized item when unparsable)
    provider_output_sha256: str  # hash of the full provider reply for this round; the excerpt is NOT that reply


class DiagnosticSink:
    def __init__(self) -> None:
        self.items: list[SpecDiagnostic] = []
        self.rounds: list[dict[str, Any]] = []
        self.truncated = False

    def add_round(self, diags: list[SpecDiagnostic], meta: dict[str, Any]) -> None:
        self.rounds.append(meta)
        for d in diags[:MAX_PER_ROUND]:
            if len(self.items) >= MAX_TOTAL:
                self.truncated = True
                return
            self.items.append(d)
        if len(diags) > MAX_PER_ROUND:
            self.truncated = True

    def to_dict(self) -> dict[str, Any]:
        out = {"schema": DIAG_SCHEMA, "rounds": self.rounds, "specs": [d.model_dump(mode="json") for d in self.items], "truncated": self.truncated}
        while len(json.dumps(out)) > MAX_JSON_BYTES and out["specs"]:
            out["specs"].pop()
            out["truncated"] = True
        return out
