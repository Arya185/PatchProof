"""Runs the real security validation runner (real dispatcher, Docker sandbox, API 1.3) and checks the recorded counts honestly."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from patchproof.config import Settings
from patchproof.tools.docker_backend import docker_available, image_present

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(not docker_available()[0] or not image_present(Settings(_env_file=None).sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")
def test_security_validation_runner_all_enforced(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "scripts/run_security_validation.py")], capture_output=True, text=True, timeout=280, cwd=ROOT)  # noqa: S603
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-400:]
    d = json.loads((ROOT / "results/phase8_1/security_validation.json").read_text())
    s = d["summary"]
    assert s["prohibited_attempted"] >= 25 and s["unexpectedly_allowed"] == 0 and s["prohibited_operations_executed"] == 0
    assert s["legitimate_unexpectedly_denied"] == 0 and s["fixture_integrity_failures"] == 0 and s["backend_invocations_for_denied_dispatcher_requests"] == 0
    assert s["all_audit_chains_valid"] is True and all(t["passed"] for t in d["tests"])
    assert len(d["tests"]) == s["total_tests"]  # nothing excluded from the denominator
    blob = json.dumps(d)
    assert "/Users/" not in blob and "/private/" not in blob and "/var/folders" not in blob
    layers = {t["layer"].split(" (")[0].split(" +")[0] for t in d["tests"]}
    assert any(x.startswith("dispatcher") for x in layers) and any(x.startswith("Docker") for x in layers) and any(x.startswith("API") for x in layers)
