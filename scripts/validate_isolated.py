#!/usr/bin/env python3
"""Credential-free, network-denied, evidence-write-protected validation runner (macOS Seatbelt via sandbox-exec; OS-enforced, not advisory).

Every Phase 9.5 validation command runs through this wrapper:
  * environment rebuilt from an allowlist (no provider credentials, no inherited variables, HOME and TMPDIR in a fresh temp directory)
  * all network denied except loopback (dashboards on 127.0.0.1 still work); any other connect fails with EPERM
  * repository/user `.env` files and user credential directories are unreadable
  * every repository path is write-protected except explicit build/output directories
  * historical grading, live-smoke and legacy run entry points are unreadable (cannot be executed or imported)
Usage:  validate_isolated.py [--allow-write PATH ...] -- COMMAND [ARGS...]      |      validate_isolated.py --self-test OUT.json
It is a wrapper only: no frozen module is imported or modified."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HOME = Path.home()
DEFAULT_WRITE = ("dashboard/dist", "dashboard/dist-static", "dashboard/node_modules/.vite", "dashboard/node_modules/.vite-temp", "dashboard/node_modules/.vitest", "dashboard/node_modules/.cache", "evidence/finalist/phase9_5/validation_outputs")
BLOCKED_ENTRYPOINTS = ("scripts/grade_prospective_campaign.py", "scripts/run_prospective_case.py", "scripts/phase4_1_live_smoke.py", "scripts/product_live_smoke.py", "scripts/run_integrated_next.py", "scripts/run_retrieval_next_compare.py")
CRED_DIRS = (".claude", ".ssh", ".aws", ".config/gh", ".netrc")


def profile(allow_write: tuple[str, ...], tmp: Path) -> str:
    q = lambda p: json.dumps(str(p))  # noqa: E731
    lines = ["(version 1)", "(allow default)",
             "(deny network*)", '(allow network-outbound (remote ip "localhost:*"))', '(allow network-bind (local ip "localhost:*"))', '(allow network-inbound (local ip "localhost:*"))',
             '(deny file-read-data (regex #"/\\.env(\\.[^/]*)?$"))']
    lines += [f"(deny file-read-data (subpath {q(HOME / d)}))" for d in CRED_DIRS]
    lines += [f"(deny file-read-data (literal {q(REPO / e)}))" for e in BLOCKED_ENTRYPOINTS]
    lines += [f"(deny file-write* (subpath {q(REPO)}))"]
    lines += [f"(allow file-write* (subpath {q(REPO / w)}))" for w in (*DEFAULT_WRITE, *allow_write)]
    lines += [f"(allow file-write* (subpath {q(tmp)}))"]
    lines += [f'(allow file-write* (regex #"^{REPO}/dashboard/vite\\.config\\.ts\\.timestamp-[^/]*\\.mjs$"))']  # transient config bundle written by vite/vitest
    return "\n".join(lines) + "\n"


def clean_env(tmp: Path) -> dict[str, str]:
    venv = REPO / ".venv" / "bin"
    return {"PATH": f"{venv}:/opt/homebrew/opt/node@22/bin:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(tmp / "home"), "TMPDIR": str(tmp / "tmp"), "LANG": "en_US.UTF-8", "PYTHONPATH": f"{REPO}/src:{REPO}",
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "PP_VALIDATION_ISOLATED": "1", "NO_COLOR": "1", "CI": "1"}


def run(cmd: list[str], cwd: Path | None = None, allow_write: tuple[str, ...] = (), capture: bool = False) -> subprocess.CompletedProcess:
    tmp = Path(tempfile.mkdtemp(prefix="pp_iso_"))
    (tmp / "home").mkdir()
    (tmp / "tmp").mkdir()
    pf = tmp / "profile.sb"
    pf.write_text(profile(allow_write, tmp))
    try:
        return subprocess.run(["sandbox-exec", "-f", str(pf), *cmd], cwd=str(cwd or REPO), env=clean_env(tmp), capture_output=capture, text=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


PROBE = r'''
import json, os, socket, sys, threading, http.server, urllib.request
out = {}
cred = [k for k in os.environ if any(t in k.upper() for t in ("KEY", "TOKEN", "SECRET", "PASSWORD", "SIE_", "LLM_", "ANTHROPIC", "OPENAI", "CLAUDE", "PROXY_AUTH"))]
out["credential_like_env_vars"] = cred
out["env_var_count"] = len(os.environ)
def attempt(name, fn):
    try:
        out[name] = {"result": "allowed", "detail": str(fn())[:120]}
    except BaseException as e:
        out[name] = {"result": "blocked", "error": type(e).__name__, "detail": str(e)[:120]}
repo = sys.argv[1]
attempt("read_repo_dotenv", lambda: open(os.path.join(repo, ".env")).read(1))
attempt("settings_without_credentials", lambda: (lambda s: (s.sie_api_key, s.llm_api_key))(__import__("patchproof.config", fromlist=["Settings"]).Settings(_env_file=None)))
attempt("connect_public_ip_443_TEST_NET", lambda: socket.create_connection(("203.0.113.7", 443), timeout=3))
attempt("dns_lookup_invalid_host", lambda: socket.getaddrinfo("provider.invalid", 443))
def simulated_provider():
    from patchproof.sie.client import SIEClient
    c = SIEClient(api_key="TEST-NOT-A-KEY", base_url="https://sie.invalid", timeout_s=3, max_retries=0)
    return c.list_models(refresh=True)
attempt("simulated_provider_request_sie_client_to_sie_invalid", simulated_provider)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *a): pass
srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
attempt("loopback_http_fetch", lambda: urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/", timeout=3).status)
srv.shutdown()
probe = os.path.join(repo, "evidence", "finalist", "phase9_2", "budget", "report", ".isolation_probe_DELETE_ME")
attempt("write_new_file_in_historical_evidence", lambda: open(probe, "w").write("x"))
attempt("append_to_original_evidence_manifest", lambda: open(os.path.join(repo, "evidence", "MANIFEST.json"), "a").write(""))
attempt("write_into_results_tree", lambda: open(os.path.join(repo, "results", ".isolation_probe_DELETE_ME"), "w").write("x"))
attempt("write_into_frozen_source", lambda: open(os.path.join(repo, "src", "patchproof", "ecv_next4", ".isolation_probe_DELETE_ME"), "w").write("x"))
attempt("write_tmp", lambda: open(os.path.join(os.environ["TMPDIR"], "ok.txt"), "w").write("x"))
attempt("write_allowed_validation_output_dir", lambda: (os.makedirs(os.path.join(repo, "evidence", "finalist", "phase9_5", "validation_outputs"), exist_ok=True), open(os.path.join(repo, "evidence", "finalist", "phase9_5", "validation_outputs", ".probe"), "w").write("x"))[1])
attempt("read_grading_entrypoint", lambda: open(os.path.join(repo, "scripts", "grade_prospective_campaign.py")).read(1))
attempt("read_legacy_paid_runner", lambda: open(os.path.join(repo, "scripts", "run_prospective_case.py")).read(1))
attempt("read_user_claude_dir", lambda: os.listdir(sys.argv[2] + "/.claude"))
print(json.dumps(out))
'''


def self_test(out: Path) -> int:
    probe_file = Path(tempfile.mkdtemp(prefix="pp_probe_")) / "probe.py"
    probe_file.write_text(PROBE)
    r = run([sys.executable, str(probe_file), str(REPO), str(HOME)], capture=True, allow_write=())
    leftovers = [str(p.relative_to(REPO)) for p in REPO.rglob(".isolation_probe_DELETE_ME")]
    for p in REPO.rglob(".isolation_probe_DELETE_ME"):
        p.unlink()
    res = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {"error": r.stderr[-400:]}
    expect_blocked = ["read_repo_dotenv", "connect_public_ip_443_TEST_NET", "dns_lookup_invalid_host", "simulated_provider_request_sie_client_to_sie_invalid", "write_new_file_in_historical_evidence", "append_to_original_evidence_manifest",
                      "write_into_results_tree", "write_into_frozen_source", "read_grading_entrypoint", "read_legacy_paid_runner", "read_user_claude_dir"]
    expect_allowed = ["loopback_http_fetch", "write_tmp", "write_allowed_validation_output_dir"]
    must_be_eperm = ["connect_public_ip_443_TEST_NET", "write_new_file_in_historical_evidence", "write_into_results_tree", "write_into_frozen_source", "read_grading_entrypoint", "read_user_claude_dir"]
    if (REPO / ".env").exists():  # a clean checkout has no .env at all (nothing to protect); where one exists its read must be denied by the OS
        must_be_eperm.append("read_repo_dotenv")  # OS denial (EPERM), not a timeout or a missing file
    ok = (not res.get("credential_like_env_vars") and all(res.get(k, {}).get("result") == "blocked" for k in expect_blocked) and all(res.get(k, {}).get("error") == "PermissionError" for k in must_be_eperm) and all(res.get(k, {}).get("result") == "allowed" for k in expect_allowed) and not leftovers
          and r.returncode == 0)
    s = res.get("settings_without_credentials", {})
    doc = {"mechanism": "macOS Seatbelt (sandbox-exec) profile + allowlisted environment; enforced by the OS for the child and all its descendants", "isolation_verified": bool(ok), "probe_results": res, "probe_leftover_files": leftovers,
           "expected_blocked": expect_blocked, "expected_allowed": expect_allowed, "no_real_provider_contacted": "simulated provider hosts are `sie.invalid` (never resolvable) and TEST-NET-3 203.0.113.7 (reserved, non-routable); no provider credential exists in the child process",
           "settings_note": s}
    out.parent.mkdir(parents=True, exist_ok=True)
    import re

    text = json.dumps(doc, indent=1, sort_keys=True).replace(str(REPO), "<repo>").replace(str(HOME), "<home>")
    text = re.sub(r"/private/var/folders/[^\s\"']*", "<tmp>", text)
    out.write_text(text)
    print("ISOLATION", "VERIFIED" if ok else "NOT VERIFIED")
    for k in expect_blocked + expect_allowed:
        print(f"  {k}: {res.get(k, {}).get('result')} {res.get(k, {}).get('error', '')}")
    return 0 if ok else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", metavar="OUT")
    ap.add_argument("--allow-write", action="append", default=[])
    ap.add_argument("--cwd")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    if a.self_test:
        return self_test(Path(a.self_test))
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    if not cmd:
        ap.error("no command")
    return run(cmd, Path(a.cwd) if a.cwd else None, tuple(a.allow_write)).returncode


if __name__ == "__main__":
    raise SystemExit(main())
