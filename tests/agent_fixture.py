"""Synthetic repair fixture. The LLM here is a SCRIPTED MOCK: these tests exercise the controller,
policy, sandbox and verification plumbing for real (Docker), but say nothing about model quality."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from patchproof.agent.controller import Limits, RepairAgent
from patchproof.agent.runs import RunStore
from patchproof.audit import AuditLog
from patchproof.config import Settings
from patchproof.llm.client import ChatResult
from patchproof.prepare import Preparer
from patchproof.registry import CaseRecord
from patchproof.retrieval.pipeline import Retriever
from patchproof.sie.client import CallMeta
from patchproof.tools.docker_backend import DockerBackend, docker_available, image_present
from patchproof.tools.executor import ToolExecutor
from patchproof.tools.policy import ActionPolicy
from tests.conftest import blocked

CASE_ID = "syn__syn-1"
SHA = "c" * 40
FILES = {
    "calc/__init__.py": "",
    "calc/core.py": '"""Calculator core."""\n\n\ndef add(a, b):\n    """Return the sum of a and b."""\n    return a - b\n\n\ndef neg(a):\n    return -a\n',
    "calc/tests/__init__.py": "",
    "calc/tests/test_core.py": "from calc.core import add, neg\n\n\ndef test_add_zero():\n    assert add(0, 0) == 0\n\n\ndef test_neg():\n    assert neg(2) == -2\n",
    "README.rst": "calc: a tiny calculator\n",
}
ISSUE = "add(2, 3) returns -1 instead of 5. The add function in calc.core subtracts."

REPRO = "from calc.core import add\nassert add(2, 3) == 5, add(2, 3)\n"
GOOD_EDIT = {"path": "calc/core.py", "old_text": "return a - b", "new_text": "return a + b"}
BAD_EDIT = {"path": "calc/core.py", "old_text": "return a - b", "new_text": "return b - a"}


def A(**kw: Any) -> str:
    return json.dumps(kw)


def create_repro(code: str = REPRO) -> str:
    return A(
        action="create_reproducer",
        code=code,
        expected_behavior="add(2,3)==5",
        observed_on_bug="returns -1",
    )


def propose(edit: dict, targets=("calc/tests/test_core.py",)) -> str:
    return A(
        action="propose_patch", edits=[edit], rationale="fix", public_test_targets=list(targets)
    )


class ScriptedLLM:  # MOCK
    model = "mock-scripted-llm"
    check_capability = False

    def __init__(self, script: list) -> None:
        self.script = list(script)
        self.prompts: list[list[dict[str, str]]] = []

    def chat(self, messages, **kw) -> ChatResult:  # noqa: ANN001, ANN003
        self.prompts.append(messages)
        item = self.script.pop(0) if self.script else A(action="abstain", reason="script exhausted")
        content = item(messages) if callable(item) else item
        return ChatResult(
            content, "stop", self.model, 100, 20, 0, 1.0, CallMeta(1.0, 1, "mock-req", 200)
        )


@dataclass
class Env:
    agent: RepairAgent
    llm: ScriptedLLM
    prep: Preparer
    store: RunStore
    audit: AuditLog
    ws: Path
    runs: Path
    case: CaseRecord


def make_env(tmp_path: Path, script: list, *, limits: Limits | None = None, files: dict | None = None,
             run_id: str = "r1", mode: str = "lexical") -> Env:  # fmt: skip
    ok, why = docker_available()
    settings = Settings(_env_file=None)
    if not ok:
        blocked(f"Docker unavailable: {why}")
    if not image_present(settings.sandbox_image):
        blocked(f"sandbox image {settings.sandbox_image} missing")
    ws, runs = tmp_path / "ws", tmp_path / "runs"
    snap = ws / CASE_ID / "snapshot"
    for rel, text in {**FILES, **(files or {})}.items():
        p = snap / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    prep = Preparer(tmp_path / "trusted", ws)
    case = CaseRecord(instance_id=CASE_ID, repo="syn/syn", base_commit=SHA, version="1",
                      problem_statement=ISSUE, datasets=["verified"])  # fmt: skip
    evaluator = tmp_path / "evaluator_private"
    retriever = Retriever(case=case, snapshot_dir=snap, snapshot_sha256="s" * 64, index_dir=tmp_path / "index",
                          evaluator_dir=evaluator, final_k=6, token_budget=4000)  # fmt: skip
    retriever.build_index()
    prep.reset_candidate(CASE_ID)
    store = RunStore(runs, run_id)
    store.create()
    audit = AuditLog(tmp_path / "audit.jsonl", run_id=run_id)
    backend = DockerBackend(
        settings.sandbox_image,
        workspace_root=ws,
        forbidden_roots=[evaluator],
        extra_mount_root=runs,
    )
    ex = ToolExecutor(case_id=CASE_ID, snapshot_dir=snap, candidate_dir=prep.candidate_dir(CASE_ID),
                      policy=ActionPolicy(prep.candidate_dir(CASE_ID), evaluator_dir=evaluator),
                      audit=audit, backend=backend, timeout_s=120)  # fmt: skip
    llm = ScriptedLLM(script)
    agent = RepairAgent(case=case, mode=mode, run_id=run_id, llm=llm, retriever=retriever, executor=ex, prep=prep,  # type: ignore[arg-type]
                        store=store, audit=audit, limits=limits or Limits(public_test_timeout_s=120, max_attempts=3))  # fmt: skip
    return Env(agent, llm, prep, store, audit, ws, runs, case)
