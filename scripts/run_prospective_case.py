"""Phase 8.9.1: budget-enforced runner for the frozen prospective matched-candidate experiment (prospective-eval-0.9).

Default mode performs NO paid inference. `run` requires --authorize-paid-live. Grading is a separate entry point
(scripts/grade_prospective_campaign.py); this script never loads evaluator-only records and never grades.

Matched-candidate order: verify frozen artifacts -> retrieve (SIE) -> extract constraints -> prepare+freeze suite on the baseline ->
B1 repair (stable engine, no verifier access) -> candidate hash -> public tests -> ECV on the IDENTICAL candidate (no revision, no
modification) -> finalize + hash artifacts. One shared BudgetController per case gates every provider request.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from patchproof.budget_next.controller import BudgetBlocked, BudgetController, Limits  # noqa: E402
from patchproof.budget_next.transport import GuardedLLM, RoleScopedSIE, guard_client  # noqa: E402
from patchproof.prospective_exec import (  # noqa: E402
    FreezeLedger,
    LedgerError,
    assert_evaluator_isolated,
    run_case,
)

PRIMARY = ["sympy__sympy-16886", "sympy__sympy-24562", "sympy__sympy-15809"]
PROTOCOL_SHA = "30b31481f97f9d216bfc01eacec6703adc04a9f382f4cbe3681e9bad4dcc3b59"
REGISTRY_SHA = "5af693f4f59acf425ea43393e551c1275d7a9029ab0927e37d28d3fca0cd0038"
EXEC091_SHA = "a3634151e98b2a37647ab7a64ed4a474c909705a7eb8669c194f3ee3fc8a6ad9"
RESULTS = ROOT / "results" / "prospective"
SUITE_BUDGET_NOTE = "verifier generations after freeze are 0 by construction: ECV verification executes tests and mutants only"
PATH_OVERRIDES = {  # validated against patchproof.config.Settings validation aliases
    "runs_dir": "PATCHPROOF_RUNS_DIR", "index_dir": "PATCHPROOF_INDEX_DIR", "cache_path": "PATCHPROOF_CACHE_PATH", "workspace_dir": "PATCHPROOF_WORKSPACE_DIR",
    "trusted_dir": "PATCHPROOF_TRUSTED_DIR", "audit_dir": "PATCHPROOF_AUDIT_DIR", "evaluator_dir": "PATCHPROOF_EVALUATOR_DIR",
}  # fmt: skip


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class NoCandidate(RuntimeError):
    pass


# ------------------------------------------------------------------ frozen artifacts
def verify_frozen(case_id: str | None = None) -> dict[str, Any]:
    pe = ROOT / "prospective"
    assert (pe / "protocol/prospective-eval-0.9.sha256").read_text().strip() == PROTOCOL_SHA, "prospective-eval-0.9 digest mismatch"
    assert sha((pe / "registry/case_registry.json").read_bytes()) == REGISTRY_SHA, "case registry digest mismatch"
    m91 = json.loads((pe / "execution/execution_readiness_manifest.json").read_text())
    assert m91["sha256"] == EXEC091_SHA == (pe / "execution/execution_readiness_manifest.sha256").read_text().strip(), "prospective-exec-0.9.1 mismatch"
    snaps = {c["instance_id"]: c for c in json.loads((pe / "execution/environment_readiness_snapshots.json").read_text())["cases"]}
    out: dict[str, Any] = {"protocol": "OK", "registry": "OK", "exec_0_9_1": "OK", "snapshots": {}}
    for iid in [case_id] if case_id else PRIMARY:
        from patchproof.prepare import snapshot_checksum

        digest, _ = snapshot_checksum(ROOT / "workspaces/prospective_0_9" / iid / "snapshot")
        assert digest == snaps[iid]["snapshot_sha256"], f"{iid}: baseline snapshot changed"
        out["snapshots"][iid] = "OK"
    exec092 = pe / "execution/execution_manifest_0_9_2.json"
    if exec092.exists():
        m = json.loads(exec092.read_text())
        body = {k: v for k, v in m.items() if k != "sha256"}
        assert sha(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()) == m["sha256"] == (pe / "execution/execution_manifest_0_9_2.sha256").read_text().strip(), "prospective-exec-0.9.2 digest mismatch"
        for rel, h in m["runner_files_sha256"].items():
            assert sha((ROOT / rel).read_bytes()) == h, f"runner file changed since freeze: {rel}"
        out["exec_0_9_2"] = "OK"
    else:
        out["exec_0_9_2"] = "NOT_FROZEN"
    return out


def make_settings(run_root: Path):  # noqa: ANN201
    """Explicit prospective storage via the supported PATCHPROOF_* aliases; asserts the resulting Settings really use them."""
    from patchproof.config import Settings

    want = {"runs_dir": run_root / "runs", "index_dir": run_root / "index", "cache_path": run_root / "cache" / "sie_cache.sqlite", "audit_dir": run_root / "audit",
            "workspace_dir": ROOT / "workspaces/prospective_0_9", "trusted_dir": ROOT / "trusted/prospective_0_9"}  # fmt: skip
    for k, p in want.items():
        os.environ[PATH_OVERRIDES[k]] = str(p)
    os.environ.setdefault(PATH_OVERRIDES["evaluator_dir"], str((ROOT.parent / "PatchProof-Evaluator" / "evaluator_private").resolve()))
    s = Settings()
    for k, p in want.items():
        assert Path(getattr(s, k)).resolve() == p.resolve(), f"directory override {k} not honoured"
    return s


@contextlib.contextmanager
def forbid_unguarded_clients():  # noqa: ANN201
    """While active, any component that builds its OWN provider client fails closed; all clients come from build_clients()."""
    import patchproof.llm.client as L
    import patchproof.sie.client as S

    saved = (L.llm_from_settings, S.client_from_settings)

    def deny(*_a: Any, **_k: Any) -> Any:  # noqa: ANN401
        raise RuntimeError("UNGUARDED_CLIENT_CONSTRUCTION_BLOCKED")

    L.llm_from_settings, S.client_from_settings = deny, deny
    try:
        yield
    finally:
        L.llm_from_settings, S.client_from_settings = saved


def build_clients(settings: Any, ctl: BudgetController, *, llm_factory: Any = None, sie_factory: Any = None) -> tuple[GuardedLLM, RoleScopedSIE]:  # noqa: ANN401
    """The ONLY place provider clients are built. Every transport is wrapped by guard_client with the shared controller."""
    from patchproof.llm.client import llm_from_settings
    from patchproof.sie.client import client_from_settings

    raw = (llm_factory or llm_from_settings)(settings)
    sie = (sie_factory or client_from_settings)(settings)
    guard_client(raw._t, ctl)  # noqa: SLF001
    guard_client(sie, ctl)
    return GuardedLLM(raw, ctl, raw), RoleScopedSIE(sie, ctl)


# ------------------------------------------------------------------ production stage parts
class ProductionParts:
    """Real components: StructuralRetriever + QuoteController (compat-0.8 verifier preparation), stable ProductRepairAgent for B1, DockerBackend."""

    def __init__(self, settings: Any, case: Any, prep: Any, manifest: dict[str, Any], run_root: Path, run_id: str, llm: Any, sie: Any) -> None:  # noqa: ANN401
        self.s, self.case, self.prep, self.manifest, self.root, self.run_id, self.llm, self.sie = settings, case, prep, manifest, run_root, run_id, llm, sie
        self.snap, self.ecv, self.cons, self.pool, self.agent, self.met = prep.snapshot_dir(case.instance_id), None, {}, [], None, None
        self.patch, self.sha, self.targets = None, None, []

    def _raw_backend(self):  # noqa: ANN202
        from patchproof.tools.docker_backend import DockerBackend

        return DockerBackend(self.s.sandbox_image, workspace_root=self.s.workspace_dir, forbidden_roots=[self.s.evaluator_dir], extra_mount_root=self.s.runs_dir)

    def _backend(self):  # noqa: ANN202
        from patchproof.repair_next.orchestrator import CountingBackend

        return CountingBackend(self._raw_backend())

    def retrieve(self) -> dict[str, Any]:
        from patchproof.evidence.extraction import build_evidence_pool, evidence_digest
        from patchproof.retrieval_next.retriever import StructuralRetriever

        s = self.s
        ret = StructuralRetriever(case=self.case, snapshot_dir=self.snap, snapshot_sha256=self.manifest["snapshot_sha256"], index_dir=s.index_dir / "ecv", evaluator_dir=None, sie=self.sie,
                                  cache_path=s.cache_path, embed_model=s.sie_embed_model, rerank_model=s.sie_rerank_model, bm25_candidates=s.bm25_candidates, semantic_top_k=s.semantic_top_k,
                                  final_k=s.final_evidence_k, token_budget=s.evidence_token_budget, batch_size=s.embed_batch_size)  # fmt: skip
        ret.build_index()
        ret.load()
        out = ret.retrieve(self.case.problem_statement, "sie")
        self.pool = build_evidence_pool(self.case, out.selection)
        return {"evidence_count": len(self.pool), "evidence_digest": evidence_digest(self.pool)}

    def extract(self) -> dict[str, Any]:
        from patchproof.evidence.extraction import extract_constraints

        ext = extract_constraints(self.llm, self.pool)
        self.cons = {c.constraint_id: c for c in ext.constraints}
        return {"constraints": len(self.cons), "rejected_constraints": len(ext.rejected)}

    def prepare_suite(self) -> dict[str, Any]:
        from patchproof.compat_next.quotes import QuoteController

        if not self.cons:
            return {"outcome": "ABSTAIN", "reason": "NO_CONSTRAINTS", "verifier_generations": 0}
        try:
            self.ecv = QuoteController(constraints=self.cons, evidence={e.evidence_id: e for e in self.pool}, snapshot=self.snap, workdir=self.root / "ecv_work", backend=self._backend(), llm=self.llm,
                                       case_id=self.case.instance_id, base_commit=self.case.base_commit)  # fmt: skip
            p = self.ecv.prepare()
        except BudgetBlocked as exc:
            return {"outcome": "PREPARATION_FAILED", "reason": f"budget:{exc.reason}", "verifier_generations": getattr(self.ecv, "requests", None)}
        except Exception as exc:  # noqa: BLE001
            return {"outcome": "PREPARATION_FAILED", "reason": type(exc).__name__, "verifier_generations": getattr(self.ecv, "requests", None)}
        if self.ecv.frozen:
            return {"outcome": "FROZEN", "suite_sha256": self.ecv.suite_digest, "verifier_generations": self.ecv.requests}
        return {"outcome": "ABSTAIN", "reason": str(p.get("reason") or p.get("status")), "verifier_generations": self.ecv.requests}

    def generate_candidate(self) -> dict[str, Any]:
        """B1: stable engine. Receives NO suite, specs, counterexamples, ECV object or feedback."""
        from patchproof.agent.controller import Limits as AgentLimits
        from patchproof.agent.runs import RunStore
        from patchproof.audit import AuditLog
        from patchproof.benchmark.conditions import load_run_candidate
        from patchproof.product.agent_adapter import ProductRepairAgent
        from patchproof.retrieval.pipeline import Retriever
        from patchproof.tools.executor import ToolExecutor
        from patchproof.tools.policy import ActionPolicy

        s, case, prep = self.s, self.case, self.prep
        ret = Retriever(case=case, snapshot_dir=self.snap, snapshot_sha256=self.manifest["snapshot_sha256"], index_dir=s.index_dir / "b1", evaluator_dir=s.evaluator_dir, sie=self.sie,
                        cache_path=s.cache_path, embed_model=s.sie_embed_model, rerank_model=s.sie_rerank_model, bm25_candidates=s.bm25_candidates, semantic_top_k=s.semantic_top_k,
                        final_k=s.final_evidence_k, token_budget=s.evidence_token_budget, batch_size=s.embed_batch_size)  # fmt: skip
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
        self.agent = ProductRepairAgent(case=case, mode="sie", run_id=self.run_id, llm=self.llm, retriever=ret, executor=ex, prep=prep, store=store, audit=audit, limits=lim, sie_models=(s.sie_embed_model, s.sie_rerank_model), mode_actions="batch")  # fmt: skip
        self.met = self.agent.run()
        loaded = load_run_candidate(s.runs_dir, self.run_id)
        if loaded["patch"] is None:
            raise NoCandidate(str(self.met.termination_reason)[:120])
        self.patch, self.sha, self.targets = loaded["patch"], loaded["frozen"]["patch_sha256"], list(loaded.get("targets") or [])
        return {"candidate_sha256": self.sha, "attempts": self.met.repair_attempts, "termination": str(self.met.termination_reason)[:120], "llm_requests": self.met.llm_requests}

    def public_tests(self) -> dict[str, Any]:
        return {"candidate_sha256": self.sha, "outcome": str(self.met.public_test_status), "publicly_verified": bool(self.met.publicly_verified)}

    def ecv_verify(self) -> dict[str, Any]:
        from patchproof.prepare import snapshot_checksum

        cand = self.prep.candidate_dir(self.case.instance_id)
        before = snapshot_checksum(cand)[0]
        if self.ecv is None or not self.ecv.frozen:
            return {"candidate_sha256": self.sha, "candidate_modified": False, "decision": "NOT_RUN", "reason": "no frozen suite"}
        backend = self._backend()

        def public(ws: Path) -> bool:
            r = backend.run(["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", *(self.targets or ["."])], mount_dir=ws, writable=False, timeout_s=self.s.public_test_timeout_s)
            return r.exit_code == 0 and not r.timed_out

        gen_before = self.ecv.requests
        rep = self.ecv.verify(cand, self.patch, self.sha, public)
        assert self.ecv.requests == gen_before, "verifier generation after freeze"
        return {"candidate_sha256": self.sha, "candidate_modified": snapshot_checksum(cand)[0] != before, "decision": rep["decision"], "reason_codes": list(rep.get("reason_codes", [])),
                "verifier_generations_after_freeze": 0}  # fmt: skip


# ------------------------------------------------------------------ orchestration
def execute_case(case_id: str, run_id: str, run_root: Path, parts: Any, ctl: BudgetController) -> dict[str, Any]:  # noqa: ANN401
    ledger = FreezeLedger(run_root / "ledger.jsonl", case_id)
    t0 = time.monotonic()
    stages = {
        "protocol_verified": lambda: {"frozen_artifacts": verify_frozen(case_id)}, "evidence_retrieved": parts.retrieve, "constraints_extracted": parts.extract,
        "suite_frozen": parts.prepare_suite, "candidate_generated": parts.generate_candidate, "public_tests_run": parts.public_tests, "ecv_evaluated": parts.ecv_verify,
    }  # fmt: skip
    status = run_case(case_id, ledger, stages)
    ctl._persist()  # noqa: SLF001
    snap = ctl.snapshot() if hasattr(ctl, "snapshot") else {}
    summary = {"case_id": case_id, "run_id": run_id, "label": "LIVE" if os.environ.get("PP_RUN_LABEL") != "SCRIPTED_NON_LIVE" else "SCRIPTED_NON_LIVE", "protocol": "prospective-eval-0.9", "status": status,
               "stages": {r["stage"]: {k: r[k] for k in r if k not in ("prev", "t")} for r in ledger.rows}, "budget": snap, "duration_s": round(time.monotonic() - t0, 1), "grading": "NOT_RUN", "note": SUITE_BUDGET_NOTE}  # fmt: skip
    out = run_root / "run_summary.json"
    with open(out, "x") as fh:
        fh.write(json.dumps(summary, indent=2, sort_keys=True, default=str) + "\n")
    return summary


def run_dir_for(case_id: str, run_id: str, *, rerun: bool) -> Path:
    base = RESULTS / case_id
    existing = [p for p in base.glob("*/ledger.jsonl")] if base.exists() else []
    if existing and not rerun:
        raise SystemExit(f"REFUSED: {case_id} already has a recorded run ({existing[0].parent.name}); reruns need --rerun-authorized and a distinct --run-id")
    d = base / run_id
    if d.exists():
        raise SystemExit(f"REFUSED: run id {run_id} already exists")
    d.mkdir(parents=True)
    return d


def credentials_present() -> bool:
    from patchproof.config import Settings

    s = Settings()
    return bool(s.sie_api_key and s.sie_api_key.get_secret_value().strip())


def cmd_readiness(args: argparse.Namespace) -> int:
    from patchproof.tools.docker_backend import docker_available, image_present

    res: dict[str, Any] = {"mode": "NON_LIVE_READINESS", "paid_inference": 0}
    res["frozen"] = verify_frozen(args.case)
    ok, why = docker_available()
    res["docker"] = "OK" if ok else f"UNAVAILABLE: {why}"
    res["sandbox_image"] = "OK" if image_present("patchproof-sandbox:py39") else "MISSING"
    res["disk_free_gib"] = round(shutil.disk_usage(ROOT).free / 2**30, 2)
    res["credentials_present"] = credentials_present()
    s = make_settings(RESULTS / "_readiness_unused")
    res["models"] = {"generation": s.safe_summary()["llm_effective_model"], "embedding": s.sie_embed_model, "rerank": s.sie_rerank_model}
    res["limits"] = asdict(Limits())
    ev = Path(s.evaluator_dir)
    assert_evaluator_isolated(ev, ROOT, [s.workspace_dir, s.runs_dir])
    res["evaluator_isolated"] = True
    print(json.dumps(res, indent=2, default=str))
    return 0 if ok and res["sandbox_image"] == "OK" else 1


def cmd_run(args: argparse.Namespace) -> int:
    if not args.authorize_paid_live:
        print("NON-LIVE: refusing to run. Paid live execution requires --authorize-paid-live (explicit user authorization). Use `readiness` for non-live checks.")
        return 2
    if args.case not in PRIMARY:
        print("REFUSED: only frozen primary cases may run; automatic replacement is not permitted")
        return 2
    verify_frozen(args.case)
    if not (ROOT / "prospective/execution/execution_manifest_0_9_2.json").exists():
        print("REFUSED: prospective-exec-0.9.2 is not frozen")
        return 2
    root = run_dir_for(args.case, args.run_id, rerun=args.rerun_authorized)
    settings = make_settings(root)
    from patchproof.prepare import Preparer
    from patchproof.registry import load_registry

    reg = load_registry(ROOT / "prospective/cases")
    prep = Preparer(settings.trusted_dir, settings.workspace_dir)
    manifest = prep.verify(reg[args.case])
    ctl = BudgetController(Limits(), job_dir=root)
    llm, sie = build_clients(settings, ctl)
    with forbid_unguarded_clients():
        parts = ProductionParts(settings, reg[args.case], prep, manifest, root, args.run_id, llm, sie)
        summary = execute_case(args.case, args.run_id, root, parts, ctl)
    print(json.dumps({k: summary[k] for k in ("case_id", "run_id", "status", "duration_s")}, indent=2))
    return 0


def cmd_finalize(_: argparse.Namespace) -> int:
    from patchproof.prospective_exec import grading_may_start, queue_for_grading

    ledgers, cands = [], {}
    for iid in PRIMARY:
        runs = sorted((RESULTS / iid).glob("*/ledger.jsonl")) if (RESULTS / iid).exists() else []
        if not runs:
            ledgers.append(FreezeLedger(RESULTS / iid / "_none" / "ledger.jsonl", iid))
            continue
        led = FreezeLedger(runs[0], iid)
        ledgers.append(led)
        cands[iid] = runs[0].parent
    ready = grading_may_start(ledgers)
    for led in ledgers:
        if led.case_id in cands and led.done("candidate_generated") and led.done("artifacts_finalized") and not led.done("queued_for_grading"):
            cand_file = next(Path(cands[led.case_id]).glob("runs/*/candidate.patch"), None)
            if cand_file is not None:
                with contextlib.suppress(LedgerError):
                    queue_for_grading(led, ledgers, cand_file)
    print(json.dumps({"campaign_finalized": ready, "cases": {x.case_id: ("FINAL" if x.rows else "NOT_RUN") for x in ledgers}, "grading": "NOT_STARTED"}, indent=2))
    return 0 if ready else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("readiness", help="non-live checks (no provider requests)")
    r.add_argument("--case", choices=PRIMARY)
    r.set_defaults(fn=cmd_readiness)
    v = sub.add_parser("verify-manifest", help="verify frozen protocol, registry, snapshots and execution manifests")
    v.add_argument("--case", choices=PRIMARY)
    v.set_defaults(fn=lambda a: print(json.dumps(verify_frozen(a.case), indent=2)) or 0)
    x = sub.add_parser("run", help="execute one frozen primary case (paid; needs --authorize-paid-live)")
    x.add_argument("--case", required=True)
    x.add_argument("--run-id", required=True)
    x.add_argument("--authorize-paid-live", action="store_true")
    x.add_argument("--rerun-authorized", action="store_true")
    x.set_defaults(fn=cmd_run)
    f = sub.add_parser("finalize", help="check campaign finalization and queue candidates (does not grade)")
    f.set_defaults(fn=cmd_finalize)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
