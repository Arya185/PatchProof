"""Independent verifier context.

The verifier is built ONLY from public case text, base-snapshot evidence, provenance records and the
extracted constraints. Forbidden inputs are REJECTED (raise) rather than silently omitted, so a caller
that tries to leak a candidate patch, repair history or private benchmark data fails loudly.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from patchproof.errors import PatchProofError
from patchproof.evidence.constraints import Constraint
from patchproof.evidence.extraction import VerifierEvidence

FORBIDDEN_FIELDS = frozenset(
    {
        "candidate_patch", "candidate", "patch", "diff", "model_patch", "repair_history", "repair_messages",
        "repair_conversation", "repair_reasoning", "repair_thoughts", "proposed_solution", "reference_patch",
        "gold_patch", "test_patch", "fail_to_pass", "pass_to_pass", "heldout", "held_out", "evaluator",
        "evaluator_dir", "evaluation", "api_key", "credentials", "env", "environ", "secrets", "paths", "workspace",
        "host_path", "candidate_sha256", "transcript",
    }
)  # fmt: skip
PRIVATE_RECORD_KEYS = frozenset({"patch", "test_patch", "fail_to_pass", "pass_to_pass", "environment_setup_commit",
                                 "eval_script", "hints_text", "gold_patch", "reference_patch"})  # fmt: skip
ALLOWED_EVIDENCE_KEYS = frozenset({"evidence_id", "case_id", "repository", "base_commit", "relative_path", "start_line",
                                   "end_line", "symbol", "source_type", "content_hash", "provenance_group", "derived_from",
                                   "retrieval_score", "rerank_score", "trust_category", "text"})  # fmt: skip


class ContextViolation(PatchProofError):
    code = "VERIFIER_CONTEXT_VIOLATION"


class VerifierContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: str
    repository: str
    base_commit: str
    snapshot_sha256: str
    problem_statement: str
    evidence: tuple[dict[str, Any], ...]
    constraints: tuple[Constraint, ...] = ()
    template_version: str
    candidate_exposed: bool = False  # always False for a pre-freeze context


def evidence_record(ev: VerifierEvidence) -> dict[str, Any]:
    s = ev.item.source
    return {
        "evidence_id": ev.evidence_id, "case_id": ev.item.case_id, "repository": ev.item.repository,
        "base_commit": s.repo_commit, "relative_path": s.path, "start_line": s.start_line, "end_line": s.end_line,
        "symbol": s.symbol, "source_type": s.source_type.value, "content_hash": ev.item.content_hash,
        "provenance_group": ev.item.provenance_group, "derived_from": list(ev.item.derived_from),
        "retrieval_score": ev.item.retrieval_score, "rerank_score": ev.item.rerank_score,
        "trust_category": ev.item.trust_category, "text": ev.text,
    }  # fmt: skip


def build_verifier_context(
    *, case_id: str, repository: str, base_commit: str, snapshot_sha256: str, problem_statement: str,
    evidence: list[VerifierEvidence], constraints: list[Constraint] | None = None, template_version: str,
    **forbidden: Any,
) -> VerifierContext:  # fmt: skip
    bad = sorted(k for k in forbidden if k.lower() in FORBIDDEN_FIELDS)
    if bad or forbidden:
        raise ContextViolation(
            f"forbidden or unknown verifier-context inputs rejected: {sorted(forbidden)}"
        )
    records = []
    for ev in evidence:
        rec = evidence_record(ev)
        if PRIVATE_RECORD_KEYS & {k.lower() for k in rec} or set(rec) - ALLOWED_EVIDENCE_KEYS:
            raise ContextViolation("private or unknown field in evidence record")
        records.append(rec)
    return VerifierContext(
        case_id=case_id, repository=repository, base_commit=base_commit, snapshot_sha256=snapshot_sha256,
        problem_statement=problem_statement, evidence=tuple(records), constraints=tuple(constraints or ()),
        template_version=template_version,
    )  # fmt: skip


def assert_candidate_not_in_context(
    ctx: VerifierContext, candidate_patch: str, *, min_len: int = 20
) -> None:
    """Defence in depth for tests/audits: no added line of the candidate patch may appear in the context."""
    blob = ctx.model_dump_json()
    for line in candidate_patch.splitlines():
        if (
            line.startswith("+")
            and not line.startswith("+++")
            and len(line.strip("+ ").strip()) >= min_len
        ):
            if line[1:].strip() in blob:
                raise ContextViolation("candidate patch text found in verifier context")
