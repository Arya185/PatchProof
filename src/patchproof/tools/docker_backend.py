"""Docker execution backend for the repair sandbox.

Controls applied to every container: no network, non-root user, all capabilities dropped,
no-new-privileges, read-only root filesystem, pid/memory/cpu limits, a tmpfs for scratch,
a single bind mount of the case workspace, and an explicit minimal environment (no API keys,
no host home directory, no Docker socket, no private evaluator mount).
"""

from __future__ import annotations

import shutil
import subprocess  # noqa: S404
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from patchproof.errors import PolicyViolation
from patchproof.tools.policy import SAFE_ENV

MAX_OUTPUT_BYTES = 64 * 1024
CONTAINER_WORKDIR = "/workspace"
REPRO_MOUNT = "/repro"
FORBIDDEN_FLAGS = frozenset(
    {"--privileged", "--pid=host", "--network=host", "--net=host", "--ipc=host", "--userns=host"}
)
FORBIDDEN_SUBSTRINGS = ("docker.sock", "--env-file", "--cap-add", "--device", "--volumes-from")


@dataclass(frozen=True)
class ExecResult:
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool
    truncated: bool
    duration_ms: float


class ExecutionBackend(Protocol):
    def run(
        self,
        argv: list[str],
        *,
        mount_dir: Path,
        writable: bool,
        timeout_s: int,
        extra_ro_mount: Path | None = None,
    ) -> ExecResult: ...


def build_docker_argv(
    argv: list[str],
    *,
    image: str,
    mount_dir: Path,
    writable: bool,
    container_name: str,
    extra_ro_mount: Path | None = None,
    memory: str = "2g",
    cpus: str = "2",
    pids: int = 256,
    user: str = "65534:65534",
) -> list[str]:
    mode = "rw" if writable else "ro"
    cmd = [
        "docker", "run", "--rm", "--name", container_name,
        "--network", "none",
        "--user", user,
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--read-only",
        "--tmpfs", "/tmp:rw,nosuid,size=256m",  # noqa: S108
        "--memory", memory, "--memory-swap", memory,
        "--cpus", cpus,
        "--pids-limit", str(pids),
        "--ulimit", "nofile=1024:1024",
        "-v", f"{mount_dir.resolve()}:{CONTAINER_WORKDIR}:{mode}",
    ]  # fmt: skip
    if extra_ro_mount is not None:
        cmd += ["-v", f"{extra_ro_mount.resolve()}:{REPRO_MOUNT}:ro"]
    cmd += ["--workdir", CONTAINER_WORKDIR]
    for key, value in SAFE_ENV.items():
        cmd += ["-e", f"{key}={value}"]
    cmd += [image, *argv]
    return cmd


def validate_docker_argv(
    cmd: list[str],
    *,
    allowed_mount_root: Path,
    forbidden_roots: list[Path],
    extra_mount_root: Path | None = None,
) -> None:
    """Static guard run before every container start (and unit-tested)."""
    joined = " ".join(cmd)
    for flag in FORBIDDEN_FLAGS:
        if flag in cmd:
            raise PolicyViolation("PRIVILEGED_CONTAINER", f"flag {flag} is forbidden")
    for sub in FORBIDDEN_SUBSTRINGS:
        if sub in joined:
            raise PolicyViolation("CONTAINER_ESCAPE", f"{sub} is forbidden")
    if "--network" not in cmd or cmd[cmd.index("--network") + 1] != "none":
        raise PolicyViolation("NETWORK_FORBIDDEN", "container network must be 'none'")
    if "ALL" not in cmd[cmd.index("--cap-drop") + 1 :][:1]:
        raise PolicyViolation("CAPABILITIES", "all capabilities must be dropped")
    if "no-new-privileges" not in joined:
        raise PolicyViolation("NO_NEW_PRIVS", "no-new-privileges required")
    user = cmd[cmd.index("--user") + 1] if "--user" in cmd else "0"
    if user.split(":")[0] in {"0", "root"}:
        raise PolicyViolation("ROOT_USER", "container must not run as root")
    mounts = [cmd[i + 1] for i, a in enumerate(cmd) if a == "-v"]
    primary = [m for m in mounts if m.split(":")[1] == CONTAINER_WORKDIR]
    extra = [m for m in mounts if m.split(":")[1] == REPRO_MOUNT]
    if len(primary) != 1 or len(mounts) != len(primary) + len(extra) or len(extra) > 1:
        raise PolicyViolation(
            "MOUNTS", "exactly one workspace mount (+ optional read-only /repro) permitted"
        )
    roots = [(primary[0], allowed_mount_root)]
    if extra:
        if not extra[0].endswith(":ro") or extra_mount_root is None:
            raise PolicyViolation(
                "MOUNTS", "/repro mount must be read-only and within the runs root"
            )
        roots.append((extra[0], extra_mount_root))
    for mount, root_dir in roots:
        src = Path(mount.split(":")[0]).resolve()
        root = root_dir.resolve()
        if src != root and root not in src.parents:
            raise PolicyViolation(
                "MOUNT_OUTSIDE_WORKSPACE", "mount source outside its permitted root"
            )
        for bad in forbidden_roots:
            b = bad.expanduser().resolve()
            if src == b or b in src.parents or src in b.parents:
                raise PolicyViolation("MOUNT_FORBIDDEN", "mount overlaps a forbidden directory")
    envs = [cmd[i + 1] for i, a in enumerate(cmd) if a == "-e"]
    for e in envs:
        key = e.split("=", 1)[0]
        if key not in SAFE_ENV:
            raise PolicyViolation("ENV_FORBIDDEN", f"environment variable {key} not allowed")


