"""api-1.5: api-1.4 + guarded global budget for successor jobs. Successor jobs are bound to the budget implementation at creation and run via worker_v15 only.
Start: `python -m uvicorn patchproof.api.app_v15:default_app --factory --host 127.0.0.1 --port 8000`"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import asdict
from typing import Any

from fastapi import FastAPI, HTTPException

from patchproof.api import app_v14
from patchproof.api.app_v14 import create_app_v14
from patchproof.api.schemas import ID_RE
from patchproof.api.store import read_json
from patchproof.api.worker import allowlisted_env
from patchproof.api.worker_v15 import budget_digest, write_binding_once
from patchproof.budget_next.controller import Limits
from patchproof.product.config import PROJECT_ROOT
from patchproof.product_next import selector

API_VERSION = "api-1.5"


class SubprocessRunnerV15:
    def __init__(self, environ: dict[str, str]) -> None:
        self.environ = environ

    def start(self, store: Any, job_id: str) -> Any:  # noqa: ANN401
        log = (store.job_dir(job_id) / "worker.log").open("ab")
        return subprocess.Popen([sys.executable, "-m", "patchproof.api.worker_v15", job_id], env=allowlisted_env(self.environ, store.cfg.storage_root), cwd=PROJECT_ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)  # noqa: S603


def create_app_v15(*args: Any, **kw: Any) -> FastAPI:
    if kw.get("runner") is None:
        kw["runner"] = SubprocessRunnerV15(dict(os.environ))
    app = create_app_v14(*args, **kw)
    store = app.state.store
    prev_create = store.create_job

    def create_job_budget_bound(job_id: str, repo_id: str, description: str) -> dict[str, Any]:
        if app_v14._ENGINE.get() == selector.SUCCESSOR:  # noqa: SLF001
            write_binding_once(store.job_dir(job_id))  # before the job record exists, so before it can be scheduled
        return prev_create(job_id, repo_id, description)

    store.create_job = create_job_budget_bound
    old_caps = next(r for r in app.router.routes if getattr(r, "path", None) == "/api/capabilities").endpoint  # type: ignore[attr-defined]
    app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/api/capabilities"]

    @app.get("/api/capabilities")
    def capabilities() -> dict[str, Any]:
        out = old_caps()
        out.update(api_version=API_VERSION, global_budget={"protocol": "patchproof-next-budget-0.7", "applies_to": "successor jobs", "limits": asdict(Limits()), "implementation_digest": budget_digest(),
                   "credits": "soft target on provider-reported usage; an in-flight request may exceed it; not a financial cap", "user_overrides": False})  # fmt: skip
        return out

    @app.get("/api/jobs/{job_id}/budget")
    def budget(job_id: str) -> dict[str, Any]:
        if not ID_RE.fullmatch(job_id) or store.read_job(job_id) is None:
            raise HTTPException(404, detail="job not found")
        d = store.job_dir(job_id)
        data = read_json(d / "report" / "budget_ledger.json")
        cfg = read_json(d / "report" / "budget_config.json")
        if data is None:
            return {"available": False, "configured": cfg is not None, "engine": selector.load(d)["selector"]}
        return {"available": True, "config": cfg, "summary": data["summary"], "ledger_tail": data["ledger"][-100:]}

    return app


def default_app() -> FastAPI:
    return create_app_v15(start_scheduler=True)
