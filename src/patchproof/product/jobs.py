"""Job-scoped storage with canonical-path checks at every filesystem boundary."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from patchproof.product.config import JOB_ID_RE, ProductConfig, ProductConfigError


def new_job_id() -> str:
    return "job_" + secrets.token_hex(8)


def resolve_inside(root: Path, rel: str | Path) -> Path:
    """Resolve `rel` under `root`; deny absolute paths, traversal and symlink escape."""
    p = Path(rel)
    if p.is_absolute() or ".." in p.parts:
        raise ProductConfigError(f"path escapes job root: {rel}")
    cur = root
    for part in p.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ProductConfigError(f"symlink in job path: {rel}")
    out = (root / p).resolve()
    if not out.is_relative_to(root.resolve()):
        raise ProductConfigError(f"path escapes job root: {rel}")
    return out


@dataclass(frozen=True)
class JobPaths:
    config: ProductConfig
    job_id: str

    def __post_init__(self) -> None:
        if not JOB_ID_RE.fullmatch(self.job_id):
            raise ProductConfigError(f"invalid job id {self.job_id!r}")

    @property
    def root(self) -> Path:
        return self.config.jobs_dir / self.job_id

    @property
    def trusted(self) -> Path:  # object store (Preparer.trusted_dir)
        return self.root / "trusted"

    @property
    def workspaces(self) -> Path:  # snapshot + candidate (Preparer.workspace_dir)
        return self.root / "workspaces"

    @property
    def meta(self) -> Path:
        return self.root / "meta"

    @property
    def home(self) -> Path:  # private empty HOME for git; never the user's real home
        return self.root / "home"

    def create(self) -> JobPaths:
        for d in (self.config.storage_root, self.config.jobs_dir):
            d.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root.mkdir(mode=0o700)  # fails if the job already exists
        for d in (self.trusted, self.workspaces, self.meta, self.home):
            d.mkdir(mode=0o700)
        return self

    def require_inside(self, path: Path) -> Path:
        """Deny any path outside this job (another job, historical data, the host)."""
        p = Path(path).resolve()
        if not p.is_relative_to(self.root.resolve()):
            raise ProductConfigError(f"path outside job: {path}")
        return p

    def disk_usage(self) -> int:
        total = 0
        for dp, _dn, fn in os.walk(self.root):
            for f in fn:
                try:
                    total += (Path(dp) / f).lstat().st_size
                except OSError:
                    pass
        return total


def job_dirs(paths: JobPaths) -> dict[str, Path]:
    """Extra job-scoped runtime directories (created on demand, mode 0700)."""
    out = {n: paths.root / n for n in ("index", "cache", "runs", "audit", "results", "report")}
    for d in out.values():
        d.mkdir(mode=0o700, exist_ok=True)
    return out
