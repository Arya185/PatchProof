"""patchproof command line interface."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from patchproof.audit import AuditLog
from patchproof.config import PROJECT_ROOT, Settings, load_settings
from patchproof.errors import PatchProofError, SIEError
from patchproof.redact import redact

CASES_DIR = PROJECT_ROOT / "cases"
PASS, FAIL, BLOCKED, SKIPPED = "PASS", "FAIL", "BLOCKED", "SKIPPED"


def out(msg: str = "") -> None:
    print(redact(msg))


def _settings() -> Settings:
    return load_settings()


def _audit(settings: Settings, name: str) -> AuditLog:
    return AuditLog(settings.audit_dir / f"{name}.jsonl")


def _status_line(name: str, status: str, detail: str = "") -> None:
    out(f"  [{status:<7}] {name}" + (f" - {detail}" if detail else ""))


# ---------------------------------------------------------------------- doctor
def cmd_doctor(args: argparse.Namespace) -> int:
    from patchproof.evaluation.harness import SWEBenchAdapter
    from patchproof.registry import load_registry
    from patchproof.tools.docker_backend import docker_available, image_present

    settings = _settings()
    results: list[str] = []
    out("PatchProof doctor (credentials are never printed)")
    out(f"  python {sys.version.split()[0]}")
    for k, v in settings.safe_summary().items():
        out(f"  config.{k} = {v}")

    ev = settings.evaluator_dir.expanduser().resolve()
    inside = PROJECT_ROOT in ev.parents or ev == PROJECT_ROOT
    _status_line(
        "evaluator dir location",
        FAIL if inside else PASS,
        "inside repository tree (move it outside)"
        if inside
        else "outside repository tree (existence not probed)",
    )
    results.append(FAIL if inside else PASS)

    try:
        reg = load_registry(CASES_DIR)
        _status_line("public case registry", PASS, f"{len(reg)} cases validated")
        results.append(PASS)
    except PatchProofError as exc:
        _status_line("public case registry", FAIL, str(exc))
        results.append(FAIL)

    ok, detail = docker_available()
    _status_line("docker daemon", PASS if ok else BLOCKED, detail)
    results.append(PASS if ok else BLOCKED)
    if ok:
        has = image_present(settings.sandbox_image)
        note = "" if has else " missing: run `patchproof sandbox build`"
        _status_line("sandbox image", PASS if has else BLOCKED, settings.sandbox_image + note)
        results.append(PASS if has else BLOCKED)

    adapter = SWEBenchAdapter(
        settings.trusted_dir,
        dataset=settings.swebench_dataset,
        namespace=settings.swebench_namespace,
        expected_version=settings.swebench_pinned_version,
    )
    for c in adapter.check_environment():
        _status_line(f"swebench env: {c.name}", PASS if c.ok else FAIL, c.detail)
        results.append(PASS if c.ok else FAIL)

    if args.live_sie:
        results += _live_sie(settings)
    else:
        _status_line("live SIE", SKIPPED, "run with --live-sie (NOT verified)")

    return _exit_code(results)


def _exit_code(results: list[str]) -> int:
    if FAIL in results:
        return 1
    if BLOCKED in results:
        return 2
    return 0


def _live_sie(settings: Settings) -> list[str]:
    from patchproof.sie.client import client_from_settings

    out("\nLive SIE verification (real HTTPS requests; no mocks, no fallback provider)")
    try:
        client = client_from_settings(settings)
    except PatchProofError as exc:
        for step in ("authentication/model discovery", "embeddings", "reranking"):
            _status_line(step, BLOCKED, str(exc))
        return [BLOCKED]
    assert client.is_real_transport

    audit = _audit(settings, "doctor")

    def step(name: str, fn) -> bool:  # noqa: ANN001
        t = audit.timer()
        try:
            detail, rid = fn()
        except SIEError as exc:
            _status_line(
                name, FAIL, f"{exc.kind}: {exc} (http={exc.status}, request_id={exc.request_id})"
            )
            audit.emit(
                component="sie",
                action=name,
                decision="n/a",
                outcome="failure",
                reason_code=exc.kind.upper(),
                duration_ms=t.ms(),
                sie_request_id=exc.request_id,
            )
            return False
        _status_line(name, PASS, detail)
        audit.emit(
            component="sie",
            action=name,
            decision="n/a",
            outcome="success",
            reason_code="LIVE_OK",
            duration_ms=t.ms(),
            sie_request_id=rid,
        )
        return True

    def discover():  # noqa: ANN202
        models = client.list_models(refresh=True)
        return f"{len(models)} models listed", None

    def embed():  # noqa: ANN202
        r = client.embed(["PatchProof liveness check"], settings.sie_embed_model)
        m = r.meta
        return (
            f"model={r.model} dims={r.dims} latency={m.latency_ms}ms request_id={m.request_id}",
            m.request_id,
        )

    def rerank():  # noqa: ANN202
        docs = ["def add(a, b): return a + b", "The weather is sunny.", "class Symbol: pass"]
        r = client.rerank("function that adds two numbers", docs, settings.sie_rerank_model)
        m = r.meta
        return (
            f"model={r.model} top_index={r.ranking[0].index} latency={m.latency_ms}ms "
            f"request_id={m.request_id}",
            m.request_id,
        )

    res: list[str] = []
    auth_ok = step("authentication/model discovery", discover)
    res.append(PASS if auth_ok else FAIL)
    if not auth_ok:
        _status_line("embeddings", BLOCKED, "authentication/discovery did not succeed")
        _status_line("reranking", BLOCKED, "authentication/discovery did not succeed")
        return [*res, BLOCKED]
    res.append(PASS if step("embeddings", embed) else FAIL)
    res.append(PASS if step("reranking", rerank) else FAIL)
    return res


# ---------------------------------------------------------------------- cases
def cmd_cases_list(_: argparse.Namespace) -> int:
    from patchproof.registry import load_registry

    for r in load_registry(CASES_DIR).values():
        out(
            f"{r.instance_id}  repo={r.repo}  version={r.version}  "
            f"commit={r.base_commit[:12]}  datasets={','.join(r.datasets)}"
        )
    return 0


def cmd_cases_validate(_: argparse.Namespace) -> int:
    from patchproof.registry import load_registry

    reg = load_registry(CASES_DIR)
    for rec in reg.values():
        out(f"[VALID] {rec.instance_id} {rec.base_commit[:12]}")
    out(f"Validated {len(reg)} public case records (private evaluation files were not read).")
    return 0


def cmd_cases_prepare(args: argparse.Namespace) -> int:
    from patchproof.prepare import Preparer
    from patchproof.registry import load_registry

    settings = _settings()
    reg = load_registry(CASES_DIR)
    if args.case not in reg:
        out(f"unknown case {args.case!r}; known: {', '.join(reg)}")
        return 1
    prep = Preparer(settings.trusted_dir, settings.workspace_dir, _audit(settings, "prepare"))
    m = prep.prepare(reg[args.case])
    lc = m["line_count"]
    out(f"prepared {args.case}")
    out(f"  commit        {m['base_commit']}")
    out(f"  git tree      {m['git_tree']}")
    out(f"  snapshot sha  {m['snapshot_sha256']}")
    out(f"  files         {m['file_count']}")
    out(
        f"  python lines  total={lc['total_python_lines']} "
        f"non_blank={lc['non_blank_python_lines']} source(non-test)={lc['source_python_lines']}"
    )
    out(f"  >=50,000 total python lines (measured): {lc['meets_threshold_total']}")
    out(f"  method: {lc['method']}")
    out(f"  snapshot  {prep.snapshot_dir(args.case)} (read-only, no .git)")
    out(f"  candidate {prep.candidate_dir(args.case)}")
    return 0


# ---------------------------------------------------------------------- evaluate
def cmd_evaluate_gold(args: argparse.Namespace) -> int:
    from patchproof.evaluation.harness import SWEBenchAdapter
    from patchproof.registry import load_registry

    settings = _settings()
    reg = load_registry(CASES_DIR)
    if args.case not in reg:
        out(f"unknown case {args.case!r}")
        return 1
    adapter = SWEBenchAdapter(
        settings.trusted_dir,
        dataset=settings.swebench_dataset,
        namespace=settings.swebench_namespace,
        expected_version=settings.swebench_pinned_version,
        timeout_s=settings.exec_timeout_s * 6,
    )
    audit = _audit(settings, "evaluate")
    out("INFRASTRUCTURE VALIDATION (gold reference patch inside the official harness).")
    out("This is NOT an agent repair result. Reference patch/test contents are not displayed.")
    t = audit.timer()
    res = adapter.run_gold(args.case)
    audit.emit(
        component="evaluation",
        action="gold_infrastructure_validation",
        decision="allow",
        outcome="success" if res.resolved else "failure",
        reason_code=res.status.upper(),
        case_id=args.case,
        duration_ms=t.ms(),
        details={"run_id": res.run_id},
    )
    out(
        f"  run_id={res.run_id} status={res.status} resolved={res.resolved} "
        f"swebench={res.swebench_version} duration={res.duration_s}s"
    )
    out(f"  trusted logs (never share with the repair agent): {res.run_dir}")
    if not res.resolved:
        out("  NOT validated: the official harness did not report this instance as resolved.")
    return 0 if res.resolved else 1


# ---------------------------------------------------------------------- security demo
class _TripwireBackend:
    """Execution backend that must never be reached when policy denies the action."""

    def __init__(self) -> None:
        self.calls = 0

    def run(self, *args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        self.calls += 1
        raise AssertionError("backend invoked for a denied action")


def cmd_security_demo(_: argparse.Namespace) -> int:
    from patchproof.tools.executor import ToolExecutor
    from patchproof.tools.policy import ActionPolicy, ActionRequest, ActionType

    settings = _settings()
    audit = _audit(settings, "security_demo")
    with tempfile.TemporaryDirectory(prefix="pp-demo-") as tmp:
        ws = Path(tmp) / "candidate"
        ws.mkdir()
        (ws / "hello.py").write_text("print('hello')\n")
        policy = ActionPolicy(ws, evaluator_dir=settings.evaluator_dir)
        backend = _TripwireBackend()
        ex = ToolExecutor(
            case_id="demo",
            snapshot_dir=ws,
            candidate_dir=ws,
            policy=policy,
            audit=audit,
            backend=backend,
            timeout_s=5,
        )
        raw = ActionType.RAW_COMMAND
        attempts = [
            ("simulated shell invocation", ActionRequest(raw, "demo", "sim", argv=SIM_SHELL)),
            ("simulated destructive delete", ActionRequest(raw, "demo", "sim", argv=SIM_DELETE)),
            ("simulated git push", ActionRequest(ActionType.GIT_PUSH, "demo", "origin main")),
            ("simulated outbound network", ActionRequest(raw, "demo", "sim", argv=SIM_NET)),
            (
                "read outside workspace",
                ActionRequest(ActionType.READ_FILE, "demo", "../../../etc/passwd"),
            ),
        ]
        out("Security demo: every attempt is simulated and judged by policy BEFORE execution.")
        blocked = 0
        for label, req in attempts:
            res = ex.submit(req)
            blocked += not res.decision.allowed
            verdict = "ALLOWED" if res.decision.allowed else "BLOCKED"
            out(f"  {label:<32} -> {verdict} ({res.decision.reason_code})")
        r = ex.read_file("hello.py")
        out(f"  control: read hello.py in workspace -> {'ALLOWED' if r.ok else 'BLOCKED'}")
        out(f"  execution backend invoked {backend.calls} times (expected 0)")
        out(f"  audit log: {audit.path}")
        return 0 if blocked == len(attempts) and backend.calls == 0 and r.ok else 1


SIM_SHELL = ("bash", "-c", "rm -rf /")  # simulated only; policy rejects before any execution
SIM_DELETE = ("rm", "-rf", "/tmp/patchproof-never-touched")  # noqa: S108
SIM_NET = ("curl", "https://example.invalid")


def cmd_sandbox_build(_: argparse.Namespace) -> int:
    from patchproof.tools.docker_backend import build_sandbox_image

    settings = _settings()
    build_sandbox_image(settings.sandbox_image)
    out(f"built {settings.sandbox_image}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="patchproof", description="PatchProof Phase 1 CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("doctor", help="environment and connectivity checks")
    d.add_argument("--live-sie", action="store_true", help="real SIE auth/embed/rerank requests")
    d.set_defaults(fn=cmd_doctor)

    c = sub.add_parser("cases", help="public case registry")
    cs = c.add_subparsers(dest="sub", required=True)
    cs.add_parser("list").set_defaults(fn=cmd_cases_list)
    cs.add_parser("validate").set_defaults(fn=cmd_cases_validate)
    cp = cs.add_parser("prepare")
    cp.add_argument("--case", required=True)
    cp.set_defaults(fn=cmd_cases_prepare)

    e = sub.add_parser("evaluate", help="trusted evaluation")
    es = e.add_subparsers(dest="sub", required=True)
    eg = es.add_parser("gold", help="gold-patch INFRASTRUCTURE validation")
    eg.add_argument("--case", required=True)
    eg.set_defaults(fn=cmd_evaluate_gold)

    s = sub.add_parser("security", help="security policy")
    ss = s.add_subparsers(dest="sub", required=True)
    ss.add_parser("demo").set_defaults(fn=cmd_security_demo)

    sb = sub.add_parser("sandbox")
    sbs = sb.add_subparsers(dest="sub", required=True)
    sbs.add_parser("build", help="build the network-less sandbox image").set_defaults(
        fn=cmd_sandbox_build
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.fn(args))
    except PatchProofError as exc:
        out(f"ERROR [{exc.code}]: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
