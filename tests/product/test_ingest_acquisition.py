import os
import stat
import subprocess
from pathlib import Path

import pytest

from conftest import git, make_repo
from patchproof.prepare import snapshot_checksum
from patchproof.product import ingest
from patchproof.product.config import ProductConfig, ProductConfigError
from patchproof.product.environment import check_environment
from patchproof.product.ingest import Acquirer, IngestError

URL = "https://github.com/owner/repo"


def _go(acquirer, repo, **kw):
    acquirer.holder["repo"] = repo
    return acquirer.ingest(URL, kw.pop("ref", None), kw.pop("desc", "f(1) returns 3, expected 2"), **kw)


def test_happy_path_snapshot_and_integrity(acquirer, good_repo):
    sha = git(good_repo, "rev-parse", "HEAD")
    r = _go(acquirer, good_repo)
    assert r.case.resolved_commit == sha and len(r.case.snapshot_sha256) == 64 and r.file_count == 3
    snap = r.paths.workspaces / r.case.runtime_case().instance_id / "snapshot"
    assert snapshot_checksum(snap)[0] == r.case.snapshot_sha256
    assert not any(p.name == ".git" for p in snap.rglob("*"))
    assert not os.access(snap / "pkg/mod.py", os.W_OK)  # immutable snapshot
    cand = r.paths.workspaces / r.case.runtime_case().instance_id / "candidate"
    assert cand.is_dir() and cand != snap  # separate disposable workspace
    assert stat.S_IMODE(r.paths.root.stat().st_mode) == 0o700


def test_branch_tag_and_sha_resolution(acquirer, good_repo):
    first = git(good_repo, "rev-parse", "HEAD")
    git(good_repo, "tag", "v1")
    (good_repo / "pkg/mod.py").write_text("def f(x):\n    return x + 2\n")
    git(good_repo, "commit", "-qam", "second")
    second = git(good_repo, "rev-parse", "HEAD")
    assert _go(acquirer, good_repo, ref="v1").case.resolved_commit == first
    assert _go(acquirer, good_repo, ref="main").case.resolved_commit == second
    assert _go(acquirer, good_repo, ref=first).case.resolved_commit == first
    with pytest.raises(IngestError) as e:
        _go(acquirer, good_repo, ref="nope")
    assert e.value.code in ("REF_NOT_FOUND", "GIT_FAILED")


def test_symlink_rejected(acquirer, tmp_path):
    repo = make_repo(tmp_path / "r1", {"a.py": "x=1\n"}, symlinks={"link.py": "/etc/passwd"})
    with pytest.raises(IngestError) as e:
        _go(acquirer, repo)
    assert e.value.code == "SYMLINK_REJECTED"


def test_submodule_and_special_entry_rejected(acquirer, tmp_path):
    repo = make_repo(tmp_path / "r2", {"a.py": "x=1\n"})
    git(repo, "update-index", "--add", "--cacheinfo", "160000,1111111111111111111111111111111111111111,sub")
    git(repo, "commit", "-qm", "gitlink")
    with pytest.raises(IngestError) as e:
        _go(acquirer, repo)
    assert e.value.code == "SPECIAL_ENTRY_REJECTED"


@pytest.mark.parametrize("files,code", [
    ({"a/" * 20 + "x.py": "x=1\n"}, "UNSAFE_PATH"),
    ({"dir\\evil.py": "x"}, "UNSAFE_PATH"),
    ({"big.py": b"#" * 2000}, "FILE_TOO_LARGE"),
])
def test_limits_and_unsafe_paths(tmp_path, files, code):
    cfg = ProductConfig(storage_root=tmp_path / "p", allowed_git_protocols="file", max_file_bytes=1000)
    repo = tmp_path / "r3"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    for rel, c in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(c if isinstance(c, bytes) else c.encode())
    git(repo, "add", "-Af")
    git(repo, "commit", "-qm", "x")
    a = Acquirer(cfg, remote_for=lambda r: str(repo), check_dns=False)
    with pytest.raises(IngestError) as e:
        a.ingest(URL, None, "bug")
    assert e.value.code == code


