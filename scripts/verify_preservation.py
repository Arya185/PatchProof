#!/usr/bin/env python3
"""Credential-free preservation check (Phase 9.5, Workstream B). Reads only; never calls code that constructs Settings (which would read the repository .env).
Usage: verify_preservation.py [OUT.json] [--expect-ahead N]   (run through scripts/validate_isolated.py)
`--expect-ahead N`: number of local commits expected on the current branch beyond `main` (default 0 = before any release commit; 6 for the finalist release)."""

from __future__ import annotations

import glob
import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
fh = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731


def tree(d: Path) -> list:
    h = hashlib.sha256()
    n = 0
    for p in sorted(Path(d).rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(d)).encode() + b"\0" + fh(p).encode() + b"\n")
            n += 1
    return [h.hexdigest(), n]


def protected() -> dict:
    o = {}
    for c in (REPO / "results/prospective").iterdir():
        for r in c.iterdir():
            o[f"attempt:{c.name}/{r.name}"] = tree(r)
    for k in ["prospective", "results/prospective_grading", "product_data/jobs", "cases", "trusted/prospective_0_9/evaluation"]:
        o["tree:" + k] = tree(REPO / k)
    for p in sorted((REPO / "results").iterdir()):
        if p.is_dir() and p.name not in ("prospective", "prospective_grading"):
            o["hist:" + p.name] = tree(p)
    for f in ["results/active_protocol.json", "results/phase8_1/security_validation.json", "results/phase8_1/security_validation_manifest.json", "evidence/security/security_validation.json", "evidence/MANIFEST.json", "dashboard/public/data/lab.json"]:
        o["file:" + f] = fh(REPO / f)
    return o


def evidence_tree_excluding_finalist() -> list:
    d = REPO / "evidence"
    h = hashlib.sha256()
    n = 0
    for p in sorted(d.rglob("*")):
        if p.is_file() and p.relative_to(d).parts[0] != "finalist":
            h.update(str(p.relative_to(d)).encode() + b"\0" + fh(p).encode() + b"\n")
            n += 1
    return [h.hexdigest(), n]


def manifest_ok(mf: str) -> dict:
    m = json.loads((REPO / mf).read_text())
    base = (REPO / mf).parent
    return {"changed_files": [f for f, x in m["files"].items() if fh(base / f) != x], "own_digest_ok": fh(REPO / mf) == (REPO / mf).with_suffix(".sha256").read_text().strip()}


def digest_protocol(path: str, groups: tuple[str, ...], roots: dict[str, Path]) -> dict:
    """Re-hash the digests recorded in an experiment protocol manifest without importing its (Settings-using) builder."""
    p = REPO / path
    m = json.loads(p.read_text())
    bad = []
    for g in groups:
        for n, h in m["digests"][g].items():
            if h is not None and fh(roots[g] / n) != h:
                bad.append(f"{g}/{n}")
    return {"manifest_digest_ok": fh(p) == p.with_suffix(".sha256").read_text().strip(), "mismatches": bad}


