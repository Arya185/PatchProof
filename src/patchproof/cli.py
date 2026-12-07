"""patchproof command line interface."""

from __future__ import annotations

import argparse
import json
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


# ---------------------------------------------------------------------- phase 2 helpers
def _case_and_prep(settings: Settings, case_id: str):  # noqa: ANN202
    from patchproof.prepare import Preparer
    from patchproof.registry import load_registry

    reg = load_registry(CASES_DIR)
    if case_id not in reg:
        raise PatchProofError(f"unknown case {case_id!r}")
    prep = Preparer(settings.trusted_dir, settings.workspace_dir)
    manifest = prep.verify(reg[case_id])  # recomputes the snapshot checksum
    return reg[case_id], prep, manifest


def _retriever(settings: Settings, case, prep, manifest, *, live_sie: bool):  # noqa: ANN001, ANN202
    from patchproof.retrieval.pipeline import Retriever
    from patchproof.sie.client import client_from_settings

    return Retriever(
        case=case,
        snapshot_dir=prep.snapshot_dir(case.instance_id),
        snapshot_sha256=manifest["snapshot_sha256"],
        index_dir=settings.index_dir,
        evaluator_dir=settings.evaluator_dir,
        sie=client_from_settings(settings) if live_sie else None,
        cache_path=settings.cache_path,
        embed_model=settings.sie_embed_model,
        rerank_model=settings.sie_rerank_model,
        bm25_candidates=settings.bm25_candidates,
        semantic_top_k=settings.semantic_top_k,
        final_k=settings.final_evidence_k,
        token_budget=settings.evidence_token_budget,
        batch_size=settings.embed_batch_size,
    )


def cmd_llm_doctor(args: argparse.Namespace) -> int:
    from patchproof.llm.client import LLMError, llm_from_settings

    settings = _settings()
    out(
        f"LLM provider={settings.llm_provider} model={settings.safe_summary()['llm_effective_model']}"
    )
    if not args.live:
        _status_line("live generation", SKIPPED, "run with --live (NOT verified)")
        return 0
    try:
        llm = llm_from_settings(settings)
    except PatchProofError as exc:
        _status_line("live generation", BLOCKED, str(exc))
        return 2
    audit = _audit(settings, "llm_doctor")
    t = audit.timer()
    try:
        r = llm.chat([{"role": "user", "content": "Reply with exactly: OK"}], max_tokens=64)
    except (LLMError, SIEError) as exc:
        _status_line("live generation", FAIL, f"{getattr(exc, 'kind', 'error')}: {exc}")
        audit.emit(component="llm", action="doctor", decision="n/a", outcome="failure",
                   reason_code=str(getattr(exc, "kind", "error")).upper(), duration_ms=t.ms())  # fmt: skip
        return 1
    caps = llm.capabilities() if llm.check_capability else {}
    ok = "OK" in r.content
    _status_line(
        "live generation", PASS if ok else FAIL,
        f"model={r.model} finish={r.finish_reason} latency={r.meta.latency_ms}ms request_id={r.meta.request_id} "
        f"tokens(in/out/reasoning)={r.prompt_tokens}/{r.completion_tokens}/{r.reasoning_tokens} "
        f"credits_charged={r.credits_charged} (provider credits, not money)",
    )  # fmt: skip
    if caps:
        c = caps["capabilities"] or {}
        out(
            f"  discovered outputs={caps['outputs']} tools={c.get('tools')} grammar={c.get('grammar')}"
        )
    audit.emit(component="llm", action="doctor", decision="n/a", outcome="success" if ok else "failure",
               reason_code="LIVE_OK" if ok else "UNEXPECTED_REPLY", duration_ms=t.ms(),
               model_id=r.model, sie_request_id=r.meta.request_id)  # fmt: skip
    return 0 if ok else 1


def cmd_index_build(args: argparse.Namespace) -> int:
    settings = _settings()
    case, prep, manifest = _case_and_prep(settings, args.case)
    m = _retriever(settings, case, prep, manifest, live_sie=False).build_index()
    out(f"indexed {args.case}: {m['chunks']} chunks in {m['build_ms']} ms; parsers={m['parsers']}")
    out(
        f"  files seen={m['stats']['files_seen']} skipped={m['stats']['files_skipped']} duplicates folded={m['stats']['duplicates_folded']}"
    )
    out(f"  source: {m['source']}")
    return 0


def cmd_retrieve(args: argparse.Namespace) -> int:
    settings = _settings()
    case, prep, manifest = _case_and_prep(settings, args.case)
    r = _retriever(settings, case, prep, manifest, live_sie=args.mode == "sie")
    res = r.retrieve(args.query, args.mode)
    for k, v in res.metrics.items():
        if k != "sie_request_ids":
            out(f"  {k}: {v}")
    for e in res.selection.selected:
        s = e.item.source
        out(f"  {s.path}:{s.start_line}-{s.end_line} {s.symbol} [{e.category}] score={e.item.selection_score} "
            f"rerank={e.item.rerank_score} bm25={e.item.bm25_score and round(e.item.bm25_score, 2)}")  # fmt: skip
    return 0


