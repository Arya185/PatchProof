"""Scripted browser-to-worker demo server (SCRIPTED transports; never a live provider run). Real ingestion, scheduler, worker entry (`run_job_v14`), successor runtime, Docker, API 1.4.
Usage: PYTHONPATH=. python scripts/serve_scripted_successor_demo.py   (then run the dashboard dev server: cd dashboard && npm run dev)"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import uvicorn
from tests.api import scripted_successor as ss
from tests.api.helpers import fx
from tests.api.test_v14 import WorkerRunner

from patchproof.api.app_v14 import create_app_v14
from patchproof.product.config import ProductConfig


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="pp841_demo_"))
    repo = tmp / "srcrepo"
    repo.mkdir()
    for rel, text in fx.REPO_FILES.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    for args in (("init", "-q", "-b", "main"), ("add", "-A"), ("-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "init")):
        subprocess.run(["git", "-C", str(repo), *args], check=True)  # noqa: S603, S607
    cfg = ProductConfig(storage_root=tmp / "prod", allowed_git_protocols="file", acquisition_timeout_s=30)
    app = create_app_v14(cfg, runner=WorkerRunner(cfg, ss.agent_script_revise), remote_for=lambda r: str(repo), check_dns=False, start_scheduler=True)
    print("SCRIPTED successor demo API on http://127.0.0.1:8010 ; storage", tmp, flush=True)
    uvicorn.run(app, host="127.0.0.1", port=8010, log_level="warning")


if __name__ == "__main__":
    main()