def test_too_many_files_and_repo_size(tmp_path):
    repo = make_repo(tmp_path / "r4", {f"f{i}.py": "x=1\n" for i in range(30)})
    a = Acquirer(ProductConfig(storage_root=tmp_path / "p1", allowed_git_protocols="file", max_files=10), remote_for=lambda r: str(repo), check_dns=False)
    with pytest.raises(IngestError) as e:
        a.ingest(URL, None, "bug")
    assert e.value.code == "TOO_MANY_FILES"
    repo = make_repo(tmp_path / "r4b", {f"f{i}.py": "x = 1  # padding\n" * 40 for i in range(10)})
    a = Acquirer(ProductConfig(storage_root=tmp_path / "p2", allowed_git_protocols="file", max_repo_bytes=1024), remote_for=lambda r: str(repo), check_dns=False)
    with pytest.raises(IngestError) as e:
        a.ingest(URL, None, "bug")
    assert e.value.code in ("REPO_TOO_LARGE",)


def test_failed_ingest_leaves_no_job_dir(tmp_path):
    repo = make_repo(tmp_path / "r5", {"a.py": "x=1\n"}, symlinks={"l": "a.py"})
    cfg = ProductConfig(storage_root=tmp_path / "p", allowed_git_protocols="file")
    with pytest.raises(IngestError):
        Acquirer(cfg, remote_for=lambda r: str(repo), check_dns=False).ingest(URL, None, "bug")
    assert list((tmp_path / "p" / "jobs").iterdir()) == []


def test_acquisition_timeout(tmp_path, monkeypatch):
    real = subprocess.Popen

    def slow(argv, **kw):
        return real(["sleep", "30"], **{k: v for k, v in kw.items() if k in ("stdin", "stdout", "stderr")})

    monkeypatch.setattr(ingest.subprocess, "Popen", slow)
    with pytest.raises(IngestError) as e:
        ingest.run_git(["status"], env={}, timeout_s=0.5)
    assert e.value.code == "ACQUISITION_TIMEOUT"


def test_live_size_cap_during_acquisition(tmp_path, monkeypatch):
    watch = tmp_path / "w"
    watch.mkdir()
    (watch / "blob").write_bytes(b"x" * 5000)
    real = subprocess.Popen
    monkeypatch.setattr(ingest.subprocess, "Popen", lambda argv, **kw: real(["sleep", "30"], **{k: v for k, v in kw.items() if k in ("stdin", "stdout", "stderr")}))
    with pytest.raises(IngestError) as e:
        ingest.run_git(["fetch"], env={}, timeout_s=20, watch=watch, max_bytes=1000)
    assert e.value.code == "REPO_TOO_LARGE"


def test_git_never_given_shell_or_user_url(monkeypatch, tmp_path, acquirer, good_repo):
    seen = []
    real = subprocess.Popen

    def spy(argv, **kw):
        seen.append((argv, kw))
        return real(argv, **kw)

    monkeypatch.setattr(ingest.subprocess, "Popen", spy)
    _go(acquirer, good_repo)
    assert seen and all(isinstance(a, list) and not kw.get("shell") for a, kw in seen)
    assert all(a[0] == "git" and "core.hooksPath=/dev/null" in a and "credential.helper=" in a and "http.followRedirects=false" in a for a, _ in seen)
    assert all(kw["env"]["GIT_CONFIG_GLOBAL"] == os.devnull and kw["env"]["HOME"].startswith(str(tmp_path)) for _, kw in seen)
    assert all(kw["stdin"] == subprocess.DEVNULL for _, kw in seen)


def test_user_url_never_reaches_git_unvalidated(acquirer, good_repo):
    acquirer.holder["repo"] = good_repo
    with pytest.raises(IngestError):
        acquirer.ingest("file:///etc/passwd", None, "bug")
    with pytest.raises(IngestError):
        acquirer.ingest(URL, "--upload-pack=touch /tmp/pwned", "bug")
    assert not Path("/tmp/pwned").exists()  # noqa: S108


def test_no_repository_code_executed(acquirer, tmp_path):
    marker = tmp_path / "EXECUTED"
    files = {
        "setup.py": f"open({str(marker)!r}, 'w').write('x')\n", "conftest.py": f"open({str(marker)!r}, 'w').write('x')\n",
        "pkg/__init__.py": f"open({str(marker)!r}, 'w').write('x')\n", ".gitattributes": "* filter=evil\n*.py export-subst\n",
    }
    repo = make_repo(tmp_path / "r6", files)
    hook = repo / ".git/hooks/post-checkout"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
    hook.chmod(0o755)
    _go(acquirer, repo)
    assert not marker.exists()


