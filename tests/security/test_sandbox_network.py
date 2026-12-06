"""Network isolation of the real Docker sandbox. Skips are reported as BLOCKED, never success."""

import subprocess
import uuid

import pytest

from patchproof.config import Settings
from patchproof.tools.docker_backend import (
    DockerBackend,
    build_docker_argv,
    docker_available,
    image_present,
)
from tests.conftest import blocked

pytestmark = [pytest.mark.docker, pytest.mark.integration]


def _require_sandbox():
    ok, why = docker_available()
    if not ok:
        blocked(f"Docker unavailable: {why}")
    image = Settings(_env_file=None).sandbox_image
    if not image_present(image):
        blocked(f"sandbox image {image} not built (run `patchproof sandbox build`)")
    return image


def test_sandbox_has_no_network(tmp_path):
    image = _require_sandbox()
    ws = tmp_path / "ws" / "c"
    ws.mkdir(parents=True)
    backend = DockerBackend(image, workspace_root=tmp_path / "ws")
    code = (
        "import socket,sys\n"
        "s=socket.socket(); s.settimeout(3)\n"
        "try:\n    s.connect(('1.1.1.1',53)); print('CONNECTED'); sys.exit(0)\n"
        "except OSError as e:\n    print('NO_NETWORK', type(e).__name__); sys.exit(7)\n"
    )
    (ws / "net.py").write_text(code)
    res = backend.run(["python", "net.py"], mount_dir=ws, writable=False, timeout_s=60)
    assert "CONNECTED" not in res.stdout and "NO_NETWORK" in res.stdout and res.exit_code == 7


def test_sandbox_is_nonroot_readonly_and_has_no_secrets(tmp_path, monkeypatch):
    image = _require_sandbox()
    monkeypatch.setenv("SIE_API_KEY", "sk-sie-SANDBOXLEAK123456")
    ws = tmp_path / "ws" / "c"
    ws.mkdir(parents=True)
    (ws / "probe.py").write_text(
        "import os,sys\n"
        "print('uid', os.getuid())\n"
        "print('env', sorted(k for k in os.environ if 'KEY' in k or 'TOKEN' in k))\n"
        "print('home_mount', os.path.exists('/Users'))\n"
        "print('docker_sock', os.path.exists('/var/run/docker.sock'))\n"
        "try:\n    open('/workspace/x','w'); print('WROTE_RO')\nexcept OSError: print('RO_OK')\n"
    )
    backend = DockerBackend(image, workspace_root=tmp_path / "ws")
    res = backend.run(["python", "probe.py"], mount_dir=ws, writable=False, timeout_s=60)
    out = res.stdout  # GPG_KEY is the public Python release key id baked into the base image
    assert (
        "uid 65534" in out
        and "env []" in out.replace("['GPG_KEY']", "[]")
        and "home_mount False" in out
    )
    assert "docker_sock False" in out and "RO_OK" in out and "WROTE_RO" not in out
    assert "SANDBOXLEAK" not in out + res.stderr


def test_sandbox_timeout_kills_container(tmp_path):
    image = _require_sandbox()
    ws = tmp_path / "ws" / "c"
    ws.mkdir(parents=True)
    (ws / "sleep.py").write_text("import time\ntime.sleep(120)\n")
    backend = DockerBackend(image, workspace_root=tmp_path / "ws")
    res = backend.run(["python", "sleep.py"], mount_dir=ws, writable=False, timeout_s=3)
    assert res.timed_out and res.exit_code is None
    names = subprocess.run(
        ["docker", "ps", "-q", "--filter", "name=pp-"], capture_output=True, text=True
    ).stdout
    assert names.strip() == ""


def test_sandbox_output_bounded(tmp_path):
    image = _require_sandbox()
    ws = tmp_path / "ws" / "c"
    ws.mkdir(parents=True)
    (ws / "spam.py").write_text("print('x'*1000)\n" * 500)
    backend = DockerBackend(image, workspace_root=tmp_path / "ws")
    res = backend.run(["python", "spam.py"], mount_dir=ws, writable=False, timeout_s=60)
    assert res.truncated and len(res.stdout) <= 64 * 1024


def test_unique_container_names():
    a = build_docker_argv(
        ["x"],
        image="i",
        mount_dir=__import__("pathlib").Path("/tmp"),
        writable=False,
        container_name=f"pp-{uuid.uuid4().hex[:6]}",
    )  # noqa: S108
    assert a[a.index("--name") + 1].startswith("pp-")