def _runtime(settings: Settings, args: argparse.Namespace):  # noqa: ANN202
    from patchproof.agent.controller import Limits, RepairAgent
    from patchproof.agent.runs import RunStore
    from patchproof.llm.client import llm_from_settings
    from patchproof.tools.docker_backend import DockerBackend, docker_available, image_present
    from patchproof.tools.executor import ToolExecutor
    from patchproof.tools.policy import ActionPolicy

    ok, why = docker_available()
    if not ok or not image_present(settings.sandbox_image):
        raise PatchProofError(f"BLOCKED: sandbox unavailable ({why}); build the image first")
    case, prep, manifest = _case_and_prep(settings, args.case)
    store = RunStore(settings.runs_dir, args.run_id)
    store.create()
    audit = AuditLog(settings.audit_dir / f"{args.run_id}.jsonl", run_id=args.run_id)
    retriever = _retriever(settings, case, prep, manifest, live_sie=args.mode == "sie")
    retriever.load()  # index must have been built from this snapshot
    llm = llm_from_settings(settings)
    backend = DockerBackend(
        settings.sandbox_image, workspace_root=settings.workspace_dir,
        forbidden_roots=[settings.evaluator_dir], extra_mount_root=settings.runs_dir,
    )  # fmt: skip
    ex = ToolExecutor(
        case_id=case.instance_id, snapshot_dir=prep.snapshot_dir(case.instance_id),
        candidate_dir=prep.candidate_dir(case.instance_id),
        policy=ActionPolicy(prep.candidate_dir(case.instance_id), evaluator_dir=settings.evaluator_dir),
        audit=audit, backend=backend, timeout_s=settings.public_test_timeout_s,
    )  # fmt: skip
    limits = Limits(
        max_attempts=settings.max_repair_attempts, max_tool_calls=settings.max_tool_calls,
        max_generations=settings.max_generation_requests, wall_clock_s=settings.wall_clock_s,
        evidence_tokens=settings.evidence_token_budget, public_test_timeout_s=settings.public_test_timeout_s,
        max_inspect_generations=settings.max_inspect_generations,
        max_reproduction_generations=settings.max_reproduction_generations,
        max_patch_generations=settings.max_patch_generations,
        max_verify_generations=settings.max_verify_generations, context_chars=settings.context_chars,
        max_credits=settings.max_credits_per_run,
    )  # fmt: skip
    return RepairAgent(
        case=case, mode=args.mode, run_id=args.run_id, llm=llm, retriever=retriever, executor=ex,
        prep=prep, store=store, audit=audit, limits=limits,
        sie_models=(settings.sie_embed_model, settings.sie_rerank_model),
        extra_config={
            "retrieval": {
                "bm25_candidates": settings.bm25_candidates, "semantic_top_k": settings.semantic_top_k,
                "final_evidence_k": settings.final_evidence_k, "evidence_token_budget": settings.evidence_token_budget,
                "symbol_localization": "2.1", "selector": "2.1",
            },
            "llm_retry_deadline_s": settings.llm_retry_deadline_s,
        },
    )  # fmt: skip


def cmd_repair(args: argparse.Namespace) -> int:
    settings = _settings()
    agent = _runtime(settings, args)
    out(f"repair run {args.run_id}: case={args.case} mode={args.mode} model={agent.llm.model}")
    out("Held-out grading is NOT triggered by this command.")
    m = agent.run()
    out(f"  final_state={m.final_state} termination={m.termination_reason}")
    out(
        f"  reproduction={m.reproduction_status} public_test_status={m.public_test_status} publicly_verified={m.publicly_verified}"
    )
    out(
        f"  attempts={m.repair_attempts} tool_calls={m.tool_calls} llm_requests={m.llm_requests} blocked={m.blocked_actions} duration={m.duration_s}s"
    )
    out(f"  patch_sha256={m.patch_sha256} bytes={m.patch_size_bytes}")
    out(f"  artefacts: {agent.store.dir}")
    return 0 if m.final_state == "COMPLETE" else 1


