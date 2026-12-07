import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product" / "fixtures"))

import subprocess  # noqa: E402

import median_fixture as fx  # noqa: E402, F401

from patchproof.product.result import ProductReport  # noqa: E402


class FakeHandle:
    """Thread-backed stand-in for a worker process (SCRIPTED: no inference, no sandbox)."""

    pid = None

    def __init__(self, fn):
        self.stop = threading.Event()
        self.rc = None
        self.t = threading.Thread(target=self._run, args=(fn,), daemon=True)
        self.t.start()

    def _run(self, fn):
        try:
            fn(self.stop)
            self.rc = 0
        except BaseException:  # noqa: BLE001
            import traceback

            self.exc = traceback.format_exc()
            self.rc = 1
            Path(__import__("os").environ.get("PP_FH_LOG", "/dev/null")).write_text(self.exc)

    def poll(self):
        return None if self.t.is_alive() else (self.rc if self.rc is not None else 0)

    def terminate(self):
        self.stop.set()
        self.t.join(2)


class FakeRunner:
    def __init__(self, mode="success"):
        self.mode, self.started = mode, []

    def start(self, store, job_id):
        self.started.append(job_id)

        def fn(stop):
            store.transition(job_id, "PREPARING", reason="fake worker")
            store.emit(job_id, "repository_validated", scripted=True)
            if self.mode == "hang":
                store.transition(job_id, "REPAIRING", reason="fake")
                stop.wait(30)
                return
            if self.mode == "crash":
                raise RuntimeError("worker crashed")
            d = store.job_dir(job_id)
            (d / "report").mkdir(exist_ok=True)
            final = {"success": "ABSTAIN", "provider": "PROVIDER_FAILURE", "budget": "BUDGET_EXHAUSTED"}[self.mode]
            rep = ProductReport(job_id=job_id, repository_source="s", resolved_commit="c" * 40, snapshot_sha256="0" * 64, defect_description="d", final_status=final, mocked_inference=True,
                                candidate_sha256=("a" * 64 if self.mode == "success" else None), api_usage={"requests": 1, "input_tokens": 2, "output_tokens": 3, "credits": 4.0})
            (d / "report" / "product_report.json").write_text(rep.model_dump_json())
            store.emit(job_id, "ecv_preparation_completed", scripted=True)
            if self.mode == "success":
                store.transition(job_id, "COMPLETED", reason="fake")
                store.emit(job_id, "job_completed", final_status=final)
            else:
                store.transition(job_id, "FAILED", reason=final, failure=final)
                store.emit(job_id, "job_failed", reason=final)

        return FakeHandle(fn)




def git(cwd, *args):
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args]
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()  # noqa: S603


def wait_repo(c, rid, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = c.get(f"/api/repos/{rid}").json()
        if r["status"] != "ACQUIRING":
            return r
        time.sleep(0.1)
    raise AssertionError("repo acquisition timed out")


def ready_repo(c):
    rid = c.post("/api/repos", json={"url": "https://github.com/product/medianlib"}).json()["repo_id"]
    r = wait_repo(c, rid)
    assert r["status"] == "READY", r
    return rid


def drain(app, until_terminal=True, timeout=20):
    s = app.state.sched
    t0 = time.time()
    while time.time() - t0 < timeout:
        s.tick()
        if s.active_id is None and not app.state.store.queued():
            return
        time.sleep(0.05)
    raise AssertionError("scheduler did not drain")


__all__ = ["json"]
