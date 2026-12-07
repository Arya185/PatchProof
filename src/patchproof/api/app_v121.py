"""API 1.2.1: identical to API 1.2 but the production entry point STARTS the job scheduler.

Defect fixed (found in the Phase 7.7B live validation): `app_v12.default_app` never started the scheduler thread, so a job submitted from the
website stayed QUEUED forever (no worker, no inference). API 1.2 sources and manifest are preserved unchanged; the startup command is now
`python -m uvicorn patchproof.api.app_v121:default_app --factory --host 127.0.0.1 --port 8000`.
Queued jobs are still never auto-started after a restart (recovery cancels them); only jobs submitted to this running process are scheduled.
"""

from __future__ import annotations

from fastapi import FastAPI

from patchproof.api.app_v12 import create_app_v12


def default_app() -> FastAPI:
    return create_app_v12(start_scheduler=True)
