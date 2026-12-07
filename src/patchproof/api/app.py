"""PatchProof local product API (FastAPI). Single user, 127.0.0.1, read-mostly; never exposes paths, credentials or raw transcripts."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from patchproof.api.scheduler import Scheduler, SubprocessRunner
from patchproof.api.schemas import ID_RE, JobRequest, RepoRequest
from patchproof.api.store import (
    MAX_DIFF_BYTES,
    Store,
    approval_info,
    clean,
    read_json,
    repair_outcome,
    sha256_text,
)
from patchproof.audit import verify_chain
from patchproof.product.config import ProductConfig
from patchproof.product.environment import check_environment
from patchproof.product.ingest import Acquirer, IngestError, parse_github_url, validate_ref
from patchproof.product.jobs import new_job_id
from patchproof.product.protocol import PRODUCT_PROTOCOL, verify_manifest
from patchproof.tools.docker_backend import docker_available

DEFAULT_ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"]
DEFAULT_HOSTS = ["127.0.0.1", "localhost"]
RUN = "runs/product-run-1"


def create_app(cfg: ProductConfig | None = None, *, runner: Any = None, origins: list[str] | None = None, hosts: list[str] | None = None, start_scheduler: bool = False,
               remote_for: Callable[[Any], str] | None = None, check_dns: bool = True, recover: bool = True) -> FastAPI:  # noqa: ANN401
    cfg = cfg or ProductConfig()
    store = Store(cfg)
    sched = Scheduler(store, runner or SubprocessRunner(dict(os.environ)))
    token = secrets.token_hex(24)
    allowed_origins = origins if origins is not None else DEFAULT_ORIGINS
    app = FastAPI(title="PatchProof local API", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store, app.state.sched, app.state.token = store, sched, token
    app.add_middleware(CORSMiddleware, allow_origins=allowed_origins, allow_credentials=False, allow_methods=["GET", "POST"], allow_headers=["X-PatchProof-Token", "Content-Type", "Last-Event-ID"])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts if hosts is not None else DEFAULT_HOSTS)
    if recover:
        store.recover()
    if start_scheduler:
        sched.start()
    ingest_sem = threading.BoundedSemaphore(2)

    def bad(status: int, code: str, detail: str = "") -> JSONResponse:
        return JSONResponse(status_code=status, content={"error": code, "detail": detail[:300]})

    @app.middleware("http")
    async def guard(request: Request, call_next):  # noqa: ANN001, ANN202
        origin = request.headers.get("origin")
        if origin is not None and origin not in allowed_origins:
            return bad(403, "ORIGIN_NOT_ALLOWED")
        if request.method == "POST" and not hmac.compare_digest(request.headers.get("x-patchproof-token", ""), token):
            return bad(403, "TOKEN_REQUIRED", "state-changing requests need the local session token")
        return await call_next(request)

    def jid(job_id: str) -> str:
        if not ID_RE.fullmatch(job_id):
            raise HTTPException(422, detail="invalid job id")
        return job_id

    def job_or_404(job_id: str) -> dict[str, Any]:
        rec = store.read_job(jid(job_id))
        if rec is None:
            raise HTTPException(404, detail="job not found")
        return rec

    def report_of(job_id: str) -> dict[str, Any] | None:
        return read_json(store.job_dir(job_id) / "report" / "product_report.json")

    def independent_of(job_id: str) -> dict[str, Any] | None:
        s = read_json(store.job_dir(job_id) / "report" / "live_smoke_summary.json")
        return (s or {}).get("independent_correctness_not_fed_back")

    def summary(rec: dict[str, Any]) -> dict[str, Any]:
        jid_ = rec["job_id"]
        rep = report_of(jid_)
        ind = independent_of(jid_)
        case = read_json(store.job_dir(jid_) / "meta" / "case.json") or {}
        snap = (rep or {}).get("snapshot_sha256") or case.get("snapshot_sha256")
        ap = approval_info(rep, integrity_ok=True, snapshot=snap)
        return clean({"job_id": jid_, "execution_state": rec["state"], "recorded": bool(rec.get("recorded")), "source": rec.get("source", "LIVE (this API created and ran it)"),
                      "repo_id": rec.get("repo_id"), "created_at": rec.get("created_at"), "updated_at": rec.get("updated_at"), "failure": rec.get("failure"),
                      "repair_outcome": repair_outcome(rep, ind), "ecv_decision": ((rep or {}).get("ecv_verification") or {}).get("decision"),
                      "ecv_reasons": ((rep or {}).get("ecv_verification") or {}).get("reasons"), "final_status": (rep or {}).get("final_status"),
                      "candidate_sha256": (rep or {}).get("candidate_sha256"), "snapshot_sha256": snap, "approval": ap.model_dump(),
                      "independent_correctness": ({"passed": ind["passed"], "scope": "fixture-specific check; arbitrary user repositories have no independent oracle"} if ind else None)})  # fmt: skip

    # ------------------------------------------------------------ session / health / capabilities
    @app.get("/api/session")
    def session() -> dict[str, Any]:
        return {"token": token, "header": "X-PatchProof-Token", "note": "local single-user session capability; not an account"}

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        ok, _why = docker_available()
        man = verify_manifest()
        return {"api": "ok", "worker": {"available": True, "active_job": sched.active_id, "queued": len(store.queued())}, "docker": {"available": bool(ok)},
                "product_protocol": {"version": PRODUCT_PROTOCOL, "integrity": "OK" if man.get("ok") else "DRIFT", "manifest_sha256": man.get("digest")}}  # fmt: skip

    @app.get("/api/capabilities")
    def capabilities() -> dict[str, Any]:
        return {"repositories": {"public_github": True, "private": False, "zip_upload": False, "branch_tag_commit": True},
                "environment": {"python": cfg.python_runtime, "test_profile": cfg.test_profile, "pytest": True, "third_party_dependencies": False,
                                "note": "repositories declaring third-party dependencies are reported UNSUPPORTED_ENVIRONMENT"},
                "limits": {"max_repo_bytes": cfg.max_repo_bytes, "max_files": cfg.max_files, "max_file_bytes": cfg.max_file_bytes, "max_path_depth": cfg.max_path_depth, "acquisition_timeout_s": cfg.acquisition_timeout_s},
                "jobs": {"max_active": 1, "max_queued": sched.max_queue, "repair_modes": ["sie"], "action_mode": "batch"},
                "verification": {"ecv": True, "independent_correctness": "fixture-specific only"},
                "approval_export": {"available": False, "note": "approval and patch download are not implemented yet"}, "recorded_jobs": True, "multi_tenant": False}  # fmt: skip

    # ------------------------------------------------------------ repositories
    def _ingest(repo_id: str, url: str, ref: str | None) -> None:
        try:
            with ingest_sem:
                acq = Acquirer(store.repo_cfg, remote_for=remote_for, check_dns=check_dns)
                res = acq.ingest(url, ref, "repository acquisition", job_id=repo_id)
                snap = res.paths.workspaces / res.case.runtime_case().instance_id / "snapshot"
                env = check_environment(snap)
                store.put_repo(repo_id, {"status": "READY", "canonical_url": res.case.source, "repo_name": res.case.repo_name, "resolved_commit": res.case.resolved_commit,
                                         "snapshot_sha256": res.case.snapshot_sha256, "file_count": res.file_count, "source_bytes": res.source_bytes, "environment": env})  # fmt: skip
        except IngestError as exc:
            store.put_repo(repo_id, {"status": "FAILED", "error": exc.code, "detail": str(exc)[:200]})
        except Exception as exc:  # noqa: BLE001
            store.put_repo(repo_id, {"status": "FAILED", "error": "ACQUISITION_ERROR", "detail": type(exc).__name__})

    @app.post("/api/repos", status_code=202)
    def post_repo(body: RepoRequest) -> JSONResponse:
        try:
            repo = parse_github_url(body.url)
            validate_ref(body.ref)
        except IngestError as exc:
            return bad(422, exc.code)
        repo_id = new_job_id()
        store.put_repo(repo_id, {"status": "ACQUIRING", "canonical_url": repo.canonical_remote, "repo_name": repo.full_name})
        threading.Thread(target=_ingest, args=(repo_id, body.url, body.ref), daemon=True).start()
        return JSONResponse(status_code=202, content=clean({"repo_id": repo_id, "status": "ACQUIRING", "canonical_url": repo.canonical_remote}))

    @app.get("/api/repos/{repo_id}")
    def get_repo(repo_id: str) -> dict[str, Any]:
        if not ID_RE.fullmatch(repo_id):
            raise HTTPException(422, detail="invalid repository id")
        rec = store.get_repo(repo_id)
        if rec is None:
            raise HTTPException(404, detail="repository not found")
        env = rec.get("environment") or {}
        return clean({**rec, "environment_status": env.get("status"), "unsupported_reasons": env.get("unprovisioned") or ([env["reason"]] if env.get("status") not in (None, "SUPPORTED_NO_THIRD_PARTY_DEPS") else [])})

    # ------------------------------------------------------------ jobs
    @app.post("/api/jobs", status_code=201)
    def post_job(body: JobRequest) -> JSONResponse:
        repo = store.get_repo(body.repo_id)
        if repo is None:
            return bad(404, "REPO_NOT_FOUND")
        if repo.get("status") != "READY":
            return bad(409, "REPO_NOT_READY", str(repo.get("status")))
        env = repo.get("environment") or {}
        if env.get("status") != "SUPPORTED_NO_THIRD_PARTY_DEPS":
            return bad(422, env.get("status") or "UNSUPPORTED_ENVIRONMENT", str(env.get("reason", ""))[:200])
        if not sched.can_enqueue():
            return bad(429, "QUEUE_FULL")
        new_id = new_job_id()
        try:  # re-acquire at the pinned commit into a fresh job directory; the snapshot digest must match the repository record
            res = Acquirer(cfg, remote_for=remote_for, check_dns=check_dns).ingest(repo["canonical_url"], repo["resolved_commit"], body.description, job_id=new_id)
        except IngestError as exc:
            return bad(422, exc.code)
        if res.case.snapshot_sha256 != repo["snapshot_sha256"]:
            Acquirer.discard(res.paths)
            return bad(409, "SNAPSHOT_DIGEST_MISMATCH")
        store.create_job(new_id, body.repo_id, body.description)
        store.emit(new_id, "job_queued", repo_id=body.repo_id)
        sched.audit(new_id, "job_created", "success", "QUEUED")
        return JSONResponse(status_code=201, content=summary(store.read_job(new_id)))  # type: ignore[arg-type]

    @app.get("/api/jobs")
    def list_jobs(offset: int = Query(0, ge=0, le=10_000), limit: int = Query(20, ge=1, le=50)) -> dict[str, Any]:
        rows, total = store.list_jobs(offset, limit)
        return {"total": total, "offset": offset, "limit": limit, "jobs": [summary(r) for r in rows]}

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        return summary(job_or_404(job_id))

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel(job_id: str) -> dict[str, Any]:
        job_or_404(job_id)
        if store.is_recorded(job_id):
            raise HTTPException(409, detail="recorded jobs cannot be cancelled")
        return {"job_id": job_id, "state": sched.cancel(job_id)}

    # ------------------------------------------------------------ events (SSE; real, sequence-numbered, resumable)
    def recorded_events(job_id: str) -> list[dict[str, Any]]:
        rep = report_of(job_id) or {}
        names = {"validate_snapshot": "snapshot_prepared", "environment": "repository_validated", "build_index": "indexing_completed", "ecv_prepare": "ecv_preparation_completed",
                 "repair_agent": "repair_agent_finished", "ecv_verify": "verification_completed"}  # fmt: skip
        evs = [{"seq": i + 1, "type": names[s["name"]], "at": None, "data": {"stage": s["name"], "recorded": True}} for i, s in enumerate([s for s in rep.get("stages", []) if s["status"] == "OK" and s["name"] in names])]
        evs.append({"seq": len(evs) + 1, "type": "job_completed", "at": None, "data": {"final_status": rep.get("final_status"), "recorded": True}})
        return evs

    @app.get("/api/jobs/{job_id}/events")
    def events(job_id: str, request: Request, after: int = Query(0, ge=0), follow: bool = True, max_seconds: int = Query(30, ge=1, le=120)) -> StreamingResponse:
        rec = job_or_404(job_id)
        last = request.headers.get("last-event-id")
        if last and last.isdigit():
            after = max(after, int(last))
        recorded = store.is_recorded(job_id)

        def gen() -> Iterator[str]:
            cur, t0 = after, time.monotonic()
            while True:
                evs = [e for e in (recorded_events(job_id) if recorded else store.events_after(job_id, cur)) if e["seq"] > cur]
                for e in evs:
                    cur = e["seq"]
                    yield f"id: {e['seq']}\nevent: {e['type']}\ndata: {json.dumps(e)}\n\n"
                st = store.read_job(job_id)["state"]
                if not follow or recorded or (st in ("COMPLETED", "FAILED", "CANCELLED") and not evs) or time.monotonic() - t0 > max_seconds:
                    yield f"event: end\ndata: {json.dumps({'state': st, 'last_seq': cur})}\n\n"
                    return
                time.sleep(0.3)

        _ = rec
        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------ results
    @app.get("/api/jobs/{job_id}/evidence")
    def evidence(job_id: str) -> dict[str, Any]:
        job_or_404(job_id)
        d = store.job_dir(job_id)
        ev = read_json(d / RUN / "evidence.json")
        dg = read_json(d / "report" / "diagnostics" / "ecv_prepare.json")
        rep = report_of(job_id) or {}
        items = None
        if ev:
            items = [{"evidence_id": i.get("evidence_id"), "path": ((i.get("source") or {}).get("path")), "lines": [(i.get("source") or {}).get("start_line"), (i.get("source") or {}).get("end_line")],
                      "provenance_group": i.get("provenance_group")} for i in ev.get("items", [])]  # fmt: skip
        return clean({"source": "recorded artifacts of this job", "retrieval": {"agent_evidence_items": len(items) if items is not None else None, "measurements": "unavailable (not persisted by this runtime)"},
                      "agent_evidence": items, "ecv_evidence": (dg or {}).get("evidence"), "constraints": (dg or {}).get("constraints") or rep.get("constraints"),
                      "precondition_coverage": [{k: r.get(k) for k in ("test_id", "coverage", "coverage_detail", "semantic", "semantic_reasons")} for r in (dg or {}).get("final_assessment", [])] if dg else None,
                      "ecv_preparation": rep.get("ecv_preparation"), "correction": (dg or {}).get("correction")})  # fmt: skip

    @app.get("/api/jobs/{job_id}/candidate")
    def candidate(job_id: str) -> dict[str, Any]:
        job_or_404(job_id)
        d = store.job_dir(job_id) / RUN
        rep = report_of(job_id) or {}
        frozen, patch_p = read_json(d / "frozen.json"), d / "candidate.patch"
        if not frozen or not patch_p.exists():
            return {"exists": False, "candidate_sha256": None, "diff": None, "paths": [], "public_tests": rep.get("public_tests"), "reproducer": (rep.get("public_tests") or {}).get("reproduction")}
        raw = patch_p.read_text()
        if sha256_text(raw) != frozen.get("patch_sha256"):
            raise HTTPException(409, detail="candidate digest mismatch; diff withheld")
        paths = sorted({ln[6:] for ln in raw.splitlines() if ln.startswith("+++ b/")})
        trunc = len(raw.encode()) > MAX_DIFF_BYTES
        return clean({"exists": True, "candidate_sha256": frozen["patch_sha256"], "digest_verified": True, "diff": raw[:MAX_DIFF_BYTES], "diff_truncated": trunc, "paths": paths,
                      "public_tests": rep.get("public_tests"), "reproducer": (rep.get("public_tests") or {}).get("reproduction"), "label": frozen.get("label")})  # fmt: skip

    @app.get("/api/jobs/{job_id}/verification")
    def verification(job_id: str) -> dict[str, Any]:
        rec = job_or_404(job_id)
        d = store.job_dir(job_id)
        rep = report_of(job_id)
        ind = independent_of(job_id)
        fm = None
        for p in sorted((d / "runs" / "ecv").glob("*/freeze_manifest.json")) if (d / "runs" / "ecv").is_dir() else []:
            fm = read_json(p)
        suite = {"digest": fm.get("suite_digest"), "tests": [{"test_id": t["spec"]["test_id"], "kind": t["kind"], "strength": t.get("strength")} for t in fm.get("tests", [])]} if fm else None
        mut = (rep or {}).get("mutation")
        mutation = {k: mut.get(k) for k in ("attempted", "eligible", "killed", "survived", "invalid", "timeouts", "errors", "killed_by_public", "killed_by_ecv", "killed_by_ecv_only", "additional_ecv_kills")} if mut else None
        dg = read_json(d / "report" / "diagnostics" / "ecv_prepare.json")
        return clean({"job_id": job_id, "recorded": bool(rec.get("recorded")), "ecv_preparation": (rep or {}).get("ecv_preparation"), "frozen_suite": suite,
                      "has_bug_reproducing_test": (any(t["kind"] == "bug_reproducing" for t in suite["tests"]) if suite else None),
                      "decision": ((rep or {}).get("ecv_verification") or {}).get("decision"), "reason_codes": ((rep or {}).get("ecv_verification") or {}).get("reasons"),
                      "required_constraints": [{"constraint_id": c.get("constraint_id"), "required_preconditions": c.get("required_preconditions")} for c in (dg or {}).get("constraints", [])] if dg else None,
                      "public_tests": (rep or {}).get("public_tests"), "mutation": mutation, "mutation_status": "RAN" if mut else "NOT_RUN",
                      "independent_correctness": ({"passed": ind["passed"], "scope": "fixture-specific; not available for arbitrary repositories"} if ind else None),
                      "final_status": (rep or {}).get("final_status")})  # fmt: skip

    @app.get("/api/jobs/{job_id}/audit")
    def audit(job_id: str, limit: int = Query(100, ge=1, le=200)) -> dict[str, Any]:
        job_or_404(job_id)
        out: dict[str, Any] = {}
        for name in ("product", "api"):
            p = store.job_dir(job_id) / "audit" / f"{name}.jsonl"
            if not p.exists():
                out[name] = None
                continue
            rows = [json.loads(x) for x in p.read_text().splitlines() if x]
            out[name] = {"chain_valid": verify_chain(p), "chain_note": "tamper-evident hash chain, unsigned", "events_total": len(rows),
                         "events": [{k: r.get(k) for k in ("timestamp", "component", "action", "decision", "outcome", "reason_code")} for r in rows[-limit:]]}  # fmt: skip
        return clean(out)

    @app.get("/api/jobs/{job_id}/usage")
    def usage(job_id: str) -> dict[str, Any]:
        job_or_404(job_id)
        rep = report_of(job_id)
        u = (rep or {}).get("api_usage")
        return clean({"requests": (u or {}).get("requests"), "input_tokens": (u or {}).get("input_tokens"), "output_tokens": (u or {}).get("output_tokens"),
                      "credits": (u or {}).get("credits"), "duration_s": (rep or {}).get("duration_s"), "credit_note": "provider-reported credits; any dollar conversion is unverified and not reported"})  # fmt: skip

    return app


def default_app() -> FastAPI:  # for `uvicorn patchproof.api.app:default_app --factory`
    return create_app()


__all__ = ["create_app", "default_app", "Path"]
