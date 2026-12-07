"""API 1.3: accurate `/api/capabilities` (approval and export now exist) on top of API 1.2 / 1.2.1.

Capabilities describe GLOBAL feature availability; whether a particular job can be approved is decided per job by
`GET /api/jobs/{id}/approval`. The production entry point starts the scheduler (the API 1.2.1 fix is preserved; API 1.2 and 1.2.1
sources and manifests are unchanged).
Start: `python -m uvicorn patchproof.api.app_v13:default_app --factory --host 127.0.0.1 --port 8000`
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from patchproof.api.app_v12 import create_app_v12


def create_app_v13(*args: Any, **kw: Any) -> FastAPI:
    app = create_app_v12(*args, **kw)
    old = next(r for r in app.router.routes if getattr(r, "path", None) == "/api/capabilities")
    base = old.endpoint()  # type: ignore[attr-defined]
    app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/api/capabilities"]

    @app.get("/api/capabilities")
    def capabilities() -> dict[str, Any]:
        out = dict(base)
        out["api_version"] = "api-1.3"
        out["approval_export"] = {
            "available": True,
            "scope": "global feature availability; whether a given job is approvable is decided per job at GET /api/jobs/{id}/approval",
            "explicit_human_approval_required": True,
            "risk_acknowledgement_for_abstain": True,
            "never_eligible": ["ECV REJECT", "verification NOT_RUN", "NO_CANDIDATE", "recorded jobs"],
            "hash_bound": ["job", "candidate_sha256", "snapshot_sha256", "ecv_decision"],
            "approval_expiry_minutes": 60,
            "revocation": True,
            "export_requires_session_token_header": True,
            "patch_application": False,
            "automatic_commit_or_push": False,
        }
        out["security"] = {"authentication": "local session capability token; not multi-user authentication", "multi_user": False, "audit": "hash-chained, tamper-evident; not independently anchored or tamper-proof",
                           "approval_state": "unsigned local file bound by hashes"}  # fmt: skip
        return out

    return app


def default_app() -> FastAPI:
    return create_app_v13(start_scheduler=True)
