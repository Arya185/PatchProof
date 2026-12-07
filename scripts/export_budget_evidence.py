"""Runs the scripted integrated budget scenarios (scripted HTTP, real Docker) and writes bounded evidence to a NEW results/phase8_4_3/run_<ts>/ directory."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from patchproof.api.app_v15 import create_app_v15
from patchproof.budget_next.controller import Limits
from patchproof.product.config import ProductConfig

from tests.api.helpers import fx, git, ready_repo  # isort: skip
from tests.budget.test_integrated import Runner15, _go  # isort: skip

OUT = Path("results/phase8_4_3") / ("run_" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))


def scenario(name: str, limits: Limits | None) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="pp843_"))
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
    runner = Runner15(cfg, limits)
    app = create_app_v15(cfg, runner=runner, hosts=["testserver"], remote_for=lambda r: str(repo), check_dns=False)
    c = TestClient(app)
    c.headers["X-PatchProof-Token"] = c.get("/api/session").json()["token"]
    jid, s = _go(c, app, ready_repo(c))
    b = c.get(f"/api/jobs/{jid}/budget").json()
    lin = c.get(f"/api/jobs/{jid}/lineage").json()
    res = {"scenario": name, "label": "SCRIPTED_HTTP_NOT_LIVE", "execution_state": s["execution_state"], "final_status": s.get("final_status"), "ecv_decision": s.get("ecv_decision"), "transport_calls_seen_by_scripted_http": len(runner.http.calls),
           "http_attempts_authorised": b["summary"]["http_attempts"], "summary": b["summary"], "config": b["config"], "ledger_tail": b["ledger_tail"], "lineage": [{k: c_[k] for k in ("attempt", "ecv_decision", "reason_codes", "public_status")} for c_ in lin.get("candidates", [])]}  # fmt: skip
    (OUT / f"{name}.json").write_text(json.dumps(res, indent=1, sort_keys=True, default=str))
    return res


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=False)
    for n, lim in (("integrated_full_budget", None), ("integrated_exhausted_budget_logical_generation_4", Limits(logical_generation=4))):
        r = scenario(n, lim)
        print(n, r["execution_state"], r["final_status"], r["ecv_decision"], "authorised", r["http_attempts_authorised"], "seen", r["transport_calls_seen_by_scripted_http"], r["summary"]["role_generation"])


if __name__ == "__main__":
    main()