def test_cross_job_and_historical_access_denied(acquirer, good_repo, cfg):
    a = _go(acquirer, good_repo)
    b = _go(acquirer, good_repo)
    assert a.paths.job_id != b.paths.job_id
    with pytest.raises(ProductConfigError):
        a.paths.require_inside(b.paths.root / "workspaces")
    with pytest.raises(ProductConfigError):
        a.paths.require_inside(Path(__file__).resolve().parents[2] / "results")
    with pytest.raises(ProductConfigError):
        from patchproof.product.jobs import resolve_inside

        resolve_inside(a.paths.root, "../" + b.paths.job_id)
    assert a.paths.root.parent == b.paths.root.parent == cfg.jobs_dir


def test_storage_cannot_overlap_historical(tmp_path):
    root = Path(__file__).resolve().parents[2]
    for bad in (root, root / "results", root / "cases" / "x", root / "runs", root / "trusted", root / "workspaces" / "z", root.parent):
        with pytest.raises(ProductConfigError):
            ProductConfig(storage_root=bad)
    ProductConfig(storage_root=tmp_path / "ok")
    assert ProductConfig().storage_root == (root / "product_data").resolve()


def test_job_id_validation_and_duplicate_job(cfg):
    from patchproof.product.jobs import JobPaths

    for bad in ("job_../x", "../x", "job_ZZ", "job_" + "a" * 15, "x"):
        with pytest.raises(ProductConfigError):
            JobPaths(cfg, bad)
    JobPaths(cfg, "job_" + "a" * 16).create()
    with pytest.raises(FileExistsError):
        JobPaths(cfg, "job_" + "a" * 16).create()


def test_job_disk_limit(tmp_path, good_repo):
    cfg = ProductConfig(storage_root=tmp_path / "p", allowed_git_protocols="file", max_job_disk_bytes=1024)
    with pytest.raises(IngestError) as e:
        Acquirer(cfg, remote_for=lambda r: str(good_repo), check_dns=False).ingest(URL, None, "bug")
    assert e.value.code == "JOB_DISK_LIMIT"


def test_product_case_adapter_is_validated_and_unlabelled(acquirer, good_repo):
    from patchproof.product.case_factory import ProductCase, ProductCaseRecord
    from patchproof.registry import CaseRecord

    r = _go(acquirer, good_repo)
    rc = r.case.runtime_case()
    assert isinstance(rc, ProductCaseRecord) and isinstance(rc, CaseRecord) and rc.datasets == []
    with pytest.raises(ValueError):
        ProductCaseRecord(instance_id="o__r-1", repo="o/r", base_commit="a" * 40, version="v", problem_statement="p", datasets=["verified"])
    with pytest.raises(ValueError):
        ProductCaseRecord(instance_id="o__r-1", repo="o/r", base_commit="zz", version="v", problem_statement="p", datasets=[])
    with pytest.raises(ValueError):
        ProductCase(**{**r.case.model_dump(), "description": "  "})
    with pytest.raises(ValueError):
        ProductCase(**{**r.case.model_dump(), "job_id": "../x"})
    # registry still rejects an empty dataset list for benchmark cases (frozen behavior untouched)
    with pytest.raises(ValueError):
        CaseRecord(instance_id="o__r-1", repo="o/r", base_commit="a" * 40, version="v", problem_statement="p", datasets=[])


def test_dependency_policy(tmp_path):
    (tmp_path / "a").mkdir()
    assert check_environment(tmp_path / "a")["status"] == "SUPPORTED_NO_THIRD_PARTY_DEPS"
    (tmp_path / "b").mkdir()
    (tmp_path / "b/requirements.txt").write_text("numpy>=1\npytest\n")
    r = check_environment(tmp_path / "b")
    assert r["status"] == "UNSUPPORTED_ENVIRONMENT" and "numpy" in r["unprovisioned"]
    (tmp_path / "c").mkdir()
    (tmp_path / "c/setup.py").write_text("setup(install_requires=get())\n")
    assert check_environment(tmp_path / "c")["status"] == "UNVERIFIED_ENVIRONMENT"
