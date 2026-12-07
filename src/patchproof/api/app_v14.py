"""api-1.4: explicit engine selector (`stable` default | `successor`) on job creation, engine-aware worker dispatch, successor lineage endpoint, accurate capabilities.
Built on API 1.3 (unchanged). The engine is persisted write-once with the implementation digest BEFORE the job enters the queue.
Start: `python -m uvicorn patchproof.api.app_v14:default_app --factory --host 127.0.0.1 --port 8000`
"""

from __future__ import annotations

import contextvars
import os
import subprocess
import sys
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from patchproof.api.app_v13 import create_app_v13
from patchproof.api.schemas import ID_RE, JobRequest
from patchproof.api.store import read_json
from patchproof.api.worker import allowlisted_env
from patchproof.product.config import PROJECT_ROOT
from patchproof.product_next import selector

API_VERSION = "api-1.4"
_ENGINE: contextvars.ContextVar[str] = contextvars.ContextVar("engine", default=selector.DEFAULT)


class JobRequestV14(JobRequest):
    engine: Literal["stable", "successor"] = "stable"


class SubprocessRunnerV14:
    """Starts the engine-aware worker in its own session with the allowlisted environment (never the API's full environment)."""

    def __init__(self, environ: dict[str, str]) -> None:
        self.environ = environ

    def start(self, store: Any, job_id: str) -> Any:  # noqa: ANN401
        log = (store.job_dir(job_id) / "worker.log").open("ab")
        return subprocess.Popen([sys.executable, "-m", "patchproof.api.worker_v14", job_id], env=allowlisted_env(self.environ, store.cfg.storage_root), cwd=PROJECT_ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)  # noqa: S603


def create_app_v14(*args: Any, **kw: Any) -> FastAPI:
    if kw.get("runner") is None:
        kw["runner"] = SubprocessRunnerV14(dict(os.environ))
    app = create_app_v13(*args, **kw)
    store = app.state.store
    old_post = next(r for r in app.router.routes if getattr(r, "path", None) == "/api/jobs" and "POST" in getattr(r, "methods", ()))
    old_create = store.create_job
    old_caps_route = next(r for r in app.router.routes if getattr(r, "path", None) == "/api/capabilities")

    def create_job_bound(job_id: str, repo_id: str, description: str) -> dict[str, Any]:
        selector.persist(store.job_dir(job_id), _ENGINE.get())  # engine + digest persisted BEFORE the job record exists (so before it can be scheduled)
        return old_create(job_id, repo_id, description)

    store.create_job = create_job_bound
    app.router.routes = [r for r in app.router.routes if r is not old_post and getattr(r, "path", None) != "/api/capabilities"]
    old_endpoint = old_post.endpoint  # type: ignore[attr-defined]
    old_caps = old_caps_route.endpoint  # type: ignore[attr-defined]

    @app.post("/api/jobs", status_code=201)
    def post_job(body: JobRequestV14) -> JSONResponse:
        tok = _ENGINE.set(selector.resolve(body.engine))
        try:
            return old_endpoint(JobRequest(repo_id=body.repo_id, description=body.description))
        finally:
            _ENGINE.reset(tok)

    def jid(job_id: str) -> str:
        if not ID_RE.fullmatch(job_id) or store.read_job(job_id) is None:
            raise HTTPException(404, detail="job not found")
        return job_id

    @app.get("/api/jobs/{job_id}/engine")
    def engine(job_id: str) -> dict[str, Any]:
        rec = selector.load(store.job_dir(jid(job_id)))
        return {**rec, "default": selector.DEFAULT, "successor_validated_live": False, "label": "development-only successor; no live validation yet" if rec["selector"] == "successor" else "original evidence-guided repair"}

    @app.get("/api/jobs/{job_id}/lineage")
    def lineage(job_id: str) -> dict[str, Any]:
        d = store.job_dir(jid(job_id))
        rec = selector.load(d)
        if rec["selector"] != "successor":
            return {"engine": rec["selector"], "available": False, "reason": "lineage exists only for successor jobs"}
        data = read_json(d / "report" / "successor_lineage.json")
        if data is None:
            return {"engine": "successor", "available": False, "reason": "not produced yet"}
        return {"available": True, **data, "note": "public-test status, ECV decision and independent correctness are separate; ECV acceptance after feedback is adaptive to the frozen suite"}

    @app.get("/api/capabilities")
    def capabilities() -> dict[str, Any]:
        base = old_caps()
        base.update(api_version=API_VERSION, engines={"stable": {"protocol": selector.SELECTORS["stable"], "default": True}, "successor": {"protocol": selector.SELECTORS["successor"], "experimental": True, "live_validated": False,
                     "max_candidates": 3, "max_verifier_generation_requests": 2}}, engine_binding="persisted write-once with implementation digest; verified by the worker before execution")  # fmt: skip
        base["live_budget"] = {"enforced": ["max 3 candidates", "max 2 verifier generation requests (none after freeze)", "total provider requests (shared meter, 40)", "output-token cap (shared meter)", "wall-clock cap (meter)", "tool-call cap", "single active job"],
                               "reported_only": ["provider credits (agent hard stop reads credits reported after each call, so overshoot by one call is possible)", "input tokens (counted, not capped)", "sandbox executions (counted for ECV/mutation; not capped)"]}  # fmt: skip
        return base

    return app


def default_app() -> FastAPI:
    return create_app_v14(start_scheduler=True)