def cmd_run_inspect(args: argparse.Namespace) -> int:
    from patchproof.agent.runs import RunStore

    store = RunStore(_settings().runs_dir, args.run_id)
    if not store.exists("metrics.json"):
        out(f"no metrics for run {args.run_id}")
        return 1
    m = store.read_json("metrics.json")
    keys = ["case_id", "configuration", "runtime_model", "final_state", "termination_reason", "reproduction_status",
            "public_test_status", "publicly_verified", "baseline_test_outcome", "candidate_test_outcome",
            "repair_attempts", "tool_calls", "llm_requests", "llm_input_tokens", "llm_output_tokens",
            "llm_credits_charged", "blocked_actions", "invalid_actions", "patch_sha256", "patch_size_bytes", "duration_s"]  # fmt: skip
    for k in keys:
        out(f"  {k}: {m.get(k)}")
    ev = store.dir / "evaluation.json"
    out(
        f"  independent_evaluation: {json.loads(ev.read_text())['status'] if ev.exists() else 'not_run'}"
    )
    out(f"  state trace: {' > '.join(m.get('state_trace', []))}")
    return 0


def cmd_evaluate_candidate(args: argparse.Namespace) -> int:
    """Held-out grading of a FROZEN candidate. Never called by the repair loop."""
    import hashlib

    from patchproof.agent.runs import RunStore
    from patchproof.evaluation.harness import SWEBenchAdapter

    settings = _settings()
    store = RunStore(settings.runs_dir, args.run_id)
    if not store.exists("frozen.json"):
        out("run has no frozen candidate; nothing to grade")
        return 1
    frozen = store.read_json("frozen.json")
    patch = (store.dir / "candidate.patch").read_text()
    if (
        hashlib.sha256(patch.encode()).hexdigest() != frozen["patch_sha256"]
        or frozen["case_id"] != args.case
    ):
        out("frozen candidate hash/case mismatch; refusing to grade")
        return 1
    if store.exists("evaluation.json") and not args.force:
        out(
            "this frozen candidate was already graded; one held-out evaluation per frozen candidate"
        )
        return 1
    if not args.confirm_final:
        out("refusing: pass --confirm-final to run the single independent held-out evaluation")
        return 1
    adapter = SWEBenchAdapter(
        settings.trusted_dir, dataset=settings.swebench_dataset, namespace=settings.swebench_namespace,
        expected_version=settings.swebench_pinned_version, timeout_s=settings.exec_timeout_s * 6,
    )  # fmt: skip
    audit = _audit(settings, "evaluate")
    t = audit.timer()
    res = adapter.evaluate_candidate(args.case, patch, model_name=args.run_id)
    store.write_json("evaluation.json", {"status": res.status, "resolved": res.resolved, "run_id": res.run_id,
                                         "patch_sha256": frozen["patch_sha256"], "swebench": res.swebench_version,
                                         "kind": res.kind, "note": "held-out outcome; never fed back to the agent"})  # fmt: skip
    audit.emit(component="evaluation", action="heldout_candidate_grading", decision="allow",
               outcome="success" if res.resolved else "failure", reason_code=res.status.upper(), case_id=args.case,
               duration_ms=t.ms(), candidate_patch_sha256=frozen["patch_sha256"])  # fmt: skip
    out(
        f"INDEPENDENT HELD-OUT EVALUATION: status={res.status} resolved={res.resolved} (run {res.run_id})"
    )
    return 0


def cmd_metrics_compare(args: argparse.Namespace) -> int:
    from patchproof.agent.runs import RunStore

    settings = _settings()
    rows = []
    for rid in args.runs:
        st = RunStore(settings.runs_dir, rid)
        if not st.exists("metrics.json"):
            out(f"missing metrics for {rid}")
            return 1
        m = st.read_json("metrics.json")
        ev = (
            json.loads((st.dir / "evaluation.json").read_text())["status"]
            if st.exists("evaluation.json")
            else "not_run"
        )
        retr = m["retrieval"][0] if m["retrieval"] else {}
        rows.append((rid, m, ev, retr))

    def stage(r, st):  # noqa: ANN001, ANN202
        return int(r[1].get("stage_usage", {}).get(st, {}).get("requests", 0))

    cols = [("controller", lambda r: r[1].get("controller_version", "phase2")), ("configuration", lambda r: r[1]["configuration"]),
            ("final", lambda r: r[1]["final_state"]), ("termination", lambda r: r[1]["termination_reason"][:34]),
            ("candidate_status", lambda r: r[1].get("candidate_status", "n/a")), ("repro", lambda r: r[1]["reproduction_status"][:18]),
            ("public_verified", lambda r: r[1]["publicly_verified"]), ("attempts", lambda r: r[1]["repair_attempts"]),
            ("gen insp/rep/patch/ver", lambda r: "/".join(str(stage(r, x)) for x in ("inspect", "reproduce", "patch", "verify"))),
            ("tools", lambda r: r[1]["tool_calls"]), ("llm_req", lambda r: r[1]["llm_requests"]),
            ("http_attempts", lambda r: r[1].get("llm_http_attempts", "n/a")),
            ("tok_in", lambda r: r[1]["llm_input_tokens"]), ("tok_out", lambda r: r[1]["llm_output_tokens"]),
            ("credits", lambda r: r[1]["llm_credits_charged"]), ("secs", lambda r: r[1]["duration_s"]),
            ("retr_ms", lambda r: r[3].get("retrieval_latency_ms")), ("files", lambda r: r[3].get("unique_source_files")),
            ("heldout", lambda r: r[2])]  # fmt: skip
    out("run_id | " + " | ".join(c for c, _ in cols))
    for r in rows:
        out(f"{r[0]} | " + " | ".join(str(f(r)) for _, f in cols))
    out("NOTE: runs from different controller versions are NOT a controlled comparison.")
    out("CAUTION: B1 differs from B0 in several retrieval components at once (SIE embeddings, reranking, "
        "provenance-aware selection); a single run per arm is an anecdote, not evidence of an effect.")  # fmt: skip
    return 0


