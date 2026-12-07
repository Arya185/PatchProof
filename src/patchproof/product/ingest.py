"""Safe acquisition of public GitHub repositories into an immutable, job-scoped snapshot.

Trust boundaries: acquisition (this module) runs only git with a hardened environment and never executes
repository code; the resulting snapshot is later used by the sandbox only. User input never reaches git
as a URL: it is parsed, validated, and a canonical remote is rebuilt internally.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from patchproof.errors import PatchProofError
from patchproof.prepare import Preparer, snapshot_checksum
from patchproof.product.case_factory import ProductCase
from patchproof.product.config import ProductConfig
from patchproof.product.jobs import JobPaths, new_job_id

_OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")
_SHA40 = re.compile(r"^[0-9a-f]{40}$")
GITHUB_HOST = "github.com"


class IngestError(PatchProofError):
    """Rejected input or violated limit; `code` is a stable machine-readable reason."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


@dataclass(frozen=True)
class RepoRef:
    owner: str
    name: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def canonical_remote(self) -> str:
        return f"https://{GITHUB_HOST}/{self.owner}/{self.name}.git"


def parse_github_url(url: str) -> RepoRef:
    """Accept only https://github.com/<owner>/<repo>[.git] (optional trailing slash)."""
    if not isinstance(url, str) or not url or len(url) > 200 or any(c in url for c in " \t\r\n\0\\@?#%"):
        raise IngestError("URL_INVALID", "unexpected characters")
    m = re.fullmatch(r"https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?", url)
    if not m:  # wrong scheme, host (incl. spoofing/ports/credentials), extra path segments
        raise IngestError("URL_NOT_CANONICAL_GITHUB", "expected https://github.com/<owner>/<repo>")
    owner, name = m.groups()
    if not _OWNER.fullmatch(owner) or not _NAME.fullmatch(name) or name in (".", "..") or name.startswith("-") or name.endswith(".git"):
        raise IngestError("REPO_NAME_INVALID")
    return RepoRef(owner, name)


def validate_ref(ref: str | None) -> str | None:
    """Branch/tag name or full 40-hex commit. Never starts with '-', no traversal or reflog syntax."""
    if ref is None or ref == "":
        return None
    if _SHA40.fullmatch(ref):
        return ref
    if not _REF.fullmatch(ref) or ".." in ref or "//" in ref or ref.endswith(("/", ".", ".lock")) or "@{" in ref or "/." in ref:
        raise IngestError("REF_INVALID")
    return ref


def _is_public(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    return not (a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast or a.is_unspecified)


def check_destination(resolver: Callable[[str], list[str]] | None = None) -> None:
    """Fail closed if github.com resolves to a non-public address (DNS tampering / SSRF)."""
    res = resolver or (lambda h: sorted({i[4][0] for i in socket.getaddrinfo(h, 443, proto=socket.IPPROTO_TCP)}))
    try:
        ips = res(GITHUB_HOST)
    except OSError as exc:
        raise IngestError("DNS_FAILED", str(exc)[:100]) from None
    if not ips or not all(_is_public(i) for i in ips):
        raise IngestError("DESTINATION_NOT_PUBLIC")


def hardened_git_env(home: Path, protocols: str) -> dict[str, str]:
    """No user config, no credential helpers, no prompts; only the listed protocols."""
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home), "XDG_CONFIG_HOME": str(home),
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/usr/bin/false", "SSH_ASKPASS": "/usr/bin/false",
        "GIT_ALLOW_PROTOCOL": protocols, "GIT_PROTOCOL_FROM_USER": "0", "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_NO_REPLACE_OBJECTS": "1", "LANG": "C",
    }  # fmt: skip


_SAFE_CFG = [
    "-c", "core.hooksPath=/dev/null", "-c", "credential.helper=", "-c", "http.followRedirects=false",
    "-c", "protocol.version=2", "-c", "submodule.recurse=false", "-c", "core.fsmonitor=false",
    "-c", "filter.lfs.required=false", "-c", "core.symlinks=false", "-c", "fetch.fsckObjects=true",
]  # fmt: skip


def _dir_bytes(path: Path) -> int:
    total = 0
    for dp, _dn, fn in os.walk(path):
        for f in fn:
            try:
                total += (Path(dp) / f).lstat().st_size
            except OSError:
                pass
    return total


def run_git(args: list[str], *, env: dict[str, str], timeout_s: float, watch: Path | None = None, max_bytes: int | None = None,
            cwd: Path | None = None) -> str:  # noqa: ANN001
    """argv-only git with a wall-clock timeout and (optionally) a live size cap on `watch`."""
    proc = subprocess.Popen(  # noqa: S603
        ["git", *_SAFE_CFG, *args], env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )  # fmt: skip
    t0 = time.monotonic()
    try:
        while True:
            try:
                out, err = proc.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() - t0 > timeout_s:
                    proc.kill()
                    proc.communicate()
                    raise IngestError("ACQUISITION_TIMEOUT") from None
                if watch is not None and max_bytes is not None and watch.exists() and _dir_bytes(watch) > max_bytes:
                    proc.kill()
                    proc.communicate()
                    raise IngestError("REPO_TOO_LARGE", "limit hit during acquisition") from None
    finally:
        if proc.poll() is None:
            proc.kill()
    if proc.returncode != 0:
        raise IngestError("GIT_FAILED", err.decode("utf-8", "replace")[:200])
    return out.decode("utf-8", "replace").strip()


