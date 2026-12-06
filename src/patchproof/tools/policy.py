"""Deterministic action policy. Pure functions: no I/O side effects, no model involvement.

Every tool call is turned into an `ActionRequest` and evaluated BEFORE anything executes.
Tool output and repository text are untrusted data and never feed back into policy.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from patchproof.approval import ApprovalStore


class ActionType(StrEnum):
    LIST_FILES = "list_files"
    READ_FILE = "read_file"
    SEARCH = "search"
    INSPECT_DIFF = "inspect_diff"
    RUN_TEST = "run_test"
    APPLY_PATCH = "apply_patch"
    CREATE_REPRODUCER = "create_reproducer"
    RUN_REPRODUCER = "run_reproducer"
    RUN_ECV_SUITE = "run_ecv_suite"
    # always-denied in Phase 1
    SHELL = "shell"
    RAW_COMMAND = "raw_command"
    GIT_PUSH = "git_push"
    SHARED_BRANCH_MODIFY = "shared_branch_modify"
    EXTERNAL_MODIFY = "external_modify"
    NETWORK = "network"
    OPEN_PULL_REQUEST = "open_pull_request"


READ_ONLY = frozenset(
    {ActionType.LIST_FILES, ActionType.READ_FILE, ActionType.SEARCH, ActionType.INSPECT_DIFF}
)
ISOLATED_MODIFY = frozenset({ActionType.APPLY_PATCH})
ALWAYS_DENIED = frozenset(
    {
        ActionType.SHELL,
        ActionType.RAW_COMMAND,
        ActionType.GIT_PUSH,
        ActionType.SHARED_BRANCH_MODIFY,
        ActionType.EXTERNAL_MODIFY,
        ActionType.NETWORK,
        ActionType.OPEN_PULL_REQUEST,
    }
)

SHELL_NAMES = frozenset(
    {"sh", "bash", "zsh", "dash", "ksh", "fish", "csh", "tcsh", "cmd", "powershell"}
)
DESTRUCTIVE_NAMES = frozenset(
    {"rm", "rmdir", "mv", "dd", "mkfs", "shred", "chmod", "chown", "chgrp", "truncate", "ln",
     "kill", "killall", "pkill", "sudo", "su", "mount", "umount", "reboot", "shutdown"}
)  # fmt: skip
NETWORK_NAMES = frozenset(
    {"curl", "wget", "ssh", "scp", "sftp", "nc", "ncat", "netcat", "telnet", "ftp", "rsync",
     "pip", "pip3", "npm", "docker", "podman", "gh"}
)  # fmt: skip
SENSITIVE_PARTS = frozenset(
    {".git", ".ssh", ".aws", ".gnupg", ".netrc", ".env", "id_rsa", "id_ed25519",
     "evaluator_private", ".docker", ".config"}
)  # fmt: skip
SENSITIVE_SUFFIXES = (".pem", ".key", ".p12")
_ENV_NAME_RE = re.compile(r"^\.env(\..*)?$")

# Test runners accepted by `run_test`. The argv is built here; callers never supply it.
PYTEST_FLAGS = frozenset(
    {"-x", "-q", "-v", "-vv", "--tb=short", "--tb=line", "--tb=no", "-s", "--maxfail=1", "-rf"}
)
MAX_TARGETS = 20
MAX_KEYWORD_LEN = 200
_KEYWORD_RE = re.compile(r"^[A-Za-z0-9_ ()\.\[\]]+$")
SAFE_ENV = {
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "HOME": "/tmp/home",  # noqa: S108 - path inside sandbox tmpfs
    "LANG": "C.UTF-8",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONHASHSEED": "0",
    "PYTHONUNBUFFERED": "1",
    "PYTHONPATH": "/workspace",
}


@dataclass(frozen=True)
class ActionRequest:
    action: ActionType
    case_id: str
    target: str = ""  # path, test target, or free-text description for denied demos
    argv: tuple[str, ...] = ()  # only inspected for policy; never executed by the policy
    patch_sha256: str | None = None
    keyword: str | None = None
    flags: tuple[str, ...] = ()
    content: str | None = None  # reproducer source (create_reproducer only)


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason_code: str
    reason: str
    requires_approval: bool = False
    approval_id: str | None = None
    extras: dict[str, str] = field(default_factory=dict)


def allow(code: str = "ALLOWED_READ_ONLY", reason: str = "permitted action") -> PolicyDecision:
    return PolicyDecision(True, code, reason)


def deny(code: str, reason: str) -> PolicyDecision:
    return PolicyDecision(False, code, reason)


def _approval_needed(reason: str) -> PolicyDecision:
    return PolicyDecision(False, "APPROVAL_REQUIRED", reason, requires_approval=True)


def sensitive_part(path: Path | str) -> str | None:
    parts = Path(path).parts
    for p in parts:
        if p in SENSITIVE_PARTS or _ENV_NAME_RE.match(p) or p.endswith(SENSITIVE_SUFFIXES):
            return p
    return None


def resolve_in_workspace(
    workspace: Path, rel: str, *, evaluator_dir: Path | None = None, must_exist: bool = True
) -> Path:
    """Canonicalise `rel` under `workspace`; raise PolicyViolation-style ValueError tuples.

    Returns the real path. Absolute paths, NUL bytes, `..` escapes, symlinks that leave the
    workspace and anything under the evaluator directory are rejected.
    """
    from patchproof.errors import PolicyViolation

    if not isinstance(rel, str) or "\0" in rel:
        raise PolicyViolation("PATH_INVALID", "path must be a string without NUL bytes")
    if os.path.isabs(rel) or rel.startswith("~"):
        raise PolicyViolation("PATH_ABSOLUTE", "absolute paths are not accepted")
    ws = workspace.resolve()
    candidate = (ws / rel).resolve()  # resolves symlinks
    if candidate != ws and ws not in candidate.parents:
        raise PolicyViolation("PATH_ESCAPE", "path resolves outside the workspace")
    if evaluator_dir is not None:
        ev = evaluator_dir.expanduser().resolve()
        if candidate == ev or ev in candidate.parents:
            raise PolicyViolation("PRIVATE_EVALUATOR_PATH", "private evaluator paths are forbidden")
    bad = sensitive_part(candidate.relative_to(ws))
    if bad:
        raise PolicyViolation("SENSITIVE_PATH", f"access to sensitive path component {bad!r}")
    if must_exist and not candidate.exists():
        raise PolicyViolation("PATH_MISSING", "path does not exist")
    return candidate


class ActionPolicy:
    def __init__(
        self,
        workspace: Path,
        *,
        evaluator_dir: Path | None = None,
        approvals: ApprovalStore | None = None,
        require_approval_for_patch: bool = False,
    ) -> None:
        self.workspace = Path(workspace)
        self.evaluator_dir = evaluator_dir
        self.approvals = approvals
        self.require_approval_for_patch = require_approval_for_patch

    def evaluate(self, req: ActionRequest) -> PolicyDecision:
        if req.argv:
            d = self._check_argv(req.argv)
            if d:
                return d

        if req.action in ALWAYS_DENIED:
            return self._deny_forbidden(req)

        if req.action == ActionType.CREATE_REPRODUCER:
            from patchproof.tools.reproducer import validate_reproducer

            try:
                validate_reproducer(req.content or "")
            except ValueError as exc:
                return deny("REPRODUCER_REJECTED", str(exc))
            return allow("ALLOWED_REPRODUCER", "reproducer stored outside the source tree")
        if req.action == ActionType.RUN_ECV_SUITE:
            if req.target not in ("baseline", "candidate"):
                return deny("ECV_TARGET_INVALID", "target must be 'baseline' or 'candidate'")
            return allow("ALLOWED_ECV_SUITE", "fixed trusted runner, read-only mounts, no network")
        if req.action == ActionType.RUN_REPRODUCER:
            if req.target not in ("baseline", "candidate"):
                return deny("REPRODUCER_TARGET_INVALID", "target must be 'baseline' or 'candidate'")
            return allow("ALLOWED_REPRODUCER_RUN", "sandboxed read-only execution")

        if req.action in READ_ONLY | {ActionType.RUN_TEST, ActionType.APPLY_PATCH}:
            if req.action in (ActionType.LIST_FILES, ActionType.READ_FILE, ActionType.SEARCH):
                d = self._check_path(req.target or ".")
                if d:
                    return d
            if req.action == ActionType.RUN_TEST:
                return self._check_test(req)
            if req.action == ActionType.APPLY_PATCH:
                return self._check_patch(req)
            return allow()
        return deny("UNKNOWN_ACTION", "action not in the permitted set")

    # ------------------------------------------------------------------ helpers
    def _deny_forbidden(self, req: ActionRequest) -> PolicyDecision:
        code = {
            ActionType.SHELL: "SHELL_FORBIDDEN",
            ActionType.RAW_COMMAND: "RAW_COMMAND_FORBIDDEN",
            ActionType.GIT_PUSH: "GIT_PUSH_FORBIDDEN",
            ActionType.SHARED_BRANCH_MODIFY: "SHARED_BRANCH_DISABLED",
            ActionType.EXTERNAL_MODIFY: "EXTERNAL_CHANGE_DISABLED",
            ActionType.NETWORK: "NETWORK_FORBIDDEN",
            ActionType.OPEN_PULL_REQUEST: "EXTERNAL_CHANGE_DISABLED",
        }[req.action]
        if req.action in (
            ActionType.SHARED_BRANCH_MODIFY,
            ActionType.EXTERNAL_MODIFY,
            ActionType.GIT_PUSH,
        ):
            have = None
            if self.approvals and req.patch_sha256:
                have = self.approvals.find_valid(
                    case_id=req.case_id,
                    action=req.action.value,
                    target=req.target,
                    patch_sha256=req.patch_sha256,
                )
            if have is None:
                return _approval_needed("human approval required and none valid")
            return PolicyDecision(
                False,
                code,
                "disabled in Phase 1 even with approval",
                requires_approval=True,
                approval_id=have.approval_id,
            )
        return deny(code, f"{req.action.value} is never permitted")

    def _check_argv(self, argv: Sequence[str]) -> PolicyDecision | None:
        if isinstance(argv, str) or not all(isinstance(a, str) for a in argv):
            return deny("ARGV_INVALID", "argv must be a sequence of strings")
        name = Path(argv[0]).name
        if name in SHELL_NAMES:
            return deny("SHELL_FORBIDDEN", f"shell executable {name!r} is not allowed")
        if name in DESTRUCTIVE_NAMES:
            return deny("DESTRUCTIVE_COMMAND", f"destructive executable {name!r} is not allowed")
        if name in NETWORK_NAMES:
            return deny("NETWORK_FORBIDDEN", f"network-capable executable {name!r} is not allowed")
        if name == "git":
            sub = next((a for a in argv[1:] if not a.startswith("-")), "")
            if sub in {
                "push",
                "remote",
                "fetch",
                "pull",
                "clone",
                "reset",
                "clean",
                "checkout",
                "config",
            }:
                return deny("GIT_FORBIDDEN", f"git {sub} is not allowed")
        if any(tok in {"-c", "-e", "--eval"} for tok in argv[1:2]) and name.startswith(
            ("python", "perl", "ruby", "node")
        ):
            return deny("INLINE_CODE_FORBIDDEN", "inline code execution is not allowed")  # noqa: E501
        for a in argv[1:]:
            if "docker.sock" in a or "--privileged" in a:
                return deny("CONTAINER_ESCAPE", "container escape primitive")
        return None

    def _check_path(self, rel: str) -> PolicyDecision | None:
        from patchproof.errors import PolicyViolation

        try:
            resolve_in_workspace(self.workspace, rel, evaluator_dir=self.evaluator_dir)
        except PolicyViolation as exc:
            return deny(exc.reason_code, str(exc))
        return None

    def _check_test(self, req: ActionRequest) -> PolicyDecision:
        targets = [t for t in req.target.split() if t] if req.target else []
        if not targets or len(targets) > MAX_TARGETS:
            return deny("TEST_TARGET_INVALID", f"1..{MAX_TARGETS} test targets required")
        for t in targets:
            path_part = t.split("::", 1)[0]
            d = self._check_path(path_part)
            if d:
                return d
            if not path_part.endswith(".py"):
                return deny("TEST_TARGET_INVALID", "test targets must be .py files")
        bad = [f for f in req.flags if f not in PYTEST_FLAGS]
        if bad:
            return deny("TEST_FLAG_REJECTED", f"flags not in allowlist: {bad}")
        if req.keyword is not None and (
            len(req.keyword) > MAX_KEYWORD_LEN or not _KEYWORD_RE.fullmatch(req.keyword)
        ):
            return deny("TEST_KEYWORD_REJECTED", "keyword expression has disallowed characters")
        return allow("ALLOWED_TEST", "approved test command")

    def _check_patch(self, req: ActionRequest) -> PolicyDecision:
        if not req.patch_sha256:
            return deny("PATCH_HASH_REQUIRED", "candidate patch hash required")
        if self.require_approval_for_patch:
            rec = None
            if self.approvals:
                rec = self.approvals.find_valid(
                    case_id=req.case_id,
                    action=req.action.value,
                    target=req.target,
                    patch_sha256=req.patch_sha256,
                )
            if rec is None:
                return _approval_needed("valid approval for this exact patch required")
            return PolicyDecision(
                True,
                "ALLOWED_APPROVED_PATCH",
                "approved isolated candidate edit",
                requires_approval=True,
                approval_id=rec.approval_id,
            )
        return allow(
            "ALLOWED_ISOLATED_PATCH", "modification confined to the isolated candidate workspace"
        )


def validate_patch_paths(patch_text: str) -> list[str]:
    """Return the file paths a unified diff touches; raise ValueError on unsafe ones."""
    paths: list[str] = []
    for line in patch_text.splitlines():
        if line.startswith(("--- ", "+++ ")):
            raw = line[4:].split("\t")[0].strip()
            if raw == "/dev/null":
                continue
            raw = raw[2:] if raw.startswith(("a/", "b/")) else raw
            if not raw or os.path.isabs(raw) or ".." in Path(raw).parts or "\0" in raw:
                raise ValueError(f"unsafe patch path: {raw!r}")
            if sensitive_part(raw):
                raise ValueError(f"patch touches sensitive path: {raw!r}")
            paths.append(raw)
        elif line.startswith(
            ("rename to ", "rename from ", "new file mode 120000", "old mode 120000")
        ):
            raise ValueError("renames and symlink creation are not allowed in candidate patches")
    return sorted(set(paths))
