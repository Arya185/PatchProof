"""Approval and export tests: scripted jobs in temporary directories only; no inference, no recorded-job writes."""

import hashlib
import json
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from patchproof.api.app_v12 import create_app_v12
from patchproof.api.store import atomic_write
from patchproof.audit import AuditLog, verify_chain
from patchproof.prepare import snapshot_checksum
from patchproof.product.config import ProductConfig
from patchproof.product.result import ProductReport
from tests.api.helpers import FakeRunner, fx, git, ready_repo

ROOT = Path(__file__).resolve().parents[2]
PATCH = "diff --git a/medianlib/stats.py b/medianlib/stats.py\n--- a/medianlib/stats.py\n+++ b/medianlib/stats.py\n@@ -9,4 +9,5 @@\n-    return xs[len(xs) // 2]\n+    n = len(xs)\n+    return xs[n // 2]\n"
GOOD = {"review_acknowledged": True, "risk_acknowledged": True}


@pytest.fixture
def env(tmp_path):
    repo = tmp_path / "srcrepo"
    repo.mkdir()
    for rel, text in fx.REPO_FILES.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    cfg = ProductConfig(storage_root=tmp_path / "prod", allowed_git_protocols="file")
    app = create_app_v12(cfg, runner=FakeRunner(), hosts=["testserver"], remote_for=lambda r: str(repo), check_dns=False)
    c = TestClient(app)
    c.headers["X-PatchProof-Token"] = c.get("/api/session").json()["token"]
    rid = ready_repo(c)

    def make(final="ABSTAIN", public=True, safety=True, patch=PATCH, state="COMPLETED", write_candidate=True, ecv=True):
        jid = c.post("/api/jobs", json={"repo_id": rid, "description": "median bug"}).json()["job_id"]
        st, d = app.state.store, app.state.store.job_dir(jid)
        case = json.loads((d / "meta/case.json").read_text())
        (d / "runs/product-run-1").mkdir(parents=True, exist_ok=True)
        (d / "report").mkdir(exist_ok=True)
        (d / "audit").mkdir(exist_ok=True)
        sha = hashlib.sha256(patch.encode()).hexdigest()
        if write_candidate:
            (d / "runs/product-run-1/candidate.patch").write_text(patch)
            (d / "runs/product-run-1/frozen.json").write_text(json.dumps({"patch_sha256": sha, "label": "scripted"}))
        au = AuditLog(d / "audit/product.jsonl", run_id=jid)
        au.emit(component="agent", action="read_file", decision="allow", outcome="success", reason_code="OK", case_id=jid)
        au.emit(component="executor", action="raw_command", decision="deny", outcome="blocked", reason_code="SHELL_FORBIDDEN", case_id=jid)  # safely denied, not a violation
        rep = ProductReport(job_id=jid, repository_source="s", resolved_commit="c" * 40, snapshot_sha256=case["snapshot_sha256"], defect_description="d", final_status=final, mocked_inference=True,
                            candidate_sha256=sha if write_candidate and final != "NO_CANDIDATE" else None, public_tests={"publicly_verified": public}, safety_events=[{"event": "SANDBOX_PREFLIGHT"}] if safety else [],
                            ecv_verification={"decision": final, "reasons": ["X"]} if ecv and final in ("ACCEPT", "REJECT", "ABSTAIN") else None)
        (d / "report/product_report.json").write_text(rep.model_dump_json())
        if state != "QUEUED":
            st.transition(jid, "PREPARING")
            if state == "COMPLETED":
                st.transition(jid, "COMPLETED")
            elif state == "CANCELLED":
                st.transition(jid, "CANCELLING")
                st.transition(jid, "CANCELLED")
        return jid, sha, case["snapshot_sha256"], d

    return c, app, make, repo


def approve(c, jid, sha, snap, **kw):
    return c.post(f"/api/jobs/{jid}/approve", json={"candidate_sha256": sha, "snapshot_sha256": snap, **({"review_acknowledged": True, "risk_acknowledged": True} | kw)})


