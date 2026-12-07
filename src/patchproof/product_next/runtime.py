"""Successor runtime: real retrieval -> real evidence pool -> real constraint extraction -> ECV suite prepared and frozen -> GuidedRepairAgent. No manually selected evidence.
Only the model/SIE transports may be scripted (by the caller)."""

from __future__ import annotations

import time
from typing import Any

from patchproof.ecv_next3.controller3 import SuccessorController
from patchproof.evidence.extraction import build_evidence_pool, evidence_digest, extract_constraints
from patchproof.verification.models import sha256_text

PRESENTATION = {  # explicit successor mapping; historical artifacts are never renamed
    "agent_terminal_state": "execution_status", "candidate_status": "candidate_generation_outcome", "publicly_verified": "public_tests_passed (NOT ECV acceptance, NOT correctness)",
}  # fmt: skip


class EvidenceBoundController(SuccessorController):
    """Also re-checks evidence digests against the frozen manifest before every candidate verification."""

    def __init__(self, *a: Any, **k: Any) -> None:  # noqa: ANN401
        super().__init__(*a, **k)
        self.evidence_tampered = False

    def verify(self, candidate_dir: Any, patch_text: str, expected_patch_sha256: str, public_runner: Any, **kw: Any) -> dict[str, Any]:  # noqa: ANN401
        if self.frozen and self.manifest is not None:
            for e, h in self.manifest["evidence_sha256"].items():
                if e not in self.evidence or sha256_text(self.evidence[e].text) != h:
                    self.evidence_tampered = True
                    return {"decision": "ABSTAIN", "reason_codes": ["INTEGRITY_FAILURE"], "details": {"cause": "evidence digest mismatch"}, "preparation_status": self.prep_status, "integrity_ok": False}
        return super().verify(candidate_dir, patch_text, expected_patch_sha256, public_runner, **kw)


def prepare_from_retrieval(*, case: Any, retriever: Any, extract_llm: Any, ecv_llm: Any, snapshot: Any, workdir: Any, backend: Any, ecv_replies_builder: Any) -> dict[str, Any]:  # noqa: ANN401
    """ecv_replies_builder(pool, constraints) -> list[str] is the SCRIPTED model hook; it receives only pipeline-derived objects (never candidates)."""
    t0 = time.monotonic()
    out = retriever.retrieve(case.problem_statement, "sie")
    pool = build_evidence_pool(case, out.selection)
    ext = extract_constraints(extract_llm, pool)
    cons = {c.constraint_id: c for c in ext.constraints}
    res: dict[str, Any] = {"retrieval_metrics": out.metrics, "evidence_ids": [e.evidence_id for e in pool], "evidence_digest": evidence_digest(pool), "constraints": list(cons), "rejected_constraints": ext.rejected,
                           "extraction_requests": getattr(extract_llm, "calls", None)}  # fmt: skip
    if not cons:
        res.update(status="NO_CONSTRAINTS", ecv=None)
        return res
    ecv_llm.replies = list(ecv_replies_builder(pool, cons))
    ecv = EvidenceBoundController(constraints=cons, evidence={e.evidence_id: e for e in pool}, snapshot=snapshot, workdir=workdir, backend=backend, llm=ecv_llm, case_id=case.instance_id, base_commit=case.base_commit)
    prep = ecv.prepare()
    res.update(status=prep["status"], ecv=ecv, suite_digest=ecv.suite_digest, coverage=prep.get("coverage"), prepare_seconds=round(time.monotonic() - t0, 2))
    return res


def accounting(*, sie: Any, extract_llm: Any, ecv: Any, agent: Any, ecv_backend: Any, wall_s: float) -> dict[str, Any]:  # noqa: ANN401
    m = agent.m
    return {"retrieval_embedding_requests": sie.calls["embed"] if sie else None, "retrieval_rerank_requests": sie.calls["rerank"] if sie else None, "sie_transport": "scripted" if getattr(sie, "scripted", False) else "real",
            "constraint_extraction_requests": getattr(extract_llm, "calls", None), "verifier_generation_requests": ecv.requests if ecv else None, "repair_generation_requests": m.llm_requests, "agent_tool_calls": m.tool_calls,
            "candidate_attempts": m.repair_attempts, "ecv_and_mutation_sandbox_executions": ecv_backend.runs if ecv_backend else None, "repair_sandbox_executions": None, "input_tokens": None, "output_tokens": None, "provider_credits": None,
            "wall_clock_s": round(wall_s, 2), "unavailable": ["repair_sandbox_executions", "input_tokens", "output_tokens", "provider_credits", "mutation_vs_ecv_sandbox_split"], "caps": {"max_candidates": 3, "verifier_generation_requests": 2}}  # fmt: skip


def present(result: dict[str, Any]) -> dict[str, Any]:
    """Successor presentation: separate fields; `publicly_verified` is never shown as ECV acceptance."""
    last = result["lineage"][-1] if result.get("lineage") else None
    return {"execution_status": result["execution_status"], "candidate_generation_outcome": result["repair_outcome"], "public_test_status": last["public_status"] if last else None, "ecv_decision": last["decision"] if last else "NOT_RUN",
            "independent_correctness": result.get("independent_correctness_final_workspace"), "approval_export_eligible": False, "approval_note": "eligibility is decided by the unchanged approval policy; ECV ACCEPT is not certification"}  # fmt: skip
