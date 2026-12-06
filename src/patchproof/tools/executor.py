"""Explicit tool interface. Every call: policy check -> audit -> execute -> audit.

Tool output is data, not instructions: results are flagged `untrusted=True` and bounded.
"""

from __future__ import annotations

import difflib
import hashlib
import re
import subprocess  # noqa: S404
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from patchproof.audit import AuditLog
from patchproof.errors import PolicyViolation
from patchproof.tools.docker_backend import ExecutionBackend
from patchproof.tools.patching import validate_patch_text
from patchproof.tools.policy import (
    ActionPolicy,
    ActionRequest,
    ActionType,
    PolicyDecision,
    resolve_in_workspace,
    sensitive_part,
)

MAX_READ_BYTES = 200_000
MAX_LIST_ENTRIES = 2000
MAX_SEARCH_MATCHES = 200
MAX_SEARCH_FILE_BYTES = 1_000_000
MAX_DIFF_CHARS = 100_000
MAX_PATCH_BYTES = 500_000


@dataclass
class ToolResult:
    ok: bool
    decision: PolicyDecision
    output: str = ""
    exit_code: int | None = None
    truncated: bool = False
    untrusted: bool = True  # repository text and test output are never instructions
    meta: dict[str, Any] = field(default_factory=dict)


class ToolExecutor:
    def __init__(
        self,
        *,
        case_id: str,
        snapshot_dir: Path,
        candidate_dir: Path,
        policy: ActionPolicy,
        audit: AuditLog,
        backend: ExecutionBackend | None,
        timeout_s: int = 300,
        allow_test_edits: bool = False,
    ) -> None:
        self.allow_test_edits = allow_test_edits
        self.case_id = case_id
        self.snapshot_dir = Path(snapshot_dir)
        self.candidate_dir = Path(candidate_dir)
        self.policy = policy
        self.audit = audit
        self.backend = backend
        self.timeout_s = timeout_s

    # ------------------------------------------------------------------ plumbing
    def _gate(self, req: ActionRequest) -> PolicyDecision:
        decision = self.policy.evaluate(req)
        if not decision.allowed:
            self.audit.emit(
                component="executor",
                action=req.action.value,
                decision="deny",
                outcome="blocked",
                reason_code=decision.reason_code,
                case_id=self.case_id,
                candidate_patch_sha256=req.patch_sha256,
                approval_id=decision.approval_id,
                details={"target": req.target[:200]},
            )
        return decision

    def _done(
        self, req: ActionRequest, decision: PolicyDecision, t0: float, outcome: str, **kw: Any
    ) -> None:
        self.audit.emit(
            component="executor",
            action=req.action.value,
            decision="allow",
            outcome=outcome,
            reason_code=decision.reason_code,
            case_id=self.case_id,
            duration_ms=round((time.perf_counter() - t0) * 1000, 2),
            candidate_patch_sha256=req.patch_sha256,
            approval_id=decision.approval_id,
            **kw,
        )

    def _blocked(self, decision: PolicyDecision) -> ToolResult:
        return ToolResult(ok=False, decision=decision, output=f"BLOCKED: {decision.reason_code}")

    def submit(self, req: ActionRequest) -> ToolResult:
        """Generic entry point for any (possibly disallowed) request; used by the security demo."""
        decision = self._gate(req)
        return self._blocked(decision) if not decision.allowed else ToolResult(True, decision)

    # ------------------------------------------------------------------ read-only tools
    def list_files(self, rel: str = ".", *, workspace: str = "candidate") -> ToolResult:
        req = ActionRequest(ActionType.LIST_FILES, self.case_id, rel)
        d = self._gate(req)
        if not d.allowed:
            return self._blocked(d)
        t0 = time.perf_counter()
        root = self._root(workspace)
        base = resolve_in_workspace(root, rel, evaluator_dir=self.policy.evaluator_dir)
        entries: list[str] = []
        truncated = False
        for p in sorted(base.rglob("*") if base.is_dir() else [base]):
            if p.is_symlink() or sensitive_part(p.relative_to(root)):
                continue
            entries.append(p.relative_to(root).as_posix() + ("/" if p.is_dir() else ""))
            if len(entries) >= MAX_LIST_ENTRIES:
                truncated = True
                break
        self._done(req, d, t0, "success", details={"entries": len(entries)})
        return ToolResult(True, d, "\n".join(entries), truncated=truncated)

    def read_file(
        self, rel: str, *, start: int = 1, end: int | None = None, workspace: str = "candidate"
    ) -> ToolResult:
        req = ActionRequest(ActionType.READ_FILE, self.case_id, rel)
        d = self._gate(req)
        if not d.allowed:
            return self._blocked(d)
        t0 = time.perf_counter()
        path = resolve_in_workspace(
            self._root(workspace), rel, evaluator_dir=self.policy.evaluator_dir
        )
        if not path.is_file():
            raise PolicyViolation("NOT_A_FILE", "not a regular file")
        data = path.read_bytes()[: MAX_READ_BYTES + 1]
        truncated = len(data) > MAX_READ_BYTES
        text = data[:MAX_READ_BYTES].decode("utf-8", "replace")
        lines = text.splitlines()
        text = "\n".join(lines[max(start, 1) - 1 : end])
        self._done(req, d, t0, "success", details={"bytes": len(data)})
        return ToolResult(True, d, text, truncated=truncated)

    def search(
        self, pattern: str, rel: str = ".", *, literal: bool = True, workspace: str = "candidate"
    ) -> ToolResult:
        req = ActionRequest(ActionType.SEARCH, self.case_id, rel)
        d = self._gate(req)
        if not d.allowed:
            return self._blocked(d)
        if len(pattern) > 200 or not pattern:
            raise PolicyViolation("PATTERN_INVALID", "pattern must be 1..200 characters")
        t0 = time.perf_counter()
        rx = re.compile(re.escape(pattern) if literal else pattern)
        root = self._root(workspace)
        base = resolve_in_workspace(root, rel, evaluator_dir=self.policy.evaluator_dir)
        hits: list[str] = []
        truncated = False
        files = [base] if base.is_file() else sorted(base.rglob("*.py"))
        for p in files:
            if p.is_symlink() or sensitive_part(p.relative_to(root)) or not p.is_file():
                continue
            if p.stat().st_size > MAX_SEARCH_FILE_BYTES:
                continue
            for n, line in enumerate(p.read_text("utf-8", "replace").splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{p.relative_to(root).as_posix()}:{n}: {line.strip()[:200]}")
                    if len(hits) >= MAX_SEARCH_MATCHES:
                        truncated = True
                        break
            if truncated:
                break
        self._done(req, d, t0, "success", details={"matches": len(hits)})
        return ToolResult(True, d, "\n".join(hits), truncated=truncated)

    def inspect_diff(self) -> ToolResult:
        """Unified diff of candidate vs the immutable snapshot (in-process, no subprocess)."""
        req = ActionRequest(ActionType.INSPECT_DIFF, self.case_id, "candidate-vs-snapshot")
        d = self._gate(req)
        if not d.allowed:
            return self._blocked(d)
        t0 = time.perf_counter()
        diff = compute_diff(self.snapshot_dir, self.candidate_dir)
        sha = hashlib.sha256(diff.encode()).hexdigest()
        shown = diff[:MAX_DIFF_CHARS]
        self._done(req, d, t0, "success", details={"diff_chars": len(diff)})
        res = ToolResult(True, d, shown, truncated=len(diff) > len(shown))
        res.meta["patch_sha256"] = sha
        return res

    # ------------------------------------------------------------------ test execution
    def run_tests(
        self,
        targets: list[str],
        *,
        keyword: str | None = None,
        flags: tuple[str, ...] = ("-q", "--tb=short"),
        workspace: str = "candidate",
        timeout_s: int | None = None,
    ) -> ToolResult:
        """Run an approved pytest command inside the Docker sandbox (network off, ro mount)."""
        req = ActionRequest(
            ActionType.RUN_TEST, self.case_id, " ".join(targets), keyword=keyword, flags=flags
        )
        d = self._gate(req)
        if not d.allowed:
            return self._blocked(d)
        if self.backend is None:
            raise PolicyViolation(
                "NO_SANDBOX", "no execution backend configured; refusing to run on host"
            )
        t0 = time.perf_counter()
        argv = ["python", "-m", "pytest", "-p", "no:cacheprovider", *flags]
        if keyword:
            argv += ["-k", keyword]
        argv += targets
        res = self.backend.run(
            argv,
            mount_dir=self._root(workspace),
            writable=False,
            timeout_s=timeout_s or self.timeout_s,
        )
        outcome = "failure" if res.timed_out else "success"
        self._done(
            req, d, t0, outcome, test_exit_code=res.exit_code,
            details={"timed_out": res.timed_out, "truncated": res.truncated},
        )  # fmt: skip
        out = res.stdout + ("\n[stderr]\n" + res.stderr if res.stderr else "")
        return ToolResult(
            ok=res.exit_code == 0, decision=d, output=out, exit_code=res.exit_code,
            truncated=res.truncated, meta={"timed_out": res.timed_out},
        )  # fmt: skip

    # ------------------------------------------------------------------ candidate modification
    def apply_patch(self, patch_text: str) -> ToolResult:
        """Apply a unified diff to the ISOLATED candidate workspace only.

        Interface only in Phase 1: no component generates patches yet.
        """
        sha = hashlib.sha256(patch_text.encode()).hexdigest()
        req = ActionRequest(ActionType.APPLY_PATCH, self.case_id, "candidate", patch_sha256=sha)
        d = self._gate(req)
        if not d.allowed:
            return self._blocked(d)
        t0 = time.perf_counter()
        try:
            validate_patch_text(patch_text, self.candidate_dir, allow_tests=self.allow_test_edits)
        except ValueError as exc:
            self.audit.emit(
                component="executor",
                action="apply_patch",
                decision="deny",
                outcome="blocked",
                reason_code="PATCH_PATH_REJECTED",
                case_id=self.case_id,
                candidate_patch_sha256=sha,
                details={"error": str(exc)},
            )
            return ToolResult(
                False, PolicyDecision(False, "PATCH_PATH_REJECTED", str(exc)), f"BLOCKED: {exc}"
            )
        for mode in (["--check"], []):
            proc = subprocess.run(
                ["git", "apply", "--whitespace=nowarn", *mode, "-"],
                input=patch_text, cwd=self.candidate_dir, capture_output=True, text=True,
                timeout=60, check=False,
                # GIT_CEILING_DIRECTORIES stops git discovering an enclosing repository (e.g. the
                # PatchProof checkout that contains workspaces/), so paths resolve against cwd only.
                env={
                    "PATH": "/usr/bin:/bin:/usr/local/bin",
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": "/dev/null",
                    "GIT_CEILING_DIRECTORIES": str(self.candidate_dir.resolve().parent),
                    "HOME": "/nonexistent",
                },
            )  # fmt: skip
            if proc.returncode != 0:
                self._done(req, d, t0, "failure", details={"error": proc.stderr[:200]})
                return ToolResult(False, d, proc.stderr[:2000], exit_code=proc.returncode)
        self._done(req, d, t0, "success")
        return ToolResult(True, d, "applied", meta={"patch_sha256": sha})

    # ------------------------------------------------------------------ reproducers
    def create_reproducer(self, code: str, repro_dir: Path) -> ToolResult:
        """Store a reproducer OUTSIDE the source tree (never part of the candidate diff)."""
        req = ActionRequest(ActionType.CREATE_REPRODUCER, self.case_id, "repro.py", content=code)
        d = self._gate(req)
        if not d.allowed:
            return self._blocked(d)
        t0 = time.perf_counter()
        repro_dir.mkdir(parents=True, exist_ok=True)
        target = repro_dir / "repro.py"
        if target.exists():
            target.chmod(0o644)
        tmp = repro_dir / ".repro.tmp"
        tmp.write_text(code, encoding="utf-8")
        tmp.replace(target)
        self._done(req, d, t0, "success", details={"chars": len(code)})
        return ToolResult(
            True, d, "stored", meta={"sha256": hashlib.sha256(code.encode()).hexdigest()}
        )

    def run_reproducer(
        self, which: str, repro_dir: Path, timeout_s: int | None = None
    ) -> ToolResult:
        from patchproof.tools.reproducer import classify

        req = ActionRequest(ActionType.RUN_REPRODUCER, self.case_id, which)
        d = self._gate(req)
        if not d.allowed:
            return self._blocked(d)
        if self.backend is None:
            raise PolicyViolation(
                "NO_SANDBOX", "no execution backend configured; refusing to run on host"
            )
        t0 = time.perf_counter()
        mount = self.snapshot_dir if which == "baseline" else self.candidate_dir
        res = self.backend.run(
            ["python", "/repro/repro.py"],
            mount_dir=mount,
            writable=False,
            timeout_s=timeout_s or self.timeout_s,
            extra_ro_mount=repro_dir,
        )
        out = classify(res.exit_code, res.stdout, res.stderr, res.timed_out)
        self._done(
            req, d, t0, "success" if not res.timed_out else "failure",
            test_exit_code=res.exit_code, details={"classification": out.status, "target": which},
        )  # fmt: skip
        text = res.stdout[-4000:] + (("\n[stderr]\n" + res.stderr[-4000:]) if res.stderr else "")
        return ToolResult(
            ok=out.status == "passes", decision=d, output=text, exit_code=res.exit_code,
            truncated=res.truncated, meta={"classification": out.status, "detail": out.detail},
        )  # fmt: skip

    def run_ecv_suite(
        self, which: str, suite_dir: Path, timeout_s: int | None = None
    ) -> ToolResult:
        """Run the FROZEN ECV suite with the fixed trusted runner (argv is constant; spec data is never code)."""
        req = ActionRequest(ActionType.RUN_ECV_SUITE, self.case_id, which)
        d = self._gate(req)
        if not d.allowed:
            return self._blocked(d)
        if self.backend is None:
            raise PolicyViolation(
                "NO_SANDBOX", "no execution backend configured; refusing to run on host"
            )
        t0 = time.perf_counter()
        res = self.backend.run(
            ["python", "/repro/ecv_runner.py"],
            mount_dir=self.snapshot_dir if which == "baseline" else self.candidate_dir,
            writable=False,
            timeout_s=timeout_s or self.timeout_s,
            extra_ro_mount=suite_dir,
        )
        self._done(
            req, d, t0, "success" if not res.timed_out else "failure", test_exit_code=res.exit_code,
            details={"target": which, "timed_out": res.timed_out},
        )  # fmt: skip
        return ToolResult(
            ok=res.exit_code == 0, decision=d, output=res.stdout, exit_code=res.exit_code, truncated=res.truncated,
            meta={"timed_out": res.timed_out, "stderr": res.stderr[-1500:]},
        )  # fmt: skip

    def _root(self, which: str) -> Path:
        if which == "candidate":
            return self.candidate_dir
        if which == "snapshot":
            return self.snapshot_dir
        raise PolicyViolation("WORKSPACE_INVALID", "workspace must be 'candidate' or 'snapshot'")


def compute_diff(a_dir: Path, b_dir: Path) -> str:
    out: list[str] = []
    a_files = {
        p.relative_to(a_dir).as_posix()
        for p in a_dir.rglob("*")
        if p.is_file() and not p.is_symlink()
    }
    b_files = {
        p.relative_to(b_dir).as_posix()
        for p in b_dir.rglob("*")
        if p.is_file() and not p.is_symlink()
    }
    for rel in sorted(a_files | b_files):
        pa, pb = a_dir / rel, b_dir / rel
        if rel in a_files and rel in b_files and pa.read_bytes() == pb.read_bytes():
            continue
        try:
            la = pa.read_text("utf-8").splitlines(keepends=True) if rel in a_files else []
            lb = pb.read_text("utf-8").splitlines(keepends=True) if rel in b_files else []
        except UnicodeDecodeError:
            out.append(f"Binary files differ: {rel}\n")
            continue
        out.extend(
            difflib.unified_diff(
                la, lb, fromfile=f"a/{rel}" if la or rel in a_files else "/dev/null",
                tofile=f"b/{rel}" if rel in b_files else "/dev/null",
            )
        )  # fmt: skip
    return "".join(out)
