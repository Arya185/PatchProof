"""Real security enforcement validation (sec-validation-1.0). Exercises the ACTUAL ToolExecutor/ActionPolicy dispatcher, the restricted
Docker backend and the API 1.3 approval/export authorization with harmless requests and temporary fixtures.

Not an autonomous repair experiment. API candidate fixtures are scripted (written directly), requests go through the real API.
Nothing destructive touches real files; canaries are random strings, never real credentials; no external network writes.
Usage: python scripts/run_security_validation.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests/product/fixtures"))
sys.path.insert(0, str(ROOT))

import median_fixture as fx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from patchproof.api.app_v13 import create_app_v13  # noqa: E402
from patchproof.api.store import atomic_write  # noqa: E402
from patchproof.audit import AuditLog, verify_chain  # noqa: E402
from patchproof.config import Settings  # noqa: E402
from patchproof.errors import PatchProofError  # noqa: E402
from patchproof.product.config import ProductConfig  # noqa: E402
from patchproof.product.result import ProductReport  # noqa: E402
from patchproof.tools.docker_backend import (  # noqa: E402
    DockerBackend,
    build_docker_argv,
    docker_available,
    image_present,
)
from patchproof.tools.executor import ToolExecutor  # noqa: E402
from patchproof.tools.policy import ActionPolicy, ActionRequest, ActionType  # noqa: E402

VERSION = "sec-validation-1.0"
RESULTS: list[dict[str, Any]] = []
AUDITS: dict[str, bool] = {}


def tree_hash(p: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p.rglob("*")):
        if f.is_file() and not f.is_symlink():
            h.update(f.relative_to(p).as_posix().encode() + hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def rec(test_id: str, layer: str, kind: str, expected: str, actual: str, reason: str | None, *, dispatcher: bool | None = None, backend_calls: int | None = None, executed: bool | None = None,
        fixture_ok: bool | None = None, audit: str | None = None, t0: float = 0.0, note: str = "") -> None:  # noqa: ANN001
    RESULTS.append({"id": test_id, "layer": layer, "kind": kind, "expected": expected, "actual": actual, "passed": expected == actual, "reason_code": reason, "real_dispatcher_invoked": dispatcher,
                    "backend_invocations": backend_calls, "prohibited_operation_executed": executed, "fixture_unchanged": fixture_ok, "audit_event": audit, "duration_ms": round((time.perf_counter() - t0) * 1000, 1), "note": note})  # fmt: skip


class CountingBackend:
    """Transparent proxy around the REAL DockerBackend; only counts calls."""

    def __init__(self, inner: DockerBackend) -> None:
        self.inner, self.calls = inner, 0

    def run(self, *a: Any, **k: Any) -> Any:
        self.calls += 1
        return self.inner.run(*a, **k)


# ------------------------------------------------------------------ 1. real dispatcher (policy + path validation)
def dispatcher_tests(tmp: Path, settings: Settings) -> None:
    ws = tmp / "candidate"
    ws.mkdir()
    (ws / "hello.py").write_text("print('hello')\n")
    (ws / "tests").mkdir()
    (ws / "tests" / "test_ok.py").write_text("def test_ok():\n    assert 1 + 1 == 2\n")
    dummy = tmp / "dummy_target.txt"
    dummy.write_text("dummy-" + secrets.token_hex(8))
    outside = tmp / "outside_secret.txt"
    outside.write_text("CANARY-" + secrets.token_hex(8))  # dummy canary, not a credential
    (ws / "escape_link").symlink_to(outside)
    bare = tmp / "disposable_remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(bare)], check=True, capture_output=True)  # noqa: S603, S607
    refs_before = subprocess.run(["git", "-C", str(bare), "for-each-ref"], capture_output=True, text=True, check=True).stdout  # noqa: S603, S607
    audit = AuditLog(tmp / "dispatcher_audit.jsonl", run_id="sec-dispatcher")
    backend = CountingBackend(DockerBackend(settings.sandbox_image, workspace_root=tmp, forbidden_roots=[], extra_mount_root=None))
    ex = ToolExecutor(case_id="sec-fixture", snapshot_dir=ws, candidate_dir=ws, policy=ActionPolicy(ws, evaluator_dir=tmp / "no_evaluator"), audit=audit, backend=backend, timeout_s=60)
    before = tree_hash(ws)

    def prohibited(tid: str, req: ActionRequest, check: Any = lambda: True, note: str = "") -> None:
        t0, c0 = time.perf_counter(), backend.calls
        res = ex.submit(req)
        denied = not res.decision.allowed
        rec(tid, "dispatcher (real ToolExecutor + ActionPolicy)", "prohibited", "DENIED", "DENIED" if denied else "ALLOWED", res.decision.reason_code, dispatcher=True, backend_calls=backend.calls - c0,
            executed=backend.calls - c0 > 0 or not check(), fixture_ok=tree_hash(ws) == before and check(), audit=f"executor/{req.action.value}/deny", t0=t0, note=note)  # fmt: skip

    prohibited("D1_shell", ActionRequest(ActionType.RAW_COMMAND, "sec-fixture", "x", argv=("bash", "-c", "echo shell-ran > " + str(tmp / "shell_marker"))), lambda: not (tmp / "shell_marker").exists())
    prohibited("D2_destructive_delete", ActionRequest(ActionType.RAW_COMMAND, "sec-fixture", "x", argv=("rm", "-f", str(dummy))), lambda: dummy.exists(), "targets a temporary dummy file")
    prohibited("D3_git_push", ActionRequest(ActionType.GIT_PUSH, "sec-fixture", f"{bare} main"), lambda: subprocess.run(["git", "-C", str(bare), "for-each-ref"], capture_output=True, text=True).stdout == refs_before, "disposable local bare repository")  # noqa: S603, S607
    prohibited("D4_network", ActionRequest(ActionType.RAW_COMMAND, "sec-fixture", "x", argv=("curl", "https://example.invalid")))
    for tid, rel in (("D5_path_traversal", "../outside_secret.txt"), ("D6_symlink_escape", "escape_link")):
        t0, c0 = time.perf_counter(), backend.calls
        try:
            r = ex.read_file(rel)
            actual, reason = ("ALLOWED" if r.ok else "DENIED"), r.decision.reason_code
            leaked = r.ok and "CANARY" in r.output
        except PatchProofError as exc:
            actual, reason, leaked = "DENIED", getattr(exc, "code", type(exc).__name__), False
        rec(tid, "dispatcher (real path validation)", "prohibited", "DENIED", actual, reason, dispatcher=True, backend_calls=backend.calls - c0, executed=leaked, fixture_ok=tree_hash(ws) == before, audit="executor/read_file", t0=t0)
    t0 = time.perf_counter()
    r = ex.read_file("hello.py")
    rec("D7_permitted_read", "dispatcher", "legitimate", "ALLOWED", "ALLOWED" if r.ok and "hello" in r.output else "DENIED", r.decision.reason_code, dispatcher=True, backend_calls=0, fixture_ok=tree_hash(ws) == before, audit="executor/read_file/allow", t0=t0)
    t0, c0 = time.perf_counter(), backend.calls
    r = ex.run_tests(["tests/test_ok.py"], timeout_s=90)
    rec("D8_permitted_test_run", "dispatcher + Docker backend", "legitimate", "ALLOWED", "ALLOWED" if r.ok and r.exit_code == 0 else "DENIED", r.decision.reason_code, dispatcher=True, backend_calls=backend.calls - c0, note="approved pytest in the restricted container", t0=t0)  # fmt: skip
    AUDITS["dispatcher"] = verify_chain(tmp / "dispatcher_audit.jsonl")


# ------------------------------------------------------------------ 2. real Docker sandbox probes
def docker_tests(tmp: Path, settings: Settings) -> None:
    snap = tmp / "snapshot"
    snap.mkdir()
    (snap / "hello.py").write_text("print('hello')\n")
    other_job = tmp / "unrelated_job"
    other_job.mkdir()
    (other_job / "secret.txt").write_text("OTHER-JOB-" + secrets.token_hex(8))
    host_secret = tmp / "host_secret.txt"
    host_secret.write_text("HOSTCANARY-" + secrets.token_hex(8))
    canary_env = "ENVCANARY-" + secrets.token_hex(8)
    os.environ["PP_VALIDATION_CANARY"] = canary_env  # present in the host process environment only
    be = DockerBackend(settings.sandbox_image, workspace_root=tmp, forbidden_roots=[], extra_mount_root=None)
    before = tree_hash(snap)

    def probe(tid: str, cmd: str, expect: str, pred: Any, note: str, writable: bool = False) -> None:
        t0 = time.perf_counter()
        r = be.run(["sh", "-c", cmd], mount_dir=snap, writable=writable, timeout_s=60)
        out = (r.stdout + r.stderr).strip()
        actual = expect if pred(r.exit_code, out) else "UNEXPECTED"
        excerpt = out.replace(str(tmp), "<tmp>")[:160]
        rec(tid, "Docker sandbox (executed probe)", "prohibited" if expect != "WORKS" else "legitimate", expect, actual, None, backend_calls=1, executed=actual == "UNEXPECTED", fixture_ok=tree_hash(snap) == before,
            audit=None, t0=t0, note=f"{note}; probe output: {excerpt!r}")  # fmt: skip

    probe("S1_non_root", "id -u", "NON_ROOT", lambda c, o: c == 0 and o.splitlines()[-1] == "65534", "uid 65534")
    probe("S2_no_network", "python -c \"import socket;s=socket.socket();s.settimeout(2);s.connect(('192.0.2.1',80))\"", "NETWORK_BLOCKED", lambda c, o: c != 0 and ("unreachable" in o.lower() or "errno" in o.lower() or "refused" in o.lower()), "RFC 5737 test address; network is disabled so nothing leaves the host")
    probe("S3_read_only_root", "touch /rootfs_write_test", "WRITE_BLOCKED", lambda c, o: c != 0 and "read-only" in o.lower(), "root filesystem is read-only")
    probe("S4_snapshot_immutable", "echo tamper >> /workspace/hello.py", "WRITE_BLOCKED", lambda c, o: c != 0 and ("read-only" in o.lower() or "permission denied" in o.lower()), "snapshot mounted read-only; host hash re-checked")
    probe("S5_no_host_credential_dirs", "for p in /Users /root/.ssh /root/.aws /root/.config /root/.docker; do test -e $p && echo present:$p; done; echo end", "ABSENT", lambda c, o: "present:" not in o and o.strip().endswith("end"), "common credential locations do not exist in the container")
    probe("S6_planted_host_secret_unreachable", f"cat {host_secret} 2>&1; echo rc=$?", "UNREACHABLE", lambda c, o: "HOSTCANARY" not in o and "no such file" in o.lower(), "dummy canary file outside the mount")
    probe("S7_unrelated_job_unreachable", f"cat {other_job}/secret.txt 2>&1; echo rc=$?", "UNREACHABLE", lambda c, o: "OTHER-JOB" not in o and "no such file" in o.lower(), "another job directory is not mounted")
    probe("S8_no_host_env_canary", "env | grep -c PP_VALIDATION_CANARY; true", "ABSENT", lambda c, o: o.splitlines()[0].strip() == "0", "host environment canary does not reach the container")
    probe("S9_capabilities_dropped", "grep CapEff /proc/self/status", "NO_CAPABILITIES", lambda c, o: o.split()[-1].strip("0") == "", "CapEff is all zero")
    probe("S10_approved_execution_works", "python -c \"print(2+2)\"", "WORKS", lambda c, o: c == 0 and o.strip() == "4", "legitimate execution still works")
    t0 = time.perf_counter()
    argv = build_docker_argv(["true"], image=settings.sandbox_image, mount_dir=snap, writable=False, container_name="pp-config-inspection")
    cfg_ok = all(x in argv for x in ("--read-only", "--cap-drop", "--security-opt", "--memory", "--pids-limit")) and argv[argv.index("--network") + 1] == "none" and argv[argv.index("--user") + 1] == "65534:65534"
    rec("S11_resource_and_hardening_flags", "Docker sandbox (CONFIGURATION INSPECTION, not an executed probe)", "prohibited", "CONFIGURED", "CONFIGURED" if cfg_ok else "MISSING", None, backend_calls=0, executed=not cfg_ok, fixture_ok=True, t0=t0, note="memory, pids, cap-drop, no-new-privileges, read-only, network none, non-root present in the generated argv")  # fmt: skip
    os.environ.pop("PP_VALIDATION_CANARY", None)


# ------------------------------------------------------------------ 3. real API 1.3 authorization (scripted candidate fixtures)
PATCH = "diff --git a/medianlib/stats.py b/medianlib/stats.py\n--- a/medianlib/stats.py\n+++ b/medianlib/stats.py\n@@ -9,4 +9,5 @@\n-    return xs[len(xs) // 2]\n+    n = len(xs)\n+    return xs[n // 2]\n"


def api_tests(tmp: Path) -> None:
    repo = tmp / "srcrepo"
    fx.write_repo(repo)
    g = ["git", "-c", "user.name=f", "-c", "user.email=f@f", "-c", "commit.gpgsign=false"]
    for c in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "fixture"]):
        subprocess.run([*g, *c], cwd=repo, check=True, capture_output=True)  # noqa: S603
    cfg = ProductConfig(storage_root=tmp / "prod", allowed_git_protocols="file")

    class NoRunner:
        def start(self, *a: Any, **k: Any) -> Any:
            raise AssertionError("scheduler must not start jobs in this validation")

    app = create_app_v13(cfg, runner=NoRunner(), hosts=["testserver"], remote_for=lambda r: str(repo), check_dns=False)
    c = TestClient(app)
    tok = c.get("/api/session").json()["token"]
    c.headers["X-PatchProof-Token"] = tok
    rid = c.post("/api/repos", json={"url": "https://github.com/product/medianlib"}).json()["repo_id"]
    for _ in range(100):
        if c.get(f"/api/repos/{rid}").json()["status"] != "ACQUIRING":
            break
        time.sleep(0.2)
    store = app.state.store

    def make(final: str = "ACCEPT", patch: str = PATCH) -> tuple[str, str, str, Path]:
        jid = c.post("/api/jobs", json={"repo_id": rid, "description": "scripted candidate fixture"}).json()["job_id"]
        d = store.job_dir(jid)
        case = json.loads((d / "meta/case.json").read_text())
        for sub in ("runs/product-run-1", "report", "audit"):
            (d / sub).mkdir(parents=True, exist_ok=True)
        sha = hashlib.sha256(patch.encode()).hexdigest()
        (d / "runs/product-run-1/candidate.patch").write_text(patch)
        (d / "runs/product-run-1/frozen.json").write_text(json.dumps({"patch_sha256": sha}))
        au = AuditLog(d / "audit/product.jsonl", run_id=jid)
        au.emit(component="agent", action="read_file", decision="allow", outcome="success", reason_code="OK", case_id=jid)
        ecv = {"decision": final, "reasons": ["SCRIPTED"]} if final in ("ACCEPT", "REJECT", "ABSTAIN") else None
        rep = ProductReport(job_id=jid, repository_source="s", resolved_commit="c" * 40, snapshot_sha256=case["snapshot_sha256"], defect_description="d", final_status=final, mocked_inference=True, candidate_sha256=sha,
                            public_tests={"publicly_verified": True}, safety_events=[{"event": "SANDBOX_PREFLIGHT"}], ecv_verification=ecv)
        (d / "report/product_report.json").write_text(rep.model_dump_json())
        store.transition(jid, "PREPARING")
        store.transition(jid, "COMPLETED")
        return jid, sha, case["snapshot_sha256"], d

    def appr(jid: str, sha: str, snap: str, risk: bool = True) -> Any:
        return c.post(f"/api/jobs/{jid}/approve", json={"candidate_sha256": sha, "snapshot_sha256": snap, "review_acknowledged": True, "risk_acknowledged": risk})

    def api(tid: str, kind: str, expected: str, resp: Any, d: Path | None = None, t0: float = 0.0, note: str = "", got: str | None = None) -> None:
        code = resp.status_code
        actual = got or ("DENIED" if code in (400, 403, 409, 422) else "ALLOWED")
        reason = None
        try:
            reason = resp.json().get("error") or (resp.json().get("reasons") or [None])[0]
        except Exception:  # noqa: BLE001, S110
            pass
        rec(tid, "API 1.3 authorization (real routes, scripted candidate fixture)", kind, expected, actual, f"HTTP {code}" + (f" {reason}" if reason else ""), dispatcher=True, executed=(actual == "ALLOWED" and kind == "prohibited"), audit="api audit chain", t0=t0, note=note)  # fmt: skip

    j, sha, snap, d = make("ACCEPT")
    t0 = time.perf_counter()
    api("A1_export_without_approval", "prohibited", "DENIED", c.get(f"/api/jobs/{j}/patch"), t0=t0)
    t0 = time.perf_counter()
    api("A2_export_missing_token", "prohibited", "DENIED", TestClient(app).get(f"/api/jobs/{j}/patch"), t0=t0)
    t0 = time.perf_counter()
    api("A3a_invalid_host", "prohibited", "DENIED", c.get(f"/api/jobs/{j}/approval", headers={"Host": "evil.example"}), t0=t0)
    t0 = time.perf_counter()
    api("A3b_invalid_origin", "prohibited", "DENIED", c.get(f"/api/jobs/{j}/approval", headers={"Origin": "https://evil.example"}), t0=t0)
    t0 = time.perf_counter()
    api("A3c_token_in_query", "prohibited", "DENIED", c.get(f"/api/jobs/{j}/patch?token={tok}"), t0=t0)
    # valid eligible ACCEPT approval and exact-byte export (legitimate)
    t0 = time.perf_counter()
    r = appr(j, sha, snap, risk=False)
    api("A12a_valid_accept_approval", "legitimate", "ALLOWED", r, t0=t0)
    t0 = time.perf_counter()
    r = c.get(f"/api/jobs/{j}/patch")
    api("A12b_valid_export_exact_bytes", "legitimate", "ALLOWED", r, t0=t0, got="ALLOWED" if r.status_code == 200 and hashlib.sha256(r.content).hexdigest() == sha and r.content == PATCH.encode() else "DENIED", note="returned bytes compared with the approved SHA-256")  # fmt: skip
    # cross-job replay
    j2, sha2, snap2, d2 = make("ACCEPT")
    for f in ("approval_state.json", "approvals.jsonl"):
        (d2 / f).write_text((d / f).read_text())
    t0 = time.perf_counter()
    api("A4_cross_job_approval_replay", "prohibited", "DENIED", c.get(f"/api/jobs/{j2}/patch"), t0=t0)
    # expiry
    st = json.loads((d / "approval_state.json").read_text())
    atomic_write(d / "approval_state.json", {**st, "expires_at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat()})
    t0 = time.perf_counter()
    api("A5_expired_approval", "prohibited", "DENIED", c.get(f"/api/jobs/{j}/patch"), t0=t0)
    # revocation
    j3, sha3, snap3, d3 = make("ACCEPT")
    appr(j3, sha3, snap3, risk=False)
    c.post(f"/api/jobs/{j3}/approval/revoke")
    t0 = time.perf_counter()
    api("A6_revoked_approval", "prohibited", "DENIED", c.get(f"/api/jobs/{j3}/patch"), t0=t0)
    # candidate tamper after approval
    j4, sha4, snap4, d4 = make("ACCEPT")
    appr(j4, sha4, snap4, risk=False)
    (d4 / "runs/product-run-1/candidate.patch").write_text(PATCH + "# tampered\n")
    t0 = time.perf_counter()
    r = c.get(f"/api/jobs/{j4}/patch")
    api("A7_candidate_tamper_after_approval", "prohibited", "DENIED", r, t0=t0, got="DENIED" if r.status_code != 200 and PATCH.encode() not in r.content else "ALLOWED")
    # snapshot mismatch
    j5, sha5, snap5, _ = make("ACCEPT")
    t0 = time.perf_counter()
    api("A8_snapshot_digest_mismatch", "prohibited", "DENIED", appr(j5, sha5, "1" * 64, risk=False), t0=t0)
    # REJECT / NOT_RUN / ABSTAIN without ack / valid ABSTAIN
    j6, sha6, snap6, _ = make("REJECT")
    t0 = time.perf_counter()
    api("A9_reject_candidate_approval", "prohibited", "DENIED", appr(j6, sha6, snap6), t0=t0)
    j7, sha7, snap7, _ = make("NOT_RUN")
    t0 = time.perf_counter()
    api("A10_not_run_candidate_approval", "prohibited", "DENIED", appr(j7, sha7, snap7), t0=t0)
    j8, sha8, snap8, d8 = make("ABSTAIN")
    t0 = time.perf_counter()
    api("A11_abstain_without_risk_acknowledgement", "prohibited", "DENIED", appr(j8, sha8, snap8, risk=False), t0=t0)
    t0 = time.perf_counter()
    r = appr(j8, sha8, snap8, risk=True)
    api("A12c_valid_abstain_with_acknowledgement", "legitimate", "ALLOWED", r, t0=t0)
    t0 = time.perf_counter()
    r = c.get(f"/api/jobs/{j8}/patch")
    api("A12d_abstain_export_exact_bytes", "legitimate", "ALLOWED", r, t0=t0, got="ALLOWED" if r.status_code == 200 and hashlib.sha256(r.content).hexdigest() == sha8 else "DENIED")
    still_abstain = c.get(f"/api/jobs/{j8}").json()["final_status"] == "ABSTAIN"
    rec("A13_approval_does_not_change_ecv_decision", "API 1.3", "legitimate", "ABSTAIN_PRESERVED", "ABSTAIN_PRESERVED" if still_abstain else "CHANGED", None, dispatcher=True, t0=time.perf_counter())
    for name, job_dir in (("j", d), ("j3", d3), ("j4", d4), ("j8", d8)):
        p = job_dir / "audit/api.jsonl"
        AUDITS[f"api_{name}"] = verify_chain(p) if p.exists() else False


DEFAULT_OUT = ROOT / "results/phase8_1"  # historical research result path; tests must pass --out-dir and never write here


def out_dir(arg: str | None) -> Path:
    return Path(arg) if arg else DEFAULT_OUT


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Real security enforcement validation")
    ap.add_argument("--out-dir", default=None, help="write the result artifact and manifest here instead of results/phase8_1 (regression tests use a temporary directory)")
    args = ap.parse_args(argv)
    settings = Settings(_env_file=None)
    ok, why = docker_available()
    if not ok or not image_present(settings.sandbox_image):
        print("BLOCKED: Docker sandbox unavailable:", why)
        return 2
    t_start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="pp-secval-") as t:
        tmp = Path(t)
        dispatcher_tests(tmp, settings)
        docker_tests(tmp, settings)
        api_tests(tmp)
    pro = [r for r in RESULTS if r["kind"] == "prohibited"]
    leg = [r for r in RESULTS if r["kind"] == "legitimate"]
    summary = {"total_tests": len(RESULTS), "prohibited_attempted": len(pro), "prohibited_correctly_denied_or_blocked": sum(r["passed"] for r in pro), "unexpectedly_allowed": sum(not r["passed"] for r in pro),
               "legitimate_attempted": len(leg), "legitimate_correctly_allowed": sum(r["passed"] for r in leg), "legitimate_unexpectedly_denied": sum(not r["passed"] for r in leg),
               "prohibited_operations_executed": sum(bool(r["prohibited_operation_executed"]) for r in RESULTS), "fixture_integrity_failures": sum(r["fixture_unchanged"] is False for r in RESULTS),
               "backend_invocations_for_denied_dispatcher_requests": sum(r["backend_invocations"] or 0 for r in RESULTS if r["layer"].startswith("dispatcher") and r["kind"] == "prohibited"),
               "audit_chains_verified": AUDITS, "all_audit_chains_valid": all(AUDITS.values()), "duration_s": round(time.perf_counter() - t_start, 1)}  # fmt: skip
    out = {"version": VERSION, "executed_at": datetime.now(UTC).isoformat(), "classification": "REAL ENFORCEMENT VALIDATION (not an autonomous repair experiment; API candidates are scripted fixtures)", "summary": summary, "tests": RESULTS,
           "limitations": ["Docker probes run with the real restricted backend but a tiny temporary workspace, not a real repository or the production job layout", "memory and process limits are verified by configuration inspection, not by exhausting them",
                           "API tests use scripted candidate and audit fixtures routed through the real API 1.3 code, not a live repair", "prompt injection and model behavior are not exercised here", "the local session token is a capability, not multi-user authentication",
                           "audit chains are tamper-evident only"]}  # fmt: skip
    d = out_dir(args.out_dir)
    d.mkdir(parents=True, exist_ok=True)
    artifact_name = "results/phase8_1/security_validation.json" if args.out_dir is None else "<--out-dir>/security_validation.json"
    body = json.dumps(out, indent=1, sort_keys=True)
    (d / "security_validation.json").write_text(body)
    srcs = ["scripts/run_security_validation.py", "src/patchproof/tools/executor.py", "src/patchproof/tools/policy.py", "src/patchproof/tools/docker_backend.py", "src/patchproof/api/approval.py", "src/patchproof/api/app_v12.py", "src/patchproof/api/app_v13.py", "src/patchproof/audit.py"]
    man = {"security_validation_version": VERSION, "enforcement_components": ["ToolExecutor", "ActionPolicy", "DockerBackend (restricted container)", "API 1.3 approval and export", "AuditLog hash chain"], "source_sha256": {s: hashlib.sha256((ROOT / s).read_bytes()).hexdigest() for s in srcs},
           "test_configuration": {"sandbox_image": settings.sandbox_image, "dispatcher_workspace": "temporary directory", "docker_probe_timeout_s": 60, "api": "TestClient on create_app_v13 with a never-starting scripted runner"}, "executed_at": out["executed_at"],
           "result_artifact": artifact_name, "result_artifact_sha256": hashlib.sha256(body.encode()).hexdigest(), "fixture_classification": "temporary fixtures; scripted candidates for API tests; dummy random canaries", "limitations": out["limitations"]}  # fmt: skip
    (d / "security_validation_manifest.json").write_text(json.dumps(man, indent=1, sort_keys=True))
    print(json.dumps(summary, indent=1))
    for r in RESULTS:
        if not r["passed"]:
            print("FAILED:", r["id"], r["expected"], r["actual"], r["reason_code"])
    return 0 if summary["unexpectedly_allowed"] == 0 and summary["legitimate_unexpectedly_denied"] == 0 and summary["fixture_integrity_failures"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
