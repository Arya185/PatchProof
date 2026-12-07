"""Successor job runtime (product-next-0.6): the existing ProductRuntime assembly (ingestion-prepared snapshot, environment checks, sandbox preflight, Docker backend,
meters, audit) with the successor retrieval + ECV-guided repair in `_pipeline`. Writes the SAME report/candidate artifacts as the stable runtime so the unchanged
approval and export services enforce their rules on successor candidates."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from patchproof.agent.controller import Limits
from patchproof.agent.runs import RunStore
from patchproof.audit import AuditLog
from patchproof.benchmark.conditions import load_run_candidate
from patchproof.errors import PatchProofError
from patchproof.evidence.extraction import build_evidence_pool, extract_constraints
from patchproof.product.environment import check_environment
from patchproof.product.result import ProductReport
from patchproof.product.runtime import ProductRuntime, _Unsupported, classify_no_candidate
from patchproof.product.safety import historical_roots, preflight_mounts, scan_untrusted_text
from patchproof.product_next.agent import SuccessorRepairAgent
from patchproof.product_next.runtime import EvidenceBoundController
from patchproof.repair_next.orchestrator import CountingBackend
from patchproof.retrieval_next.retriever import StructuralRetriever
from patchproof.sie.client import client_from_settings
from patchproof.tools.docker_backend import DockerBackend, docker_available, image_present
from patchproof.tools.executor import ToolExecutor
from patchproof.tools.policy import ActionPolicy

LINEAGE_FILE = "successor_lineage.json"


class _EmittingAgent(SuccessorRepairAgent):
    """Emits real audit events for verification milestones (only when they actually happened)."""

    audit_sink: Any = None
    targets_now: list[str] = []  # noqa: RUF012

    def _attempt(self, a: Any) -> str:  # noqa: ANN401
        self.targets_now = list(getattr(a, "public_test_targets", []) or [])[:3] or list(self.test_candidates[:2])
        n = len(self.lineage)
        v = super()._attempt(a)
        if len(self.lineage) > n and self.audit_sink:
            r = self.lineage[-1]
            if r["decision"] != "NOT_RUN":
                self.audit_sink("ecv_verified", {"decision": r["decision"], "attempt": r["attempt"]})
                if r.get("mutation") and r["mutation"].get("status") == "RAN":
                    self.audit_sink("mutation_verified", {"eligible": r["mutation"].get("eligible")})
            if v == "ecv_feedback":
                self.audit_sink("revision_requested", {"trigger": (r.get("revision_eligibility") or {}).get("reason")})
        return v


class SuccessorProductRuntime(ProductRuntime):
    def retriever(self, sie: Any) -> StructuralRetriever:  # noqa: ANN401
        s = self.settings
        return StructuralRetriever(case=self.rc, snapshot_dir=self.prep.snapshot_dir(self.rc.instance_id), snapshot_sha256=self.case.snapshot_sha256, index_dir=self.dirs["index"], evaluator_dir=None, sie=sie,
                                   cache_path=self.dirs["cache"] / "sie_cache.sqlite", embed_model=s.sie_embed_model, rerank_model=s.sie_rerank_model, bm25_candidates=s.bm25_candidates, semantic_top_k=s.semantic_top_k,
                                   final_k=s.final_evidence_k, token_budget=s.evidence_token_budget, batch_size=s.embed_batch_size)  # fmt: skip

    def _pipeline(self, rep: ProductReport, stage: Any, audit: AuditLog, run_id: str, suite_id: str, t0: float) -> ProductReport:  # noqa: ANN401
        rc, snap = self.rc, self.prep.snapshot_dir(self.rc.instance_id)

        def ev(action: str, details: dict[str, Any] | None = None, component: str = "successor") -> None:
            audit.emit(component=component, action=action, decision="allow", outcome="success", reason_code=action.upper()[:60], case_id=rc.instance_id, details=details or {})

        stage("validate_snapshot", lambda: self.prep.verify(rc))
        rep.environment = stage("environment", lambda: check_environment(snap))
        rep.safety_events = scan_untrusted_text(snap)
        if rep.environment["status"] == "UNSUPPORTED_ENVIRONMENT":
            raise _Unsupported(rep.environment["reason"])
        ok, why = docker_available()
        if not ok or not image_present(self.settings.sandbox_image):
            raise PatchProofError(f"sandbox unavailable: {why}")
        pf = stage("sandbox_preflight", lambda: preflight_mounts(self.paths, self.settings.sandbox_image))
        rep.safety_events.append({"event": "SANDBOX_PREFLIGHT", **pf})
        sie = self._sie if self._sie is not None else (client_from_settings(self.settings) if self.live and self.mode == "sie" else None)
        ret = self.retriever(sie)
        stage("build_index", ret.build_index)
        ret.load()
        # retrieval -> evidence pool -> constraints (verifier side), then suite frozen BEFORE any candidate exists
        root_backend = CountingBackend(DockerBackend(self.settings.sandbox_image, workspace_root=self.paths.root, forbidden_roots=historical_roots(), extra_mount_root=self.paths.root))
        holder: dict[str, Any] = {}

        def prepare() -> dict[str, Any]:
            out = ret.retrieve(rc.problem_statement, self.mode)
            if getattr(ret, "last", None):
                ev("structural_expansion", {k: ret.last.get(k) for k in ("added", "unresolved", "max_additional", "per_seed", "max_depth")})
            pool = build_evidence_pool(rc, out.selection)
            ext = extract_constraints(self._llm(), pool)
            cons = {c.constraint_id: c for c in ext.constraints}
            ev("constraint_extraction", {"constraints": len(cons)}, component="ecv")
            rep.retrieval = {k: out.metrics.get(k) for k in ("retrieved_chunks", "unique_source_files", "evidence_tokens", "candidate_pool_size", "evidence_groups")}
            rep.evidence_ids = [e.evidence_id for e in pool]
            rep.constraints = [{"constraint_id": c.constraint_id, "behavioral_statement": c.behavioral_statement, "confidence_category": str(c.confidence_category), "evidence_ids": list(c.evidence_ids)} for c in cons.values()]
            holder["structural"] = getattr(ret, "last", None)
            if not cons:
                holder["ecv"] = None
                rep.ecv_preparation = {"status": "ABSTAIN", "reason": "NO_CONSTRAINTS", "detail": "no constraints extracted; verification NOT RUN"}
                return {"status": "NO_CONSTRAINTS"}
            ecv = EvidenceBoundController(constraints=cons, evidence={e.evidence_id: e for e in pool}, snapshot=snap, workdir=self.dirs["runs"] / "ecv_next", backend=root_backend, llm=self._llm(), case_id=rc.instance_id, base_commit=rc.base_commit)
            p = ecv.prepare()
            holder["ecv"] = ecv
            if ecv.requests > 1:
                ev("verification_correction", {"generation_requests": ecv.requests}, component="ecv")
            if ecv.frozen:
                ev("suite_freeze", {"digest": ecv.suite_digest, "status": p["status"]}, component="ecv")
                rep.frozen_suite_digest = ecv.suite_digest
                rep.ecv_preparation = {"status": p["status"], "reason": None, "suite_id": suite_id}
            else:
                rep.ecv_preparation = {"status": "ABSTAIN", "reason": p.get("reason") or p["status"], "detail": "no usable specification; verification NOT RUN"}
            return p

        stage("ecv_prepare", prepare)
        ecv = holder.get("ecv")
        self.meter.check()
        agent_store = RunStore(self.dirs["runs"], run_id)
        agent_store.create()
        self.prep.reset_candidate(rc.instance_id)
        cand_dir = self.prep.candidate_dir(rc.instance_id)
        ex = ToolExecutor(case_id=rc.instance_id, snapshot_dir=snap, candidate_dir=cand_dir, policy=ActionPolicy(cand_dir, evaluator_dir=self.paths.root.parent.parent / "trusted"), audit=audit, backend=self.backend(), timeout_s=self.settings.public_test_timeout_s)  # fmt: skip
        s = self.settings
        limits = Limits(max_attempts=min(self.max_attempts, 3), max_tool_calls=s.max_tool_calls, max_generations=min(s.max_generation_requests, 20), wall_clock_s=int(self.meter.max_s), evidence_tokens=s.evidence_token_budget,
                        public_test_timeout_s=s.public_test_timeout_s, max_credits=self.max_credits, context_chars=s.context_chars)  # fmt: skip
        cell: dict[str, Any] = {}

        def public(ws: Path) -> bool:
            tg = cell["agent"].targets_now or ["."]
            r = root_backend.run(["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", *tg], mount_dir=ws, writable=False, timeout_s=s.public_test_timeout_s)
            return r.exit_code == 0 and not r.timed_out

        agent = _EmittingAgent(case=rc, mode=self.mode, run_id=run_id, llm=self._llm(), retriever=ret, executor=ex, prep=self.prep, store=agent_store, audit=audit, limits=limits, sie_models=(s.sie_embed_model, s.sie_rerank_model),
                               ecv=ecv or _NoSuite(), public_runner=public)  # fmt: skip
        agent.audit_sink = lambda action, d: ev(action, d)
        cell["agent"] = agent
        met = stage("repair_agent", agent.run)
        rep.public_tests = {"final_state": met.final_state, "termination": met.termination_reason, "reproduction": met.reproduction_status, "public_test_status": met.public_test_status, "publicly_verified": met.publicly_verified, "attempts": met.repair_attempts}  # fmt: skip
        self._lineage(agent, ecv, ret, root_backend, holder, rep, run_id)
        loaded = load_run_candidate(self.dirs["runs"], run_id)
        if loaded["patch"] is None:
            rep.final_status = classify_no_candidate(met.final_state, met.termination_reason)
            rep.status_detail = met.termination_reason[:200]
            return rep
        rep.candidate_sha256 = loaded["frozen"]["patch_sha256"]
        if not met.publicly_verified:
            rep.final_status, rep.status_detail = "PUBLIC_TESTS_FAILED", "candidate frozen but public checks did not verify it"
            return rep
        final = next((r for r in agent.lineage if r["candidate_sha256"] == rep.candidate_sha256), None)  # the decision of THIS candidate only; never an earlier one
        if ecv is None or not ecv.frozen or final is None or final["decision"] == "NOT_RUN":
            rep.final_status, rep.status_detail = "NOT_RUN", "ECV verification NOT RUN for the final candidate; uncertified"
            return rep
        rep.ecv_verification = {"decision": final["decision"], "reasons": list(final["reason_codes"])}
        m = final.get("mutation") or {}
        rep.mutation = {"attempted": m.get("attempted"), "eligible": m.get("eligible"), "killed": m.get("combined_killed"), "survived": m.get("surviving"), "killed_by_public": m.get("public_killed"), "killed_by_ecv_only": m.get("additional_ecv_only_kills")} if m.get("status") == "RAN" else None  # fmt: skip
        rep.final_status = final["decision"]
        ev("final_decision", {"decision": final["decision"]})
        return rep

    def _lineage(self, agent: Any, ecv: Any, ret: Any, backend: Any, holder: dict[str, Any], rep: ProductReport, run_id: str) -> None:  # noqa: ANN401
        rows = []
        for r in agent.lineage:
            m = r.get("mutation") or {}
            rows.append({"attempt": r["attempt"], "candidate_sha256": r["candidate_sha256"], "parent_candidate_sha256": r["parent_candidate_sha256"], "revision_trigger": r["revision_trigger"], "public_status": r["public_status"], "ecv_decision": r["decision"],
                         "reason_codes": r["reason_codes"], "frozen_suite_digest": r["frozen_suite_digest"], "suite_digest_consistent": r.get("suite_digest_consistent"),
                         "mutation": {k: m.get(k) for k in ("status", "attempted", "eligible", "public_killed", "combined_killed", "additional_ecv_only_kills", "surviving")} if m else None, "budget": r["budget"]})  # fmt: skip
        diags = [{"spec_id": d.spec_id, "outcome": d.outcome, "reason_codes": list(d.reason_codes)[:4], "baseline_ok": d.baseline_ok} for d in (ecv.diags if ecv else [])][:64]
        out = {"engine": "successor", "protocol": "patchproof-next-0.5", "label": "successor lineage (development-only; adaptive to the frozen suite, not independent evaluation)", "candidates": rows, "duplicate_candidates": agent.duplicate_count, "no_progress": agent.no_progress,
               "structural_expansion": {k: (holder.get("structural") or {}).get(k) for k in ("added", "unresolved", "max_additional", "per_seed", "max_depth", "new_candidates", "already_in_pool")} if holder.get("structural") else None,
               "specifications": diags, "verifier_generation_requests": ecv.requests if ecv else None, "frozen_suite_digest": getattr(ecv, "suite_digest", None), "coverage": (ecv.coverage() if ecv and ecv.frozen else None),
               "ecv_sandbox_executions": backend.runs, "unavailable": ["repair_sandbox_executions", "provider_credits_prospective_cap"], "generated_at": time.time()}  # fmt: skip
        out["coverage"] = {k: v for k, v in (out["coverage"] or {}).items() if k != "rows"} or None
        d = self.dirs["report"]
        (d / LINEAGE_FILE).write_text(json.dumps(out, indent=1, sort_keys=True, default=str))
        (d / LINEAGE_FILE).chmod(0o600)


class _NoSuite:
    frozen, manifest, suite_digest = False, None, None