# ---------------------------------------------------------------------- Phase 3: ECV
ECV_EXIT = {"ACCEPT": 0, "REJECT": 10, "ABSTAIN": 20}
RESULTS_DIR = PROJECT_ROOT / "results" / "phase3"


def _ecv_controller(
    settings: Settings,
    case_id: str,
    *,
    name: str,
    mode: str,
    live: bool,
    args: argparse.Namespace | None = None,
):  # noqa: ANN202
    from patchproof.llm.client import llm_from_settings
    from patchproof.tools.docker_backend import DockerBackend, docker_available, image_present
    from patchproof.verification.budget import Phase3Budget
    from patchproof.verification.controller import ECVController, ECVPaths
    from patchproof.verification.decision import DecisionConfig

    ok, why = docker_available()
    if not ok or not image_present(settings.sandbox_image):
        raise PatchProofError(f"BLOCKED: sandbox unavailable ({why})")
    case, prep, manifest = _case_and_prep(settings, case_id)
    audit = AuditLog(settings.audit_dir / f"ecv-{name}.jsonl", run_id=f"ecv-{name}")
    retriever = _retriever(settings, case, prep, manifest, live_sie=live and mode == "sie")
    retriever.load()
    backend = DockerBackend(settings.sandbox_image, workspace_root=settings.workspace_dir,
                            forbidden_roots=[settings.evaluator_dir], extra_mount_root=settings.runs_dir)  # fmt: skip
    cfg = DecisionConfig(
        policy_version=getattr(
            args, "policy", "ecv-v1.0"
        ),  # reaches the controller: prepare() dispatches on this
        min_eligible_mutants=getattr(args, "min_eligible_mutants", 2),
        min_mutation_score=getattr(args, "min_mutation_score", 0.67),
    )
    ctl = ECVController(
        case=case, prep=prep, backend=backend, audit=audit, paths=ECVPaths(settings.runs_dir, settings.workspace_dir, RESULTS_DIR),
        evaluator_dir=settings.evaluator_dir, budget=Phase3Budget(), decision_cfg=cfg, retriever=retriever, mode=mode,
        extraction_llm=llm_from_settings(settings), verifier_llm=llm_from_settings(settings),  # two SEPARATE clients/histories
        test_timeout_s=settings.public_test_timeout_s,
    )  # fmt: skip
    return ctl


def cmd_ecv_prepare(args: argparse.Namespace) -> int:
    from patchproof.benchmark.reporting import write_artifacts
    from patchproof.verification.controller import PrepareFailure

    settings = _settings()
    ctl = _ecv_controller(
        settings, args.case, name=args.suite_id, mode=args.mode, live=True, args=args
    )
    out(
        f"ECV prepare (policy {args.policy}): the suite is built and frozen BEFORE any candidate is shown to the verifier."
    )
    try:
        m = ctl.prepare(args.suite_id)
    except PrepareFailure as exc:
        out(f"ABSTAIN at prepare ({exc.reason.value}): {exc}")
        fail = {"suite_id": args.suite_id, "decision": "ABSTAIN", "reason": exc.reason.value, "detail": str(exc)[:300],
                "diagnostics": exc.diagnostics, "budget": ctl.budget.snapshot()}  # fmt: skip
        write_artifacts(
            RESULTS_DIR / f"{args.suite_id}-failed",
            manifest=None,
            report=None,
            comparison=None,
            metrics=None,
            synthetic=fail,
        )
        out(
            f"  failure diagnostics (public data only): {RESULTS_DIR / (args.suite_id + '-failed') / 'synthetic_results.json'}"
        )
        return ECV_EXIT["ABSTAIN"]
    write_artifacts(
        RESULTS_DIR / args.suite_id, manifest=m, report=None, comparison=None, metrics=None
    )
    bc = m["diagnostics"]["baseline_classification"]
    out(
        f"frozen suite {args.suite_id} digest={m['suite_digest']} policy={m['config']['decision']['policy_version']}"
    )
    out(
        f"  constraints={len(m['constraints'])} tests={len(m['tests'])} bug_reproducing={bc['bug_reproducing']} regression_preservation={bc['regression_preservation']} dropped={len(bc['dropped'])}"
    )
    out(
        f"  rejected constraints={len(m['diagnostics']['extraction']['rejected'])} rejected specs={len(m['diagnostics']['specs']['rejected'])}"
    )
    out(f"  budget used: {ctl.budget.snapshot()['used']}")
    out(f"  artefacts: {RESULTS_DIR / args.suite_id}")
    return 0


