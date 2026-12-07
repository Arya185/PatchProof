"""API 1.1 extension: adds read-only `GET /api/jobs/{job_id}/meta` (defect text, repository name, duration) for the website.

Wraps `create_app` without touching the api-1.0 sources (their manifest stays valid). Start with
`python -m uvicorn patchproof.api.app_ext:default_app --factory`.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException

from patchproof.api.app import create_app
from patchproof.api.schemas import ID_RE
from patchproof.api.store import clean, read_json

SUMMARY_CHARS = 160


def create_app_ext(*args: Any, **kw: Any) -> FastAPI:
    app = create_app(*args, **kw)
    store = app.state.store

    @app.get("/api/jobs/{job_id}/meta")
    def meta(job_id: str) -> dict[str, Any]:
        if not ID_RE.fullmatch(job_id):
            raise HTTPException(422, detail="invalid job id")
        rec = store.read_job(job_id)
        if rec is None:
            raise HTTPException(404, detail="job not found")
        d = store.job_dir(job_id)
        rep = read_json(d / "report" / "product_report.json") or {}
        repo = (store.get_repo(rec["repo_id"]) if rec.get("repo_id") else None) or {}
        desc = rec.get("description") or rep.get("defect_description")
        started_to_end = rep.get("duration_s")
        return clean({"job_id": job_id, "description": desc, "description_summary": (desc or "")[:SUMMARY_CHARS] or None,
                      "repository": repo.get("repo_name") or (rep.get("repository_source") or "").replace("https://github.com/", "").removesuffix(".git") or None,
                      "resolved_commit": rep.get("resolved_commit") or repo.get("resolved_commit"), "duration_s": started_to_end,
                      "created_at": rec.get("created_at"), "recorded": bool(rec.get("recorded")), "mocked_inference": rep.get("mocked_inference")})  # fmt: skip

    return app


def default_app() -> FastAPI:
    return create_app_ext()
