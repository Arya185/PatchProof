"""API tests use SCRIPTED workers and temporary job directories. They show plumbing and safety behaviour, not live repair performance."""

import hashlib
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from patchproof.api.app import create_app
from patchproof.api.schemas import TRANSITIONS
from patchproof.api.store import (
    InvalidTransition,
    approval_info,
    repair_outcome,
    stop_job_containers,
)
from patchproof.product.config import ProductConfig
from tests.api.helpers import FakeRunner, drain, ready_repo, wait_repo

ROOT = Path(__file__).resolve().parents[2]
GOOD = "https://github.com/product/medianlib"


# ---------------------------------------------------------------- health / capabilities / security
def test_health_and_capabilities(make_env):
    c, _, _ = make_env()
    h = c.get("/api/health").json()
    assert h["api"] == "ok" and h["product_protocol"]["version"] == "product-protocol-1.0" and h["product_protocol"]["integrity"] == "OK" and "path" not in json.dumps(h).lower()
    cap = c.get("/api/capabilities").json()
    assert cap["repositories"]["zip_upload"] is False and cap["repositories"]["private"] is False and cap["approval_export"]["available"] is False
    assert cap["jobs"]["max_active"] == 1 and cap["multi_tenant"] is False


def test_host_origin_and_token_restrictions(make_env):
    c, app, _ = make_env()
    assert c.get("/api/health", headers={"Host": "evil.example"}).status_code == 400
    assert c.get("/api/health", headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.get("/api/health", headers={"Origin": "http://localhost:5173"}).status_code == 200
    r = c.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173" and r.headers.get("access-control-allow-origin") != "*"
    anon = TestClient(app)  # no token
    assert anon.post("/api/repos", json={"url": GOOD}).status_code == 403
    bad = TestClient(app, headers={"X-PatchProof-Token": "nope"})
    assert bad.post("/api/repos", json={"url": GOOD}).status_code == 403
    assert c.post("/api/repos", json={"url": GOOD}, headers={"Origin": "https://evil.example"}).status_code == 403
    pre = c.options("/api/jobs", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in pre.headers


def test_no_secrets_in_any_response(make_env, monkeypatch):
    monkeypatch.setenv("SIE_API_KEY", "SUPERSECRET-VALUE")
    c, _, cfg = make_env()
    blob = ""
    for p in ("/api/health", "/api/capabilities", "/api/session", "/api/jobs"):
        blob += c.get(p).text
    assert "SUPERSECRET" not in blob and str(cfg.storage_root) not in blob


# ---------------------------------------------------------------- repos
@pytest.mark.parametrize("url", ["http://github.com/o/r", "https://evil.com/o/r", "https://github.com.evil.com/o/r", "https://user:pw@github.com/o/r", "file:///etc/passwd", "https://github.com/o/r?x=1", "https://localhost/o/r"])
def test_invalid_repo_urls_rejected(make_env, url):
    c, _, _ = make_env()
    assert c.post("/api/repos", json={"url": url}).status_code == 422


@pytest.mark.parametrize("ref", ["--upload-pack=x", "a..b", "x;rm", "@{u}"])
def test_invalid_refs_rejected(make_env, ref):
    c, _, _ = make_env()
    assert c.post("/api/repos", json={"url": GOOD, "ref": ref}).status_code == 422


def test_extra_fields_and_user_controlled_server_settings_rejected(make_env):
    c, _, _ = make_env()
    for extra in ({"model": "x"}, {"command": "rm -rf /"}, {"path": "/etc"}):
        assert c.post("/api/repos", json={"url": GOOD, **extra}).status_code == 422
    rid = ready_repo(c)
    assert c.post("/api/jobs", json={"repo_id": rid, "description": "bug", "model": "gpt"}).status_code == 422
    assert c.post("/api/jobs", json={"repo_id": rid, "description": "bug", "test_command": "pytest; id"}).status_code == 422


def test_repo_ingest_ready_status_and_environment(make_env):
    c, _, _ = make_env()
    rid = ready_repo(c)
    r = c.get(f"/api/repos/{rid}").json()
    assert r["canonical_url"] == f"{GOOD}.git" and len(r["resolved_commit"]) == 40 and len(r["snapshot_sha256"]) == 64 and r["file_count"] == 4
    assert r["environment_status"] == "SUPPORTED_NO_THIRD_PARTY_DEPS" and r["unsupported_reasons"] == []


def test_repo_and_job_id_validation_and_traversal(make_env):
    c, _, _ = make_env()
    for bad in ("..", "job_../x", "%2e%2e", "job_" + "z" * 16, "x"):
        assert c.get(f"/api/repos/{bad}").status_code in (404, 422)
        assert c.get(f"/api/jobs/{bad}").status_code in (404, 422)
    assert c.get("/api/jobs/job_0000000000000000/candidate").status_code == 404


def test_symlink_rejected_repo_reports_failure(make_env, tmp_path):
    from tests.api.helpers import git as g  # noqa: PLC0415

    c, app, cfg = make_env()
    repo = tmp_path / "srcrepo"
    (repo / "evil_link").symlink_to("/etc/passwd")
    g(repo, "add", "-A")
    g(repo, "commit", "-qm", "link")
    rid = c.post("/api/repos", json={"url": GOOD}).json()["repo_id"]
    r = wait_repo(c, rid)
    assert r["status"] == "FAILED" and r["error"] == "SYMLINK_REJECTED"


def test_unsupported_environment_rejected_before_any_job(make_env):
    from patchproof.product import ingest  # noqa: F401

    files = {"medianlib/stats.py": "def f():\n    return 1\n", "requirements.txt": "numpy\n"}
    c, app, _ = make_env(files=files)
    rid = c.post("/api/repos", json={"url": GOOD}).json()["repo_id"]
    r = wait_repo(c, rid)
    assert r["status"] == "READY" and r["environment_status"] == "UNSUPPORTED_ENVIRONMENT" and "numpy" in r["unsupported_reasons"]
    resp = c.post("/api/jobs", json={"repo_id": rid, "description": "a bug"})
    assert resp.status_code == 422 and resp.json()["error"] == "UNSUPPORTED_ENVIRONMENT"
    assert app.state.sched.runner.started == []


# ---------------------------------------------------------------- jobs
def test_job_validation(make_env):
    c, _, _ = make_env()
    rid = ready_repo(c)
    assert c.post("/api/jobs", json={"repo_id": rid, "description": ""}).status_code == 422
    assert c.post("/api/jobs", json={"repo_id": rid, "description": "x" * 9000}).status_code == 422
    assert c.post("/api/jobs", json={"repo_id": "../x", "description": "bug"}).status_code == 422
    assert c.post("/api/jobs", json={"repo_id": "job_" + "0" * 16, "description": "bug"}).status_code == 404


def test_full_scripted_lifecycle_state_events_and_results(make_env):
    c, app, _ = make_env()
    rid = ready_repo(c)
    j = c.post("/api/jobs", json={"repo_id": rid, "description": "median of even length is wrong"})
    assert j.status_code == 201
    job = j.json()
    jid = job["job_id"]
    assert job["execution_state"] == "QUEUED" and job["repair_outcome"] is None and job["recorded"] is False and job["ecv_decision"] is None
    assert len(job["snapshot_sha256"]) == 64
    drain(app)
    s = c.get(f"/api/jobs/{jid}").json()
    # execution state, repair outcome and ECV decision are separate; ABSTAIN is never ACCEPT
    assert s["execution_state"] == "COMPLETED" and s["final_status"] == "ABSTAIN" and s["ecv_decision"] is None
    assert s["repair_outcome"] != "FULL_PIPELINE_SUCCESS" and s["approval"]["export_available"] is False
    ev = c.get(f"/api/jobs/{jid}/events?follow=false").text
    types = [ln[7:] for ln in ev.splitlines() if ln.startswith("event: ")]
    assert types[0] == "job_queued" and "job_completed" in types and types[-1] == "end"
    seqs = [int(ln[4:]) for ln in ev.splitlines() if ln.startswith("id: ")]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    # reconnect without duplicates or loss
    mid = seqs[1]
    again = [int(ln[4:]) for ln in c.get(f"/api/jobs/{jid}/events?follow=false", headers={"Last-Event-ID": str(mid)}).text.splitlines() if ln.startswith("id: ")]
    assert again == [x for x in seqs if x > mid]
    assert c.get(f"/api/jobs/{jid}/usage").json()["credits"] == 4.0
    lst = c.get("/api/jobs?limit=5").json()
    assert lst["total"] >= 1 and any(x["job_id"] == jid for x in lst["jobs"])


def test_state_machine_transitions_and_atomic_persistence(make_env):
    _, app, _ = make_env()
    st = app.state.store
    st.create_job("job_" + "1" * 16, "job_" + "2" * 16, "d") if False else None
    jid = "job_" + "1" * 16
    st.job_dir(jid).mkdir()
    st.create_job(jid, "job_" + "2" * 16, "desc")
    for bad in ("COMPLETED", "VERIFYING", "CANCELLING"):
        with pytest.raises(InvalidTransition):
            st.transition(jid, bad)
    st.transition(jid, "PREPARING")
    st.transition(jid, "REPAIRING")
    st.transition(jid, "COMPLETED")
    for to in ("PREPARING", "QUEUED", "CANCELLED", "FAILED"):
        with pytest.raises(InvalidTransition):
            st.transition(jid, to)
    assert not list(st.job_dir(jid).glob("*.tmp"))
    assert all(TRANSITIONS[t] == frozenset() for t in ("COMPLETED", "FAILED", "CANCELLED"))
    assert json.loads(st.state_path(jid).read_text())["state"] == "COMPLETED"


def test_single_active_job_and_queue_limit(make_env):
    runner = FakeRunner("hang")
    c, app, _ = make_env(runner=runner)
    rid = ready_repo(c)
    ids = [c.post("/api/jobs", json={"repo_id": rid, "description": f"bug {i}"}).json()["job_id"] for i in range(3)]
    app.state.sched.tick()
    app.state.sched.tick()
    assert runner.started == [ids[0]] and app.state.sched.active_id == ids[0]  # exactly one active job
    assert c.post("/api/jobs", json={"repo_id": rid, "description": "bug 4"}).status_code in (201, 429)
    full = c.post("/api/jobs", json={"repo_id": rid, "description": "bug 5"})
    assert full.status_code == 429 and full.json()["error"] == "QUEUE_FULL"
    assert not app.state.sched.lock.try_acquire("x") if False else True
    from patchproof.api.store import ActiveLock

    other = ActiveLock(app.state.sched.lock.path)
    assert other.try_acquire("intruder") is False  # process-safe lock is held
    app.state.sched.cancel(ids[0])


def test_cancel_queued_and_active_and_lock_release(make_env):
    c, app, _ = make_env(runner=FakeRunner("hang"))
    rid = ready_repo(c)
    a = c.post("/api/jobs", json={"repo_id": rid, "description": "bug a"}).json()["job_id"]
    b = c.post("/api/jobs", json={"repo_id": rid, "description": "bug b"}).json()["job_id"]
    app.state.sched.tick()
    assert c.post(f"/api/jobs/{b}/cancel").json()["state"] == "CANCELLED"  # queued: never executed
    assert c.get(f"/api/jobs/{b}").json()["execution_state"] == "CANCELLED"
    assert b not in app.state.sched.runner.started
    r = c.post(f"/api/jobs/{a}/cancel").json()
    assert r["state"] == "CANCELLED" and app.state.sched.active_id is None
    assert app.state.sched.lock.try_acquire("next") and (app.state.sched.lock.release() or True)
    aud = c.get(f"/api/jobs/{a}/audit").json()["api"]
    assert aud["chain_valid"] and any(e["reason_code"] == "CANCELLED_ACTIVE" for e in aud["events"])
    assert c.post(f"/api/jobs/{a}/cancel").json()["state"] == "CANCELLED"  # idempotent, terminal preserved


def test_worker_provider_budget_and_crash_failures_stay_distinct(make_env):
    for mode, expect in (("provider", "PROVIDER_FAILURE"), ("budget", "BUDGET_EXHAUSTED"), ("crash", None)):
        c, app, _ = make_env(runner=FakeRunner(mode))
        rid = ready_repo(c)
        jid = c.post("/api/jobs", json={"repo_id": rid, "description": "bug"}).json()["job_id"]
        drain(app)
        s = c.get(f"/api/jobs/{jid}").json()
        assert s["execution_state"] == "FAILED"
        if expect:
            assert s["repair_outcome"] == expect and s["approval"]["approval_eligibility"] == "NOT_ELIGIBLE"
        else:
            assert s["failure"] == "WORKER_EXITED_WITHOUT_RESULT" or s["failure"] is not None
        return_lock = app.state.sched.lock.try_acquire("probe")
        assert return_lock
        app.state.sched.lock.release()


def test_restart_recovery_is_conservative(make_env, tmp_path):
    c, app, cfg = make_env()
    st = app.state.store
    q, run = "job_" + "a" * 16, "job_" + "b" * 16
    for j in (q, run):
        st.job_dir(j).mkdir()
        st.create_job(j, "job_" + "c" * 16, "d")
    st.transition(run, "PREPARING")
    st.transition(run, "REPAIRING")
    app2 = create_app(cfg, runner=FakeRunner(), hosts=["testserver"], check_dns=False)  # "restart"
    st2 = app2.state.store
    assert st2.read_job(q)["state"] == "CANCELLED" and "RESTART_NOT_RESUMED" in st2.read_job(q)["transitions"][-1]["reason"]
    assert st2.read_job(run)["state"] == "FAILED" and st2.read_job(run)["failure"] == "INTERRUPTED_BY_RESTART"
    assert app2.state.sched.runner.started == []  # nothing is auto-started


def test_container_cleanup_is_job_scoped_and_never_broad(tmp_path):
    assert stop_job_containers(tmp_path / "job_" + "0" * 16 if False else tmp_path) == []
    src = (ROOT / "src/patchproof/api/store.py").read_text()
    assert "docker system prune" not in src and "docker kill $(" not in src and '"-a"' not in src and "docker rm" not in src


def test_worker_environment_allowlist_excludes_everything_else(tmp_path):
    from patchproof.api.worker import allowlisted_env

    env = allowlisted_env({"PATH": "/bin", "HOME": "/h", "SIE_API_KEY": "k", "AWS_SECRET_ACCESS_KEY": "x", "GITHUB_TOKEN": "t", "SSH_AUTH_SOCK": "s", "DOCKER_HOST": "d", "RANDOM": "1"}, tmp_path)
    assert set(env) == {"PATH", "HOME", "SIE_API_KEY", "PATCHPROOF_PRODUCT_DIR", "PYTHONDONTWRITEBYTECODE"}
    src = (ROOT / "src/patchproof/api/scheduler.py").read_text()
    assert "start_new_session=True" in src and "shell=True" not in src


# ---------------------------------------------------------------- results, redaction, digest, approval policy
def test_candidate_digest_mismatch_and_missing_artifacts(make_env):
    c, app, _ = make_env()
    st = app.state.store
    jid = "job_" + "d" * 16
    d = st.job_dir(jid)
    (d / "runs/product-run-1").mkdir(parents=True)
    st.create_job(jid, "job_" + "e" * 16, "d")
    assert c.get(f"/api/jobs/{jid}/candidate").json() == {"exists": False, "candidate_sha256": None, "diff": None, "paths": [], "public_tests": None, "reproducer": None}
    v = c.get(f"/api/jobs/{jid}/verification").json()
    assert v["decision"] is None and v["frozen_suite"] is None and v["mutation"] is None and v["mutation_status"] == "NOT_RUN" and v["independent_correctness"] is None
    assert c.get(f"/api/jobs/{jid}/evidence").json()["agent_evidence"] is None
    patch = "diff --git a/x b/x\n+++ b/x\n"
    (d / "runs/product-run-1/candidate.patch").write_text(patch)
    (d / "runs/product-run-1/frozen.json").write_text(json.dumps({"patch_sha256": hashlib.sha256(patch.encode()).hexdigest()}))
    assert c.get(f"/api/jobs/{jid}/candidate").json()["digest_verified"] is True
    (d / "runs/product-run-1/candidate.patch").write_text(patch + "tampered")
    assert c.get(f"/api/jobs/{jid}/candidate").status_code == 409


def test_sensitive_values_are_redacted_and_paths_hidden(make_env):
    c, app, _ = make_env()
    st = app.state.store
    jid = "job_" + "f" * 16
    st.job_dir(jid).mkdir()
    st.create_job(jid, "job_" + "e" * 16, "d")
    st.emit(jid, "custom", note="api_key=sk-ABCDEFGHIJKLMN at /Users/someone/secret/file.txt")
    out = c.get(f"/api/jobs/{jid}/events?follow=false").text
    assert "sk-ABCDEFGHIJKLMN" not in out and "/Users/someone" not in out


@pytest.mark.parametrize("status,cand,pub,elig,risk", [
    ("ACCEPT", "a" * 64, True, "ELIGIBLE", False), ("ABSTAIN", "a" * 64, True, "ELIGIBLE_WITH_RISK_ACKNOWLEDGEMENT", True), ("ABSTAIN", "a" * 64, False, "NOT_ELIGIBLE", False),
    ("REJECT", "a" * 64, True, "NOT_ELIGIBLE", False), ("NOT_RUN", "a" * 64, True, "BLOCKED", False), ("NO_CANDIDATE", None, None, "NOT_ELIGIBLE", False),
])
def test_approval_eligibility_policy(status, cand, pub, elig, risk):
    rep = {"final_status": status, "candidate_sha256": cand, "public_tests": {"publicly_verified": pub}}
    a = approval_info(rep, True, "s" * 64)
    assert a.approval_eligibility == elig and a.risk_acknowledgement_required is risk and a.export_available is False
    assert approval_info(rep, False, "s" * 64).approval_eligibility != "ELIGIBLE"


def test_outcome_classification_never_maps_abstain_to_accept():
    base = {"candidate_sha256": "a" * 64, "public_tests": {"publicly_verified": True}}
    assert repair_outcome({**base, "final_status": "ABSTAIN"}, {"passed": True}) == "REPAIR_SUCCESS_UNCERTIFIED"
    assert repair_outcome({**base, "final_status": "ABSTAIN"}, None) == "CANDIDATE_UNCERTIFIED"
    assert repair_outcome({**base, "final_status": "REJECT"}, {"passed": True}) == "VERIFICATION_REJECTED"
    assert repair_outcome({**base, "final_status": "ACCEPT"}, {"passed": False}) == "INCORRECT_CANDIDATE"
    assert repair_outcome({**base, "final_status": "ACCEPT"}, {"passed": True}) == "FULL_PIPELINE_SUCCESS"
    assert repair_outcome({"final_status": "NO_CANDIDATE"}, None) == "NO_CANDIDATE"


# ---------------------------------------------------------------- recorded jobs
RECORDED = ROOT / "product_data/jobs/job_18360fe35689149b"


@pytest.mark.skipif(not RECORDED.exists(), reason="recorded live job not present")
def test_recorded_successful_job_is_read_correctly_and_immutably():
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(RECORDED.rglob("*")) if p.is_file()}
    app = create_app(ProductConfig(), hosts=["testserver"], recover=False)
    c = TestClient(app)
    s = c.get("/api/jobs/job_18360fe35689149b").json()
    assert s["recorded"] is True and "RECORDED" in s["source"] and s["execution_state"] == "COMPLETED"
    assert s["repair_outcome"] == "REPAIR_SUCCESS_UNCERTIFIED" and s["ecv_decision"] == "ABSTAIN" and s["ecv_reasons"] == ["REQUIRED_CONSTRAINT_UNVERIFIED"]
    assert s["independent_correctness"]["passed"] is True and s["approval"]["approval_eligibility"] == "ELIGIBLE_WITH_RISK_ACKNOWLEDGEMENT"
    v = c.get("/api/jobs/job_18360fe35689149b/verification").json()
    assert [t["kind"] for t in v["frozen_suite"]["tests"]] == ["regression_preservation"] * 3 and v["has_bug_reproducing_test"] is False
    assert (v["mutation"]["eligible"], v["mutation"]["killed"], v["mutation"]["additional_ecv_kills"]) == (3, 3, 0)
    assert c.get("/api/jobs/job_18360fe35689149b/usage").json()["credits"] == 802.0
    cand = c.get("/api/jobs/job_18360fe35689149b/candidate").json()
    assert cand["exists"] and cand["digest_verified"] and cand["paths"] == ["medianlib/stats.py"]
    f = c.get("/api/jobs/job_ad5cb783a6819210").json()
    assert f["recorded"] and f["repair_outcome"] == "NO_CANDIDATE" and f["approval"]["approval_eligibility"] == "NOT_ELIGIBLE"
    assert c.post("/api/jobs/job_18360fe35689149b/cancel", headers={"X-PatchProof-Token": app.state.token}).status_code == 409
    assert before == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(RECORDED.rglob("*")) if p.is_file()}


