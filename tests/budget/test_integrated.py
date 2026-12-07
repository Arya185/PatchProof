"""Integrated scripted run of the REAL budgeted successor worker (api-1.5 -> scheduler -> run_job_v15 -> BudgetedSuccessorRuntime) with scripted HTTP; real Docker."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from patchproof.api.app_v15 import create_app_v15
from patchproof.api.worker_v15 import BudgetBindingError, check_budget_binding, run_job_v15
from patchproof.budget_next.controller import Limits
from patchproof.budget_next.runtime import BudgetedSuccessorRuntime
from patchproof.config import Settings
from patchproof.llm.client import LLMClient
from patchproof.product.case_factory import ProductCase
from patchproof.product.config import ProductConfig
from patchproof.product.jobs import JobPaths
from patchproof.sie.client import SIEClient
from patchproof.tools.docker_backend import docker_available, image_present

from tests.api.helpers import FakeHandle, FakeRunner, fx, git, ready_repo  # isort: skip  (sets the fixture path first)
from tests.api import scripted_successor as ss  # isort: skip
from tests.budget.scripted_http import GEN, ScriptedHTTP

SETTINGS = Settings(_env_file=None)
DOCKER = pytest.mark.skipif(not docker_available()[0] or not image_present(SETTINGS.sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")


class Runner15:
    def __init__(self, cfg, limits=None):
        self.cfg, self.limits, self.http = cfg, limits, None

    def start(self, store, job_id):
        def fn(stop):
            router = ss.Router(ss.agent_script_revise())
            self.http = ScriptedHTTP(chat_handler=router.chat)
            self.router = router

            def factory():
                paths = JobPaths(self.cfg, job_id)
                case = ProductCase.model_validate_json((paths.meta / "case.json").read_text())
                llm = LLMClient(api_key="k", base_url="http://scripted.invalid", model=GEN, session=self.http, sleep=lambda s: None)
                sie = SIEClient(api_key="k", base_url="http://scripted.invalid", session=self.http, sleep=lambda s: None)
                return BudgetedSuccessorRuntime(paths, case, SETTINGS, llm_client=llm, sie_client=sie, limits=self.limits, mocked=True)

            run_job_v15(job_id, self.cfg, SETTINGS, runtime_factory=factory)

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
        app = create_app_v15(cfg, runner=runner, hosts=["testserver"], remote_for=lambda r: str(repo), check_dns=False)
        c = TestClient(app)
        c.headers["X-PatchProof-Token"] = c.get("/api/session").json()["token"]
        return c, app

    return build, cfg


def _go(c, app, rid, engine="successor"):
    jid = c.post("/api/jobs", json={"repo_id": rid, "description": fx.DEFECT, "engine": engine}).json()["job_id"]
    t0 = time.time()
    while time.time() - t0 < 240:
        app.state.sched.tick()
        if c.get(f"/api/jobs/{jid}").json()["execution_state"] in ("COMPLETED", "FAILED", "CANCELLED"):
            break
        time.sleep(0.4)
    return jid, c.get(f"/api/jobs/{jid}").json()


def test_binding_and_capabilities(env):
    build, cfg = env
    c, app = build(FakeRunner(mode="hang"))
    rid = ready_repo(c)
    caps = c.get("/api/capabilities").json()
    assert caps["api_version"] == "api-1.5" and caps["global_budget"]["limits"]["http_attempts"] == 60 and caps["global_budget"]["user_overrides"] is False
    sj = c.post("/api/jobs", json={"repo_id": rid, "description": "median bug", "engine": "successor"}).json()["job_id"]
    stable = c.post("/api/jobs", json={"repo_id": rid, "description": "median bug"}).json()["job_id"]
    assert check_budget_binding(app.state.store.job_dir(sj))["protocol"] == "patchproof-next-budget-0.7"
    with pytest.raises(BudgetBindingError):
        check_budget_binding(app.state.store.job_dir(stable))  # stable jobs are never budget-bound (and never routed through the budget runtime)
    assert c.get(f"/api/jobs/{sj}/budget").json()["available"] is False


@DOCKER
def test_integrated_successor_shares_one_ledger_and_never_resets(env):
    build, cfg = env
    runner = Runner15(cfg)
    c, app = build(runner)
    rid = ready_repo(c)
    jid, s = _go(c, app, rid)
    assert s["execution_state"] == "COMPLETED" and s["ecv_decision"] == "ACCEPT"
    b = c.get(f"/api/jobs/{jid}/budget").json()
    sm = b["summary"]
    assert sm["role_generation"] == {"extraction": 1, "verifier": 1, "repair": 3} and sm["logical_generation"] == 5 <= 20
    assert sm["http_attempts"] == len(runner.http.calls) <= 60  # the transport saw exactly the authorised attempts
    assert sm["http_by_kind"]["embedding"] >= 1 and sm["http_by_kind"]["rerank"] >= 1 and sm["http_by_kind"]["generation"] == 5
    assert sm["input_tokens_committed"] <= 100_000 and sm["output_tokens_committed"] <= 12_000 and sm["halted"] is None and sm["credits_known_calls"] >= 5
    lin = c.get(f"/api/jobs/{jid}/lineage").json()
    assert [x["ecv_decision"] for x in lin["candidates"]] == ["REJECT", "ACCEPT"] and lin["verifier_generation_requests"] == 1
    assert b["config"]["limits"]["output_tokens"] == 12_000 and runner.router.calls["verifier"] == 1


@DOCKER
def test_exhausted_budget_stops_the_transport_and_never_accepts(env):
    build, cfg = env
    runner = Runner15(cfg, Limits(logical_generation=4))
    c, app = build(runner)
    rid = ready_repo(c)
    jid, s = _go(c, app, rid)
    b = c.get(f"/api/jobs/{jid}/budget").json()
    sm = b["summary"]
    assert sm["logical_generation"] == 4  # the 5th generation never reached the gate (the runtime meter, derived from the same limit, stops it first)
    assert sm["http_attempts"] == len(runner.http.calls)  # nothing dispatched after the block
    lin = c.get(f"/api/jobs/{jid}/lineage").json()
    assert lin["candidates"] and lin["candidates"][0]["ecv_decision"] == "REJECT"  # previously rejected candidate stays REJECT
    assert s["ecv_decision"] != "ACCEPT" and s["final_status"] in ("BUDGET_EXHAUSTED", "NO_CANDIDATE", "REJECT")
    assert c.get(f"/api/jobs/{jid}/approval").json()["eligibility"]["eligible"] is False


def test_unbudgeted_runtime_is_rejected_and_stable_delegates(env, monkeypatch):
    build, cfg = env
    c, app = build(FakeRunner(mode="hang"))
    rid = ready_repo(c)
    sj = c.post("/api/jobs", json={"repo_id": rid, "description": "median bug", "engine": "successor"}).json()["job_id"]
    with pytest.raises(BudgetBindingError):  # a foreign runtime must not execute (worker main() turns this into a FAILED job)
        run_job_v15(sj, cfg, SETTINGS, runtime_factory=lambda: object())
    assert app.state.store.read_job(sj)["state"] not in ("COMPLETED",)
    import patchproof.api.worker_v15 as w15

    called = {}
    monkeypatch.setattr(w15, "run_job_v14", lambda *a, **k: called.setdefault("v14", 0))
    stable = c.post("/api/jobs", json={"repo_id": rid, "description": "median bug"}).json()["job_id"]
    w15.run_job_v15(stable, cfg, SETTINGS)
    assert called == {"v14": 0}


def test_json_unused():
    assert json.dumps({}) == "{}"
