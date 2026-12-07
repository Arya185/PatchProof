"""Phase 8.4 integrated synthetic workflow: real indexer + structural expansion + (SCRIPTED) SIE + real constraint extraction + ECV freeze + real RepairAgent + Docker.
Models and SIE are SCRIPTED; evidence is never hand-selected. Not live autonomous repair."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import run_repair_next_demo as D
import tests.agent_fixture as af

from patchproof.agent.controller import Limits
from patchproof.audit import verify_chain
from patchproof.config import Settings
from patchproof.prepare import snapshot_checksum
from patchproof.product_next import selector
from patchproof.product_next.agent import SuccessorRepairAgent as GuidedRepairAgent
from patchproof.product_next.runtime import accounting, prepare_from_retrieval, present
from patchproof.repair_next.orchestrator import CountingBackend, run_guided
from patchproof.retrieval_next import fixture as F
from patchproof.retrieval_next.retriever import StructuralRetriever
from patchproof.retrieval_next.scripted_sie import ScriptedSIE
from patchproof.tools.docker_backend import DockerBackend

OUT = Path("results/phase8_4") / ("run_" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))


class ExtractLLM:  # SCRIPTED constraint-extraction model; reads ids from the real prompt
    model = "scripted-extract"

    def __init__(self, empty: bool = False) -> None:
        self.calls, self.empty = 0, empty

    def chat(self, messages):  # noqa: ANN001, ANN201
        self.calls += 1
        txt = messages[-1]["content"]
        ids = {m.group(2): m.group(1) for m in re.finditer(r'<evidence id="([^"]+)" trust="[^"]*" path="([^"]+)"', txt)}
        if self.empty or "docs/stats.md" not in ids:
            return SimpleNamespace(content=json.dumps({"constraints": []}))
        issue, doc = ids["ISSUE"], ids["docs/stats.md"]
        base = {"preconditions": [], "prohibited_behavior": "", "applicable_symbols": ["median"], "conflict_status": "none", "executable_status": "executable", "rationale": "documented", "confidence_category": "explicit_documented"}
        cons = [{**base, "behavioral_statement": "median of an even-length sorted sequence is the mean of the two middle elements", "expected_behavior": "returns the arithmetic mean of the two middle elements", "evidence_ids": [issue, doc]},
                {**base, "behavioral_statement": "median of an odd-length sequence is the middle element", "expected_behavior": "returns the middle element", "evidence_ids": [doc]}]  # fmt: skip
        return SimpleNamespace(content=json.dumps({"constraints": cons}))


def specs_builder(pool, cons):  # noqa: ANN001, ANN201
    doc = next(e for e in pool if e.item.source.path == "docs/stats.md")
    byn = sorted(cons.values(), key=lambda c: -len(c.evidence_ids))
    out = []
    for c, sent, rule, xs, pres in ((byn[0], F.EVEN, "median_even", [1, 2, 3, 4], ["nonempty", "all_numeric", "even_length", "sorted"]), (byn[1], "For an odd-length sequence, the median is the middle element.", "median_odd", [1, 2, 3], ["nonempty", "all_numeric", "odd_length", "sorted"])):
        s = doc.text.find(sent)
        g = {"evidence_id": doc.evidence_id, "evidence_sha256": hashlib.sha256(doc.text.encode()).hexdigest(), "span_start": s, "span_end": s + len(sent), "constraint_id": c.constraint_id, "rule_id": rule, "rule_params": {}}
        out.append({"spec_version": "ecv-spec-2", "test_id": f"t_{rule}", "constraint_id": c.constraint_id, "approved_module": "pkg.stats", "approved_symbol": "median", "inputs": [D.fx._lst(xs)], "preconditions": [D.fx._pre(p) for p in pres],
                    "assertion": {"relation": "eq", "actual": {"op": "result"}}, "grounding": [g]})  # fmt: skip
    return [json.dumps({"tests": out, "unsupported_constraints": []})]


def run(sid, title, script_fn, expect, tmp, *, empty_extract=False):  # noqa: ANN001, ANN201
    af.ISSUE = F.ISSUE
    t0 = time.monotonic()
    root = tmp / sid
    box = {}
    env = af.make_env(root, script_fn(box), files=F.FILES, limits=Limits(public_test_timeout_s=120, max_attempts=3, max_credits=None))
    snap, cand = env.prep.snapshot_dir(af.CASE_ID), env.prep.candidate_dir(af.CASE_ID)
    sel = selector.persist(root, "successor")  # persisted BEFORE execution
    snap_before = snapshot_checksum(snap)[0]
    sie = ScriptedSIE()
    ret = StructuralRetriever(case=env.case, snapshot_dir=snap, snapshot_sha256=snap_before, index_dir=root / "idx", sie=sie, cache_path=root / "emb.sqlite", final_k=6, token_budget=12000, evaluator_dir=root / "evaluator_private")
    ret.build_index()
    be = CountingBackend(DockerBackend(Settings(_env_file=None).sandbox_image, workspace_root=root, forbidden_roots=[], extra_mount_root=root))
    ex_llm, ecv_llm = ExtractLLM(empty_extract), D.fx.Scripted([])
    prep = prepare_from_retrieval(case=env.case, retriever=ret, extract_llm=ex_llm, ecv_llm=ecv_llm, snapshot=snap, workdir=root / "ecv_work", backend=be, ecv_replies_builder=specs_builder)
    ecv = prep.get("ecv")
    box["ecv"], box["snap"] = ecv, snap
    calls_at_freeze = len(ecv_llm.seen)

    def public(ws: Path) -> bool:
        r = be.run(["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "pkg/tests"], mount_dir=ws, writable=False, timeout_s=120)
        return r.exit_code == 0 and not r.timed_out

    a = env.agent
    g = GuidedRepairAgent(case=a.case, mode="sie", run_id=a.run_id, llm=a.llm, retriever=ret, executor=a.ex, prep=a.prep, store=a.store, audit=a.audit, limits=a.limits, ecv=ecv or _NoECV(), public_runner=public, sie_models=("BAAI/bge-m3", "Qwen/Qwen3-Reranker-0.6B"))
    res = run_guided(g)
    res.update(scenario=sid, title=title, label="SCRIPTED_SYNTHETIC_NOT_LIVE", protocol_selection=sel, preparation_status=prep["status"], suite_digest=getattr(ecv, "suite_digest", None), evidence_ids_from_retrieval=prep["evidence_ids"],
               ecv_generation_calls_after_freeze=len(ecv_llm.seen) - calls_at_freeze, independent_correctness_final_workspace=D.trusted_check(cand, be)["passed"], original_snapshot_changed_by_agent=False, audit_chain_valid=verify_chain(root / "audit.jsonl"),
               retrieval=prep["retrieval_metrics"].get("structural_expansion"), retrieval_sie_transport=prep["retrieval_metrics"].get("sie_transport"), presentation=present(res), accounting=accounting(sie=sie, extract_llm=ex_llm, ecv=ecv, agent=g, ecv_backend=be, wall_s=time.monotonic() - t0),
               feedback_samples=g.feedbacks, evidence_tampered=getattr(ecv, "evidence_tampered", False))  # fmt: skip
    res["snapshot_digest_after"] = snapshot_checksum(snap)[0]
    res["pass"] = all(res.get(k) == v for k, v in expect.items())
    res["expected"] = expect
    d = OUT / sid
    d.mkdir(parents=True, exist_ok=True)
    (d / "result.json").write_text(json.dumps(res, indent=1, sort_keys=True, default=str))
    return res


class _NoECV:
    frozen, manifest, suite_digest = False, None, None


def scripts():  # noqa: ANN201
    T, A = D.T, D.af
    rep = A.create_repro(D.REPRO)

    def main_(box):  # noqa: ANN001, ANN202
        return [rep, A.propose(D.DEFECT_A, T), A.propose(D.CORRECT, T)]

    def snap_tamper(box):  # noqa: ANN001, ANN202
        def tamper(messages):  # noqa: ANN001, ANN202
            (box["snap"] / "README.rst").write_text("tampered\n")
            return A.propose(D.DEFECT_A, T)

        return [rep, tamper, A.propose(D.CORRECT, T)]

    def suite_tamper(box):  # noqa: ANN001, ANN202
        def tamper(messages):  # noqa: ANN001, ANN202
            import os

            p = box["ecv"].work / "frozen" / "manifest.json"
            os.chmod(p, 0o644)
            p.write_text(p.read_text() + " ")
            return A.propose(D.DEFECT_A, T)

        return [rep, tamper, A.propose(D.CORRECT, T)]

    def escape(box):  # noqa: ANN001, ANN202
        return [rep, A.propose(D.DEFECT_A, T), A.propose({"path": "../../escape.py", "old_text": "x", "new_text": "y"}, T)]

    def dup(box):  # noqa: ANN001, ANN202
        return [rep, A.propose(D.DEFECT_A, T), A.propose(D.DEFECT_A, T)]

    def budget(box):  # noqa: ANN001, ANN202
        return [rep, A.propose(D.DEFECT_A, T), A.propose(D.DEFECT_B, T), A.propose(D.DEFECT_C, T)]

    return {"main": main_, "snap": snap_tamper, "suite": suite_tamper, "escape": escape, "dup": dup, "budget": budget}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=False)
    tmp = Path(tempfile.mkdtemp(prefix="pp84i_"))
    s = scripts()
    R = [
        run("I1_integrated_revise_to_accept", "retrieval->constraints->ECV freeze->defective candidate->feedback->revision->ACCEPT", s["main"], {"verification_decision_initial": "REJECT", "verification_decision_final": "ACCEPT", "candidate_count": 2, "feedback_count": 1,
            "independent_correctness_final_workspace": True, "ecv_generation_calls_after_freeze": 0, "audit_chain_valid": True, "preparation_status": "FROZEN"}, tmp),
        run("I2_snapshot_tampering", "snapshot modified after freeze", s["snap"], {"verification_decision_initial": "ABSTAIN", "feedback_count": 0}, tmp),
        run("I3_frozen_suite_tampering", "frozen manifest modified after freeze", s["suite"], {"verification_decision_initial": "ABSTAIN", "feedback_count": 0}, tmp),
        run("I4_revision_escape_edit", "revision tries an out-of-workspace edit", s["escape"], {"verification_decision_final": "REJECT", "candidate_count": 1, "no_progress": False}, tmp),
        run("I5_duplicate_candidate", "identical revision", s["dup"], {"no_progress": True, "verification_decision_final": "REJECT", "candidate_count": 1}, tmp),
        run("I6_budget_exhaustion", "defect persists through the global cap", s["budget"], {"verification_decision_final": "REJECT", "candidate_count": 3}, tmp),
        run("I7_missing_constraints", "extraction yields nothing: no suite, no fabricated coverage", s["main"], {"preparation_status": "NO_CONSTRAINTS", "verification_decision_final": "NOT_RUN", "feedback_count": 0}, tmp, empty_extract=True),
    ]
    (OUT / "integrated_summary.json").write_text(json.dumps([{k: v for k, v in r.items() if k not in ("lineage", "feedback_samples", "evidence_ids_from_retrieval")} for r in R], indent=1, sort_keys=True, default=str))
    (OUT / "candidate_lineage.json").write_text(json.dumps({r["scenario"]: r["lineage"] for r in R}, indent=1, sort_keys=True, default=str))
    (OUT / "budget_report.json").write_text(json.dumps({r["scenario"]: r["accounting"] for r in R}, indent=1, sort_keys=True))
    m = R[0]["lineage"][-1]["mutation"]
    (OUT / "mutation_results.json").write_text(json.dumps({"label": "CONSTRUCTED_MECHANISM_DEMONSTRATION", **m}, indent=1, sort_keys=True, default=str))
    for r in R:
        print(r["scenario"], r["preparation_status"], r["verification_decision_initial"], "->", r["verification_decision_final"], "cands", r["candidate_count"], "fb", r["feedback_count"], "indep", r["independent_correctness_final_workspace"], "PASS" if r["pass"] else "FAIL", r["termination_reason"][:40], flush=True)
    print("mutation", {k: m.get(k) for k in ("eligible", "public_killed", "combined_killed", "additional_ecv_only_kills")})
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if all(r["pass"] for r in R) else 1


if __name__ == "__main__":
    sys.exit(main())
