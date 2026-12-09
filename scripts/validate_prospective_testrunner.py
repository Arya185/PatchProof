"""Phase 8.10D: offline infrastructure validation of the prospective test-runner adapter on disposable BASELINE copies
(actual DockerBackend, network none, read-only mount). No candidates, no inference, no agent workflow."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from patchproof.prospective_exec.testrunner import run_profile, select_profile  # noqa: E402
from patchproof.tools.docker_backend import DockerBackend  # noqa: E402

IMAGE = "patchproof-sandbox:py39"
PRIMARY = ["sympy__sympy-16886", "sympy__sympy-24562", "sympy__sympy-15809"]
EXPECT_KIND = {"sympy__sympy-16886": "sympy_native", "sympy__sympy-15809": "sympy_native", "sympy__sympy-24562": "pytest"}


def _writable(root: Path) -> None:
    """Make OUR disposable copy writable so it can be removed (never applied to project paths)."""
    for dp, dns, fns in os.walk(root):
        for n in [*dns, *fns]:
            q = Path(dp) / n
            if not q.is_symlink():
                q.chmod(0o755 if q.is_dir() else 0o644)
    root.chmod(0o755)


def main() -> int:
    ref = {r["instance_id"]: r for r in json.loads((ROOT / "prospective/execution/baseline_public_tests.json").read_text())["results"]}
    scratch = Path(sys.argv[1]).resolve()
    rows = []
    for iid in PRIMARY:
        work = Path(tempfile.mkdtemp(prefix="pp810d_", dir=scratch))
        try:
            ws = work / "ws"
            shutil.copytree(ROOT / "workspaces/prospective_0_9" / iid / "snapshot", ws, symlinks=True)
            _writable(ws)
            be = DockerBackend(IMAGE, workspace_root=scratch, forbidden_roots=[], extra_mount_root=scratch)
            target = ref[iid]["public_test_module"]
            profile, probe = select_profile(be, ws, [target], IMAGE)
            res, rec = run_profile(be, profile, ws, [target], snapshot=ws, timeout_s=300, label="baseline_validation")
            rows.append({"instance_id": iid, "target": target, "runner": profile.kind, "expected_runner": EXPECT_KIND[iid], "profile_sha256": profile.digest(), "probe": {k: probe[k] for k in ("exit_code", "py_test_signature", "native_marker")},
                         "outcome": res["outcome"], "executed": res["executed"], "passed": res["passed"], "skipped": res["skipped"], "expected_failures": res["expected_failures"], "targets_seen": res["targets_seen"],
                         "phase8_9_reference": {"passed_count": ref[iid]["passed_count"], "summary_line": ref[iid]["summary_line"]}, "passed_matches_reference": res["passed"] == ref[iid]["passed_count"],
                         "duration_s": rec.get("duration_s")})  # fmt: skip
            print(iid, profile.kind, res["outcome"], res["passed"], "ref", ref[iid]["passed_count"], "targets_seen", res["targets_seen"])
        finally:
            real = work.resolve()
            assert real.parent == scratch and real.name.startswith("pp810d_")
            _writable(real)
            shutil.rmtree(real)
    out = ROOT / "prospective/execution/testrunner_validation.json"
    with open(out, "x") as fh:
        fh.write(json.dumps({"report_version": "prospective-testrunner-validation-1", "adapter": "prospective-testrunner-1", "image": IMAGE, "label": "INFRASTRUCTURE_VALIDATION_BASELINE_ONLY_NO_CANDIDATE_NO_INFERENCE", "cases": rows}, indent=2) + "\n")
    return 0 if all(r["runner"] == r["expected_runner"] and r["outcome"] == "passed" and r["passed_matches_reference"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
