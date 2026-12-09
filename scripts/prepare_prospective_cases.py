"""Phase 8.9: deterministic preparation of the three frozen primary cases (offline except one depth-1 fetch per baseline commit).

* Evaluator-only fields go straight from the cached dataset into an isolated directory OUTSIDE the repository
  (mode 0600, write-once). Their values are never printed, logged or placed in any public artifact.
* Public case records, immutable read-only baseline snapshots (no .git, no future history) and a public-safe readiness
  report are produced. No inference, no grading, no Docker.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from patchproof.prepare import Preparer, snapshot_checksum  # noqa: E402
from patchproof.registry import CaseRecord  # noqa: E402

PRIMARY = ["sympy__sympy-16886", "sympy__sympy-24562", "sympy__sympy-15809"]
EVAL_DIR = Path(os.environ.get("PATCHPROOF_EVALUATOR_DIR", ROOT.parent / "PatchProof-Evaluator" / "evaluator_private")).resolve()
PRIVATE_FIELDS = ["patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS", "environment_setup_commit", "version", "base_commit", "instance_id"]
FROZEN_MANIFEST_SHA = "30b31481f97f9d216bfc01eacec6703adc04a9f382f4cbe3681e9bad4dcc3b59"
FROZEN_REGISTRY_SHA = "5af693f4f59acf425ea43393e551c1275d7a9029ab0927e37d28d3fca0cd0038"
OUT = ROOT / "prospective/execution"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def free_gib(p: Path) -> float:
    return round(shutil.disk_usage(p).free / 2**30, 2)


def main() -> int:
    assert (ROOT / "prospective/protocol/prospective-eval-0.9.sha256").read_text().strip() == FROZEN_MANIFEST_SHA
    reg_bytes = (ROOT / "prospective/registry/case_registry.json").read_bytes()
    assert sha(reg_bytes) == FROZEN_REGISTRY_SHA
    registry = {c["instance_id"]: c for c in json.loads(reg_bytes)["cases"]}
    assert EVAL_DIR != ROOT and ROOT not in EVAL_DIR.parents, "evaluator dir must be outside the repository"
    disk_before = free_gib(ROOT)

    os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
    from datasets import load_dataset

    rows: dict[str, dict] = {}
    for name, did in (("verified", "SWE-bench/SWE-bench_Verified"), ("lite", "SWE-bench/SWE-bench_Lite")):
        for r in load_dataset(did, split="test"):
            if r["instance_id"] in PRIMARY:
                rows.setdefault(r["instance_id"], dict(r, sets=[]))["sets"].append(name)

    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(EVAL_DIR, 0o700)
    prep = Preparer(ROOT / "trusted/prospective_0_9", ROOT / "workspaces/prospective_0_9")
    public_scan = "\n".join(p.read_text("utf-8", "ignore") for p in (ROOT / "prospective").rglob("*") if p.is_file() and p.suffix in (".json", ".md", ".sha256")) + (ROOT / "docs/PHASE8_8_PROSPECTIVE_PLAN.md").read_text()
    report = {"report_version": "prospective-environment-readiness-1", "protocol_version": "prospective-eval-0.9", "public_safe": True, "disk_free_gib_before": disk_before, "cases": []}

    for iid in PRIMARY:
        r, reg = rows[iid], registry[iid]
        assert r["base_commit"] == reg["base_commit"] and sha(r["problem_statement"].encode()) == reg["issue_sha256"], f"{iid}: dataset drift vs frozen registry"
        # ---- evaluator-only record (private fields never printed)
        d = EVAL_DIR / iid
        d.mkdir(exist_ok=True)
        os.chmod(d, 0o700)
        payload = json.dumps({k: r[k] for k in PRIVATE_FIELDS}, indent=2).encode()
        target = d / "evaluation_prospective.json"
        if target.exists():
            assert sha(target.read_bytes()) == sha(payload), f"{target} exists and differs; refusing to overwrite"
        else:
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload)
        mode = stat.S_IMODE(target.stat().st_mode)
        leak_hits = sum(1 for src in (r["patch"], r["test_patch"]) for ln in {x[1:].strip() for x in src.splitlines() if x[:1] == "+" and len(x.strip()) >= 30} if ln in public_scan)
        # ---- public case record + immutable snapshot
        public = {"instance_id": iid, "repo": r["repo"], "base_commit": r["base_commit"], "version": r["version"], "problem_statement": r["problem_statement"], "datasets": sorted(r["sets"])}
        case = CaseRecord(**public)
        cdir = OUT.parent / "cases" / iid
        cdir.mkdir(parents=True, exist_ok=True)
        cfile = cdir / "case.json"
        if not cfile.exists():
            with open(cfile, "x") as fh:
                fh.write(json.dumps(public, indent=2) + "\n")
        manifest = prep.prepare(case)
        snap = prep.snapshot_dir(iid)
        digest, n = snapshot_checksum(snap)
        assert digest == manifest["snapshot_sha256"] and not any(p.name == ".git" for p in snap.rglob("*")), f"{iid}: snapshot integrity"
        report["cases"].append({
            "instance_id": iid, "base_commit": r["base_commit"], "git_tree": manifest["git_tree"], "snapshot_sha256": digest, "snapshot_files": n,
            "snapshot_python_lines": manifest["line_count"], "snapshot_has_git_history": False, "snapshot_read_only": True,
            "evaluator_record": {"stored_outside_repository": True, "file_mode_octal": oct(mode), "fields_present": PRIVATE_FIELDS, "record_sha256": sha(payload), "values_printed": False},
            "private_text_hits_in_public_artifacts": leak_hits,
        })  # fmt: skip
        print(iid, "snapshot", digest[:12], "evaluator_mode", oct(mode), "private_hits", leak_hits)
    report["disk_free_gib_after"] = free_gib(ROOT)
    assert all(c["private_text_hits_in_public_artifacts"] == 0 for c in report["cases"])
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "environment_readiness_snapshots.json", "x") as fh:
        fh.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("disk free GiB", disk_before, "->", report["disk_free_gib_after"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
