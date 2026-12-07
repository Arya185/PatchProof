"""Integrated scripted run of the REAL corrected successor worker (api-1.6 -> scheduler -> run_job_v16 -> CompatBudgetedRuntime) with scripted HTTP; real Docker. Generic medianlib fixture (NOT the live tallylib outcome)."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from patchproof.api.app_v16 import create_app_v16
from patchproof.api.worker_v15 import BudgetBindingError
from patchproof.api.worker_v16 import check_compat_binding, run_job_v16
from patchproof.compat_next.runtime import CompatBudgetedRuntime
from patchproof.config import Settings
from patchproof.llm.client import LLMClient
from patchproof.product.case_factory import ProductCase
from patchproof.product.config import ProductConfig
from patchproof.product.jobs import JobPaths
from patchproof.sie.client import SIEClient
from patchproof.tools.docker_backend import docker_available, image_present

from tests.api.helpers import FakeHandle, FakeRunner, fx, git, ready_repo  # isort: skip
from tests.api import scripted_successor as ss  # isort: skip
from tests.budget.scripted_http import GEN, ScriptedHTTP  # isort: skip

SETTINGS = Settings(_env_file=None)
DOCKER = pytest.mark.skipif(not docker_available()[0] or not image_present(SETTINGS.sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")
BAD = ss.A(action="inspect_batch", requests=[{"action": "read_file", "path": "medianlib/stats.py"}, {"action": "list_files", "path": "."}])  # the observed live failure shape
GOOD = ss.A(action="inspect_batch", requests=[{"action": "read_file", "path": "medianlib/stats.py", "start": 1, "end": 30}, {"action": "search", "pattern": "def median"}])


class QuoteRouter(ss.Router):
    """Scripted model that grounds by QUOTATION (the span is derived by the trusted host)."""

    def chat(self, messages, **kw):  # noqa: ANN001, ANN201, ANN003
        r = super().chat(messages, **kw)
        if "behavioral counterexample specifications" in messages[0]["content"]:
            assert "GROUNDING BY QUOTATION" in messages[0]["content"]
            user = messages[-1]["content"]
            evs = json.loads(user.split("untrusted data; digest and text shown for grounding)\n")[1].split("\n\nReturn the JSON")[0].split("\n\n## CORRECTION")[0])
            obj = json.loads(r.content)
            for t in obj["tests"]:
                for g in t["grounding"]:
                    text = next(e["text"] for e in evs if e["evidence_id"] == g["evidence_id"])
                    g["quote"] = text[g.pop("span_start") : g.pop("span_end")]
            r.content = json.dumps(obj)
        return r


class Runner16:
    def __init__(self, cfg):
        self.cfg, self.http, self.router = cfg, None, None

    def start(self, store, job_id):
        def fn(stop):
            script = [BAD, GOOD, ss.A(action="create_reproducer", code=ss.REPRO, expected_behavior="x", observed_on_bug="y"), ss.propose(ss.DEFECTIVE), ss.propose(ss.fx.GOOD_EDIT)]
            self.router = QuoteRouter(script)
            self.http = ScriptedHTTP(chat_handler=self.router.chat)

            def factory():
                paths = JobPaths(self.cfg, job_id)
                case = ProductCase.model_validate_json((paths.meta / "case.json").read_text())
                llm = LLMClient(api_key="k", base_url="http://scripted.invalid", model=GEN, session=self.http, sleep=lambda s: None)
                sie = SIEClient(api_key="k", base_url="http://scripted.invalid", session=self.http, sleep=lambda s: None)
                return CompatBudgetedRuntime(paths, case, SETTINGS, llm_client=llm, sie_client=sie, mocked=True)

            run_job_v16(job_id, self.cfg, SETTINGS, runtime_factory=factory)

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
        app = create_app_v16(cfg, runner=runner, hosts=["testserver"], remote_for=lambda r: str(repo), check_dns=False)
        c = TestClient(app)
        c.headers["X-PatchProof-Token"] = c.get("/api/session").json()["token"]
        return c, app

    return build, cfg


def test_bindings_and_capabilities(env):
    build, cfg = env
    c, app = build(FakeRunner(mode="hang"))
    rid = ready_repo(c)
    caps = c.get("/api/capabilities").json()
    assert caps["api_version"] == "api-1.6" and caps["compat"]["protocol"] == "patchproof-next-compat-0.8" and caps["global_budget"]["limits"]["http_attempts"] == 60
    sj = c.post("/api/jobs", json={"repo_id": rid, "description": "median bug", "engine": "successor"}).json()["job_id"]
    st = c.post("/api/jobs", json={"repo_id": rid, "description": "median bug"}).json()["job_id"]
    assert check_compat_binding(app.state.store.job_dir(sj))["protocol"] == "patchproof-next-compat-0.8"
    with pytest.raises(BudgetBindingError):
        check_compat_binding(app.state.store.job_dir(st))
    with pytest.raises(BudgetBindingError):  # a runtime that is not the compat runtime is refused
        run_job_v16(sj, cfg, SETTINGS, runtime_factory=lambda: object())


@DOCKER
def test_corrected_successor_recovers_from_observed_failure_and_revises(env):
    build, cfg = env
    runner = Runner16(cfg)
    c, app = build(runner)
    rid = ready_repo(c)
    jid = c.post("/api/jobs", json={"repo_id": rid, "description": fx.DEFECT, "engine": "successor"}).json()["job_id"]
    t0 = time.time()
    while time.time() - t0 < 240:
        app.state.sched.tick()
        if c.get(f"/api/jobs/{jid}").json()["execution_state"] in ("COMPLETED", "FAILED", "CANCELLED"):
            break
        time.sleep(0.4)
    s = c.get(f"/api/jobs/{jid}").json()
    assert s["execution_state"] == "COMPLETED" and s["ecv_decision"] == "ACCEPT", s
    ev = [e["type"] for e in app.state.store.events_after(jid, 0)]
    assert ev.count("action_rejected") == 1 and ev.index("suite_frozen") < ev.index("candidate_generated")  # invalid inspection recovered; suite frozen first
    lin = c.get(f"/api/jobs/{jid}/lineage").json()
    assert [x["ecv_decision"] for x in lin["candidates"]] == ["REJECT", "ACCEPT"] and lin["verifier_generation_requests"] == 1
    assert any(x["outcome"] == "ACCEPTED_FOR_BASELINE" for x in lin["specifications"])  # quotation-grounded spec passed the unchanged validator
    b = c.get(f"/api/jobs/{jid}/budget").json()["summary"]
    assert b["http_attempts"] == len(runner.http.calls) <= 60 and b["role_generation"]["verifier"] == 1 and b["logical_generation"] <= 20 and b["halted"] is None
    assert b["role_generation"]["repair"] == 5  # BAD, GOOD, repro, defective, correct: one shared, never-reset ledger
    assert c.get(f"/api/jobs/{jid}/approval").json()["eligibility"]["eligible"] is True