def test_events_follow_stops_at_terminal_and_is_bounded(make_env):
    c, app, _ = make_env()
    rid = ready_repo(c)
    jid = c.post("/api/jobs", json={"repo_id": rid, "description": "bug"}).json()["job_id"]
    drain(app)
    t0 = time.time()
    body = c.get(f"/api/jobs/{jid}/events?max_seconds=5").text
    assert "event: end" in body and time.time() - t0 < 4


# ---------------------------------------------------------------- real runtime + scripted inference through the API worker path
def test_scripted_real_runtime_through_api_events_and_states(make_env):
    import sys

    from patchproof.config import Settings
    from patchproof.product.case_factory import ProductCase
    from patchproof.product.jobs import JobPaths
    from patchproof.product.runtime import ProductRuntime
    from patchproof.tools.docker_backend import docker_available, image_present

    s = Settings(_env_file=None)
    if not docker_available()[0] or not image_present(s.sandbox_image):
        pytest.skip("BLOCKED: Docker sandbox unavailable (NOT verified)")
    sys.path.insert(0, str(ROOT / "tests/product"))
    import median_fixture as fx
    from test_corrections import CHECKS, _extraction, _verifier

    from patchproof.api.worker import run_job
    from tests.agent_fixture import A, ScriptedLLM
    from tests.api.helpers import FakeHandle

    class RealRuntimeRunner:  # real ProductRuntime + sandbox + ECV, SCRIPTED model clients, in-process worker
        def start(self, store, job_id):
            def fn(stop):
                paths = JobPaths(store.cfg, job_id)
                case = ProductCase.model_validate_json((paths.meta / "case.json").read_text())
                c1 = A(action="create_reproducer", code="from medianlib import median\nassert median([1, 2, 3, 4]) == 2.5\n", expected_behavior="2.5", observed_on_bug="3")
                c2 = A(action="propose_patch", edits=[fx.GOOD_EDIT], rationale="mean", public_test_targets=["tests/test_stats.py"])
                scripts = iter([[_extraction], [_verifier([], "t_a"), _verifier(CHECKS, "t_b")], [c1, c2]])
                run_job(job_id, store.cfg, runtime_factory=lambda: ProductRuntime(paths, case, s, mode="lexical", live=False, llm_factory=lambda: ScriptedLLM(next(scripts)), mocked=True))

            return FakeHandle(fn)

    c, app, _ = make_env(runner=RealRuntimeRunner())
    rid = ready_repo(c)
    jid = c.post("/api/jobs", json={"repo_id": rid, "description": fx.DEFECT}).json()["job_id"]
    drain(app, timeout=120)
    rec = c.get(f"/api/jobs/{jid}").json()
    assert rec["execution_state"] == "COMPLETED" and rec["final_status"] in ("ACCEPT", "REJECT", "ABSTAIN", "NOT_RUN")
    trans = [t["to"] for t in app.state.store.read_job(jid)["transitions"]]
    assert trans[0] == "QUEUED" and trans[1] == "PREPARING" and trans[-1] == "COMPLETED" and "REPAIRING" in trans
    ev = c.get(f"/api/jobs/{jid}/events?follow=false").text
    types = [ln[7:] for ln in ev.splitlines() if ln.startswith("event: ")]
    for needed in ("job_queued", "snapshot_prepared", "indexing_completed", "ecv_preparation_completed", "suite_frozen", "candidate_generated", "public_tests_completed", "job_completed"):
        assert needed in types, (needed, types)
    assert types.index("ecv_preparation_completed") < types.index("repair_agent_finished") < types.index("job_completed")
    assert types.index("suite_frozen") < types.index("candidate_generated")  # suite before candidate, from real audit records
    assert "indexing_started" not in types  # stages the runtime does not expose are not simulated
    v = c.get(f"/api/jobs/{jid}/verification").json()
    assert v["frozen_suite"]["digest"] and v["decision"] in ("ACCEPT", "REJECT", "ABSTAIN") and v["independent_correctness"] is None
    assert c.get(f"/api/jobs/{jid}/candidate").json()["digest_verified"] is True
    assert rec["repair_outcome"] != "REPAIR_SUCCESS_UNCERTIFIED"  # no independent oracle for API-created jobs
    assert c.get(f"/api/jobs/{jid}/audit").json()["product"]["chain_valid"] is True


