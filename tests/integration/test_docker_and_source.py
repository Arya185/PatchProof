"""Integration tests. A skip here means NOT VERIFIED (BLOCKED), never success."""

import json
import subprocess

import pytest

from patchproof.audit import AuditLog
from patchproof.config import PROJECT_ROOT, Settings
from patchproof.prepare import Preparer, snapshot_checksum
from patchproof.registry import load_registry
from patchproof.tools.docker_backend import DockerBackend, docker_available, image_present
from patchproof.tools.executor import ToolExecutor
from patchproof.tools.policy import ActionPolicy
from tests.conftest import blocked

pytestmark = pytest.mark.integration
S = Settings(_env_file=None)
REG = load_registry(PROJECT_ROOT / "cases")
CASES = list(REG)


@pytest.mark.docker
def test_docker_connectivity():
    ok, why = docker_available()
    if not ok:
        blocked(why)
    out = subprocess.run(
        ["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True
    )
    assert out.returncode == 0 and out.stdout.strip()


def _prepared(case_id):
    prep = Preparer(S.trusted_dir, S.workspace_dir)
    if not prep.manifest_path(case_id).exists():
        blocked(f"{case_id} not prepared (run `patchproof cases prepare --case {case_id}`)")
    return prep


@pytest.mark.parametrize("case_id", CASES)
def test_source_commit_verification_and_checksum(case_id):
    prep = _prepared(case_id)
    case = REG[case_id]
    m = prep.verify(case)  # recomputes snapshot checksum, compares with trusted manifest
    assert m["base_commit"] == case.base_commit
    store = prep.store_path(case.repo)
    tree = subprocess.run(["git", "-C", str(store), "rev-parse", f"{case.base_commit}^{{tree}}"],
                          capture_output=True, text=True, check=True).stdout.strip()  # fmt: skip
    assert tree == m["git_tree"]
    snap = prep.snapshot_dir(case_id)
    assert not list(snap.rglob(".git")), "snapshot must not contain .git"
    assert not any(p.name == "evaluator_private" for p in snap.rglob("*"))
    assert snapshot_checksum(snap)[0] == m["snapshot_sha256"]


@pytest.mark.parametrize("case_id", CASES)
def test_repository_line_count_measured(case_id):
    prep = _prepared(case_id)
    lc = json.loads(prep.manifest_path(case_id).read_text())["line_count"]
    assert lc["method"] and lc["total_python_lines"] > 0
    # Records the MEASURED result; the threshold claim comes from this number, not assumption.
    assert lc["meets_threshold_total"] is (lc["total_python_lines"] >= 50_000)
    print(
        f"{case_id}: total_python_lines={lc['total_python_lines']} source={lc['source_python_lines']}"
    )


@pytest.mark.docker
def test_restricted_test_execution_in_sandbox(tmp_path):
    ok, why = docker_available()
    if not ok:
        blocked(why)
    if not image_present(S.sandbox_image):
        blocked(f"image {S.sandbox_image} missing")
    case_id = CASES[0]
    prep = _prepared(case_id)
    audit = AuditLog(tmp_path / "audit.jsonl", run_id="it")
    backend = DockerBackend(
        S.sandbox_image, workspace_root=S.workspace_dir, forbidden_roots=[S.evaluator_dir]
    )
    ex = ToolExecutor(
        case_id=case_id, snapshot_dir=prep.snapshot_dir(case_id), candidate_dir=prep.candidate_dir(case_id),
        policy=ActionPolicy(prep.candidate_dir(case_id), evaluator_dir=S.evaluator_dir),
        audit=audit, backend=backend, timeout_s=600,
    )  # fmt: skip
    res = ex.run_tests(["sympy/core/tests/test_symbol.py"], flags=("-q", "-x", "--tb=short"))
    assert res.exit_code == 0, res.output[-1500:]
    assert "passed" in res.output
    last = audit.read()[-1]
    assert last.test_exit_code == 0 and last.action == "run_test"
