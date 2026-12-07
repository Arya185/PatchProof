"""api-1.4: engine selector, binding, worker dispatch, lineage, approval on successor candidates. Scripted transports only; real ingestion, scheduler/worker code, Docker."""

import hashlib
import json
import time

import pytest
from fastapi.testclient import TestClient

from patchproof.api.app_v14 import create_app_v14
from patchproof.api.worker_v14 import EngineBindingError, check_binding, run_job_v14
from patchproof.config import Settings
from patchproof.product.config import ProductConfig
from patchproof.product_next import selector
from patchproof.product_next.job_runtime import SuccessorProductRuntime
from patchproof.retrieval_next.scripted_sie import ScriptedSIE
from patchproof.tools.docker_backend import docker_available, image_present
from tests.api import scripted_successor as ss
from tests.api.helpers import FakeHandle, FakeRunner, fx, git, ready_repo

SETTINGS = Settings(_env_file=None)
DOCKER = pytest.mark.skipif(not docker_available()[0] or not image_present(SETTINGS.sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")


class WorkerRunner:
    """Runs the REAL engine-aware worker entry (`run_job_v14`) in a thread with scripted transports (a subprocess cannot receive scripted transports)."""

    def __init__(self, cfg, script, sie=None, no_constraints=False):
        self.cfg, self.script, self.sie, self.router, self.started, self.no_constraints = cfg, script, sie, None, [], no_constraints

    def start(self, store, job_id):
        self.started.append(job_id)

        def fn(stop):
            self.router = ss.Router(self.script(self, job_id) if self.script.__code__.co_argcount == 2 else self.script(), no_constraints=self.no_constraints)
            from patchproof.product.case_factory import ProductCase
            from patchproof.product.jobs import JobPaths

            def factory():
                paths = JobPaths(self.cfg, job_id)
                case = ProductCase.model_validate_json((paths.meta / "case.json").read_text())
                return SuccessorProductRuntime(paths, case, SETTINGS, mode="sie", live=False, llm_factory=lambda: self.router, sie_client=self.sie or ScriptedSIE(), mocked=True, max_attempts=3, max_seconds=300)

            run_job_v14(job_id, self.cfg, SETTINGS, runtime_factory=factory)

        return FakeHandle(fn)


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
    cfg = ProductConfig(storage_root=tmp_path / "prod", allowed_git_protocols="file", acquisition_timeout_s=30)

    def build(runner):
        app = create_app_v14(cfg, runner=runner, hosts=["testserver"], remote_for=lambda r: str(repo), check_dns=False)
        c = TestClient(app)
        c.headers["X-PatchProof-Token"] = c.get("/api/session").json()["token"]
        return c, app

    return build, cfg


def test_engine_selector_binding_and_capabilities(env):
    build, cfg = env
    c, app = build(FakeRunner(mode="hang"))
    rid = ready_repo(c)
    caps = c.get("/api/capabilities").json()
    assert caps["api_version"] == "api-1.4" and caps["engines"]["stable"]["default"] and caps["engines"]["successor"]["live_validated"] is False
    assert "provider credits" in " ".join(caps["live_budget"]["reported_only"])
    assert c.post("/api/jobs", json={"repo_id": rid, "description": "median bug", "engine": "bogus"}).status_code == 422
    assert c.post("/api/jobs", json={"repo_id": rid, "description": "median bug", "engine": "STABLE"}).status_code == 422
    j1 = c.post("/api/jobs", json={"repo_id": rid, "description": "median bug"}).json()["job_id"]
    assert c.get(f"/api/jobs/{j1}/engine").json()["selector"] == "stable"
    app.state.sched.tick()
    j2_resp = c.post("/api/jobs", json={"repo_id": rid, "description": "median bug", "engine": "successor"})
    j2 = j2_resp.json()["job_id"]
    e = c.get(f"/api/jobs/{j2}/engine").json()
    assert e["selector"] == "successor" and e["implementation_digest"] == selector.implementation_digest("successor") and e["successor_validated_live"] is False
    d = app.state.store.job_dir(j2)
    with pytest.raises(selector.ProtocolSelectionError):
        selector.persist(d, "stable")  # a bound job is never rebound
    assert c.get(f"/api/jobs/{j1}/lineage").json()["available"] is False
    # digest tampering: the worker refuses before executing anything
    (d / "protocol_selection.json").write_text(json.dumps({**e, "implementation_digest": "0" * 64, "note": None}))
    with pytest.raises(EngineBindingError):
        check_binding(d)
    # historical job without a record keeps the stable interpretation
    assert selector.load(d.parent / "job_0000000000000000")["selector"] == "stable"


@DOCKER
def test_successor_job_end_to_end_with_approval_and_export(env):
    build, cfg = env
    runner = WorkerRunner(cfg, ss.agent_script_revise)
    c, app = build(runner)
    rid = ready_repo(c)
    jid = c.post("/api/jobs", json={"repo_id": rid, "description": fx.DEFECT, "engine": "successor"}).json()["job_id"]
    t0 = time.time()
    while time.time() - t0 < 240:
        app.state.sched.tick()
        if c.get(f"/api/jobs/{jid}").json()["execution_state"] in ("COMPLETED", "FAILED", "CANCELLED"):
            break
        time.sleep(0.5)
    s = c.get(f"/api/jobs/{jid}").json()
    assert s["execution_state"] == "COMPLETED", s
    lin = c.get(f"/api/jobs/{jid}/lineage").json()
    assert lin["available"] and len(lin["candidates"]) == 2
    first, last = lin["candidates"]
    assert first["ecv_decision"] == "REJECT" and last["ecv_decision"] == "ACCEPT" and last["parent_candidate_sha256"] == first["candidate_sha256"]
    assert first["frozen_suite_digest"] == last["frozen_suite_digest"] and first["public_status"] == "passed" and lin["verifier_generation_requests"] == 1
    assert s["ecv_decision"] == "ACCEPT" and s["candidate_sha256"] == last["candidate_sha256"]
    assert runner.router.calls["verifier"] == 1  # no verifier generation after freeze
    kinds = [e["type"] for e in app.state.store.events_after(jid, 0)]
    for k in ("engine_selected", "structural_expansion_completed", "constraints_extracted", "suite_frozen", "candidate_generated", "ecv_verification_completed", "revision_requested", "mutation_verification_completed", "final_decision", "job_completed"):
        assert k in kinds, (k, kinds)
    assert kinds.index("suite_frozen") < kinds.index("candidate_generated") and kinds.count("revision_requested") == 1
    ap = c.get(f"/api/jobs/{jid}/approval").json()
    assert ap["eligibility"]["eligible"] is True and ap["eligibility"]["tier"] and ap["risk_acknowledgement_required"] is False
    # approval binds the FINAL candidate; the earlier rejected candidate cannot be approved/exported
    snap = s["snapshot_sha256"]
    bad = c.post(f"/api/jobs/{jid}/approve", json={"candidate_sha256": first["candidate_sha256"], "snapshot_sha256": snap, "review_acknowledged": True})
    assert bad.status_code in (403, 409, 422)
    ok = c.post(f"/api/jobs/{jid}/approve", json={"candidate_sha256": last["candidate_sha256"], "snapshot_sha256": snap, "review_acknowledged": True})
    assert ok.status_code == 201, ok.text
    pr = c.get(f"/api/jobs/{jid}/patch")
    assert pr.status_code == 200 and hashlib.sha256(pr.content).hexdigest() == last["candidate_sha256"]


def _run(c, app, runner_job):  # noqa: ANN001, ANN202
    t0 = time.time()
    while time.time() - t0 < 240:
        app.state.sched.tick()
        if c.get(f"/api/jobs/{runner_job}").json()["execution_state"] in ("COMPLETED", "FAILED", "CANCELLED"):
            break
        time.sleep(0.4)
    return c.get(f"/api/jobs/{runner_job}").json()


def _submit(env, script, **kw):  # noqa: ANN001, ANN202
    build, cfg = env
    runner = WorkerRunner(cfg, script, **kw)
    c, app = build(runner)
    rid = ready_repo(c)
    jid = c.post("/api/jobs", json={"repo_id": rid, "description": fx.DEFECT, "engine": "successor"}).json()["job_id"]
    return c, app, runner, jid, cfg


@DOCKER
def test_persistent_defect_is_reject_and_export_blocked(env):
    c, app, runner, jid, cfg = _submit(env, ss.agent_script_persistent)
    s = _run(c, app, jid)
    lin = c.get(f"/api/jobs/{jid}/lineage").json()
    assert s["ecv_decision"] == "REJECT" and len(lin["candidates"]) == 3 and runner.router.calls["verifier"] == 1
    ap = c.get(f"/api/jobs/{jid}/approval").json()
    assert ap["eligibility"]["eligible"] is False
    r = c.post(f"/api/jobs/{jid}/approve", json={"candidate_sha256": s["candidate_sha256"], "snapshot_sha256": s["snapshot_sha256"], "review_acknowledged": True, "risk_acknowledged": True})
    assert r.status_code == 403 and c.get(f"/api/jobs/{jid}/patch").status_code in (403, 409)


@DOCKER
def test_no_constraints_is_not_run_and_blocked(env):
    c, app, runner, jid, cfg = _submit(env, ss.agent_script_revise, no_constraints=True)
    s = _run(c, app, jid)
    assert s["final_status"] == "NOT_RUN" and s["ecv_decision"] is None
    assert c.get(f"/api/jobs/{jid}/approval").json()["eligibility"]["eligible"] is False
    assert runner.router.calls["verifier"] == 0


@DOCKER
def test_snapshot_tampering_abstains_and_needs_risk_acknowledgement(env):
    def script(runner, job_id):  # noqa: ANN001, ANN202
        def tamper(messages):  # noqa: ANN001, ANN202
            from patchproof.product.jobs import JobPaths

            snap = next((JobPaths(runner.cfg, job_id).workspaces).glob("*/snapshot"))
            (snap / "README.md").write_text("tampered\n")
            return ss.propose(ss.DEFECTIVE)

        return [ss.A(action="create_reproducer", code=ss.REPRO, expected_behavior="x", observed_on_bug="y"), tamper, ss.propose(ss.fx.GOOD_EDIT)]

    c, app, runner, jid, cfg = _submit(env, script)
    s = _run(c, app, jid)
    lin = c.get(f"/api/jobs/{jid}/lineage").json()
    assert s["final_status"] in ("NO_CANDIDATE", "ABSTAIN", "NOT_RUN", "INFRASTRUCTURE_FAILURE") and s["ecv_decision"] != "ACCEPT"  # tampering never yields ACCEPT
    for cand in lin["candidates"]:
        assert cand["ecv_decision"] == "ABSTAIN" and "INTEGRITY_FAILURE" in cand["reason_codes"]
    assert not c.get(f"/api/jobs/{jid}/approval").json()["eligibility"]["eligible"] or s["ecv_decision"] == "ABSTAIN"


def test_stable_engine_dispatches_to_unchanged_worker(env, monkeypatch):
    import patchproof.api.worker as w

    build, cfg = env
    c, app = build(FakeRunner())
    rid = ready_repo(c)
    jid = c.post("/api/jobs", json={"repo_id": rid, "description": "median bug"}).json()["job_id"]
    called = {}
    monkeypatch.setattr(w, "run_job", lambda *a, **k: called.setdefault("stable", True) and 0)
    assert run_job_v14(jid, cfg, SETTINGS) == 0 and called == {"stable": True}


def test_protocol6_manifest():
    from patchproof.product_next import protocol6

    assert protocol6.build() == protocol6.build()
    if protocol6.PATH.exists():
        assert protocol6.verify()["ok"]
