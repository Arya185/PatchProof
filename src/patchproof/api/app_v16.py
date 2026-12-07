"""api-1.6: api-1.5 + compatibility correction (product-compatible repair agent, quotation grounding). Successor jobs are bound to the compat implementation at creation and run via worker_v16.
Start: `python -m uvicorn patchproof.api.app_v16:default_app --factory --host 127.0.0.1 --port 8000`"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Any

from fastapi import FastAPI

from patchproof.api import app_v14
from patchproof.api.app_v15 import create_app_v15
from patchproof.api.worker import allowlisted_env
from patchproof.api.worker_v16 import PROTOCOL, compat_digest, write_compat_binding_once
from patchproof.product.config import PROJECT_ROOT
from patchproof.product_next import selector

API_VERSION = "api-1.6"


class SubprocessRunnerV16:
    def __init__(self, environ: dict[str, str]) -> None:
        self.environ = environ

    def start(self, store: Any, job_id: str) -> Any:  # noqa: ANN401
        log = (store.job_dir(job_id) / "worker.log").open("ab")
        return subprocess.Popen([sys.executable, "-m", "patchproof.api.worker_v16", job_id], env=allowlisted_env(self.environ, store.cfg.storage_root), cwd=PROJECT_ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)  # noqa: S603


def create_app_v16(*args: Any, **kw: Any) -> FastAPI:
    if kw.get("runner") is None:
        kw["runner"] = SubprocessRunnerV16(dict(os.environ))
    app = create_app_v15(*args, **kw)
    store = app.state.store
    prev_create = store.create_job

    def create_job_compat_bound(job_id: str, repo_id: str, description: str) -> dict[str, Any]:
        if app_v14._ENGINE.get() == selector.SUCCESSOR:  # noqa: SLF001
            write_compat_binding_once(store.job_dir(job_id))  # before the job record exists
        return prev_create(job_id, repo_id, description)

    store.create_job = create_job_compat_bound
    old_caps = next(r for r in app.router.routes if getattr(r, "path", None) == "/api/capabilities").endpoint  # type: ignore[attr-defined]
    app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/api/capabilities"]

    @app.get("/api/capabilities")
    def capabilities() -> dict[str, Any]:
        out = old_caps()
        out.update(api_version=API_VERSION, compat={"protocol": PROTOCOL, "implementation_digest": compat_digest(), "repair_agent": "product-compatible (schema-derived action prompt, bounded invalid-action feedback with remaining allowance)",
                                                    "evidence_grounding": "exact-quotation resolution by trusted host code (no fuzzy matching)", "applies_to": "successor jobs"})  # fmt: skip
        return out

    return app


def default_app() -> FastAPI:
    return create_app_v16(start_scheduler=True)