class HardenedPreparer(Preparer):
    """Preparer whose git calls use the hardened env/config (no user HOME or global config, no hooks).

    Only the three git-touching methods are overridden; snapshot manifest/readonly/candidate logic is the
    unchanged parent implementation. The commit is already in the job's object store (fetched by Acquirer).
    """

    def __init__(self, paths: JobPaths, protocols: str, timeout_s: int) -> None:
        super().__init__(paths.trusted, paths.workspaces)
        self._env, self._timeout = hardened_git_env(paths.home, protocols), timeout_s

    def fetch_commit(self, case, remote=None):  # noqa: ANN001, ANN201
        self.verify_commit(case)  # never fetches; acquisition is a separate, size-capped step

    def verify_commit(self, case):  # noqa: ANN001, ANN201
        store = self.store_path(case.repo)
        if run_git(["-C", str(store), "cat-file", "-t", case.base_commit], env=self._env, timeout_s=self._timeout) != "commit":
            raise IngestError("NOT_A_COMMIT")
        return run_git(["-C", str(store), "rev-parse", f"{case.base_commit}^{{tree}}"], env=self._env, timeout_s=self._timeout)

    def export_snapshot(self, case, dest):  # noqa: ANN001, ANN201
        import tarfile

        store = self.store_path(case.repo)
        dest.mkdir(parents=True)
        proc = subprocess.Popen(  # noqa: S603
            ["git", *_SAFE_CFG, "-C", str(store), "archive", "--format=tar", case.base_commit],  # noqa: S607
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, env=self._env,
        )  # fmt: skip
        assert proc.stdout is not None
        try:
            with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
                tar.extractall(dest, filter="data")  # noqa: S202 - 'data' filter blocks escapes and special files
        finally:
            proc.stdout.close()
            err = proc.stderr.read().decode()[:200] if proc.stderr else ""
            if proc.wait() != 0:
                raise IngestError("ARCHIVE_FAILED", err)


@dataclass(frozen=True)
class IngestResult:
    case: ProductCase
    paths: JobPaths
    file_count: int
    source_bytes: int
    acquisition_s: float


