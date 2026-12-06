"""Public case registry. Reads only `cases/manifest.json` and `cases/<id>/case.json`."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from patchproof.errors import RegistryError

PRIVATE_FIELDS = frozenset(
    {
        "patch",
        "test_patch",
        "FAIL_TO_PASS",
        "PASS_TO_PASS",
        "environment_setup_commit",
        "eval_script",
        "hints_text",
    }
)
VALID_DATASETS = frozenset({"verified", "lite"})
_INSTANCE_RE = re.compile(r"^[A-Za-z0-9_.\-]+__[A-Za-z0-9_.\-]+-\d+$")
_REPO_RE = re.compile(r"^[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
EXPECTED_CASE_ORDER = ("sympy__sympy-20590", "sympy__sympy-12419", "sympy__sympy-18199")


class CaseRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    instance_id: str
    repo: str
    base_commit: str
    version: str
    problem_statement: str
    datasets: list[str]

    @field_validator("instance_id")
    @classmethod
    def _iid(cls, v: str) -> str:
        if not _INSTANCE_RE.fullmatch(v):
            raise ValueError(f"invalid instance id {v!r}")
        return v

    @field_validator("repo")
    @classmethod
    def _repo(cls, v: str) -> str:
        if not _REPO_RE.fullmatch(v):
            raise ValueError(f"invalid repository name {v!r}")
        return v

    @field_validator("base_commit")
    @classmethod
    def _sha(cls, v: str) -> str:
        if not _SHA_RE.fullmatch(v):
            raise ValueError("base_commit must be a 40-character lowercase hex hash")
        return v

    @field_validator("problem_statement")
    @classmethod
    def _problem(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("problem_statement is empty")
        return v

    @field_validator("datasets")
    @classmethod
    def _datasets(cls, v: list[str]) -> list[str]:
        if not v or set(v) - VALID_DATASETS or len(set(v)) != len(v):
            raise ValueError(
                f"datasets must be a unique non-empty subset of {sorted(VALID_DATASETS)}"
            )
        return v

    def model_post_init(self, __context: object) -> None:
        if self.instance_id.split("__")[0] != self.repo.split("/")[0]:
            raise ValueError("instance id owner does not match repo owner")


def _reject_private(raw: dict, where: str) -> None:
    leaked = PRIVATE_FIELDS.intersection(raw)
    if leaked:
        raise RegistryError(f"{where}: private fields present: {sorted(leaked)}")


def _parse(raw: object, where: str) -> CaseRecord:
    if not isinstance(raw, dict):
        raise RegistryError(f"{where}: expected object")
    _reject_private(raw, where)
    try:
        return CaseRecord.model_validate(raw)
    except ValidationError as exc:
        msgs = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise RegistryError(f"{where}: {msgs}") from None


def _load_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RegistryError(f"missing file: {path}") from None
    except json.JSONDecodeError as exc:
        raise RegistryError(f"{path}: invalid JSON ({exc.msg})") from None


def load_manifest(cases_dir: Path) -> list[CaseRecord]:
    raw = _load_json(cases_dir / "manifest.json")
    if not isinstance(raw, list) or not raw:
        raise RegistryError("manifest.json must be a non-empty list")
    cases: list[CaseRecord] = []
    seen: set[str] = set()
    for i, item in enumerate(raw):
        rec = _parse(item, f"manifest[{i}]")
        if rec.instance_id in seen:
            raise RegistryError(f"duplicate case id in manifest: {rec.instance_id}")
        seen.add(rec.instance_id)
        cases.append(rec)
    return cases


def load_registry(cases_dir: Path) -> dict[str, CaseRecord]:
    """Load and cross-validate the manifest and every case.json (exact agreement)."""
    manifest = load_manifest(cases_dir)
    registry: dict[str, CaseRecord] = {}
    for rec in manifest:
        single = _parse(
            _load_json(cases_dir / rec.instance_id / "case.json"), f"{rec.instance_id}/case.json"
        )
        if single != rec:
            diff = sorted(
                k for k in CaseRecord.model_fields if getattr(single, k) != getattr(rec, k)
            )
            raise RegistryError(f"{rec.instance_id}: manifest and case.json disagree on {diff}")
        registry[rec.instance_id] = rec
    on_disk = {p.parent.name for p in cases_dir.glob("*/case.json")}
    extra = on_disk - set(registry)
    if extra:
        raise RegistryError(f"case.json present but absent from manifest: {sorted(extra)}")
    return registry
