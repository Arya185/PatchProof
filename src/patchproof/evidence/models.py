"""Typed scaffolding for the evidence engine. Scoring/ECV logic is NOT implemented in Phase 1."""

from __future__ import annotations

import hashlib
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SourceType(StrEnum):
    SOURCE_CODE = "source_code"
    TEST = "test"
    DOCUMENTATION = "documentation"
    ISSUE_TEXT = "issue_text"
    DOCSTRING = "docstring"


def content_hash(text: str) -> str:
    """SHA-256 over UTF-8 text with newlines normalised to LF."""
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def source_id(repo_commit: str, path: str, start_line: int, end_line: int) -> str:
    """Deterministic ID for a source span: depends only on commit, path and line range."""
    key = f"{repo_commit}\0{path}\0{start_line}\0{end_line}"
    return "src_" + hashlib.sha256(key.encode()).hexdigest()[:16]


def evidence_id(source: str, chash: str) -> str:
    return "ev_" + hashlib.sha256(f"{source}\0{chash}".encode()).hexdigest()[:16]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class EvidenceSource(_Frozen):
    source_id: str
    path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    source_type: SourceType
    repo_commit: str = Field(pattern=r"^[0-9a-f]{40}$")

    @model_validator(mode="after")
    def _range(self) -> EvidenceSource:
        if self.end_line < self.start_line:
            raise ValueError("end_line < start_line")
        return self

    @classmethod
    def create(
        cls, repo_commit: str, path: str, start_line: int, end_line: int, source_type: SourceType
    ) -> EvidenceSource:
        return cls(
            source_id=source_id(repo_commit, path, start_line, end_line),
            path=path,
            start_line=start_line,
            end_line=end_line,
            source_type=source_type,
            repo_commit=repo_commit,
        )


class EvidenceItem(_Frozen):
    evidence_id: str
    source: EvidenceSource
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    retrieval_score: float | None = None
    provenance_group: str | None = None  # EvidenceGroup.group_id

    @classmethod
    def from_text(
        cls,
        source: EvidenceSource,
        text: str,
        retrieval_score: float | None = None,
        provenance_group: str | None = None,
    ) -> EvidenceItem:
        h = content_hash(text)
        return cls(
            evidence_id=evidence_id(source.source_id, h),
            source=source,
            content_hash=h,
            retrieval_score=retrieval_score,
            provenance_group=provenance_group,
        )


class EvidenceGroup(_Frozen):
    """Items sharing provenance (e.g. same file/author) for later independence analysis."""

    group_id: str
    description: str
    evidence_ids: tuple[str, ...] = ()


class RetrievalResult(_Frozen):
    query: str
    items: tuple[EvidenceItem, ...]
    embed_model: str | None = None
    rerank_model: str | None = None
    sie_request_ids: tuple[str, ...] = ()


class BehaviouralConstraint(_Frozen):
    constraint_id: str
    statement: str
    supporting_evidence_ids: tuple[str, ...]
    # Phase 1: structure only; no scoring semantics are attached.


class VerificationResult(_Frozen):
    candidate_patch_sha256: str
    status: str = "not_implemented"  # Phase 1 placeholder; ECV arrives in Phase 2+
    constraints_checked: tuple[str, ...] = ()
    notes: str = ""
