"""Shared helpers for the Phase 9.2 finalist oracle evaluation. Harness only: no verifier implementation is modified here."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from patchproof.config import Settings
from patchproof.ecv_next3 import fixtures as fx
from patchproof.ecv_next4.docexample import lit_node
from patchproof.evidence.constraints import ConfidenceCategory, Constraint, ExecutableStatus
from patchproof.tools.docker_backend import DockerBackend

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "evidence" / "finalist" / "phase9_2"
CASE, SHA = fx.CASE, fx.SHA


def sha(text: str | bytes) -> str:
    return hashlib.sha256(text.encode() if isinstance(text, str) else text).hexdigest()


def digest_json(obj: Any) -> str:
    return sha(json.dumps(obj, sort_keys=True, default=str))


def workdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="pp92_"))


def backend(root: Path) -> DockerBackend:
    return DockerBackend(Settings(_env_file=None).sandbox_image, workspace_root=root, forbidden_roots=[], extra_mount_root=root)


def ev(path: str, text: str, trust: str, group: str):  # noqa: ANN201
    return fx._ev(path, text, trust, group)


def con(cid: str, evs: tuple[Any, ...], symbols: tuple[str, ...], statement: str, expected: str) -> Constraint:
    return Constraint(constraint_id=cid, behavioral_statement=statement, expected_behavior=expected, evidence_ids=tuple(e.evidence_id for e in evs), applicable_symbols=symbols,
                      confidence_category=ConfidenceCategory.EXPLICIT_DOCUMENTED, executable_status=ExecutableStatus.EXECUTABLE)


def span_of(text: str, needle: str) -> tuple[int, int]:
    i = text.index(needle)
    return i, i + len(needle)


def spec(tid: str, cid: str, module: str, symbol: str, args: list[Any], e: Any, needle: str | None, *, rule: str = "doc_example", digest: str | None = None, span: tuple[int, int] | None = None,
         expected: dict | None = None) -> dict[str, Any]:  # noqa: ANN401
    s, f = span or (span_of(e.text, needle) if needle else (0, len(e.text)))
    d: dict[str, Any] = {"spec_version": "ecv-spec-2", "test_id": tid, "constraint_id": cid, "approved_module": module, "approved_symbol": symbol, "inputs": [lit_node(a) for a in args], "preconditions": [],
                         "assertion": {"relation": "eq", "actual": {"op": "result"}},
                         "grounding": [{"evidence_id": e.evidence_id, "evidence_sha256": digest or sha(e.text), "span_start": s, "span_end": f, "constraint_id": cid, "rule_id": rule, "rule_params": {}}]}
    if expected is not None:
        d["assertion"]["expected"] = expected
    return d


def write_pkg(root: Path, modules: dict[str, str]) -> Path:
    if root.exists():
        shutil.rmtree(root)
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("")
    for name, src in modules.items():
        (root / "pkg" / f"{name}.py").write_text(src)
    return root


def public_runner(be: DockerBackend, script: str, timeout: int = 60):  # noqa: ANN201
    code = "import sys\nsys.path.insert(0, '/workspace')\n" + script

    def run(ws: Path) -> bool:
        r = be.run(["python", "-c", code], mount_dir=ws, writable=False, timeout_s=timeout)
        return r.exit_code == 0 and not r.timed_out

    return run


class Recorder:
    """Wraps an llm: records every message list and reply; used for scripted and live conditions alike."""

    def __init__(self, inner: Any) -> None:  # noqa: ANN401
        self.inner, self.calls = inner, []

    def chat(self, messages: list[dict[str, str]], **kw: Any) -> Any:  # noqa: ANN401
        t0 = time.monotonic()
        try:
            r = self.inner.chat(messages, **kw)
        except BaseException as exc:
            self.calls.append({"messages": messages, "error": type(exc).__name__, "detail": str(exc)[:300], "seconds": round(time.monotonic() - t0, 2)})
            raise
        self.calls.append({"messages": messages, "content": r.content, "finish_reason": getattr(r, "finish_reason", None), "prompt_tokens": getattr(r, "prompt_tokens", None),
                           "completion_tokens": getattr(r, "completion_tokens", None), "reasoning_tokens": getattr(r, "reasoning_tokens", None), "credits": getattr(r, "credits_charged", None), "seconds": round(time.monotonic() - t0, 2)})
        return r


def log_baseline(c: Any) -> list[tuple[str, tuple[str, str]]]:  # noqa: ANN401
    """Instance-level observer of classify_baseline return values (no verifier code modified)."""
    log: list[tuple[str, tuple[str, str]]] = []
    orig = c.classify_baseline

    def rec(spec_: Any, staged: Any) -> tuple[str, str]:  # noqa: ANN401
        r = orig(spec_, staged)
        log.append((spec_.test_id, r))
        return r

    c.classify_baseline = rec
    return log


def prep_summary(c: Any, out: dict[str, Any], cls_log: list[Any]) -> dict[str, Any]:  # noqa: ANN401
    return {"status": out["status"], "reason": out.get("reason"), "requests": c.requests, "suite_digest": c.suite_digest, "baseline_classes": {t: {"class": r[0], "code": r[1]} for t, r in cls_log},
            "diagnostics": [{"spec_id": d.spec_id, "round": d.round, "constraint_id": d.constraint_id, "outcome": d.outcome, "stage": d.stage, "codes": d.reason_codes[:4]} for d in c.diags],
            "coverage": {"required_uncovered": out["coverage"]["required_uncovered"], "defect_uncovered": out["coverage"]["defect_uncovered"],
                         "rows": [{"constraint_id": r["constraint_id"], "regression_covered": r["regression_covered"], "bug_reproduction_covered": r["bug_reproduction_covered"]} for r in out["coverage"]["rows"]]}}
