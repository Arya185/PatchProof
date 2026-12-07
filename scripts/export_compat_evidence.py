"""Runs the scripted corrected-successor scenario (scripted HTTP, real Docker) and writes bounded evidence to a NEW results/phase8_4_4/run_<ts>/ directory."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, ".")
from fastapi.testclient import TestClient  # noqa: E402

from patchproof.api.app_v16 import create_app_v16  # noqa: E402
from patchproof.product.config import ProductConfig  # noqa: E402

from tests.api.helpers import fx, git, ready_repo  # noqa: E402  # isort: skip
from tests.compat.test_integrated import Runner16  # noqa: E402  # isort: skip

OUT = Path("results/phase8_4_4") / ("integrated_" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=False)
    tmp = Path(tempfile.mkdtemp(prefix="pp844_"))
    repo = tmp / "srcrepo"
    repo.mkdir()
    for rel, text in fx.REPO_FILES.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    cfg = ProductConfig(storage_root=tmp / "prod", allowed_git_protocols="file", acquisition_timeout_s=30)
    runner = Runner16(cfg)
    app = create_app_v16(cfg, runner=runner, hosts=["testserver"], remote_for=lambda r: str(repo), check_dns=False)
    c = TestClient(app)
    c.headers["X-PatchProof-Token"] = c.get("/api/session").json()["token"]
    jid = c.post("/api/jobs", json={"repo_id": ready_repo(c), "description": fx.DEFECT, "engine": "successor"}).json()["job_id"]
    t0 = time.time()
    while time.time() - t0 < 240:
        app.state.sched.tick()
        if c.get(f"/api/jobs/{jid}").json()["execution_state"] in ("COMPLETED", "FAILED", "CANCELLED"):
            break
        time.sleep(0.4)
    res = {"label": "SCRIPTED_HTTP_NOT_LIVE; generic medianlib fixture", "job": c.get(f"/api/jobs/{jid}").json(), "lineage": c.get(f"/api/jobs/{jid}/lineage").json(), "budget": c.get(f"/api/jobs/{jid}/budget").json(),
           "events": [e["type"] for e in app.state.store.events_after(jid, 0)], "transport_calls_seen": len(runner.http.calls)}
    (OUT / "integrated_scripted_workflow.json").write_text(json.dumps(res, indent=1, sort_keys=True, default=str))
    print(res["job"]["execution_state"], res["job"]["ecv_decision"], res["budget"]["summary"]["http_attempts"], res["transport_calls_seen"], res["events"].count("action_rejected"), res["budget"]["summary"]["role_generation"])


if __name__ == "__main__":
    main()
