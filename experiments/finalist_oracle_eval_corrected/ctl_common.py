"""Helpers for Phase 9.2B (own copy; the Phase 9.2 namespace is not imported or modified)."""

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
REPO = HERE.parents[1]
OUT = REPO / "evidence" / "finalist" / "phase9_2b"
CASE, SHA = fx.CASE, fx.SHA


def sha(t: str | bytes) -> str:
    return hashlib.sha256(t.encode() if isinstance(t, str) else t).hexdigest()


def digest_json(o: Any) -> str:
    return sha(json.dumps(o, sort_keys=True, default=str))


def workdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="pp92b_"))


def backend(root: Path) -> DockerBackend:
    return DockerBackend(Settings(_env_file=None).sandbox_image, workspace_root=root, forbidden_roots=[], extra_mount_root=root)


def ev(path: str, text: str, trust: str, group: str):  # noqa: ANN201
    return fx._ev(path, text, trust, group)


def write_pkg(root: Path, modules: dict[str, str]) -> Path:
    if root.exists():
        shutil.rmtree(root)
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("")
    for n, s in modules.items():
        (root / "pkg" / f"{n}.py").write_text(s)
    return root


def make_constraint(cid: str, evs: tuple[Any, ...], symbols: tuple[str, ...], statement: str, expected: str, preconditions: tuple[str, ...]) -> Constraint:
    return Constraint(constraint_id=cid, behavioral_statement=statement, expected_behavior=expected, preconditions=preconditions, evidence_ids=tuple(e.evidence_id for e in evs), applicable_symbols=symbols,
                      confidence_category=ConfidenceCategory.EXPLICIT_DOCUMENTED, executable_status=ExecutableStatus.EXECUTABLE)


def spec(tid: str, cid: str, module: str, symbol: str, args: list[Any], e: Any, span: tuple[int, int], rule: str) -> dict[str, Any]:  # noqa: ANN401
    return {"spec_version": "ecv-spec-2", "test_id": tid, "constraint_id": cid, "approved_module": module, "approved_symbol": symbol, "inputs": [lit_node(a) for a in args], "preconditions": [],
            "assertion": {"relation": "eq", "actual": {"op": "result"}},
            "grounding": [{"evidence_id": e.evidence_id, "evidence_sha256": sha(e.text), "span_start": span[0], "span_end": span[1], "constraint_id": cid, "rule_id": rule, "rule_params": {}}]}


class Recorder:
    def __init__(self, inner: Any) -> None:  # noqa: ANN401
        self.inner, self.calls = inner, []

    def chat(self, messages: list[dict[str, str]], **kw: Any) -> Any:  # noqa: ANN401
        t0 = time.monotonic()
        try:
            r = self.inner.chat(messages, **kw)
        except BaseException as exc:
            self.calls.append({"messages": messages, "error": type(exc).__name__, "detail": str(exc)[:300], "seconds": round(time.monotonic() - t0, 2)})
            raise
        self.calls.append({"messages": messages, "content": r.content, "finish_reason": getattr(r, "finish_reason", None), "prompt_tokens": getattr(r, "prompt_tokens", None), "completion_tokens": getattr(r, "completion_tokens", None),
                           "reasoning_tokens": getattr(r, "reasoning_tokens", None), "credits": getattr(r, "credits_charged", None), "seconds": round(time.monotonic() - t0, 2)})
        return r