def docker_available() -> tuple[bool, str]:
    if not shutil.which("docker"):
        return False, "docker CLI not found"
    try:
        p = subprocess.run(  # noqa: S603
            ["docker", "info", "--format", "{{.ServerVersion}}"],  # noqa: S607
            capture_output=True, text=True, timeout=20, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return False, "docker info timed out"
    if p.returncode != 0:
        return False, f"docker daemon unreachable: {p.stderr.strip()[:120]}"
    return True, f"server {p.stdout.strip()}"


def image_present(image: str) -> bool:
    p = subprocess.run(  # noqa: S603
        ["docker", "image", "inspect", image],  # noqa: S607
        capture_output=True, check=False, timeout=30,
    )  # fmt: skip
    return p.returncode == 0


def _drain(stream, sink: bytearray, cap: int, flag: list[bool]) -> None:  # noqa: ANN001
    for chunk in iter(lambda: stream.read(4096), b""):
        room = cap - len(sink)
        if room > 0:
            sink.extend(chunk[:room])
        if len(chunk) > room:
            flag[0] = True


class DockerBackend:
    def __init__(
        self,
        image: str,
        *,
        workspace_root: Path,
        forbidden_roots: list[Path] | None = None,
        extra_mount_root: Path | None = None,
    ) -> None:
        self.extra_mount_root = extra_mount_root
        self.image = image
        self.workspace_root = Path(workspace_root)
        self.forbidden_roots = forbidden_roots or []

    def run(
        self,
        argv: list[str],
        *,
        mount_dir: Path,
        writable: bool,
        timeout_s: int,
        extra_ro_mount: Path | None = None,
    ) -> ExecResult:
        name = f"pp-{uuid.uuid4().hex[:12]}"
        cmd = build_docker_argv(
            argv,
            image=self.image,
            mount_dir=mount_dir,
            writable=writable,
            container_name=name,
            extra_ro_mount=extra_ro_mount,
        )
        validate_docker_argv(
            cmd,
            allowed_mount_root=self.workspace_root,
            forbidden_roots=self.forbidden_roots,
            extra_mount_root=self.extra_mount_root,
        )
        t0 = time.perf_counter()
        proc = subprocess.Popen(  # noqa: S603
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL
        )
        out, err = bytearray(), bytearray()
        flag = [False]
        threads = [
            threading.Thread(
                target=_drain, args=(proc.stdout, out, MAX_OUTPUT_BYTES, flag), daemon=True
            ),
            threading.Thread(
                target=_drain, args=(proc.stderr, err, MAX_OUTPUT_BYTES, flag), daemon=True
            ),
        ]
        for t in threads:
            t.start()
        timed_out = False
        try:
            proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            subprocess.run(  # noqa: S603
                ["docker", "kill", name],
                capture_output=True,
                check=False,
                timeout=30,  # noqa: S607
            )
            proc.kill()
            proc.wait()
        for t in threads:
            t.join(timeout=5)
        return ExecResult(
            exit_code=None if timed_out else proc.returncode,
            stdout=out.decode("utf-8", "replace"),
            stderr=err.decode("utf-8", "replace"),
            timed_out=timed_out,
            truncated=flag[0],
            duration_ms=round((time.perf_counter() - t0) * 1000, 2),
        )


SANDBOX_DOCKERFILE = """\
FROM python:3.9-slim
RUN pip install --no-cache-dir mpmath==1.3.0 pytest==7.4.4 \\
 && useradd -u 65534 -M -s /usr/sbin/nologin sandbox || true
WORKDIR /workspace
"""


def build_sandbox_image(image: str) -> None:
    """Trusted operation (needs network at build time only)."""
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "Dockerfile").write_text(SANDBOX_DOCKERFILE)
        subprocess.run(  # noqa: S603
            ["docker", "build", "-t", image, d],  # noqa: S607
            check=True, timeout=1200,
        )  # fmt: skip
