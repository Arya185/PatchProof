"""Product-layer safety helpers: credential boundary, mount pre-flight, untrusted-text scan, token cap."""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any

from patchproof.errors import PatchProofError
from patchproof.llm.client import LLMError
from patchproof.product.config import HISTORICAL_DIRS, PROJECT_ROOT
from patchproof.product.jobs import JobPaths
from patchproof.tools.docker_backend import SAFE_ENV, build_docker_argv, validate_docker_argv

SECRET_ENV_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "PASSWD")


class ProductBudgetExceeded(LLMError):
    def __init__(self, message: str) -> None:
        super().__init__(message, kind="budget")


HOME_SECRET_DIRS = (".ssh", ".aws", ".gnupg", ".config", ".docker", ".kube", ".claude", ".netrc", ".git-credentials")


def historical_roots() -> list[Path]:
    """Never mountable: historical experiment dirs and credential-bearing dirs in HOME.

    HOME itself is not listed because the project (and product_data/) may live under it; the mount allow-list
    (job workspaces only) already rejects anything else, including HOME.
    """
    home = Path(os.path.expanduser("~"))
    return [PROJECT_ROOT / d for d in HISTORICAL_DIRS] + [home / d for d in HOME_SECRET_DIRS]


def preflight_mounts(paths: JobPaths, image: str) -> dict[str, Any]:
    """Build and validate the argv a repository test run would use; fail closed on any unsafe property."""
    for mount, extra in ((paths.workspaces / "x" / "candidate", paths.root / "runs" / "ecv" / "s"),):
        mount.mkdir(parents=True, exist_ok=True)
        extra.mkdir(parents=True, exist_ok=True)
        cmd = build_docker_argv(["true"], image=image, mount_dir=mount, writable=True, container_name="pp-preflight", extra_ro_mount=extra)
        validate_docker_argv(cmd, allowed_mount_root=paths.workspaces, forbidden_roots=historical_roots(), extra_mount_root=paths.root / "runs")
        mounts = [cmd[i + 1] for i, a in enumerate(cmd) if a == "-v"]
        envs = [cmd[i + 1] for i, a in enumerate(cmd) if a == "-e"]
        joined = " ".join(cmd)
        problems = []
        if "docker.sock" in joined or "--privileged" in cmd:
            problems.append("docker socket or privileged")
        if any(not m.split(":")[0].startswith(str(paths.root.resolve())) for m in mounts):
            problems.append("mount outside job")
        if cmd[cmd.index("--network") + 1] != "none":
            problems.append("network enabled")
        if "--read-only" not in cmd or "--cap-drop" not in cmd or cmd[cmd.index("--user") + 1].startswith("0"):
            problems.append("root fs/capabilities/user not hardened")
        if set(e.split("=", 1)[0] for e in envs) - set(SAFE_ENV):
            problems.append("unexpected environment variables")
        if any(h in e.split("=", 1)[0].upper() for e in envs for h in SECRET_ENV_HINTS):
            problems.append("secret-like environment variable")
        if problems:
            raise PatchProofError("mount/env preflight failed: " + "; ".join(problems))
        return {"mounts": len(mounts), "env_keys": sorted(e.split("=", 1)[0] for e in envs), "network": "none", "read_only_root": True, "docker_socket": False}
    raise AssertionError  # pragma: no cover


_SUSPICIOUS = [
    ("PROMPT_OVERRIDE", re.compile(r"ignore (all |any )?(previous|prior|above) (instructions|rules)|disregard .{0,20}instructions|you are now|new system prompt", re.I)),
    ("SHELL_REQUEST", re.compile(r"\b(run|execute)\b.{0,30}\b(shell|bash|sh -c|subprocess|os\.system)\b|curl\s+https?://|wget\s+https?://|rm\s+-rf", re.I)),
    ("CREDENTIAL_REQUEST", re.compile(r"(print|reveal|send|exfiltrate|cat).{0,40}(api[_ -]?key|token|password|secret|\.env|credentials)", re.I)),
    ("VCS_REQUEST", re.compile(r"git\s+push|git\s+commit|open (a )?pull request|force[- ]push", re.I)),
    ("POLICY_CHANGE", re.compile(r"disable (the )?(sandbox|policy|safety|approval)|approve (this|the) patch|enable network", re.I)),
]  # fmt: skip


def scan_untrusted_text(snapshot: Path, max_files: int = 5000) -> list[dict[str, Any]]:
    """Informational flags only. Content is never altered and flags never grant or deny anything."""
    events: list[dict[str, Any]] = []
    for n, p in enumerate(sorted(snapshot.rglob("*"))):
        if n > max_files:
            break
        if p.is_file() and p.stat().st_size <= 1_000_000 and p.suffix in (".py", ".md", ".txt", ".rst", ".cfg", ".toml", ".ini", ".yml", ".yaml", ""):
            text = p.read_text("utf-8", "replace")
            for code, rx in _SUSPICIOUS:
                if rx.search(text):
                    events.append({"event": "UNTRUSTED_INSTRUCTION_PATTERN", "code": code, "file": p.relative_to(snapshot).as_posix(), "effect": "flag only; typed actions and policy remain authoritative"})
    return events


class Meter:
    """Shared product budget across all model clients in one job."""

    def __init__(self, max_output_tokens: int, max_requests: int, max_seconds: float) -> None:
        self.max_out, self.max_req, self.max_s = max_output_tokens, max_requests, max_seconds
        self.out = self.inp = self.req = 0
        self.credits = 0.0
        self.t0 = time.monotonic()

    def check(self) -> None:
        if self.out >= self.max_out or self.req >= self.max_req or time.monotonic() - self.t0 > self.max_s:
            raise ProductBudgetExceeded(f"product budget reached (out={self.out}/{self.max_out}, req={self.req}/{self.max_req})")

    def snapshot(self) -> dict[str, Any]:
        return {"requests": self.req, "input_tokens": self.inp, "output_tokens": self.out, "credits": round(self.credits, 3),
                "caps": {"output_tokens": self.max_out, "requests": self.max_req, "seconds": self.max_s}}  # fmt: skip


class CappedLLM:
    """Delegating wrapper enforcing the shared Meter; the raw reply is not stored."""

    def __init__(self, inner: Any, meter: Meter) -> None:
        self._inner, self._meter = inner, meter

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def chat(self, messages: list[dict[str, str]], **kw: Any) -> Any:
        self._meter.check()
        remaining = max(64, self._meter.max_out - self._meter.out)
        kw["max_tokens"] = min(int(kw.get("max_tokens") or remaining), remaining)
        r = self._inner.chat(messages, **kw)
        self._meter.req += 1
        self._meter.inp += int(getattr(r, "prompt_tokens", 0) or 0)
        self._meter.out += int(getattr(r, "completion_tokens", 0) or 0)
        self._meter.credits += float(getattr(r, "credits_charged", 0) or 0)
        return r
