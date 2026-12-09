"""Phase 8.10D: prospective runner v2 (prospective-exec-0.9.3). Same matched-candidate protocol as run_prospective_case.py (kept unchanged and
still bound to exec-0.9.2) with two infrastructure repairs:

* public tests run through the frozen repository-aware profile (prospective-testrunner-1), selected from the baseline before repair;
* sanitized, write-once verifier and test-execution diagnostics are persisted and hash-bound to the run ledger.

Default mode makes no paid requests. `run` needs --authorize-paid-live; a case that already has a recorded run additionally needs
--exploratory-rerun-authorized and is labelled EXPLORATORY_POST_INFRASTRUCTURE_FIX_RERUN (never an untouched prospective first attempt).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
_spec = importlib.util.spec_from_file_location("run_prospective_case_v1", ROOT / "scripts/run_prospective_case.py")
base = importlib.util.module_from_spec(_spec)
sys.modules["run_prospective_case_v1"] = base
_spec.loader.exec_module(base)

from patchproof.budget_next.controller import BudgetBlocked, BudgetController, Limits  # noqa: E402
from patchproof.prospective_exec import FreezeLedger, run_case  # noqa: E402
from patchproof.prospective_exec import diagnostics as diag  # noqa: E402
from patchproof.prospective_exec import testrunner as tr  # noqa: E402
from patchproof.prospective_exec.agent import ProspectiveRepairAgent  # noqa: E402

PRIMARY, RESULTS, sha = base.PRIMARY, base.RESULTS, base.sha
PARENT_EXEC_092_SHA = "2fe198e04f887a1901c9e5cdbf084120b38e80b98619ad0594f0bbf5bac43a25"
EXEC_DIR = ROOT / "prospective/execution"
ORIGINAL_RUN = {"sympy__sympy-16886": "p16886-r1"}


def manifest_chain() -> list[Path]:
    """prospective-exec-0.9.N manifests (N >= 3), oldest first."""
    return sorted(EXEC_DIR.glob("execution_manifest_0_9_[3-9].json"), key=lambda p: int(p.stem.rsplit("_", 1)[1]))


def latest_manifest() -> Path | None:
    chain = manifest_chain()
    return chain[-1] if chain else None


def verify_frozen_v2(case_id: str | None = None) -> dict[str, Any]:
    out = base.verify_frozen(case_id)  # protocol, registry, exec-0.9.1, snapshots, exec-0.9.2 and its runner files (unchanged)
    assert (EXEC_DIR / "execution_manifest_0_9_2.sha256").read_text().strip() == PARENT_EXEC_092_SHA
    chain = manifest_chain()
    if not chain:
        out["exec_chain"] = "NOT_FROZEN"
        return out
    parent_sha, versions = PARENT_EXEC_092_SHA, []
    for path in chain:
        m = json.loads(path.read_text())
        body = {k: v for k, v in m.items() if k != "sha256"}
        assert sha(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()) == m["sha256"] == path.with_suffix(".sha256").read_text().strip(), f"{path.name}: digest mismatch"
        assert m["parent_execution_manifest"]["sha256"] == parent_sha, f"{path.name}: parent digest mismatch"
        parent_sha, versions = m["sha256"], [*versions, m["manifest_version"]]
    for rel, h in m["implementation_files_sha256"].items():  # only the ACTIVE (latest) manifest binds current files
        assert sha((ROOT / rel).read_bytes()) == h, f"implementation file changed since freeze: {rel}"
    out["exec_chain"] = versions
    out["active_manifest"] = {"version": m["manifest_version"], "sha256": m["sha256"]}
    return out


class PartsV2(base.ProductionParts):
    """ProductionParts + frozen test-runner profile + diagnostic persistence. No change to prompts, retrieval, extraction, verification or repair strategy."""

    def __init__(self, *a: Any, reference_targets: dict[str, str] | None = None, **k: Any) -> None:  # noqa: ANN401
        super().__init__(*a, **k)
        self.reference_targets = reference_targets
        self.profile, self.profile_meta = None, None
        self.test_records: list[dict[str, Any]] = []
        self.ecv_test_records: list[dict[str, Any]] = []
        self.artifacts: dict[str, Any] = {}

    def _backend(self):  # noqa: ANN202
        """ECV and matched-public-test backend. Typed-runner `/repro` mounts and mutated workspaces live in the ECV working directory, so both permitted mount
        roots are the prospective workspace root (the v1 backend used the runs directory as the /repro root, which rejects `ecv_work`)."""
        from patchproof.repair_next.orchestrator import CountingBackend
        from patchproof.tools.docker_backend import DockerBackend

        return CountingBackend(DockerBackend(self.s.sandbox_image, workspace_root=self.s.workspace_dir, forbidden_roots=[self.s.evaluator_dir], extra_mount_root=self.s.workspace_dir))

    @property
    def ecv_workdir(self) -> Path:
        return Path(self.prep.workspace_dir) / self.case.instance_id / f"ecv_work_{self.run_id}"

    @property
    def fixed_targets(self) -> tuple[str, ...]:
        """The FIXED matched public-test target set: the pre-declared public reference module(s) for the case (baseline_public_tests.json, fixed before any run),
        independent of whatever the agent explores. Used identically for the baseline, the candidate, ECV and the profile probe."""
        ref = self.reference_targets or {r["instance_id"]: r["public_test_module"] for r in json.loads((EXEC_DIR / "baseline_public_tests.json").read_text())["results"]}
        return (ref[self.case.instance_id],)

    def retrieve(self) -> dict[str, Any]:
        out = super().retrieve()
        self.profile, probe = tr.select_profile(self._raw_backend(), self.snap, list(self.fixed_targets), self.s.sandbox_image)
        rec = {"schema_version": diag.SCHEMA_VERSION, "kind": "runner_profile", "profile": {"kind": self.profile.kind, "argv_prefix": list(self.profile.argv_prefix), "image": self.profile.image, "infra_sha256": self.profile.infra_sha256,
               "selection_basis": self.profile.selection_basis, "adapter_version": self.profile.adapter_version}, "profile_sha256": self.profile.digest(), "probe": {k: v for k, v in probe.items() if k != "probe_argv"},
               "frozen_before": "repair_generation"}  # fmt: skip
        self.artifacts["runner_profile"] = diag.write_once(self.root, "runner_profile.json", rec)
        return {**out, "runner": self.profile.kind, "runner_profile_sha256": self.profile.digest(), "runner_profile_artifact_sha256": self.artifacts["runner_profile"]["sha256"]}

    def prepare_suite(self) -> dict[str, Any]:
        from patchproof.compat_next.quotes import QuoteController

        p: dict[str, Any] | None = None
        freeze: dict[str, Any]
        if not self.cons:
            freeze = {"status": "ABSTAIN", "reason": "NO_CONSTRAINTS"}
            ctl: Any = SimpleNamespace(diags=[], correction={}, requests=0, PROTOCOL=None, unsupported=[])
        else:
            ctl = None
            try:
                self.ecv = ctl = QuoteController(constraints=self.cons, evidence={e.evidence_id: e for e in self.pool}, snapshot=self.snap, workdir=self.ecv_workdir, backend=self._backend(), llm=self.llm,
                                                 case_id=self.case.instance_id, base_commit=self.case.base_commit)  # fmt: skip
                p = ctl.prepare()
                freeze = {"status": p["status"] if ctl.frozen else "ABSTAIN", "reason": None if ctl.frozen else str(p.get("reason") or p.get("status")), "suite_digest": ctl.suite_digest}
            except BudgetBlocked as exc:
                freeze = {"status": "PREPARATION_FAILED", "reason": f"budget:{exc.reason}"}
            except Exception as exc:  # noqa: BLE001
                freeze = {"status": "PREPARATION_FAILED", "reason": type(exc).__name__}
            ctl = ctl or SimpleNamespace(diags=[], correction={}, requests=0, PROTOCOL=None, unsupported=[])
        meta = diag.write_once(self.root, "verifier_diagnostics.json", diag.build_verifier_diagnostics(ctl, p, run_id=self.run_id, case_id=self.case.instance_id, freeze=freeze))
        self.artifacts["verifier_diagnostics"] = meta
        outcome = "FROZEN" if getattr(self.ecv, "frozen", False) else ("PREPARATION_FAILED" if freeze["status"] == "PREPARATION_FAILED" else "ABSTAIN")
        res: dict[str, Any] = {"outcome": outcome, "verifier_generations": getattr(ctl, "requests", 0), "diagnostics_sha256": meta["sha256"], "freeze_status": freeze["status"]}
        if freeze.get("reason"):
            res["reason"] = freeze["reason"]
        if outcome == "FROZEN":
            res["suite_sha256"] = self.ecv.suite_digest
        return res

    def generate_candidate(self) -> dict[str, Any]:
        """B1 repair: identical to v1 except public tests use the frozen profile. Receives no suite/specs/ECV feedback."""
        from patchproof.agent.controller import Limits as AgentLimits
        from patchproof.agent.runs import RunStore
        from patchproof.audit import AuditLog
        from patchproof.benchmark.conditions import load_run_candidate
        from patchproof.retrieval.pipeline import Retriever
        from patchproof.tools.executor import ToolExecutor
        from patchproof.tools.policy import ActionPolicy

        s, case, prep = self.s, self.case, self.prep
        ret = Retriever(case=case, snapshot_dir=self.snap, snapshot_sha256=self.manifest["snapshot_sha256"], index_dir=s.index_dir / "b1", evaluator_dir=s.evaluator_dir, sie=self.sie, cache_path=s.cache_path,
                        embed_model=s.sie_embed_model, rerank_model=s.sie_rerank_model, bm25_candidates=s.bm25_candidates, semantic_top_k=s.semantic_top_k, final_k=s.final_evidence_k,
                        token_budget=s.evidence_token_budget, batch_size=s.embed_batch_size)  # fmt: skip
        ret.build_index()
        ret.load()
        store = RunStore(s.runs_dir, self.run_id)
        store.create()
        audit = AuditLog(s.audit_dir / f"{self.run_id}.jsonl", run_id=self.run_id)
        prep.reset_candidate(case.instance_id)
        cand = prep.candidate_dir(case.instance_id)
        ex = ToolExecutor(case_id=case.instance_id, snapshot_dir=self.snap, candidate_dir=cand, policy=ActionPolicy(cand, evaluator_dir=s.evaluator_dir), audit=audit, backend=self._raw_backend(), timeout_s=s.public_test_timeout_s)  # fmt: skip
        lim = AgentLimits(max_attempts=min(s.max_repair_attempts, 3), max_tool_calls=s.max_tool_calls, max_generations=20, wall_clock_s=600, evidence_tokens=s.evidence_token_budget,
                          public_test_timeout_s=s.public_test_timeout_s, max_inspect_generations=s.max_inspect_generations, max_reproduction_generations=s.max_reproduction_generations,
                          max_patch_generations=s.max_patch_generations, max_verify_generations=s.max_verify_generations, context_chars=s.context_chars, max_credits=None)  # fmt: skip
        self.agent = ProspectiveRepairAgent(case=case, mode="sie", run_id=self.run_id, llm=self.llm, retriever=ret, executor=ex, prep=prep, store=store, audit=audit, limits=lim, sie_models=(s.sie_embed_model, s.sie_rerank_model),
                                            mode_actions="batch", profile=self.profile, snapshot_dir=self.snap, test_records=self.test_records)  # fmt: skip
        try:
            self.met = self.agent.run()
        finally:
            self._persist_tests("test_execution_diagnostics.json", self.test_records, "b1_public_tests")
        loaded = load_run_candidate(s.runs_dir, self.run_id)
        if loaded["patch"] is None:
            raise base.NoCandidate(str(self.met.termination_reason)[:120])
        self.patch, self.sha, self.targets = loaded["patch"], loaded["frozen"]["patch_sha256"], list(loaded.get("targets") or [])
        return {"candidate_sha256": self.sha, "attempts": self.met.repair_attempts, "termination": str(self.met.termination_reason)[:120], "llm_requests": self.met.llm_requests,
                "test_diagnostics_sha256": self.artifacts["b1_public_tests"]["sha256"]}  # fmt: skip

    def _persist_tests(self, name: str, records: list[dict[str, Any]], key: str) -> None:
        prof = {"kind": self.profile.kind, "profile_sha256": self.profile.digest(), "adapter_version": tr.ADAPTER_VERSION}
        self.artifacts[key] = diag.write_once(self.root, name, diag.build_test_diagnostics(records, run_id=self.run_id, profile=prof))

    def public_tests(self) -> dict[str, Any]:
        """Matched public-test evaluation on the FIXED target set: the plan is written (write-once) BEFORE anything runs; baseline and candidate use the
        identical profile, targets, arguments and image. The agent's own exploratory runs are reported separately and are not used for matching."""
        cand_dir = self.prep.candidate_dir(self.case.instance_id)
        targets = list(self.fixed_targets)
        plan = {"schema_version": diag.SCHEMA_VERSION, "kind": "matched_public_evaluation_plan", "case_id": self.case.instance_id, "fixed_targets": targets, "target_origin": "pre-declared public reference modules; not agent selected",
                "agent_exploratory_targets": list(self.targets)[:3], "profile_sha256": self.profile.digest(), "argv_prefix": list(self.profile.argv_prefix), "image": self.profile.image, "timeout_s": self.s.public_test_timeout_s,
                "baseline_snapshot_sha256": self.manifest["snapshot_sha256"], "candidate_sha256": self.sha, "conditions": ["baseline", "candidate"]}  # fmt: skip
        plan_meta = diag.write_once(self.root, "matched_public_evaluation_plan.json", plan)
        backend = self._backend()
        b, brec = tr.run_profile(backend, self.profile, self.snap, targets, snapshot=self.snap, timeout_s=self.s.public_test_timeout_s, label="matched_baseline")
        c, crec = tr.run_profile(backend, self.profile, cand_dir, targets, snapshot=self.snap, timeout_s=self.s.public_test_timeout_s, label="matched_candidate")
        new_failures = sorted(set(c["failed"]) - set(b["failed"]))
        identical = brec["profile_sha256"] == crec["profile_sha256"] == plan["profile_sha256"] and brec["targets"] == crec["targets"] == targets
        verified = identical and c["outcome"] == "passed" and b["outcome"] in ("passed", "failed") and not new_failures
        result = {"schema_version": diag.SCHEMA_VERSION, "kind": "matched_public_evaluation_result", "plan_sha256": plan_meta["sha256"], "candidate_sha256": self.sha, "identical_configuration": identical,
                  "baseline": brec["parsed"], "candidate": crec["parsed"], "baseline_classification": brec["classification"], "candidate_classification": crec["classification"], "new_failures": new_failures[:50],
                  "matched_public_verified": verified}  # fmt: skip
        res_meta = diag.write_once(self.root, "matched_public_evaluation_result.json", result)
        self.artifacts["matched_public_plan"], self.artifacts["matched_public_result"] = plan_meta, res_meta
        return {"candidate_sha256": self.sha, "outcome": c["outcome"], "matched_public_verified": verified, "matched_baseline_outcome": b["outcome"], "new_failures_count": len(new_failures), "plan_sha256": plan_meta["sha256"],
                "result_sha256": res_meta["sha256"], "agent_reported_public_status": str(self.met.public_test_status), "agent_reported_publicly_verified": bool(self.met.publicly_verified)}  # fmt: skip

    def ecv_verify(self) -> dict[str, Any]:
        from patchproof.prepare import snapshot_checksum

        cand = self.prep.candidate_dir(self.case.instance_id)
        before = snapshot_checksum(cand)[0]
        if self.ecv is None or not self.ecv.frozen:
            return {"candidate_sha256": self.sha, "candidate_modified": False, "decision": "NOT_RUN", "reason": "no frozen suite"}
        backend = self._backend()

        def public(ws: Path) -> bool:
            res, rec = tr.run_profile(backend, self.profile, ws, list(self.fixed_targets), snapshot=self.snap, timeout_s=self.s.public_test_timeout_s, label="ecv_public")
            self.ecv_test_records.append(rec)
            return res["outcome"] == "passed"

        gen_before = self.ecv.requests
        try:
            rep = self.ecv.verify(cand, self.patch, self.sha, public)
        finally:
            self._persist_tests("ecv_public_test_diagnostics.json", self.ecv_test_records, "ecv_public_tests")
        assert self.ecv.requests == gen_before, "verifier generation after freeze"
        return {"candidate_sha256": self.sha, "candidate_modified": snapshot_checksum(cand)[0] != before, "decision": rep["decision"], "reason_codes": list(rep.get("reason_codes", [])), "verifier_generations_after_freeze": 0,
                "test_diagnostics_sha256": self.artifacts["ecv_public_tests"]["sha256"]}  # fmt: skip


