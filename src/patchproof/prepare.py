"""Trusted historical-source preparation.

A bare Git object store (trusted, outside any agent mount) is used to fetch exactly one
commit per case (depth 1, so no future history is downloaded). The repair agent only ever
sees a `git archive` export: no .git directory, remotes, or history.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess  # noqa: S404
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from patchproof.audit import AuditLog
from patchproof.errors import PreparationError
from patchproof.registry import CaseRecord

LINE_COUNT_METHOD = (
    "Physical lines (newline-delimited, final unterminated line counted) in regular, non-symlink "
    "files with suffix .py in the exported snapshot. 'source' excludes files under a 'tests' "
    "directory and files named test_*.py or *_tests.py. Non-Python files are not counted. "
    "Blank lines are included in 'total' and excluded in 'non_blank'."
)
THRESHOLD = 50_000
_GIT_ENV_KEEP = ("PATH", "HOME", "LANG")


def _git_env() -> dict[str, str]:
    env = {k: os.environ[k] for k in _GIT_ENV_KEEP if k in os.environ}
    env.update(
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_ASKPASS="/usr/bin/false",
    )
    return env


def _git(args: list[str], *, cwd: Path | None = None, timeout: int = 900) -> str:
    cmd = ["git", "-c", "credential.helper=", *args]
    proc = subprocess.run(  # noqa: S603
        cmd, cwd=cwd, env=_git_env(), capture_output=True, text=True, timeout=timeout, check=False
    )
    if proc.returncode != 0:
        raise PreparationError(f"git {args[0]} failed: {proc.stderr.strip()[:300]}")
    return proc.stdout.strip()


def snapshot_checksum(root: Path) -> tuple[str, int]:
    """Deterministic SHA-256 over (kind, exec-bit, relative path, content hash), sorted by path."""
    entries: list[str] = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            entries.append(f"L\0{rel}\0{os.readlink(path)}")
        elif path.is_file():
            h = hashlib.sha256()
            with path.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            x = "x" if path.stat().st_mode & stat.S_IXUSR else "-"
            entries.append(f"F\0{x}\0{rel}\0{h.hexdigest()}")
    digest = hashlib.sha256("\n".join(entries).encode()).hexdigest()
    return digest, len(entries)


def count_lines(root: Path) -> dict[str, Any]:
    total = non_blank = source = tests = files = 0
    for path in root.rglob("*.py"):
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        n = data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)
        nb = sum(1 for ln in data.splitlines() if ln.strip())
        rel = path.relative_to(root)
        is_test = (
            "tests" in rel.parts or path.name.startswith("test_") or path.name.endswith("_tests.py")
        )
        files += 1
        total += n
        non_blank += nb
        if is_test:
            tests += n
        else:
            source += n
    return {
        "method": LINE_COUNT_METHOD,
        "python_files": files,
        "total_python_lines": total,
        "non_blank_python_lines": non_blank,
        "source_python_lines": source,
        "test_python_lines": tests,
        "threshold": THRESHOLD,
        "meets_threshold_total": total >= THRESHOLD,
        "meets_threshold_source": source >= THRESHOLD,
    }


def _make_readonly(root: Path) -> None:
    for p in [root, *root.rglob("*")]:
        if p.is_symlink():
            continue
        mode = p.stat().st_mode
        p.chmod(mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


def _make_writable(root: Path) -> None:
    for p in [root, *root.rglob("*")]:
        if not p.is_symlink():
            p.chmod(p.stat().st_mode | stat.S_IWUSR)


class Preparer:
    def __init__(
        self, trusted_dir: Path, workspace_dir: Path, audit: AuditLog | None = None
    ) -> None:
        self.trusted_dir = Path(trusted_dir)
        self.workspace_dir = Path(workspace_dir)
        self.audit = audit

    def store_path(self, repo: str) -> Path:
        return self.trusted_dir / "objects" / (repo.replace("/", "__") + ".git")

    def manifest_path(self, case_id: str) -> Path:
        return self.trusted_dir / "manifests" / f"{case_id}.json"

    def snapshot_dir(self, case_id: str) -> Path:
        return self.workspace_dir / case_id / "snapshot"

    def candidate_dir(self, case_id: str) -> Path:
        return self.workspace_dir / case_id / "candidate"

    # ------------------------------------------------------------------ steps
    def fetch_commit(self, case: CaseRecord, remote: str | None = None) -> None:
        store = self.store_path(case.repo)
        if not store.exists():
            store.parent.mkdir(parents=True, exist_ok=True)
            _git(["init", "--bare", "-q", str(store)])
        have = subprocess.run(  # noqa: S603
            ["git", "-C", str(store), "cat-file", "-e", f"{case.base_commit}^{{commit}}"],  # noqa: S607
            env=_git_env(),
            capture_output=True,
            check=False,
        )
        if have.returncode == 0:
            return
        url = remote or f"https://github.com/{case.repo}.git"
        _git(["-C", str(store), "fetch", "--depth", "1", "--no-tags", url, case.base_commit])

    def verify_commit(self, case: CaseRecord) -> str:
        store = self.store_path(case.repo)
        kind = _git(["-C", str(store), "cat-file", "-t", case.base_commit])
        if kind != "commit":
            raise PreparationError(f"{case.base_commit} is a {kind}, not a commit")
        resolved = _git(["-C", str(store), "rev-parse", f"{case.base_commit}^{{commit}}"])
        if resolved != case.base_commit:
            raise PreparationError("resolved commit differs from requested commit")
        return _git(["-C", str(store), "rev-parse", f"{case.base_commit}^{{tree}}"])

    def export_snapshot(self, case: CaseRecord, dest: Path) -> None:
        store = self.store_path(case.repo)
        dest.mkdir(parents=True)
        proc = subprocess.Popen(  # noqa: S603
            ["git", "-C", str(store), "archive", "--format=tar", case.base_commit],  # noqa: S607
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_git_env(),
        )
        assert proc.stdout is not None
        try:
            with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
                tar.extractall(dest, filter="data")  # noqa: S202 - 'data' filter blocks escapes
        finally:
            proc.stdout.close()
            err = proc.stderr.read().decode()[:300] if proc.stderr else ""
            if proc.wait() != 0:
                raise PreparationError(f"git archive failed: {err}")

    # ------------------------------------------------------------------ main
    def prepare(self, case: CaseRecord, *, remote: str | None = None) -> dict[str, Any]:
        timer = self.audit.timer() if self.audit else None
        self.fetch_commit(case, remote)
        tree = self.verify_commit(case)
        snap = self.snapshot_dir(case.instance_id)
        existing = self._load_manifest(case.instance_id)

        if snap.exists():
            digest, n_files = snapshot_checksum(snap)
            if not existing or existing["snapshot_sha256"] != digest:
                raise PreparationError(
                    f"{snap} exists but does not match its trusted manifest; "
                    "refusing to overwrite (inspect and remove manually)"
                )
            manifest = existing
        else:
            tmp = Path(tempfile.mkdtemp(prefix="pp-export-", dir=self.workspace_dir_parent()))
            staged = tmp / "snapshot"
            try:
                self.export_snapshot(case, staged)
                bad = [p for p in staged.rglob("*") if p.name == ".git"]
                if bad:
                    raise PreparationError("export contains .git entries")
                digest, n_files = snapshot_checksum(staged)
                lines = count_lines(staged)
                snap.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(staged), str(snap))
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            _make_readonly(snap)
            manifest = {
                "instance_id": case.instance_id,
                "repo": case.repo,
                "base_commit": case.base_commit,
                "git_tree": tree,
                "snapshot_sha256": digest,
                "snapshot_checksum_method": (
                    "sha256 over sorted lines 'F\\0<x|->\\0<relpath>\\0<sha256(content)>' and "
                    "'L\\0<relpath>\\0<target>' for symlinks"
                ),
                "file_count": n_files,
                "line_count": lines,
                "exported_with": "git archive --format=tar (honours export-ignore)",
                "prepared_at": datetime.now(UTC).isoformat(),
            }
            mp = self.manifest_path(case.instance_id)
            mp.parent.mkdir(parents=True, exist_ok=True)
            mp.write_text(json.dumps(manifest, indent=2, sort_keys=True))

        self._ensure_candidate(case.instance_id)
        if self.audit and timer:
            self.audit.emit(
                component="prepare",
                action="prepare_case",
                decision="allow",
                outcome="success",
                reason_code="SNAPSHOT_READY",
                case_id=case.instance_id,
                duration_ms=timer.ms(),
                details={
                    "commit": case.base_commit,
                    "snapshot_sha256": manifest["snapshot_sha256"],
                },
            )
        return manifest

    def workspace_dir_parent(self) -> Path:
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        return self.workspace_dir

    def _load_manifest(self, case_id: str) -> dict[str, Any] | None:
        mp = self.manifest_path(case_id)
        return json.loads(mp.read_text()) if mp.exists() else None

    def _ensure_candidate(self, case_id: str) -> None:
        cand = self.candidate_dir(case_id)
        if not cand.exists():
            shutil.copytree(self.snapshot_dir(case_id), cand, symlinks=True)
            _make_writable(cand)

    def reset_candidate(self, case_id: str) -> Path:
        """Replace the candidate workspace with a fresh copy of the immutable snapshot.

        The new copy is built beside the old one and swapped in, so a failure never leaves a
        half-written candidate. Only the candidate directory is ever deleted.
        """
        cand = self.candidate_dir(case_id)
        fresh = cand.with_name("candidate.new")
        old = cand.with_name("candidate.old")
        for leftover in (fresh, old):
            if leftover.exists():
                _make_writable(leftover)
                shutil.rmtree(leftover)
        shutil.copytree(self.snapshot_dir(case_id), fresh, symlinks=True)
        _make_writable(fresh)
        if cand.exists():
            cand.rename(old)
        fresh.rename(cand)
        if old.exists():
            _make_writable(old)
            shutil.rmtree(old)
        return cand

    def verify(self, case: CaseRecord) -> dict[str, Any]:
        """Re-verify an existing snapshot against its manifest and the requested commit."""
        m = self._load_manifest(case.instance_id)
        if not m:
            raise PreparationError("no trusted manifest; run `patchproof cases prepare` first")
        if m["base_commit"] != case.base_commit:
            raise PreparationError("manifest commit differs from case commit")
        digest, _ = snapshot_checksum(self.snapshot_dir(case.instance_id))
        if digest != m["snapshot_sha256"]:
            raise PreparationError("snapshot checksum mismatch")
        return m
