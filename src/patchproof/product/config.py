"""Explicit product limits. Every limit is finite; there is no 'unlimited' setting."""

from __future__ import annotations

import os
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from patchproof.errors import PatchProofError

PROJECT_ROOT = Path(__file__).resolve().parents[3]
# Historical research locations a product job must never read, write or overlap.
HISTORICAL_DIRS = ("cases", "runs", "results", "trusted", "workspaces", "audit", "index", "cache", "src", "tests", "docs", "dashboard", "scripts", "logs")
JOB_ID_RE = re.compile(r"^job_[0-9a-f]{16}$")


class ProductConfigError(PatchProofError):
    pass


class ProductConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    storage_root: Path = Field(default_factory=lambda: Path(os.environ.get("PATCHPROOF_PRODUCT_DIR", PROJECT_ROOT / "product_data")))
    acquisition_timeout_s: int = Field(default=120, ge=5, le=600)
    max_repo_bytes: int = Field(default=50 * 1024 * 1024, ge=1024, le=500 * 1024 * 1024)  # fetched object store
    max_files: int = Field(default=5000, ge=1, le=50_000)
    max_file_bytes: int = Field(default=1_000_000, ge=1, le=10_000_000)  # matches the retrieval chunker's per-file cap
    max_path_depth: int = Field(default=12, ge=1, le=64)
    max_path_len: int = Field(default=240, ge=16, le=1024)
    max_job_disk_bytes: int = Field(default=250 * 1024 * 1024, ge=1024, le=2 * 1024**3)
    max_concurrent_jobs: int = Field(default=1, ge=1, le=1)  # MVP: single job at a time
    python_runtime: str = "3.9"  # the existing trusted sandbox image
    test_profile: str = "pytest-py39-no-network"
    allowed_git_protocols: str = "https"  # tests may widen this for local fixtures only

    @model_validator(mode="after")
    def _storage_isolated(self) -> ProductConfig:
        root = self.storage_root.expanduser().resolve()
        proj = PROJECT_ROOT.resolve()
        if root == proj or proj.is_relative_to(root):
            raise ProductConfigError("product storage root must not contain the project")
        for name in HISTORICAL_DIRS:
            h = (proj / name).resolve()
            if root == h or root.is_relative_to(h) or h.is_relative_to(root):
                raise ProductConfigError(f"product storage overlaps historical directory {name!r}")
        object.__setattr__(self, "storage_root", root)
        return self

    @property
    def jobs_dir(self) -> Path:
        return self.storage_root / "jobs"
