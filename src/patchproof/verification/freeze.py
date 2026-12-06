"""Freeze manifest + integrity verification (tamper-EVIDENT by digest, immutable by policy via chmod)."""

from __future__ import annotations

import os
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from patchproof.errors import PatchProofError
from patchproof.evidence.constraints import Constraint
from patchproof.evidence.extraction import VerifierEvidence
from patchproof.verification.counterexamples import compile_suite, compiled_digests
from patchproof.verification.models import SuiteTest, canonical_json, digest_of, sha256_text

MANIFEST = "freeze_manifest.json"
SCHEMA_VERSION = 1


class SuiteIntegrityError(PatchProofError):
    code = "SUITE_INTEGRITY_ERROR"


def _readonly(path: Path) -> None:
    path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)


def freeze_suite(
    *, suite_dir: Path, suite_id: str, case_id: str, repository: str, base_commit: str, snapshot_sha256: str,
    pool: list[VerifierEvidence], constraints: list[Constraint], tests: list[SuiteTest], models: dict[str, Any],
    prompt_versions: dict[str, str], config: dict[str, Any], diagnostics: dict[str, Any],
    policy: dict[str, Any] | None = None,
) -> dict[str, Any]:  # fmt: skip
    if suite_dir.exists():
        raise SuiteIntegrityError(
            f"suite {suite_id} already exists; frozen suites are never overwritten"
        )
    suite_dir.mkdir(parents=True)
    files = compile_suite([t.spec for t in tests])
    for name, text in files.items():
        (suite_dir / name).write_text(text)
    body: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "suite_id": suite_id,
        "case_id": case_id,
        "repository": repository,
        "base_commit": base_commit,
        "snapshot_sha256": snapshot_sha256,
        "evidence": [
            {
                "evidence_id": e.evidence_id,
                "content_hash": e.item.content_hash,
                "path": e.item.source.path,
                "lines": [e.item.source.start_line, e.item.source.end_line],
                "trust": e.trust,
                "provenance_group": e.item.provenance_group,
            }
            for e in sorted(pool, key=lambda e: e.evidence_id)
        ],  # fmt: skip
        "constraints": [
            c.model_dump(mode="json") for c in sorted(constraints, key=lambda c: c.constraint_id)
        ],
        "tests": [t.model_dump(mode="json") for t in sorted(tests, key=lambda t: t.spec.test_id)],
        "compiled_digests": compiled_digests(files),
        "random_seeds": {t.spec.test_id: t.spec.deterministic_seed for t in tests},
        "models": models,
        "prompt_versions": prompt_versions,
        "config": config,
        "diagnostics": diagnostics,
        **({"policy": policy} if policy is not None else {}),
        "candidate_exposed_before_freeze": False,
        "frozen_at": datetime.now(UTC).isoformat(),
    }
    manifest = {**body, "suite_digest": digest_of(body)}
    (suite_dir / MANIFEST).write_text(canonical_json(manifest))
    for p in suite_dir.iterdir():
        _readonly(p)
    suite_dir.chmod(0o555)
    return manifest


def load_manifest(suite_dir: Path) -> dict[str, Any]:
    import json

    try:
        return json.loads((suite_dir / MANIFEST).read_text())
    except (OSError, ValueError) as exc:
        raise SuiteIntegrityError(f"cannot read freeze manifest: {exc}") from None


def verify_integrity(suite_dir: Path, *, expected_digest: str | None = None) -> dict[str, Any]:
    """Recompute every digest; raise SuiteIntegrityError on ANY mismatch or unexpected file."""
    m = load_manifest(suite_dir)
    body = {k: v for k, v in m.items() if k != "suite_digest"}
    if digest_of(body) != m.get("suite_digest"):
        raise SuiteIntegrityError("manifest digest mismatch (manifest was modified)")
    if expected_digest and m["suite_digest"] != expected_digest:
        raise SuiteIntegrityError("suite digest differs from the expected frozen digest")
    present = {p.name for p in suite_dir.iterdir()}
    expected_files = set(m["compiled_digests"]) | {MANIFEST}
    if present != expected_files:
        raise SuiteIntegrityError(f"unexpected suite files: {sorted(present ^ expected_files)}")
    for name, digest in m["compiled_digests"].items():
        if sha256_text((suite_dir / name).read_text()) != digest:
            raise SuiteIntegrityError(f"compiled artefact {name} was modified")
    for p in suite_dir.iterdir():
        if os.access(p, os.W_OK) and os.geteuid() != 0:
            raise SuiteIntegrityError(f"{p.name} is writable (freeze permissions were relaxed)")
    return m