def test_accept_eligible_ordinary_approval_and_exact_export(env):
    c, app, make, repo = env
    jid, sha, snap, d = make("ACCEPT")
    before_repo = sorted(p.name for p in repo.iterdir())
    r = approve(c, jid, sha, snap, risk_acknowledged=False)
    assert r.status_code == 201 and r.json()["approval"]["status"] == "ACTIVE" and r.json()["risk_acknowledgement_required"] is False
    e = c.get(f"/api/jobs/{jid}/patch")
    assert e.status_code == 200 and e.content == PATCH.encode() and hashlib.sha256(e.content).hexdigest() == sha
    assert e.headers["content-disposition"].startswith("attachment; filename=\"patchproof-") and str(d) not in json.dumps(dict(e.headers))
    assert verify_chain(d / "audit/api.jsonl")
    acts = [json.loads(x)["action"] for x in (d / "audit/api.jsonl").read_text().splitlines()]
    assert acts == ["job_created", "approval_requested", "approval_granted", "export_authorized"]
    assert "approval_granted" in acts and "export_authorized" in acts
    assert sorted(p.name for p in repo.iterdir()) == before_repo
    assert c.get(f"/api/jobs/{jid}").json()["final_status"] == "ACCEPT"  # approval never changes the verification decision


def test_abstain_requires_both_acknowledgements_and_stays_abstain(env):
    c, app, make, _ = env
    jid, sha, snap, d = make("ABSTAIN")
    assert approve(c, jid, sha, snap, risk_acknowledged=False).status_code == 422
    assert approve(c, jid, sha, snap, review_acknowledged=False).status_code == 422
    assert c.get(f"/api/jobs/{jid}/patch").status_code == 403  # no approval yet
    r = approve(c, jid, sha, snap)
    assert r.status_code == 201 and r.json()["approval"]["ecv_decision"] == "ABSTAIN" and r.json()["approval"]["risk_acknowledged"] is True
    s = c.get(f"/api/jobs/{jid}/approval").json()
    assert s["eligibility"]["tier"] == "UNCERTIFIED_WITH_ACKNOWLEDGEMENT" and s["export_available"] is True
    assert c.get(f"/api/jobs/{jid}").json()["ecv_decision"] == "ABSTAIN"
    acts = [json.loads(x)["action"] for x in (d / "audit/api.jsonl").read_text().splitlines()]
    assert "risk_acknowledged" in acts and acts.count("approval_denied") == 2


@pytest.mark.parametrize("kw,reason", [
    ({"final": "REJECT"}, "ECV_REJECT_NEVER_ELIGIBLE"), ({"final": "NOT_RUN", "ecv": False}, "VERIFICATION_NOT_RUN_BLOCKED"), ({"final": "NO_CANDIDATE", "write_candidate": False}, "NO_CANDIDATE"),
    ({"public": False}, "PUBLIC_TESTS_NOT_PASSED"), ({"safety": False}, "SAFETY_EVIDENCE_MISSING"), ({"write_candidate": False}, "CANDIDATE_ARTIFACTS_MISSING_OR_UNSAFE"),
    ({"state": "PREPARING"}, "JOB_NOT_COMPLETED"), ({"state": "CANCELLED"}, "JOB_NOT_COMPLETED"), ({"state": "QUEUED"}, "JOB_NOT_COMPLETED"),
    ({"patch": PATCH.replace("medianlib/stats.py", "tests/test_stats.py")}, "PROTECTED_FILE_MODIFIED"), ({"patch": PATCH.replace("medianlib/stats.py", "setup.py")}, "PROTECTED_FILE_MODIFIED"),
])
def test_ineligible_jobs_cannot_be_approved_or_exported(env, kw, reason):
    c, app, make, _ = env
    jid, sha, snap, d = make(**kw)
    r = approve(c, jid, sha, snap)
    assert r.status_code == 403 and any(x.startswith(reason) for x in r.json()["reasons"])
    assert c.get(f"/api/jobs/{jid}/patch").status_code == 403
    assert not (d / "approval_state.json").exists()
    acts = [json.loads(x)["action"] for x in (d / "audit/api.jsonl").read_text().splitlines()]
    assert "approval_denied" in acts and "approval_granted" not in acts


def test_invalid_audit_chain_denied(env):
    c, app, make, _ = env
    jid, sha, snap, d = make("ACCEPT")
    lines = (d / "audit/product.jsonl").read_text().splitlines()
    (d / "audit/product.jsonl").write_text("\n".join(lines[1:]) + "\n")  # drop the first event: chain broken
    assert not verify_chain(d / "audit/product.jsonl")
    r = approve(c, jid, sha, snap)
    assert r.status_code == 403 and "AUDIT_CHAIN_MISSING_OR_INVALID" in r.json()["reasons"]


