"""Protocol freeze for ECV v1.1: a versioned, canonical, public-safe manifest with a DETACHED sha256.

The manifest does not contain its own digest (non-self-referential): `protocol_manifest.sha256` holds
sha256(canonical manifest bytes). Source files are recorded by digest and the git state (HEAD + dirty flag) is
recorded honestly: an uncommitted tree is reported as dirty, never as a clean commit.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_args

from patchproof.mutation.operators import OPERATOR_VERSIONS
from patchproof.verification.budget import Phase3Budget
from patchproof.verification.decision import POLICY_V11, DecisionConfig
from patchproof.verification.models import OracleKind, canonical_json
from patchproof.verification.oracle_validation import ORACLE_VALIDATOR_VERSION
from patchproof.verification.semantic_validation import SEMANTIC_VALIDATOR_VERSION

PROTOCOL_VERSION = "ecv-protocol-1.1"
SOURCE_GLOBS = [
    "src/patchproof/verification/*.py", "src/patchproof/verification/templates/*.py", "src/patchproof/evidence/*.py", "src/patchproof/mutation/*.py",
    "src/patchproof/benchmark/*.py", "src/patchproof/tools/*.py", "src/patchproof/agent/*.py", "src/patchproof/retrieval/*.py", "src/patchproof/llm/*.py",
    "src/patchproof/sie/*.py", "src/patchproof/config.py", "src/patchproof/cli.py", "src/patchproof/audit.py", "src/patchproof/approval.py", "src/patchproof/prepare.py",
    "src/patchproof/evaluation/*.py", "pyproject.toml", "requirements-lock.txt",
]  # fmt: skip


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def source_digests(root: Path) -> dict[str, str]:
    files: set[Path] = set()
    for g in SOURCE_GLOBS:
        files |= {p for p in root.glob(g) if p.is_file() and "__pycache__" not in p.parts}
    return {p.relative_to(root).as_posix(): sha256_file(p) for p in sorted(files)}


def git_state(root: Path) -> dict[str, Any]:
    def run(*a: str) -> str:
        try:
            return subprocess.run(
                ["git", *a], cwd=root, capture_output=True, text=True, timeout=30, check=False
            ).stdout.strip()  # noqa: S603, S607
        except (OSError, subprocess.SubprocessError):
            return ""

    head = run("rev-parse", "HEAD")
    dirty = run("status", "--porcelain", "--", "src", "pyproject.toml", "requirements-lock.txt")
    return {"git_head": head or None, "dirty": bool(dirty), "dirty_path_count": len(dirty.splitlines()),
            "note": "tree has uncommitted changes: the source digests below, not the HEAD commit, identify what was frozen" if dirty else "clean for the listed paths"}  # fmt: skip


def build_manifest(root: Path, *, originals_manifest: Path | None = None) -> dict[str, Any]:
    from patchproof.agent.controller import CONTROLLER_VERSION, SYSTEM_PROMPT
    from patchproof.evidence.extraction import PROMPT_VERSION as EXTRACT
    from patchproof.verification.counterexamples import PROMPT_VERSION_V11 as SPEC

    b = Phase3Budget()
    cfg = DecisionConfig(policy_version=POLICY_V11)
    synth = root / "src/patchproof/verification/synthetic_v11.py"
    body: dict[str, Any] = {
        "protocol_version": PROTOCOL_VERSION,
        "decision_policy_version": POLICY_V11,
        "semantic_validator_version": SEMANTIC_VALIDATOR_VERSION,
        "oracle_validator_version": ORACLE_VALIDATOR_VERSION,
        "mutation_operator_versions": OPERATOR_VERSIONS["v1.1"],
        "supported_oracle_kinds": list(get_args(OracleKind)),
        "advisory_materiality_rules": {
            "classes": {"definitive": "constraint is explicit-documented or public-test-supported, non-conflicting, oracle VALID",
                        "corroborative": "non-definitive constraint with >=2 distinct provenance groups, oracle VALID",
                        "advisory": "any other test with a VALID oracle"},
            "material": "a non-definitive test/constraint is material iff its constraint cites public_issue evidence or has >=2 distinct provenance groups",
            "frozen_at": "suite-freeze time, before any candidate exists; stored in the hashed manifest; never recomputed from candidate behaviour",
            "decision": "material corroborative/advisory failure => ABSTAIN; non-material failure => reported warning; definitive failure => REJECT"},
        "mutation_adequacy_threshold": {"ratio": list(cfg.min_mutation_ratio), "comparison": "killed*3 >= 2*eligible (exact)", "legacy_v1_0_decimal": 0.67},
        "minimum_eligible_mutants": cfg.min_eligible_mutants,
        "maximum_mutants": {"historical": b.max_mutants, "synthetic": 6},
        "execution_budgets": {"max_exec_s_each": b.max_exec_s_each, "max_total_exec_s": b.max_total_exec_s},
        "API_budgets": {"max_extraction_requests": b.max_extraction_requests, "max_verifier_requests": b.max_verifier_requests, "max_generation_tokens": b.max_generation_tokens,
                        "per_request_max_tokens": b.per_request_max_tokens, "max_credits": b.max_credits},
        "repair_prompt_version": {"controller_version": CONTROLLER_VERSION, "system_prompt_sha256": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()},
        "verifier_prompt_version": {"extraction": EXTRACT, "specs": SPEC},
        "provider_and_models": {"provider": "sie", "generation_model": "deepseek-ai/DeepSeek-V4.1-Flash-1017", "reasoning_effort": "none",
                                "embedding_model": "BAAI/bge-m3", "rerank_model": "Qwen/Qwen3-Reranker-0.6B", "swebench": "3.0.17"},
        "synthetic_fixture_version": {"id": "synthetic-v1.1", "sha256": sha256_file(synth) if synth.exists() else None},
        "source_checkpoint": git_state(root),
        "relevant_source_digests": source_digests(root),
        "originals_manifest_sha256": sha256_file(originals_manifest) if originals_manifest and originals_manifest.exists() else None,
        "developed_after_observing_public_phase3_pilot": True,
        "not_preregistered": "Phase 3.1 is an exploratory refinement informed by the public Phase 3 pilot; it was frozen before any official grading and validated only on synthetic fixtures",
        "freeze_timestamp": datetime.now(UTC).isoformat(),
    }  # fmt: skip
    body["configuration_digest"] = hashlib.sha256(
        canonical_json(
            {
                k: v
                for k, v in body.items()
                if k not in ("freeze_timestamp", "source_checkpoint", "relevant_source_digests")
            }
        ).encode()
    ).hexdigest()
    return body


def freeze(
    root: Path, out_dir: Path, *, originals_manifest: Path | None = None
) -> tuple[Path, str]:
    mf, dg = out_dir / "protocol_manifest.json", out_dir / "protocol_manifest.sha256"
    if mf.exists() or dg.exists():
        raise FileExistsError(
            "a frozen protocol manifest already exists; it is never overwritten (create a new version instead)"
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    text = canonical_json(build_manifest(root, originals_manifest=originals_manifest))
    digest = hashlib.sha256(text.encode()).hexdigest()
    mf.write_text(text)
    dg.write_text(f"{digest}  protocol_manifest.json\n")
    mf.chmod(0o444)
    dg.chmod(0o444)
    return mf, digest


def verify(root: Path, out_dir: Path) -> dict[str, Any]:
    mf, dg = out_dir / "protocol_manifest.json", out_dir / "protocol_manifest.sha256"
    result: dict[str, Any] = {"ok": False, "problems": []}
    if not mf.exists() or not dg.exists():
        result["problems"].append("manifest or detached digest missing")
        return result
    text = mf.read_text()
    expected = dg.read_text().split()[0]
    if hashlib.sha256(text.encode()).hexdigest() != expected:
        result["problems"].append("manifest does not match its detached sha256")
    m = json.loads(text)
    current = source_digests(root)
    for path, d in m["relevant_source_digests"].items():
        if current.get(path) != d:
            result["problems"].append(f"source changed since freeze: {path}")
    for path in set(current) - set(m["relevant_source_digests"]):
        result["problems"].append(f"source added since freeze: {path}")
    if m.get("originals_manifest_sha256"):
        om = root / "results/phase3_1/original_artifacts_manifest.json"
        if not om.exists() or sha256_file(om) != m["originals_manifest_sha256"]:
            result["problems"].append("original-artifacts manifest changed")
    result.update(
        ok=not result["problems"],
        protocol_version=m["protocol_version"],
        manifest_sha256=expected,
        source_files=len(current),
        git=m["source_checkpoint"],
    )
    return result


def verify_originals(root: Path) -> dict[str, Any]:
    """Re-hash every file listed in the Phase 3.1 start-of-session snapshot of the ORIGINAL Phase 3 artefacts."""
    man = json.loads((root / "results/phase3_1/original_artifacts_manifest.json").read_text())
    bad = []
    for f, d in man["files"].items():
        p = root / f
        if not p.exists() or sha256_file(p) != d:
            bad.append(f)
    return {
        "ok": not bad,
        "files_checked": len(man["files"]),
        "mismatched": bad,
        "candidate_sha256": man["candidate_sha256"],
        "suite_digest": man["suite_digest"],
    }


__all__ = [
    "freeze",
    "verify",
    "verify_originals",
    "build_manifest",
    "PROTOCOL_VERSION",
    "inspect",
    "Any",
]
