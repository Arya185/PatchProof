import subprocess
from pathlib import Path

import pytest

from patchproof.product.config import ProductConfig
from patchproof.product.ingest import Acquirer, RepoRef

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


def git(cwd: Path, *args: str) -> str:
    return subprocess.run([*GIT, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()  # noqa: S603


def make_repo(root: Path, files: dict[str, str | bytes], *, symlinks: dict[str, str] | None = None, executable: tuple[str, ...] = ()) -> Path:
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content if isinstance(content, bytes) else content.encode())
    for rel, target in (symlinks or {}).items():
        (root / rel).symlink_to(target)
    for rel in executable:
        (root / rel).chmod(0o755)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root


@pytest.fixture
def cfg(tmp_path):
    return ProductConfig(storage_root=tmp_path / "product", allowed_git_protocols="file:https", acquisition_timeout_s=30)


@pytest.fixture
def acquirer(cfg):
    holder = {}

    def remote_for(ref: RepoRef) -> str:
        return str(holder["repo"])

    a = Acquirer(cfg, remote_for=remote_for, check_dns=False)
    a.holder = holder  # type: ignore[attr-defined]
    return a


@pytest.fixture
def good_repo(tmp_path):
    return make_repo(tmp_path / "src_repo", {"pkg/__init__.py": "", "pkg/mod.py": "def f(x):\n    return x + 1\n", "tests/test_mod.py": "from pkg.mod import f\ndef test_f():\n    assert f(1) == 2\n"})