def cmd_ecv_verify(args: argparse.Namespace) -> int:
    from patchproof.benchmark.conditions import load_run_candidate
    from patchproof.benchmark.metrics import ecv_case_metrics
    from patchproof.benchmark.reporting import render_summary, write_artifacts
    from patchproof.verification.freeze import load_manifest

    settings = _settings()
    if bool(args.run_id) == bool(args.patch_file):
        out("provide exactly one of --run-id or --patch-file")
        return 1
    targets = list(args.targets or [])
    notes: list[str] = []
    if args.run_id:
        loaded = load_run_candidate(settings.runs_dir, args.run_id)
        if loaded["patch"] is None:
            out(f"run {args.run_id} has no frozen candidate")
            return 1
        patch, targets = loaded["patch"], targets or loaded["targets"]
    else:
        patch = Path(args.patch_file).read_text()
    ctl = _ecv_controller(
        settings, args.case, name=args.verification_id, mode="lexical", live=False, args=args
    )
    sdir = ctl.paths.suite_dir(args.suite_id)
    manifest = load_manifest(sdir)
    if args.run_id:
        prospective = (
            loaded["frozen"]["frozen_at"]
            > __import__("datetime").datetime.fromisoformat(manifest["frozen_at"]).timestamp()
        )
        notes.append(
            "prospective: candidate was frozen after the verification suite"
            if prospective
            else "RETROSPECTIVE: candidate existed before the suite was frozen (the verifier never saw it)"
        )
    rep = ctl.verify(
        args.suite_id, patch, public_targets=targets, verification_id=args.verification_id
    )
    d = rep.as_dict()
    metrics = ecv_case_metrics(manifest, d)
    write_artifacts(RESULTS_DIR / args.verification_id, manifest=manifest, report=d, comparison=None, metrics=metrics,
                    summary=render_summary(f"ECV verification {args.verification_id}", d, None, notes))  # fmt: skip
    st = rep.decision.state.value
    out(f"ECV DECISION: {st} reasons={[r.value for r in rep.decision.reasons]}")
    out(
        f"  candidate={rep.candidate_sha256[:16]} suite={str(rep.suite_digest)[:16]} public={rep.public.get('candidate_outcome')} new_public_failures={rep.public.get('new_failures')}"
    )
    mu = rep.mutation
    out(
        f"  mutation: attempted={mu.get('attempted')} eligible={mu.get('eligible')} killed={mu.get('killed')} survived={mu.get('survived')} invalid={mu.get('invalid')} score={mu.get('mutation_score')} ({mu.get('unavailable_reason')})"
    )
    for n in notes:
        out(f"  note: {n}")
    out(
        "  ACCEPT = verified under the implemented checks (not proof of correctness; does not authorise merging)."
    )
    out(f"  artefacts: {RESULTS_DIR / args.verification_id}")
    return ECV_EXIT[st]


def cmd_ecv_compare(args: argparse.Namespace) -> int:
    from patchproof.benchmark.comparison import compare
    from patchproof.benchmark.conditions import (
        ConditionResult,
        load_run_candidate,
        official_status,
        public_status,
    )
    from patchproof.benchmark.reporting import write_artifacts

    settings = _settings()
    rep = json.loads((RESULTS_DIR / args.verification_id / "verification_results.json").read_text())

    def cond(label: str, run_id: str | None) -> ConditionResult | None:
        if not run_id:
            return None
        ld = load_run_candidate(settings.runs_dir, run_id)
        sha = ld["frozen"]["patch_sha256"] if ld["frozen"] else None
        m = ld["metrics"]
        return ConditionResult(label, args.case, run_id, sha, "historical_agent", False, public_status(ld), retrieval_mode=m.get("configuration"),
                               controller_version=m.get("controller_version", "phase2"), official=official_status(settings.runs_dir, run_id))  # fmt: skip

    b1 = cond("B1", args.b1_run)
    assert b1 is not None
    from datetime import datetime

    suite_frozen = (
        datetime.fromisoformat(rep["suite_frozen_at"]).timestamp()
        if rep.get("suite_frozen_at")
        else None
    )
    run_frozen = load_run_candidate(settings.runs_dir, args.b1_run)["frozen"]["frozen_at"]
    prospective = bool(
        suite_frozen and run_frozen > suite_frozen
    )  # suite frozen BEFORE the candidate existed
    ecv = ConditionResult("ECV", args.case, args.b1_run, rep["candidate_sha256"], "historical_agent", prospective, "n/a",
                          ecv_decision=rep["decision"]["state"], ecv_reasons=rep["decision"]["reason_codes"], official=b1.official)  # fmt: skip
    pub = {"outcome": rep["public"].get("candidate_outcome"), "passed": rep["public"].get("passed"), "new_failures": rep["public"].get("new_failures"),
           "targets": rep["public"].get("targets")}  # fmt: skip
    out_cmp = compare(cond("B0", args.b0_run), b1, ecv, pub)
    write_artifacts(
        RESULTS_DIR / args.verification_id,
        manifest=None,
        report=None,
        comparison=out_cmp,
        metrics=None,
    )
    ve = out_cmp["verification_effect"]
    out(
        f"B1 vs ECV on candidate {str(ve['b1_candidate_sha256'])[:16]}: valid={ve['valid']} B1 public={ve['b1_public_decision']} ECV={ve['ecv_decision']} {ve['ecv_reason_codes']}"
    )
    if "retrieval_effect" in out_cmp:
        re_ = out_cmp["retrieval_effect"]
        out(
            f"B0 vs B1: B0 public={re_['b0']['public_decision']} B1 public={re_['b1']['public_decision']} same_controller={re_['same_controller_version']}"
        )
    for c in out_cmp["caveats"]:
        out(f"  caveat: {c}")
    return 0 if ve["valid"] else 1


