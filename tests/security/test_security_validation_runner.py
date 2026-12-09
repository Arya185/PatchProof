"""Runs the real security validation runner (real dispatcher, Docker sandbox, API 1.3) and checks the recorded counts honestly."""

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from patchproof.config import Settings
from patchproof.tools.docker_backend import docker_available, image_present

ROOT = Path(__file__).resolve().parents[2]
HISTORICAL = ROOT / "results/phase8_1"


def _digests() -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(HISTORICAL.glob("*"))} if HISTORICAL.exists() else {}


def _runner():
    spec = importlib.util.spec_from_file_location("run_security_validation_mod", ROOT / "scripts/run_security_validation.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_default_output_is_historical_path_and_tests_cannot_overwrite_it(tmp_path):
    """Regression guard (Phase 8.15): the runner's default stays the historical path, an explicit --out-dir redirects it, and this module's Docker test passes --out-dir."""
    m = _runner()
    assert m.out_dir(None) == HISTORICAL and m.out_dir(str(tmp_path)) == tmp_path
    src = Path(__file__).read_text()
    assert '"--out-dir"' in src and "(ROOT / \"results/phase8_1/security_validation.json\").read_text()" not in src


@pytest.mark.skipif(not docker_available()[0] or not image_present(Settings(_env_file=None).sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")
def test_security_validation_runner_all_enforced(tmp_path):
    before = _digests()
    out = tmp_path / "secval"
    r = subprocess.run([sys.executable, str(ROOT / "scripts/run_security_validation.py"), "--out-dir", str(out)], capture_output=True, text=True, timeout=280, cwd=ROOT)  # noqa: S603
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-400:]
    assert _digests() == before, "the regression test must not modify historical security artifacts"
    assert (out / "security_validation.json").exists() and (out / "security_validation_manifest.json").exists()
    d = json.loads((out / "security_validation.json").read_text())
    s = d["summary"]
    assert s["prohibited_attempted"] >= 25 and s["unexpectedly_allowed"] == 0 and s["prohibited_operations_executed"] == 0
    assert s["legitimate_unexpectedly_denied"] == 0 and s["fixture_integrity_failures"] == 0 and s["backend_invocations_for_denied_dispatcher_requests"] == 0
    assert s["all_audit_chains_valid"] is True and all(t["passed"] for t in d["tests"])
    assert len(d["tests"]) == s["total_tests"]  # nothing excluded from the denominator
    blob = json.dumps(d)
    assert "/Users/" not in blob and "/private/" not in blob and "/var/folders" not in blob
    layers = {t["layer"].split(" (")[0].split(" +")[0] for t in d["tests"]}
    assert any(x.startswith("dispatcher") for x in layers) and any(x.startswith("Docker") for x in layers) and any(x.startswith("API") for x in layers)