def interpret(status: str, rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Explicit, separate fields: a finalized runner is not a verified repair, and missing evaluations are NOT_RUN, never success."""
    g = lambda stage, key, default="NOT_RUN": rows.get(stage, {}).get(key, default) if rows.get(stage, {}).get("status") == "OK" else default  # noqa: E731
    return {"runner_completed": status == "FINALIZED", "candidate_generated": rows.get("candidate_generated", {}).get("status") == "OK", "suite_outcome": g("suite_frozen", "outcome"),
            "matched_public_verified": g("public_tests_run", "matched_public_verified"), "ecv_decision": g("ecv_evaluated", "decision"), "verified_repair": "NOT_ESTABLISHED", "correctness": "UNKNOWN_GRADING_NOT_RUN"}  # fmt: skip


def execute_case_v2(case_id: str, run_id: str, run_root: Path, parts: Any, ctl: BudgetController, *, classification: str, verify: Any = None) -> dict[str, Any]:  # noqa: ANN401
    ledger = FreezeLedger(run_root / "ledger.jsonl", case_id)
    t0 = time.monotonic()
    stages = {"protocol_verified": lambda: {"frozen_artifacts": (verify or verify_frozen_v2)(case_id)}, "evidence_retrieved": parts.retrieve, "constraints_extracted": parts.extract, "suite_frozen": parts.prepare_suite,
              "candidate_generated": parts.generate_candidate, "public_tests_run": parts.public_tests, "ecv_evaluated": parts.ecv_verify}  # fmt: skip
    status = run_case(case_id, ledger, stages)
    ctl._persist()  # noqa: SLF001
    summary = {"case_id": case_id, "run_id": run_id, "label": "LIVE" if os.environ.get("PP_RUN_LABEL") != "SCRIPTED_NON_LIVE" else "SCRIPTED_NON_LIVE", "classification": classification, "protocol": "prospective-eval-0.9",
               "execution_manifest": (latest_manifest().stem.replace("execution_manifest_", "prospective-exec-").replace("_", ".") if latest_manifest() else None), "status": status, "stages": {r["stage"]: {k: r[k] for k in r if k not in ("prev", "t")} for r in ledger.rows}, "budget": ctl.snapshot(),
               "duration_s": round(time.monotonic() - t0, 1), "grading": "NOT_RUN", "diagnostic_artifacts": {k: v for k, v in getattr(parts, "artifacts", {}).items()}}
    summary["interpretation"] = interpret(status, summary["stages"])  # fmt: skip
    with open(run_root / "run_summary.json", "x") as fh:
        fh.write(json.dumps(summary, indent=2, sort_keys=True, default=str) + "\n")
    return summary


def classification_for(case_id: str) -> str:
    prior = ORIGINAL_RUN.get(case_id)
    return "EXPLORATORY_POST_INFRASTRUCTURE_FIX_RERUN" if prior and (RESULTS / case_id / prior / "ledger.jsonl").exists() else "PROSPECTIVE_FIRST_ATTEMPT"


def cmd_run(args: argparse.Namespace) -> int:
    if not args.authorize_paid_live:
        print("NON-LIVE: refusing to run. Paid live execution requires --authorize-paid-live (explicit user authorization).")
        return 2
    if args.case not in PRIMARY:
        print("REFUSED: only frozen primary cases may run; automatic replacement is not permitted")
        return 2
    verify_frozen_v2(args.case)
    if latest_manifest() is None:
        print("REFUSED: no prospective execution manifest beyond 0.9.2 is frozen")
        return 2
    cls = classification_for(args.case)
    if cls.startswith("EXPLORATORY") and not args.exploratory_rerun_authorized:
        print(f"REFUSED: {args.case} already has the original prospective attempt; a post-fix rerun needs --exploratory-rerun-authorized and a distinct --run-id")
        return 2
    root = base.run_dir_for(args.case, args.run_id, rerun=args.exploratory_rerun_authorized)
    settings = base.make_settings(root)
    from patchproof.prepare import Preparer
    from patchproof.registry import load_registry

    reg = load_registry(ROOT / "prospective/cases")
    prep = Preparer(settings.trusted_dir, settings.workspace_dir)
    manifest = prep.verify(reg[args.case])
    ctl = BudgetController(Limits(), job_dir=root)
    llm, sie = base.build_clients(settings, ctl)
    with base.forbid_unguarded_clients():
        parts = PartsV2(settings, reg[args.case], prep, manifest, root, args.run_id, llm, sie)
        summary = execute_case_v2(args.case, args.run_id, root, parts, ctl, classification=cls)
    print(json.dumps({k: summary[k] for k in ("case_id", "run_id", "classification", "status", "duration_s")}, indent=2))
    return 0


def cmd_readiness(args: argparse.Namespace) -> int:
    rc = base.cmd_readiness(args)
    print(json.dumps({"v2": verify_frozen_v2(args.case)}, indent=2))
    return rc


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("readiness")
    r.add_argument("--case", choices=PRIMARY)
    r.set_defaults(fn=cmd_readiness)
    v = sub.add_parser("verify-manifest")
    v.add_argument("--case", choices=PRIMARY)
    v.set_defaults(fn=lambda a: print(json.dumps(verify_frozen_v2(a.case), indent=2)) or 0)
    x = sub.add_parser("run")
    x.add_argument("--case", required=True)
    x.add_argument("--run-id", required=True)
    x.add_argument("--authorize-paid-live", action="store_true")
    x.add_argument("--exploratory-rerun-authorized", action="store_true")
    x.set_defaults(fn=cmd_run)
    f = sub.add_parser("finalize")
    f.set_defaults(fn=base.cmd_finalize)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
