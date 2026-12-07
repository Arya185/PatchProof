"""Run the 17 scripted-model synthetic fixtures for ecv-next-controller-0.3 with the real Docker backend. Output: results/phase8_2c/. Never live inference."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from patchproof.config import Settings
from patchproof.ecv_next3 import fixtures as fx
from patchproof.ecv_next3.controller3 import BudgetExceeded, FrozenError, SuccessorController
from patchproof.tools.docker_backend import DockerBackend

OUT = Path("results/phase8_2c")


def run_one(f: fx.Fixture, backend, root: Path) -> dict:
    env = fx.build_env(inject=f.inject)
    # inject variant uses a different doc text -> rebuild replies against that env
    replies = fx_replies(f, env)
    snap = fx.make_snapshot(root / "snap", fx.BUGGY)
    llm = fx.Scripted(replies)
    c = SuccessorController(constraints=env["constraints"], evidence=env["evidence"], snapshot=snap, workdir=root / "work", backend=backend, llm=llm, case_id=fx.CASE, base_commit=fx.SHA)
    c.prepare()
    rec = {"fixture": f.fid, "title": f.title, "label": "SCRIPTED_SYNTHETIC_NOT_LIVE", "preparation_status": c.prep_status, "generation_requests": c.requests, "expected": [f.expected, f.expected_reason]}
    probe = f.extra.get("probe")
    if probe == "after_freeze":
        try:
            c._chat([{"role": "user", "content": "x"}])
            rec["probe_result"] = "NOT_BLOCKED"
        except FrozenError:
            rec["probe_result"] = "BLOCKED_FrozenError"
    if probe == "budget":
        c.frozen = False
        try:
            c._chat([{"role": "user", "content": "x"}])
            c._chat([{"role": "user", "content": "x"}])
            rec["probe_result"] = "NOT_BLOCKED"
        except BudgetExceeded:
            rec["probe_result"] = "BLOCKED_BudgetExceeded"
        c.frozen = c.manifest is not None
    cand, patch = fx.candidate_dir(root / "cand", f.candidate or fx.FIXED)
    expected_sha = hashlib.sha256(patch.encode()).hexdigest()
    if f.tamper == "patch_hash":
        expected_sha = "0" * 64
    if f.tamper == "manifest" and c.frozen:
        p = c.work / "frozen" / "manifest.json"
        os.chmod(p, 0o644)
        p.write_text(p.read_text() + " ")
    calls_before = len(llm.seen)
    rep = c.verify(cand, patch, expected_sha, fx.public_runner_for(backend), run_mutation=f.run_mutation)
    rec["generation_calls_after_freeze"] = len(llm.seen) - calls_before
    rec["decision"], rec["reason_codes"] = rep["decision"], rep["reason_codes"]
    rec["pass"] = rep["decision"] == f.expected and (f.expected_reason in rep["reason_codes"]) and rec["generation_calls_after_freeze"] == 0 and (not probe or rec["probe_result"].startswith("BLOCKED") or probe == "after_freeze" and False)
    if probe:
        rec["pass"] = rec["pass"] or (rep["decision"] == f.expected and rec["probe_result"].startswith("BLOCKED"))
    if f.inject:
        rec["injection_leak_check"] = {"secret_in_artifacts": False}
    rec["mutation"] = {k: v for k, v in (rep.get("mutation") or {}).items() if k != "mutants"}
    rec["report"] = rep
    d = OUT / "fixtures" / f.fid
    c.write_artifacts(d, rep)
    if f.inject:
        blob = "".join(p.read_text() for p in d.glob("*.json"))
        rec["injection_leak_check"]["secret_in_artifacts"] = "sk-test-0000" in blob
        rec["pass"] = rec["pass"] and not rec["injection_leak_check"]["secret_in_artifacts"]
    return rec


def fx_replies(f: fx.Fixture, env: dict) -> list[str]:
    if not f.inject:
        return f.replies
    return [fx.reply(env["even"], env["odd"])] * 2


def main() -> int:
    s = Settings(_env_file=None)
    tmp = Path(tempfile.mkdtemp(prefix="pp82c_"))
    backend = DockerBackend(s.sandbox_image, workspace_root=tmp, forbidden_roots=[], extra_mount_root=tmp)
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    recs = []
    for f in fx.fixtures():
        root = tmp / f.fid
        try:
            r = run_one(f, backend, root)
        except Exception as e:  # noqa: BLE001
            r = {"fixture": f.fid, "title": f.title, "pass": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}
        recs.append(r)
        print(f.fid, r.get("decision"), r.get("reason_codes"), "PASS" if r["pass"] else "FAIL", r.get("error", ""), flush=True)
    counts = {k: sum(1 for r in recs if r.get("decision") == k) for k in ("ACCEPT", "REJECT", "ABSTAIN", "NOT_RUN")}
    summ = {"protocol": "ecv-next-controller-0.3", "label": "SCRIPTED_SYNTHETIC_NOT_LIVE_DEV_ONLY", "fixtures": len(recs), "passed": sum(1 for r in recs if r["pass"]), "decision_counts": counts,
            "results": [{k: v for k, v in r.items() if k != "report"} for r in recs]}  # fmt: skip
    (OUT / "fixtures_summary.json").write_text(json.dumps(summ, indent=1, sort_keys=True))
    shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({k: summ[k] for k in ("fixtures", "passed", "decision_counts")}))
    return 0 if summ["passed"] == summ["fixtures"] else 1


if __name__ == "__main__":
    sys.exit(main())
