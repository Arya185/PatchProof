"""Generic product repair runtime: assembles the existing engines around a job-scoped ProductCaseRecord.

Reuses (unchanged): HardenedPreparer/Preparer, Retriever, RepairAgent, ToolExecutor, DockerBackend, ECVController,
AuditLog. Does not duplicate repair or verification algorithms. All artifacts stay under the job directory.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from patchproof.agent.controller import Limits
from patchproof.agent.runs import RunStore
from patchproof.audit import AuditLog
from patchproof.benchmark.conditions import load_run_candidate
from patchproof.config import Settings
from patchproof.errors import PatchProofError
from patchproof.llm.client import LLMError, llm_from_settings
from patchproof.product.agent_adapter import ProductRepairAgent
from patchproof.product.case_factory import ProductCase
from patchproof.product.diagnostics import DiagnosticsLog, write_json
from patchproof.product.ecv_adapter import ProductECVController
from patchproof.product.environment import check_environment
from patchproof.product.ingest import HardenedPreparer
from patchproof.product.jobs import JobPaths, job_dirs
from patchproof.product.result import ProductReport, Stage
from patchproof.product.safety import (
    CappedLLM,
    Meter,
    ProductBudgetExceeded,
    historical_roots,
    preflight_mounts,
    scan_untrusted_text,
)
from patchproof.retrieval.pipeline import Retriever
from patchproof.sie.client import SIEError, client_from_settings
from patchproof.tools.docker_backend import DockerBackend, docker_available, image_present
from patchproof.tools.executor import ToolExecutor
from patchproof.tools.policy import ActionPolicy
from patchproof.verification.budget import Phase3Budget
from patchproof.verification.controller import ECVController, ECVPaths, PrepareFailure
from patchproof.verification.decision import DecisionConfig

ECV_POLICY = "ecv-v1.1"  # existing frozen policy; selected, not modified


class ProductRuntime:
    def __init__(
        self, paths: JobPaths, case: ProductCase, settings: Settings, *, mode: str = "sie", live: bool = True,
        llm_factory: Callable[[], Any] | None = None, sie_client: Any = None, backend: Any = None,
        max_output_tokens: int = 15_000, max_requests: int = 40, max_seconds: float = 600.0, max_credits: float = 8000.0,
        mocked: bool = False, max_attempts: int = 3, action_mode: str = "batch",
    ) -> None:  # fmt: skip
        self.paths, self.case, self.settings, self.mode, self.live, self.mocked = paths, case, settings, mode, live, mocked
        self.dirs = job_dirs(paths)
        self.meter = Meter(max_output_tokens, max_requests, max_seconds)
        self.max_credits, self.max_attempts, self.action_mode = max_credits, max_attempts, action_mode
        self.pdiag: dict[str, Any] = {}
        self._llm_factory = llm_factory or (lambda: llm_from_settings(settings))
        self._sie = sie_client
        self._backend = backend
        self.rc = case.runtime_case()
        self.prep = HardenedPreparer(paths, "https", 60)

    # ---------------------------------------------------------------- assembly
    def _llm(self) -> CappedLLM:
        return CappedLLM(self._llm_factory(), self.meter)

    def backend(self) -> DockerBackend:
        return self._backend or DockerBackend(
            self.settings.sandbox_image, workspace_root=self.paths.workspaces, forbidden_roots=historical_roots(), extra_mount_root=self.dirs["runs"],
        )  # fmt: skip

    def retriever(self, sie: Any) -> Retriever:
        s = self.settings
        return Retriever(
            case=self.rc, snapshot_dir=self.prep.snapshot_dir(self.rc.instance_id), snapshot_sha256=self.case.snapshot_sha256, index_dir=self.dirs["index"],
            evaluator_dir=None, sie=sie, cache_path=self.dirs["cache"] / "sie_cache.sqlite", embed_model=s.sie_embed_model, rerank_model=s.sie_rerank_model,
            bm25_candidates=s.bm25_candidates, semantic_top_k=s.semantic_top_k, final_k=s.final_evidence_k, token_budget=s.evidence_token_budget, batch_size=s.embed_batch_size,
        )  # fmt: skip

    def ecv(self, retriever: Retriever, audit: AuditLog) -> ECVController:
        return ProductECVController(
            pdiag=self.pdiag, case=self.rc, prep=self.prep, backend=self.backend(), audit=audit, paths=ECVPaths(self.dirs["runs"], self.paths.workspaces, self.dirs["results"]),
            evaluator_dir=None, budget=Phase3Budget(), decision_cfg=DecisionConfig(policy_version=ECV_POLICY), retriever=retriever, mode=self.mode,
            extraction_llm=self._llm(), verifier_llm=self._llm(), test_timeout_s=self.settings.public_test_timeout_s,
        )  # fmt: skip

    # ---------------------------------------------------------------- pipeline
    def run(self, run_id: str = "product-run-1", suite_id: str = "product-suite-1") -> ProductReport:
        t0 = time.monotonic()
        rep = ProductReport(job_id=self.case.job_id, repository_source=self.case.source, resolved_commit=self.case.resolved_commit, snapshot_sha256=self.case.snapshot_sha256,
                            defect_description=self.case.description, mocked_inference=self.mocked, final_status="INFRASTRUCTURE_FAILURE")  # fmt: skip
        audit = AuditLog(self.dirs["audit"] / "product.jsonl", run_id=run_id)

        def stage(name: str, fn: Callable[[], Any], *, fail_status: str | None = None) -> Any:
            s0 = time.monotonic()
            try:
                out = fn()
                rep.stages.append(Stage(name=name, status="OK", duration_s=round(time.monotonic() - s0, 3)))
                return out
            except BaseException as exc:
                rep.stages.append(Stage(name=name, status="FAILED", duration_s=round(time.monotonic() - s0, 3), detail=f"{type(exc).__name__}: {str(exc)[:160]}"))
                raise

        try:
            return self._pipeline(rep, stage, audit, run_id, suite_id, t0)
        except ProductBudgetExceeded as exc:
            rep.final_status, rep.status_detail = "BUDGET_EXHAUSTED", str(exc)[:200]
        except (LLMError, SIEError) as exc:
            kind = getattr(exc, "kind", "")
            rep.final_status = "BUDGET_EXHAUSTED" if kind == "budget" else "PROVIDER_FAILURE"
            rep.status_detail = f"{type(exc).__name__}:{kind}"[:200]
        except _Unsupported as exc:
            rep.final_status, rep.status_detail = "UNSUPPORTED_ENVIRONMENT", str(exc)[:200]
        except PatchProofError as exc:
            rep.final_status, rep.status_detail = "INFRASTRUCTURE_FAILURE", f"{type(exc).__name__}: {str(exc)[:160]}"
        except Exception as exc:  # noqa: BLE001
            rep.final_status, rep.status_detail = "INFRASTRUCTURE_FAILURE", f"{type(exc).__name__}: {str(exc)[:160]}"
        finally:
            if self.pdiag:
                write_json(self.dirs["report"] / "diagnostics", "ecv_prepare.json", self.pdiag)
            rep.duration_s = round(time.monotonic() - t0, 3)
            rep.api_usage = self.meter.snapshot()
            self._write(rep)
        return rep

    def _pipeline(self, rep: ProductReport, stage: Callable[..., Any], audit: AuditLog, run_id: str, suite_id: str, t0: float) -> ProductReport:
        rc, snap = self.rc, self.prep.snapshot_dir(self.rc.instance_id)
        # 1 validate job and snapshot (recomputes the checksum and compares with the manifest)
        stage("validate_snapshot", lambda: self.prep.verify(rc))
        # 2 environment compatibility (static; nothing is installed or executed)
        rep.environment = stage("environment", lambda: check_environment(snap))
        rep.safety_events = scan_untrusted_text(snap)
        if rep.environment["status"] == "UNSUPPORTED_ENVIRONMENT":
            raise _Unsupported(rep.environment["reason"])
        ok, why = docker_available()
        if not ok or not image_present(self.settings.sandbox_image):
            raise PatchProofError(f"sandbox unavailable: {why}")
        pf = stage("sandbox_preflight", lambda: preflight_mounts(self.paths, self.settings.sandbox_image))
        rep.safety_events.append({"event": "SANDBOX_PREFLIGHT", **pf})
        # 3 index + 4 retrieval client
        sie = self._sie if self._sie is not None else (client_from_settings(self.settings) if self.live and self.mode == "sie" else None)
        ret = self.retriever(sie)
        stage("build_index", ret.build_index)
        ret.load()
        # 5-6 ECV preparation: the suite is frozen BEFORE any candidate exists
        ctl = self.ecv(ret, audit)
        suite_ok = False
        try:
            m = stage("ecv_prepare", lambda: ctl.prepare(suite_id))
            suite_ok, rep.frozen_suite_digest = True, m.get("suite_digest") if isinstance(m, dict) else getattr(m, "suite_digest", None)
            rep.ecv_preparation = {"status": "FROZEN", "reason": None, "suite_id": suite_id}
            self.pdiag.setdefault("events", []).append("suite_frozen")
        except PrepareFailure as exc:
            d = exc.diagnostics or {}
            self.pdiag.update({"prepare_failure": {"reason": exc.reason.value, "specs_valid": (d.get("specs") or {}).get("valid"), "specs_rejected": [r.get("reason", "")[:80] for r in (d.get("specs") or {}).get("rejected", [])][:20], "funnel": (d.get("policy_v11") or {}).get("funnel"), "quarantine": (d.get("policy_v11") or {}).get("quarantine")}})
            rep.ecv_preparation = {"status": "ABSTAIN", "reason": exc.reason.value, "detail": str(exc)[:200], "funnel": (d.get("policy_v11") or {}).get("funnel"),
                                   "evidence_count": d.get("evidence_count"), "constraints_extracted": (d.get("extraction") or {}).get("constraints"),
                                   "specs_valid": (d.get("specs") or {}).get("valid")}  # fmt: skip
            rep.stages[-1] = Stage(name="ecv_prepare", status="OK", duration_s=rep.stages[-1].duration_s, detail=f"ABSTAIN {exc.reason.value}; repair continues, verification NOT RUN")
            d_ev = d.get("evidence_count")
            rep.retrieval = {"evidence_count": d_ev, **{k: v for k, v in (d.get("retrieval") or {}).items() if isinstance(v, (int, float, str, bool))}} if d else None
            if d.get("constraints"):
                rep.constraints = [{k: c.get(k) for k in ("constraint_id", "behavioral_statement", "confidence_category", "evidence_ids")} for c in d["constraints"]]
        self.meter.check()
        # 7 repair agent in the isolated workspace
        agent_store = RunStore(self.dirs["runs"], run_id)
        agent_store.create()
        self.prep.reset_candidate(rc.instance_id)
        ex = ToolExecutor(case_id=rc.instance_id, snapshot_dir=snap, candidate_dir=self.prep.candidate_dir(rc.instance_id),
                          policy=ActionPolicy(self.prep.candidate_dir(rc.instance_id), evaluator_dir=self.paths.root.parent.parent / "trusted"),
                          audit=audit, backend=self.backend(), timeout_s=self.settings.public_test_timeout_s)  # fmt: skip
        s = self.settings
        limits = Limits(max_attempts=self.max_attempts, max_tool_calls=s.max_tool_calls, max_generations=min(s.max_generation_requests, 20), wall_clock_s=int(self.meter.max_s),
                        evidence_tokens=s.evidence_token_budget, public_test_timeout_s=s.public_test_timeout_s, max_credits=self.max_credits, context_chars=s.context_chars)  # fmt: skip
        agent = ProductRepairAgent(mode_actions=self.action_mode, diag=DiagnosticsLog(self.dirs["report"] / "diagnostics", "agent_requests.jsonl"), case=rc, mode=self.mode, run_id=run_id, llm=self._llm(), retriever=ret, executor=ex, prep=self.prep, store=agent_store, audit=audit,
                            limits=limits, sie_models=(s.sie_embed_model, s.sie_rerank_model))  # fmt: skip
        met = stage("repair_agent", agent.run)
        rep.public_tests = {"final_state": met.final_state, "termination": met.termination_reason, "reproduction": met.reproduction_status,
                            "public_test_status": met.public_test_status, "publicly_verified": met.publicly_verified, "attempts": met.repair_attempts}  # fmt: skip
        loaded = load_run_candidate(self.dirs["runs"], run_id)
        if loaded["patch"] is None:
            rep.final_status = classify_no_candidate(met.final_state, met.termination_reason)
            rep.status_detail = met.termination_reason[:200]
            if rep.ecv_preparation and rep.ecv_preparation["status"] == "ABSTAIN":
                rep.ecv_verification = None
            return rep
        rep.candidate_sha256 = loaded["frozen"]["patch_sha256"]
        # 8 candidate freeze ordering and integrity
        if suite_ok:
            from patchproof.verification.freeze import load_manifest

            rep.candidate_frozen_after_suite = loaded["frozen"]["frozen_at"] > __import__("datetime").datetime.fromisoformat(load_manifest(ctl.paths.suite_dir(suite_id))["frozen_at"]).timestamp()
        if not met.publicly_verified:
            rep.final_status, rep.status_detail = "PUBLIC_TESTS_FAILED", "candidate frozen but public checks did not verify it"
            return rep
        if not suite_ok:
            rep.final_status = "NOT_RUN"
            rep.status_detail = "ECV verification NOT RUN: no frozen suite (preparation abstained); candidate is uncertified"
            return rep
        # 9 ECV verification against the frozen suite
        vr = stage("ecv_verify", lambda: ctl.verify(suite_id, loaded["patch"], public_targets=loaded["targets"], verification_id=f"{run_id}-ecv"))
        d = vr.as_dict()
        rep.ecv_verification = {"decision": vr.decision.state.value, "reasons": [r.value for r in vr.decision.reasons]}
        rep.mutation = d.get("mutation")
        rep.final_status = vr.decision.state.value  # ACCEPT | REJECT | ABSTAIN, never inferred
        return rep

    def _write(self, rep: ProductReport) -> None:
        p = self.dirs["report"] / "product_report.json"
        p.write_text(rep.model_dump_json(indent=2))
        p.chmod(0o600)


def classify_no_candidate(final_state: str, termination: str) -> str:
    """Map an agent run that produced no frozen candidate to a product status without conflating causes.

    Model-format or loop limits (e.g. too_many_invalid_actions) are NO_CANDIDATE, not infrastructure failures.
    """
    term = termination.lower()
    if "budget" in term or "credit" in term:
        return "BUDGET_EXHAUSTED"
    if term.startswith("infrastructure_failure"):
        return "PROVIDER_FAILURE" if any(k in term for k in ("provider", "rate_limited", "unavailable")) else "INFRASTRUCTURE_FAILURE"
    return "NO_CANDIDATE"


class _Unsupported(PatchProofError):
    pass


def settings_from_env() -> Settings:
    return Settings()  # reads .env; provider credentials stay in this trusted process only


__all__ = ["ProductRuntime", "ProductReport", "Path", "settings_from_env"]


def independent_check(rt: ProductRuntime, check_script: str, timeout_s: int = 60) -> dict[str, Any]:
    """Trusted correctness check, OUTSIDE the agent loop: runs a script against a copy of the candidate workspace in the
    restricted sandbox. The result is reported separately and is never fed back to the agent."""
    import shutil

    cand = rt.prep.candidate_dir(rt.rc.instance_id)
    work = rt.paths.workspaces / rt.rc.instance_id / "independent_eval"
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(cand, work, symlinks=False)
    checks = rt.dirs["runs"] / "independent_checks"
    checks.mkdir(exist_ok=True, mode=0o700)
    (checks / "check.py").write_text(check_script)
    r = rt.backend().run(["python", "/repro/check.py"], mount_dir=work, writable=False, timeout_s=timeout_s, extra_ro_mount=checks)
    return {"passed": r.exit_code == 0 and not r.timed_out, "exit_code": r.exit_code, "timed_out": r.timed_out, "output_tail": (r.stdout + r.stderr)[-300:]}
