import pytest
from fastapi.testclient import TestClient

from patchproof.api.app import create_app
from patchproof.product.config import ProductConfig
from tests.api.helpers import FakeRunner, fx, git


@pytest.fixture
def make_env(tmp_path):
    def build(runner=None, files=None, **kw):
        repo = tmp_path / "srcrepo"
        if not repo.exists():
            repo.mkdir()
            for rel, text in (files or fx.REPO_FILES).items():
                p = repo / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            git(repo, "init", "-q", "-b", "main")
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", "init")
        cfg = ProductConfig(storage_root=tmp_path / "prod", allowed_git_protocols="file", acquisition_timeout_s=30)
        app = create_app(cfg, runner=runner or FakeRunner(), hosts=["testserver"], remote_for=lambda r: str(repo), check_dns=False, **kw)
        c = TestClient(app)
        tok = c.get("/api/session").json()["token"]
        c.headers["X-PatchProof-Token"] = tok
        return c, app, cfg

    return build
