"""API 1.2: human approval and hash-bound patch export on top of API 1.1. Start with
`python -m uvicorn patchproof.api.app_v12:default_app --factory --host 127.0.0.1 --port 8000`.

Approval authorises ONLY the application export of the frozen candidate bytes (`download_patch`). It does not apply, commit, push or
open anything, does not change the ECV decision, and does not restrict operating-system access to local artifacts.
"""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from patchproof.api.app_ext import create_app_ext
from patchproof.api.approval import ApprovalService
from patchproof.api.schemas import ID_RE

HEX64 = "^[0-9a-f]{64}$"


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_sha256: str = Field(pattern=HEX64)
    snapshot_sha256: str = Field(pattern=HEX64)
    review_acknowledged: bool
    risk_acknowledged: bool = False


def create_app_v12(*args: Any, **kw: Any) -> FastAPI:
    app = create_app_ext(*args, **kw)
    store = app.state.store
    svc = ApprovalService(store)
    app.state.approvals = svc

    def jid(job_id: str) -> str:
        if not ID_RE.fullmatch(job_id):
            raise HTTPException(422, detail="invalid job id")
        if store.read_job(job_id) is None:
            raise HTTPException(404, detail="job not found")
        return job_id

    @app.get("/api/jobs/{job_id}/approval")
    def approval_status(job_id: str) -> dict[str, Any]:
        return svc.status(jid(job_id))

    @app.post("/api/jobs/{job_id}/approve")
    def approve(job_id: str, body: ApproveRequest) -> JSONResponse:
        jid(job_id)
        if store.is_recorded(job_id):  # recorded jobs are read-only: no approval record and no audit event is ever written to them
            return JSONResponse(status_code=403, content={"error": "NOT_ELIGIBLE", "reasons": ["RECORDED_JOB_READ_ONLY"]})
        code, payload = svc.approve(job_id, body.candidate_sha256, body.snapshot_sha256, body.review_acknowledged, body.risk_acknowledged)
        return JSONResponse(status_code=code, content=payload)

    @app.post("/api/jobs/{job_id}/approval/revoke")
    def revoke(job_id: str) -> JSONResponse:
        jid(job_id)
        if store.is_recorded(job_id):
            return JSONResponse(status_code=409, content={"error": "NO_ACTIVE_APPROVAL"})
        code, payload = svc.revoke(job_id)
        return JSONResponse(status_code=code, content=payload)

    @app.get("/api/jobs/{job_id}/patch")
    def patch(job_id: str, request: Request) -> Response:
        jid(job_id)
        if "token" in request.query_params:
            raise HTTPException(400, detail="tokens must be sent in the X-PatchProof-Token header, never in the URL")
        if not hmac.compare_digest(request.headers.get("x-patchproof-token", ""), app.state.token):
            return JSONResponse(status_code=403, content={"error": "TOKEN_REQUIRED"})
        if store.is_recorded(job_id):
            return JSONResponse(status_code=403, content={"error": "NOT_ELIGIBLE", "reasons": ["RECORDED_JOB_READ_ONLY"]})
        code, payload, sha = svc.export(job_id)
        if code != 200 or not isinstance(payload, bytes):
            return JSONResponse(status_code=code, content=payload)
        return Response(content=payload, media_type="text/x-diff", headers={"Content-Disposition": f'attachment; filename="patchproof-{job_id}-{(sha or "")[:12]}.patch"', "X-PatchProof-Candidate-SHA256": sha or "",
                                                                             "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})  # fmt: skip

    return app


def default_app() -> FastAPI:
    return create_app_v12()