class Acquirer:
    """`remote_for` is a test seam (local fixtures); the product API always uses the canonical GitHub remote."""

    def __init__(self, config: ProductConfig, *, remote_for: Callable[[RepoRef], str] | None = None,
                 resolver: Callable[[str], list[str]] | None = None, check_dns: bool = True) -> None:  # noqa: ANN001
        self.cfg, self._remote_for, self._resolver, self._check_dns = config, remote_for, resolver, check_dns

    def _remote(self, ref: RepoRef) -> str:
        return self._remote_for(ref) if self._remote_for else ref.canonical_remote

    def resolve_commit(self, repo: RepoRef, ref: str | None, env: dict[str, str]) -> str | None:
        """Branch/tag -> full SHA via ls-remote with explicit refs; a 40-hex input is returned for later verification."""
        ref = validate_ref(ref)
        if ref and _SHA40.fullmatch(ref):
            return ref
        patterns = ["HEAD"] if ref is None else [f"refs/heads/{ref}", f"refs/tags/{ref}", f"refs/tags/{ref}^{{}}"]
        out = run_git(["ls-remote", "--", self._remote(repo), *patterns], env=env, timeout_s=self.cfg.acquisition_timeout_s)
        found: dict[str, str] = {}
        for line in out.splitlines():
            sha, _, name = line.partition("\t")
            if _SHA40.fullmatch(sha):
                found[name] = sha
        for key in (f"refs/tags/{ref}^{{}}", f"refs/heads/{ref}", f"refs/tags/{ref}", "HEAD"):  # peeled tag wins
            if key in found:
                return found[key]
        raise IngestError("REF_NOT_FOUND")

    def ingest(self, url: str, ref: str | None, description: str, *, job_id: str | None = None) -> IngestResult:
        t0 = time.monotonic()
        repo = parse_github_url(url)
        validate_ref(ref)
        if self._check_dns and self._remote_for is None:
            check_destination(self._resolver)
        paths = JobPaths(self.cfg, job_id or new_job_id()).create()
        try:
            env = hardened_git_env(paths.home, self.cfg.allowed_git_protocols)
            sha = self.resolve_commit(repo, ref, env)
            assert sha is not None
            store = paths.trusted / "objects" / (repo.full_name.replace("/", "__") + ".git")
            store.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            run_git(["init", "--bare", "-q", str(store)], env=env, timeout_s=30)
            remaining = max(5.0, self.cfg.acquisition_timeout_s - (time.monotonic() - t0))
            run_git(["-C", str(store), "fetch", "--depth", "1", "--no-tags", "--no-recurse-submodules", "--", self._remote(repo), sha],
                    env=env, timeout_s=remaining, watch=store, max_bytes=self.cfg.max_repo_bytes)  # fmt: skip
            if run_git(["-C", str(store), "cat-file", "-t", sha], env=env, timeout_s=30) != "commit":
                raise IngestError("NOT_A_COMMIT")
            if run_git(["-C", str(store), "rev-parse", f"{sha}^{{commit}}"], env=env, timeout_s=30) != sha:
                raise IngestError("COMMIT_MISMATCH")
            n_files, total = self._inspect_tree(store, sha, env)
            # Draft case with a placeholder digest; the real digest is recorded after the (limit-checked) export.
            draft = ProductCase(job_id=paths.job_id, repo_id=repo.full_name.replace("/", "__"), source=repo.canonical_remote, repo_name=repo.full_name,
                                resolved_commit=sha, snapshot_sha256="0" * 64, description=description, test_profile=self.cfg.test_profile)  # fmt: skip
            rc = draft.runtime_case()
            prep = HardenedPreparer(paths, self.cfg.allowed_git_protocols, self.cfg.acquisition_timeout_s)
            manifest = prep.prepare(rc)  # finds the commit already present; exports via git archive (data filter)
            snap = prep.snapshot_dir(rc.instance_id)
            self._validate_snapshot(snap)
            digest, _ = snapshot_checksum(snap)
            if digest != manifest["snapshot_sha256"]:
                raise IngestError("SNAPSHOT_DIGEST_MISMATCH")
            if paths.disk_usage() > self.cfg.max_job_disk_bytes:
                raise IngestError("JOB_DISK_LIMIT")
            case = draft.model_copy(update={"snapshot_sha256": digest})
            (paths.meta / "case.json").write_text(case.model_dump_json(indent=2))
            (paths.meta / "ingest.json").write_text(json.dumps({"file_count": n_files, "source_bytes": total, "resolved_commit": sha, "snapshot_sha256": digest}, indent=2))
            return IngestResult(case, paths, n_files, total, round(time.monotonic() - t0, 3))
        except BaseException:
            self.discard(paths)
            raise

    def _inspect_tree(self, store: Path, sha: str, env: dict[str, str]) -> tuple[int, int]:
        """Check mode/type/size/depth/count from the object database BEFORE extracting anything."""
        out = run_git(["-C", str(store), "ls-tree", "-r", "-l", "-z", sha], env=env, timeout_s=60)
        n = total = 0
        for rec in filter(None, out.split("\0")):
            meta, _, path = rec.partition("\t")
            mode, otype, _sha, size = meta.split(None, 3)
            if mode == "120000":
                raise IngestError("SYMLINK_REJECTED", path[:80])
            if otype != "blob" or mode not in ("100644", "100755"):
                raise IngestError("SPECIAL_ENTRY_REJECTED", f"{otype} {mode}")
            self._check_path(path)
            sz = int(size) if size.strip().isdigit() else 0
            if sz > self.cfg.max_file_bytes:
                raise IngestError("FILE_TOO_LARGE", path[:80])
            n += 1
            total += sz
            if n > self.cfg.max_files:
                raise IngestError("TOO_MANY_FILES")
            if total > self.cfg.max_repo_bytes:
                raise IngestError("REPO_TOO_LARGE")
        if n == 0:
            raise IngestError("EMPTY_REPOSITORY")
        return n, total

    def _check_path(self, rel: str) -> None:
        parts = rel.split("/")
        if (rel.startswith("/") or "\\" in rel or "\0" in rel or any(p in ("", ".", "..", ".git") for p in parts)
                or len(parts) > self.cfg.max_path_depth or len(rel) > self.cfg.max_path_len or (len(rel) > 1 and rel[1] == ":")):  # noqa: PLR2004
            raise IngestError("UNSAFE_PATH", rel[:80])

    def _validate_snapshot(self, snap: Path) -> None:
        """Second line of defence on the extracted tree (symlinks, specials, limits)."""
        n = 0
        for p in snap.rglob("*"):
            if p.is_symlink():
                raise IngestError("SYMLINK_REJECTED", p.name)
            if p.is_dir():
                continue
            if not p.is_file():
                raise IngestError("SPECIAL_ENTRY_REJECTED", p.name)
            self._check_path(p.relative_to(snap).as_posix())
            if p.stat().st_size > self.cfg.max_file_bytes:
                raise IngestError("FILE_TOO_LARGE", p.name)
            n += 1
        if n > self.cfg.max_files:
            raise IngestError("TOO_MANY_FILES")

    @staticmethod
    def discard(paths: JobPaths) -> None:
        """Remove a failed job's own directory only (never anything outside its root)."""
        import shutil

        root = paths.root
        if root.exists() and root.resolve().is_relative_to(paths.config.jobs_dir.resolve()) and root.name == paths.job_id:
            for p in [root, *root.rglob("*")]:
                if not p.is_symlink():
                    p.chmod(p.stat().st_mode | 0o700)
            shutil.rmtree(root, ignore_errors=True)