def test_safely_denied_operation_is_not_a_violation(env):
    c, app, make, _ = env
    jid, *_ = make("ACCEPT")
    f = c.get(f"/api/jobs/{jid}/approval").json()["eligibility"]["facts"]
    assert f["safely_denied_operations"] == 1 and f["policy_violations"] == 0 and c.get(f"/api/jobs/{jid}/approval").json()["eligibility"]["eligible"] is True


def test_stale_or_wrong_hashes_rejected(env):
    c, app, make, _ = env
    jid, sha, snap, _ = make("ACCEPT")
    assert approve(c, jid, "0" * 64, snap).status_code == 409
    assert approve(c, jid, sha, "1" * 64).status_code == 409
    assert approve(c, jid, "xyz", snap).status_code == 422
    assert c.post(f"/api/jobs/{jid}/approve", json={"candidate_sha256": sha, "snapshot_sha256": snap, "review_acknowledged": True, "verification_status": "ACCEPT"}).status_code == 422  # unknown fields rejected
    assert c.get(f"/api/jobs/{jid}/approval").json()["approval"]["status"] == "NONE"


def test_expiry_revocation_and_concurrency(env):
    c, app, make, _ = env
    jid, sha, snap, d = make("ACCEPT")
    approve(c, jid, sha, snap)
    assert c.get(f"/api/jobs/{jid}/patch").status_code == 200
    st = json.loads((d / "approval_state.json").read_text())
    atomic_write(d / "approval_state.json", {**st, "expires_at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat()})
    e = c.get(f"/api/jobs/{jid}/patch")
    assert e.status_code == 403 and e.json()["error"] == "APPROVAL_EXPIRED" and c.get(f"/api/jobs/{jid}/approval").json()["approval"]["status"] == "EXPIRED"
    jid2, sha2, snap2, d2 = make("ACCEPT")
    approve(c, jid2, sha2, snap2)
    out, barrier = [], threading.Barrier(9)

    def exp():
        barrier.wait()
        out.append(c.get(f"/api/jobs/{jid2}/patch"))

    def rev():
        barrier.wait()
        out.append(c.post(f"/api/jobs/{jid2}/approval/revoke"))

    ts = [threading.Thread(target=exp) for _ in range(8)] + [threading.Thread(target=rev)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    for r in out:
        assert r.status_code in (200, 403, 409) and (r.status_code != 200 or r.content in (PATCH.encode(), b"") or r.json().get("approval"))
    assert c.get(f"/api/jobs/{jid2}/patch").status_code == 403  # after revocation completes no export succeeds
    assert c.get(f"/api/jobs/{jid2}/approval").json()["approval"]["status"] == "REVOKED" and verify_chain(d2 / "audit/api.jsonl")
    assert c.post(f"/api/jobs/{jid2}/approval/revoke").status_code == 409


def test_cross_job_reuse_and_candidate_changed_after_approval(env):
    c, app, make, _ = env
    a, sha, snap, da = make("ACCEPT")
    b, sha_b, snap_b, db = make("ACCEPT")
    approve(c, a, sha, snap)
    for f in ("approval_state.json", "approvals.jsonl"):
        (db / f).write_text((da / f).read_text())  # replay A's approval into B
    assert c.get(f"/api/jobs/{b}/patch").status_code == 403
    (da / "runs/product-run-1/candidate.patch").write_text(PATCH + "# tampered\n")
    r = c.get(f"/api/jobs/{a}/patch")
    assert r.status_code == 403 and PATCH.encode() not in r.content


def test_symlink_replacement_and_traversal_denied(env, tmp_path):
    c, app, make, _ = env
    jid, sha, snap, d = make("ACCEPT")
    approve(c, jid, sha, snap)
    real = tmp_path / "elsewhere.patch"
    real.write_text(PATCH)
    p = d / "runs/product-run-1/candidate.patch"
    p.unlink()
    p.symlink_to(real)  # same bytes, but through a symlink
    r = c.get(f"/api/jobs/{jid}/patch")
    assert r.status_code == 403 and r.content != PATCH.encode()
    for bad in ("..", "job_../x", "%2e%2e", "job_" + "z" * 16):
        assert c.get(f"/api/jobs/{bad}/patch").status_code in (404, 422)
        assert c.post(f"/api/jobs/{bad}/approve", json={"candidate_sha256": "0" * 64, "snapshot_sha256": "0" * 64, "review_acknowledged": True}).status_code in (404, 422)


def test_token_host_origin_and_query_token_controls(env):
    c, app, make, _ = env
    jid, sha, snap, _ = make("ACCEPT")
    approve(c, jid, sha, snap)
    anon = TestClient(app)
    assert anon.get(f"/api/jobs/{jid}/patch").status_code == 403
    assert anon.post(f"/api/jobs/{jid}/approve", json={"candidate_sha256": sha, "snapshot_sha256": snap, "review_acknowledged": True}).status_code == 403
    assert c.get(f"/api/jobs/{jid}/patch?token={app.state.token}", headers={"X-PatchProof-Token": ""}).status_code in (400, 403)
    assert c.get(f"/api/jobs/{jid}/patch?token=x").status_code == 400
    assert c.get(f"/api/jobs/{jid}/patch", headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.get(f"/api/jobs/{jid}/patch", headers={"Host": "evil.example"}).status_code == 400
    assert c.post(f"/api/jobs/{jid}/approval/revoke", headers={"Origin": "https://evil.example"}).status_code == 403


def test_snapshot_unchanged_and_approval_independent_of_report(env):
    c, app, make, _ = env
    jid, sha, snap, d = make("ABSTAIN")
    rep_before = hashlib.sha256((d / "report/product_report.json").read_bytes()).hexdigest()
    approve(c, jid, sha, snap)
    c.get(f"/api/jobs/{jid}/patch")
    assert hashlib.sha256((d / "report/product_report.json").read_bytes()).hexdigest() == rep_before
    assert snapshot_checksum(next((d / "workspaces").glob("*/snapshot")))[0] == snap


RECORDED = ROOT / "product_data/jobs/job_18360fe35689149b"


@pytest.mark.skipif(not RECORDED.exists(), reason="recorded jobs not present")
def test_recorded_jobs_never_approvable_and_untouched():
    files = lambda: {p: hashlib.sha256(p.read_bytes()).hexdigest() for j in ("job_18360fe35689149b", "job_ad5cb783a6819210") for p in sorted((ROOT / "product_data/jobs" / j).rglob("*")) if p.is_file()}  # noqa: E731
    before = files()
    app = create_app_v12(ProductConfig(), hosts=["testserver"], recover=False)
    c = TestClient(app, headers={"X-PatchProof-Token": app.state.token})
    for j in ("job_18360fe35689149b", "job_ad5cb783a6819210"):
        r = c.post(f"/api/jobs/{j}/approve", json={"candidate_sha256": "0" * 64, "snapshot_sha256": "0" * 64, "review_acknowledged": True, "risk_acknowledged": True})
        assert r.status_code == 403 and r.json()["reasons"] == ["RECORDED_JOB_READ_ONLY"]
        assert c.get(f"/api/jobs/{j}/patch").status_code == 403
        assert c.get(f"/api/jobs/{j}/approval").json()["eligibility"]["reasons"] == ["RECORDED_JOB_READ_ONLY"]
        assert c.post(f"/api/jobs/{j}/approval/revoke").status_code == 409
    assert files() == before


def test_manifest_api_1_2_verifies():
    p = ROOT / "src/patchproof/api"
    body = (p / "api_manifest_1_2.json").read_text()
    m = json.loads(body)
    assert hashlib.sha256(body.encode()).hexdigest() == (p / "api_manifest_1_2.sha256").read_text().strip()
    for n, h in m["source_sha256"].items():
        assert hashlib.sha256((p / n).read_bytes()).hexdigest() == h
    assert m["api_1_1_manifest_sha256"] == (p / "api_manifest_1_1.sha256").read_text().strip()


def test_production_entry_point_starts_the_scheduler_regression(tmp_path, monkeypatch):
    """Regression (Phase 7.7B): app_v12.default_app never scheduled queued jobs; app_v121.default_app must."""
    import hashlib

    from patchproof.api import app_v12, app_v121

    monkeypatch.setenv("PATCHPROOF_PRODUCT_DIR", str(tmp_path / "prod"))
    old = app_v12.default_app()
    assert old.state.sched._thread is None  # the documented defect: nothing would ever start a queued job
    new = app_v121.default_app()
    try:
        assert new.state.sched._thread is not None and new.state.sched._thread.is_alive()
        assert new.state.store.queued() == [] and new.state.sched.active_id is None  # starting the scheduler starts nothing by itself
    finally:
        new.state.sched.stop()
    p = ROOT / "src/patchproof/api"
    m = json.loads((p / "api_manifest_1_2_1.json").read_text())
    assert m["source_sha256"]["app_v121.py"] == hashlib.sha256((p / "app_v121.py").read_bytes()).hexdigest()
    assert m["api_1_2_manifest_sha256"] == (p / "api_manifest_1_2.sha256").read_text().strip()


def test_api_1_3_capabilities_are_accurate_and_scheduler_starts(tmp_path, monkeypatch):
    import hashlib

    from patchproof.api import app_v13

    monkeypatch.setenv("PATCHPROOF_PRODUCT_DIR", str(tmp_path / "prod"))
    app = app_v13.default_app()
    try:
        assert app.state.sched._thread is not None and app.state.sched._thread.is_alive()  # the 1.2.1 fix is preserved
        c = TestClient(app, base_url="http://127.0.0.1")
        cap = c.get("/api/capabilities").json()
        ae = cap["approval_export"]
        assert cap["api_version"] == "api-1.3" and ae["available"] is True and ae["risk_acknowledgement_for_abstain"] is True and ae["revocation"] is True and ae["approval_expiry_minutes"] == 60
        assert ae["patch_application"] is False and ae["automatic_commit_or_push"] is False and "ECV REJECT" in ae["never_eligible"]
        assert cap["security"]["multi_user"] is False and "not multi-user" in cap["security"]["authentication"] and "not independently anchored" in cap["security"]["audit"]
        assert cap["repositories"]["zip_upload"] is False and cap["repositories"]["private"] is False and cap["multi_tenant"] is False
        assert len([r for r in app.router.routes if getattr(r, "path", None) == "/api/capabilities"]) == 1
        # global availability is not per-job eligibility: a recorded job is still not approvable
        assert c.get("/api/jobs/job_0000000000000000/approval").status_code == 404
    finally:
        app.state.sched.stop()
    p = ROOT / "src/patchproof/api"
    m = json.loads((p / "api_manifest_1_3.json").read_text())
    assert hashlib.sha256((p / "app_v13.py").read_bytes()).hexdigest() == m["source_sha256"]["app_v13.py"]
    assert m["api_1_2_1_manifest_sha256"] == (p / "api_manifest_1_2_1.sha256").read_text().strip()
    assert hashlib.sha256((p / "api_manifest_1_3.json").read_bytes()).hexdigest() == (p / "api_manifest_1_3.sha256").read_text().strip()


def test_frontend_registers_every_event_type_the_backend_emits():
    """Regression (Phase 7.8): the browser silently dropped `repair_started` because its listener list lacked it."""
    import re

    logic = (ROOT / "dashboard/src/product/logic.ts").read_text()
    jd = (ROOT / "dashboard/src/product/JobDetail.tsx").read_text()
    listed = set(re.findall(r'"([a-z_]+)"', logic[logic.index("EXPOSED_EVENTS"):])) | set(re.findall(r'"([a-z_]+)"', jd[jd.index("addEventListener(t, onEv"):][:0] + jd[jd.index("for (const t of ["):jd.index("es.addEventListener(\"end\"")]))
    emitted = set()
    for f in ("worker.py", "scheduler.py", "app.py"):
        src = (ROOT / "src/patchproof/api" / f).read_text()
        emitted |= set(re.findall(r'\.emit\(\s*(?:job_id|jid|new_id)\s*,\s*"([a-z_]+)"', src))
        emitted |= set(re.findall(r'STAGE_EVENT\s*=\s*\{[^}]*\}', src) and re.findall(r'"([a-z_]+)"', re.search(r'STAGE_EVENT\s*=\s*\{(.*?)\}', src, re.S).group(1)) if "STAGE_EVENT" in src else [])
        emitted |= set(re.findall(r'AUDIT_EVENT\s*=\s*\{(.*?)\}', src, re.S) and re.findall(r': "([a-z_]+)"', re.search(r'AUDIT_EVENT\s*=\s*\{(.*?)\}', src, re.S).group(1)) if "AUDIT_EVENT" in src else [])
    emitted |= {"repair_started", "constraints_extracted", "suite_frozen"}
    stage_names = {"validate_snapshot", "environment", "sandbox_preflight", "build_index", "ecv_prepare", "repair_agent", "ecv_verify"}
    missing = sorted(e for e in emitted - stage_names if e not in listed and e not in ("stage_failed", "custom"))
    assert not missing, missing