def main(out: str | None) -> int:
    expect_ahead = int(sys.argv[sys.argv.index("--expect-ahead") + 1]) if "--expect-ahead" in sys.argv else 0
    r: dict = {"expected_commits_ahead_of_main": expect_ahead}
    git = lambda *a: subprocess.run(["git", *a], cwd=REPO, capture_output=True, text=True).stdout.strip()  # noqa: E731
    r["git"] = {"branch": git("branch", "--show-current"), "head": git("rev-parse", "HEAD"), "tags": {t: git("rev-parse", t + "^{commit}") for t in git("tag", "-l", "inferathon*").split()}, "tracked_changes": git("diff", "--stat", "HEAD"),
                "staged": git("diff", "--cached", "--name-only"), "commits_on_branch_beyond_main": git("rev-list", "--count", "main..HEAD")}
    base = json.loads((REPO / "evidence/finalist/phase9_5/preservation_baseline_before_phase9.json").read_text())
    now = protected()
    r["protected_artifacts"] = {"compared": len(now), "differing": [k for k in now if base.get(k) != now[k]], "missing": [k for k in base if k not in now and k != "tree:evidence"], "evidence_tree_excluding_finalist_equal": evidence_tree_excluding_finalist() == base["tree:evidence"]}
    r["original_evidence_manifest_sha256"] = fh(REPO / "evidence/MANIFEST.json")
    r["manifests"] = {m: manifest_ok(m) for m in ("evidence/finalist/MANIFEST.json", "evidence/finalist/phase9_2/MANIFEST.json", "evidence/finalist/phase9_2b/MANIFEST.json", "evidence/finalist/phase9_3/MANIFEST.json")}
    r["frozen_protocol_manifest_digests"] = {j: fh(REPO / j) == (REPO / j).with_suffix(".sha256").read_text().strip() for j in sorted(glob.glob("src/patchproof/**/protocol_manifest_*.json", recursive=True))}
    from patchproof.ecv_next2 import protocol2
    from patchproof.ecv_next3 import protocol3
    from patchproof.ecv_next4 import protocol4

    r["frozen_verifier_protocols_verify"] = {"0.2": protocol2.verify()["ok"], "0.3": protocol3.verify()["ok"], "0.4": protocol4.verify()["ok"]}
    e92, e93, e92b = REPO / "experiments/finalist_oracle_eval", REPO / "experiments/finalist_retrieval_eval", REPO / "experiments/finalist_oracle_eval_corrected"
    r["phase9_2_protocol"] = digest_protocol("experiments/finalist_oracle_eval/protocol_manifest.json", ("experiment_files_sha256",), {"experiment_files_sha256": e92})
    r["phase9_2_amendment"] = {"digest_ok": fh(e92 / "protocol_amendment_1.json") == (e92 / "protocol_amendment_1.sha256").read_text().strip()}
    r["phase9_2b_protocol"] = digest_protocol("experiments/finalist_oracle_eval_corrected/protocol_manifest.json", ("experiment_files_sha256",), {"experiment_files_sha256": e92b})
    r["phase9_3_protocol"] = digest_protocol("experiments/finalist_retrieval_eval/protocol_manifest.json", ("experiment_files_sha256", "artifacts_sha256", "production_files_sha256"),
                                            {"experiment_files_sha256": e93, "artifacts_sha256": REPO / "evidence/finalist/phase9_3", "production_files_sha256": REPO / "src/patchproof"})
    o93 = REPO / "evidence/finalist/phase9_3"
    r["phase9_3_original_protocol_and_main_plan"] = {"original_ok": fh(o93 / "protocol_manifest_original.json") == (o93 / "protocol_manifest_original.sha256").read_text().strip(), "main_plan_ok": fh(o93 / "main_plan.json") == (o93 / "main_plan.sha256").read_text().strip()}
    mani = {j: Path(j).read_text() for j in glob.glob(str(REPO / "**/*MANIFEST*.json"), recursive=True) + glob.glob(str(REPO / "**/protocol_manifest*.json"), recursive=True) + glob.glob(str(REPO / "**/protocol_amendment*.json"), recursive=True) if "node_modules" not in j and ".venv" not in j}
    edited = ["tests/unit/test_phase9_2_protocol.py", "tests/unit/test_phase9_3_eval.py"]
    r["two_edited_test_files"] = {t: {"sha256": fh(REPO / t), "referenced_by_any_manifest": [Path(j).name for j, s in mani.items() if Path(t).name in s or fh(REPO / t) in s]} for t in edited}
    r["incident_ledger"] = {"restored_9_2_ledger_equals_manifest_digest": fh(REPO / "evidence/finalist/phase9_2/budget/report/budget_ledger.json") == json.loads((REPO / "evidence/finalist/phase9_2/MANIFEST.json").read_text())["files"]["budget/report/budget_ledger.json"],
                            "accidental_ledger_preserved": (REPO / "evidence/finalist/phase9_2b/incident/accidental_phase9_2_rerun_budget_ledger.json").exists()}
    ok = (not r["protected_artifacts"]["differing"] and not r["protected_artifacts"]["missing"] and r["protected_artifacts"]["evidence_tree_excluding_finalist_equal"] and all(not v["changed_files"] and v["own_digest_ok"] for v in r["manifests"].values())
          and all(r["frozen_protocol_manifest_digests"].values()) and all(r["frozen_verifier_protocols_verify"].values()) and r["phase9_2_protocol"]["manifest_digest_ok"] and not r["phase9_2_protocol"]["mismatches"] and r["phase9_2_amendment"]["digest_ok"]
          and r["phase9_2b_protocol"]["manifest_digest_ok"] and not r["phase9_2b_protocol"]["mismatches"] and r["phase9_3_protocol"]["manifest_digest_ok"] and not r["phase9_3_protocol"]["mismatches"] and all(r["phase9_3_original_protocol_and_main_plan"].values())
          and r["incident_ledger"]["restored_9_2_ledger_equals_manifest_digest"] and r["git"]["branch"] == "phase9/finalist" and r["git"]["commits_on_branch_beyond_main"] == str(expect_ahead) and not r["git"]["staged"])
    r["all_ok"] = bool(ok)
    text = json.dumps(r, indent=1, sort_keys=True)
    if out:
        Path(out).write_text(text)
    print("PRESERVATION", "OK" if ok else "DISCREPANCY", {k: v for k, v in r["protected_artifacts"].items() if k != "compared"}, r["git"]["head"][:8])
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else None))