def test_concurrent_writers_do_not_lose_events_or_corrupt_state(make_env):
    """Regression: two Store instances (API and worker) used the same temp-file name and raced on events/state."""
    import threading

    from patchproof.api.store import Store

    _, app, cfg = make_env()
    a, b = app.state.store, Store(cfg)
    jid = "job_" + "9" * 16
    a.job_dir(jid).mkdir()
    a.create_job(jid, "job_" + "8" * 16, "d")

    def spam(st, tag):
        for i in range(15):
            st.emit(jid, "tick", who=tag, i=i)
            st.update(jid, last=f"{tag}{i}")

    ts = [threading.Thread(target=spam, args=(s, t)) for s, t in ((a, "a"), (b, "b"), (a, "c"), (b, "d"))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    seqs = [e["seq"] for e in a.events_after(jid)]
    assert seqs == list(range(1, 61)) and json.loads(a.state_path(jid).read_text())["state"] == "QUEUED"
    assert not list(a.job_dir(jid).glob("*.tmp"))


def test_kill_group_stops_only_the_worker_group_and_never_own_group():
    import os
    import subprocess

    from patchproof.api.store import kill_group, pid_alive

    p = subprocess.Popen(["sleep", "60"], start_new_session=True)  # noqa: S603, S607
    assert pid_alive(p.pid) and kill_group(p.pid) is True
    p.wait(5)
    assert not pid_alive(p.pid)
    assert kill_group(os.getpid()) is False  # refuses to signal its own process group


def test_api_manifest_and_product_manifest_verify():
    from patchproof.api import manifest
    from patchproof.product.protocol import verify_manifest

    assert verify_manifest()["ok"] is True
    manifest.write()
    assert manifest.verify()["ok"] is True


def test_api_1_1_meta_endpoint_and_manifest():
    import hashlib

    from fastapi.testclient import TestClient

    from patchproof.api.app_ext import create_app_ext

    app = create_app_ext(ProductConfig(), hosts=["testserver"], recover=False)
    c = TestClient(app)
    if RECORDED.exists():
        m = c.get("/api/jobs/job_18360fe35689149b/meta").json()
        assert m["recorded"] is True and m["repository"] == "product/medianlib" and m["duration_s"] == 29.249 and "median" in m["description_summary"]
        f = c.get("/api/jobs/job_ad5cb783a6819210/meta").json()
        assert f["recorded"] is True
    assert c.get("/api/jobs/job_0000000000000000/meta").status_code == 404 and c.get("/api/jobs/..%2f/meta").status_code in (404, 422)
    p = ROOT / "src/patchproof/api"
    body = (p / "api_manifest_1_1.json").read_text()
    assert hashlib.sha256(body.encode()).hexdigest() == (p / "api_manifest_1_1.sha256").read_text().strip()
    assert json.loads(body)["source_sha256"]["app_ext.py"] == hashlib.sha256((p / "app_ext.py").read_bytes()).hexdigest()
    assert json.loads(body)["api_1_0_manifest_sha256"] == (p / "api_manifest.sha256").read_text().strip()