def cmd_ecv_report(args: argparse.Namespace) -> int:
    if args.id == "all":
        from patchproof.benchmark.reporting import aggregate

        res = aggregate(RESULTS_DIR)
        out(
            f"aggregated {len(res['historical_ecv_verifications'])} historical verification(s); synthetic all-match={res['synthetic_all_match']}"
        )
        out(f"  written: {RESULTS_DIR / 'metrics.json'}, {RESULTS_DIR / 'summary.md'}")
        return 0
    d = RESULTS_DIR / args.id
    if not d.exists():
        out(f"no artefacts at {d}")
        return 1
    for f in sorted(d.iterdir()):
        out(f"  {f.name} ({f.stat().st_size} bytes)")
    if (d / "summary.md").exists():
        out("")
        out((d / "summary.md").read_text())
    return 0


def cmd_ecv_synthetic(args: argparse.Namespace) -> int:
    from patchproof.benchmark.reporting import write_artifacts
    from patchproof.verification.synthetic import SyntheticUnavailable, run_scenarios

    out_dir = Path(args.out or RESULTS_DIR / "synthetic")
    try:
        with tempfile.TemporaryDirectory(prefix="pp-ecv-syn-") as tmp:
            res = run_scenarios(Path(tmp) / "s")
    except SyntheticUnavailable as exc:
        out(f"BLOCKED: {exc}")
        return 2
    write_artifacts(
        out_dir,
        manifest=None,
        report=None,
        comparison=res["comparison_b1_vs_ecv_identical_candidate"],
        metrics=res["tally"],
        synthetic=res,
    )
    out(res["label"])
    for r in res["scenarios"]:
        out(
            f"  [{'OK ' if r['match'] else 'BAD'}] {r['scenario']}: expected={r['expected']} observed={r['observed']}"
        )
    out(f"all scenarios match expectations: {res['all_match']}   artefacts: {out_dir}")
    return 0 if res["all_match"] else 1


def cmd_ecv_v11_report(args: argparse.Namespace) -> int:
    """Run the Phase 3.1 synthetic workflows (real sandbox, scripted verifier) and write the public-safe reports."""
    from patchproof.benchmark.reporting import write_json
    from patchproof.verification.synthetic import SyntheticUnavailable
    from patchproof.verification.synthetic_v11 import run_v11_reports

    out_dir = Path(args.out)
    try:
        with tempfile.TemporaryDirectory(prefix="pp-ecv-v11-") as tmp:
            res = run_v11_reports(Path(tmp) / "s")
    except SyntheticUnavailable as exc:
        out(f"BLOCKED: {exc}")
        return 2
    write_json(
        out_dir / "semantic_validation_results.json",
        {"label": res["label"], "validator": "semantic-1.1", "results": res["semantic"]},
    )
    write_json(
        out_dir / "oracle_validation_results.json",
        {
            "label": res["label"],
            "validator": "oracle-1.1",
            "results": res["oracle"],
            "limitation": "textual support only; no semantic entailment is proven",
        },
    )
    write_json(
        out_dir / "synthetic_mutation_results.json",
        {"label": res["label"], **res["mutation"], "quarantine": res["quarantine"]},
    )
    write_json(
        out_dir / "policy_regression_results.json",
        {"label": res["label"], "results": res["policy"]},
    )
    ok = all(r["match"] for r in [*res["semantic"], *res["policy"]])
    for r in res["semantic"]:
        out(
            f"  [{'OK ' if r['match'] else 'BAD'}] semantic: {r['scenario']}: expected={r['expected']} observed={r['observed']}"
        )
    for r in res["policy"]:
        out(
            f"  [{'OK ' if r['match'] else 'BAD'}] policy:   {r['scenario']}: expected={r['expected']} observed={r['observed']}"
        )
    m = res["mutation"]
    out(
        f"  declarative mutation (v1.1): attempted={m['attempted']} eligible={m['eligible']} killed={m['killed']} invalid={m['invalid']} public={m['public_mutation_score']} combined={m['combined_mutation_score']} additional_ecv_kills={m['additional_ecv_kills']}"
    )
    out(
        f"  same patch under legacy v1.0 operators: eligible={m['legacy_v1_0_same_patch']['eligible']} ({m['legacy_v1_0_same_patch']['unavailable_reason']})"
    )
    out(f"all synthetic expectations match: {ok}   artefacts: {out_dir}")
    return 0 if ok else 1


def cmd_ecv_protocol(args: argparse.Namespace) -> int:
    from patchproof.verification import protocol

    root = PROJECT_ROOT
    if args.out is None and args.action == "verify":  # plain `verify` means: the ACTIVE protocol
        args.active = True
    if args.out is None and args.action == "freeze":
        out("freeze requires an explicit --out directory (frozen protocols are never overwritten)")
        return 1
    out_dir = Path(args.out) if args.out else root / "results/phase3_1"
    if args.action == "freeze":
        try:
            mf, digest = protocol.freeze(
                root,
                out_dir,
                originals_manifest=PROJECT_ROOT
                / "results/phase3_1/original_artifacts_manifest.json",
                version=args.version or protocol.PROTOCOL_VERSION,
                parent_dir=Path(args.parent) if args.parent else None,
            )
        except FileExistsError as exc:
            out(f"refused: {exc}")
            return 1
        if args.activate:
            out(f"active protocol pointer: {protocol.activate(root, out_dir)}")
        out(
            f"froze {args.version or protocol.PROTOCOL_VERSION}: {mf}\n  sha256={digest}\n  verify with: patchproof ecv protocol verify --out {out_dir}"
        )
        return 0
    if args.action == "verify":
        historical = args.manifest_only or args.historical
        if args.active:
            try:
                out_dir = protocol.resolve_active(root)
            except (FileNotFoundError, ValueError) as exc:
                out(f"cannot resolve the active protocol: {exc}")
                return 1
        r = protocol.verify(root, out_dir, manifest_only=historical)
        out(f"protocol {r.get('protocol_version')} sha256={r.get('manifest_sha256')}")
        out(f"  manifest integrity (historical): {r.get('manifest_integrity')}")
        out(f"  current source integrity:        {r.get('current_source_integrity')}")
        out(f"  status: {r.get('status')}")
        for p in r["problems"]:
            out(f"  problem: {p}")
        if r.get("note"):
            out(f"  note: {r['note']}")
        if historical and r.get("status", "").startswith("HISTORICAL") and r["drifted_files"]:
            out(
                "  this protocol does NOT describe the current source; verify the ACTIVE protocol with `patchproof ecv protocol verify --active`"
            )
        return 0 if r["ok"] else 1
    r = protocol.verify_originals(root)
    out(
        f"original Phase 3 artefacts: {'UNCHANGED' if r['ok'] else 'CHANGED'} ({r['files_checked']} files re-hashed) B0={r['candidate_sha256']['B0'][:12]} B1={r['candidate_sha256']['B1'][:12]} suite={r['suite_digest'][:12]}"
    )
    for p in r["mismatched"]:
        out(f"  mismatch: {p}")
    return 0 if r["ok"] else 1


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

    ec = es.add_parser("candidate", help="independent held-out grading of a FROZEN candidate")
    ec.add_argument("--case", required=True)
    ec.add_argument("--run-id", required=True)
    ec.add_argument(
        "--confirm-final", action="store_true", help="acknowledge this is the single final grading"
    )
    ec.add_argument("--force", action="store_true")
    ec.set_defaults(fn=cmd_evaluate_candidate)

    ll = sub.add_parser("llm", help="runtime LLM")
    lls = ll.add_subparsers(dest="sub", required=True)
    ld = lls.add_parser("doctor")
    ld.add_argument("--live", action="store_true")
    ld.set_defaults(fn=cmd_llm_doctor)

    ix = sub.add_parser("index", help="retrieval index")
    ixs = ix.add_subparsers(dest="sub", required=True)
    ib = ixs.add_parser("build")
    ib.add_argument("--case", required=True)
    ib.set_defaults(fn=cmd_index_build)

    rt = sub.add_parser("retrieve", help="evidence retrieval")
    rt.add_argument("--case", required=True)
    rt.add_argument("--query", required=True)
    rt.add_argument("--mode", choices=["lexical", "sie"], required=True)
    rt.set_defaults(fn=cmd_retrieve)

    rp = sub.add_parser("repair", help="autonomous repair attempt (does NOT run held-out grading)")
    rp.add_argument("--case", required=True)
    rp.add_argument("--mode", choices=["lexical", "sie"], required=True)
    rp.add_argument("--run-id", required=True)
    rp.set_defaults(fn=cmd_repair)

    rn = sub.add_parser("run", help="run artefacts")
    rns = rn.add_subparsers(dest="sub", required=True)
    ri = rns.add_parser("inspect")
    ri.add_argument("--run-id", required=True)
    ri.set_defaults(fn=cmd_run_inspect)

    mt = sub.add_parser("metrics", help="metrics")
    mts = mt.add_subparsers(dest="sub", required=True)
    mc = mts.add_parser("compare")
    mc.add_argument("--runs", nargs="+", required=True)
    mc.set_defaults(fn=cmd_metrics_compare)

    ecv = sub.add_parser("ecv", help="Evidence-Guided Counterexample Verification (Phase 3)")
    ecs = ecv.add_subparsers(dest="sub", required=True)
    ep = ecs.add_parser(
        "prepare", help="build + FREEZE the verification suite (no candidate involved)"
    )
    ep.add_argument("--case", required=True)
    ep.add_argument("--suite-id", required=True)
    ep.add_argument("--mode", choices=["sie", "lexical"], default="sie")
    ep.add_argument(
        "--policy",
        choices=["ecv-v1.0", "ecv-v1.1"],
        default="ecv-v1.0",
        help="decision policy the suite is frozen under (recorded in the manifest; verification always uses the recorded policy)",
    )
    ep.set_defaults(fn=cmd_ecv_prepare)
    ev_ = ecs.add_parser(
        "verify",
        help="verify a candidate against a frozen suite (exit 0 ACCEPT, 10 REJECT, 20 ABSTAIN)",
    )
    ev_.add_argument("--case", required=True)
    ev_.add_argument("--suite-id", required=True)
    ev_.add_argument("--verification-id", required=True)
    ev_.add_argument("--run-id", help="frozen repair run whose candidate.patch is verified")
    ev_.add_argument("--patch-file")
    ev_.add_argument(
        "--targets", nargs="*", help="public test files (default: those the repair run used)"
    )
    ev_.add_argument("--min-mutation-score", type=float, default=0.67)
    ev_.add_argument("--min-eligible-mutants", type=int, default=2)
    ev_.set_defaults(fn=cmd_ecv_verify)
    ec_ = ecs.add_parser(
        "compare", help="B0 / B1 / ECV comparison (B1 vs ECV uses the identical candidate hash)"
    )
    ec_.add_argument("--case", required=True)
    ec_.add_argument("--verification-id", required=True)
    ec_.add_argument("--b1-run", required=True)
    ec_.add_argument("--b0-run")
    ec_.set_defaults(fn=cmd_ecv_compare)
    er_ = ecs.add_parser("report", help="show stored artefacts for a suite or verification id")
    er_.add_argument("--id", required=True)
    er_.set_defaults(fn=cmd_ecv_report)
    e11 = ecs.add_parser(
        "v11-report", help="Phase 3.1 synthetic reports (semantic/oracle/mutation/policy)"
    )
    e11.add_argument("--out", default=str(RESULTS_DIR.parent / "phase3_1"))
    e11.set_defaults(fn=cmd_ecv_v11_report)
    epr = ecs.add_parser(
        "protocol",
        help="freeze / verify the ECV v1.1 protocol manifest; verify original Phase 3 artefacts",
    )
    epr.add_argument("action", choices=["freeze", "verify", "originals"])
    epr.add_argument("--version", default=None, help="protocol version label for freeze")
    epr.add_argument(
        "--parent",
        default=None,
        help="directory of the parent protocol manifest (recorded, never modified)",
    )
    epr.add_argument(
        "--active",
        action="store_true",
        help="verify the designated ACTIVE protocol (strict: manifest AND current source)",
    )
    epr.add_argument(
        "--activate", action="store_true", help="with freeze: designate the new protocol as active"
    )
    epr.add_argument(
        "--historical",
        action="store_true",
        help="verify only the historical manifest integrity; reports source drift explicitly",
    )
    epr.add_argument(
        "--manifest-only",
        action="store_true",
        help="verify only the manifest/digest; report source drift as information",
    )
    epr.add_argument(
        "--out", default=None, help="protocol directory (verify default: the active protocol)"
    )
    epr.set_defaults(fn=cmd_ecv_protocol)
    es_ = ecs.add_parser(
        "synthetic", help="run the synthetic ECV scenarios (real sandbox, scripted verifier)"
    )
    es_.add_argument("--out")
    es_.set_defaults(fn=cmd_ecv_synthetic)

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
