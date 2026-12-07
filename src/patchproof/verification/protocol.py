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


PHASE41_1_CHANGES = [
    "reproducer classifier corrected (reproducer-3): an exception raised inside the repository NEVER confirms a reproduction; it is reported as EXCEPTION_IN_REPOSITORY_UNCONFIRMED:<T> (other_error) because a traceback cannot show that it is the reported defect rather than the documented rejection of invalid input; only an uncaught AssertionError from the reproducer's own assert confirms",
    "setup errors (Name/Attribute/Type/Syntax) and import errors remain non-reproductions; applied identically to B0 and B1",
    "supersedes the reproducer-2 behaviour recorded in ecv-protocol-1.2.0 (frozen unchanged)",
    "no change to decision policy, thresholds, mutation, validators, prompts, budgets or sandbox",
]
PHASE41_CHANGES = [
    "capability registry derived from the schema and the trusted runner (cross-checked; mismatch raises) and rendered into the ecv-v1.1 generation prompt (ecv-spec-v3 -> ecv-spec-v4)",
    "bounded correction round now points at the capability list; limits unchanged (<=2 verifier requests)",
    "failure funnel and per-reason-code quarantine persisted in public prepare diagnostics",
    "reproducer classification: an exception raised inside the repository while evaluating a reproducer assert counts as a reproduction; name/attribute/type/syntax/import errors never do",
    "no change to decision policy, thresholds, mutation operators, budgets, repair prompt or sandbox; no new trusted template",
]


def build_manifest(
    root: Path,
    *,
    originals_manifest: Path | None = None,
    version: str = PROTOCOL_VERSION,
    parent_dir: Path | None = None,
) -> dict[str, Any]:
    from patchproof.agent.controller import CONTROLLER_VERSION, SYSTEM_PROMPT
    from patchproof.evidence.extraction import PROMPT_VERSION as EXTRACT
    from patchproof.verification.counterexamples import PROMPT_VERSION_V11 as SPEC

    b = Phase3Budget()
    cfg = DecisionConfig(policy_version=POLICY_V11)
    synth = root / "src/patchproof/verification/synthetic_v11.py"
    body: dict[str, Any] = {
        "protocol_version": version,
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
    if version.startswith("ecv-protocol-1.2"):
        from patchproof.tools import reproducer
        from patchproof.verification import capabilities, counterexamples

        body["capability_registry"] = {
            "version": capabilities.REGISTRY_VERSION,
            "sha256": capabilities.registry_digest(),
        }
        body["spec_prompt"] = {"version": counterexamples.PROMPT_VERSION_V11, "legacy_version": counterexamples.PROMPT_VERSION_V11_LEGACY,
                               "system_sha256": hashlib.sha256((counterexamples.SPEC_SYSTEM + counterexamples.ORACLE_ADDENDUM + "\n" + capabilities.capability_block()).encode()).hexdigest()}  # fmt: skip
        body["reproduction"] = {"classifier": "reproducer-3 (assertion-only confirmation; repository exceptions unconfirmed)" if version.startswith("ecv-protocol-1.2.1") else "reproducer-2 (exception-during-asserted-call; setup errors excluded)",
                                "source_sha256": sha256_file(Path(reproducer.__file__)),
                                "repair_prompt_unchanged": True}  # fmt: skip
        body[
            "new_template_identifiers"
        ] = []  # none: no new trusted template was justified by the diagnosis
    if parent_dir is not None:
        pm = json.loads((parent_dir / "protocol_manifest.json").read_text())
        pd = (parent_dir / "protocol_manifest.sha256").read_text().split()[0]
        cur, old = body["relevant_source_digests"], pm["relevant_source_digests"]
        body["parent_protocol"] = {
            "version": pm["protocol_version"],
            "manifest_sha256": pd,
            "dir": parent_dir.relative_to(root).as_posix()
            if parent_dir.is_relative_to(root)
            else str(parent_dir),
        }
        body["source_changes_since_parent"] = {
            "changed": [
                {"path": p, "old": old[p], "new": cur[p]}
                for p in sorted(cur)
                if p in old and old[p] != cur[p]
            ],
            "added": sorted(set(cur) - set(old)),
            "removed": sorted(set(old) - set(cur)),
        }
        keys = (
            "decision_policy_version",
            "mutation_operator_versions",
            "mutation_adequacy_threshold",
            "minimum_eligible_mutants",
            "maximum_mutants",
            "execution_budgets",
            "API_budgets",
            "repair_prompt_version",
            "verifier_prompt_version",
            "provider_and_models",
            "supported_oracle_kinds",
            "advisory_materiality_rules",
        )
        body["unchanged_from_parent"] = {k: pm.get(k) == body.get(k) for k in keys}
        body["documented_changes"] = (
            (PHASE41_1_CHANGES if version.startswith("ecv-protocol-1.2.1") else PHASE41_CHANGES)
            if version.startswith("ecv-protocol-1.2")
            else None
        ) or [
            "CLI: `ecv prepare --policy {ecv-v1.0,ecv-v1.1}` is passed into the controller and recorded in the frozen manifest and audit",
            "verification resolves the policy ONLY from the hash-verified manifest; unknown or inconsistent policy versions fail closed (ABSTAIN SUITE_INTEGRITY_FAILURE)",
            "required-precondition safety: free-text preconditions without trusted structured checks are UNCERTAIN (quarantined) instead of a warning; semantic validator 1.1 -> 1.1.1",
            "no change to thresholds, decision-rule order, mutation operators, budgets or prompts",
        ]
        body["semantics_note"] = (
            "ecv-v1.1 decision semantics retained except the documented required-precondition correction"
        )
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
    root: Path,
    out_dir: Path,
    *,
    originals_manifest: Path | None = None,
    version: str = PROTOCOL_VERSION,
    parent_dir: Path | None = None,
) -> tuple[Path, str]:
    mf, dg = out_dir / "protocol_manifest.json", out_dir / "protocol_manifest.sha256"
    if mf.exists() or dg.exists():
        raise FileExistsError(
            "a frozen protocol manifest already exists; it is never overwritten (create a new version instead)"
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    text = canonical_json(
        build_manifest(
            root, originals_manifest=originals_manifest, version=version, parent_dir=parent_dir
        )
    )
    digest = hashlib.sha256(text.encode()).hexdigest()
    mf.write_text(text)
    dg.write_text(f"{digest}  protocol_manifest.json\n")
    mf.chmod(0o444)
    dg.chmod(0o444)
    return mf, digest


def verify(root: Path, out_dir: Path, *, manifest_only: bool = False) -> dict[str, Any]:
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
    drift = [
        f"source changed since freeze: {p}"
        for p, d in m["relevant_source_digests"].items()
        if current.get(p) != d
    ]
    drift += [
        f"source added since freeze: {p}"
        for p in sorted(set(current) - set(m["relevant_source_digests"]))
    ]
    result["source_drift_count"] = len(drift)
    if manifest_only:
        result["note"] = (
            "manifest-only: source drift is reported, not failed (this protocol may be superseded by a child version)"
        )
    else:
        result["problems"] += drift
    if m.get("parent_protocol"):
        pdir = Path(m["parent_protocol"]["dir"])
        pdir = pdir if pdir.is_absolute() else root / pdir
        pf = pdir / "protocol_manifest.sha256"
        if not pf.exists() or pf.read_text().split()[0] != m["parent_protocol"]["manifest_sha256"]:
            result["problems"].append("parent protocol digest changed or missing")
    if m.get("originals_manifest_sha256"):
        om = root / "results/phase3_1/original_artifacts_manifest.json"
        if not om.exists() or sha256_file(om) != m["originals_manifest_sha256"]:
            result["problems"].append("original-artifacts manifest changed")
    # Distinguish HISTORICAL manifest integrity from CURRENT source integrity; never let one pose as the other.
    manifest_intact = not any(
        ("detached sha256" in p) or ("parent protocol" in p) or ("original-artifacts" in p)
        for p in result["problems"]
    )
    source_matches = not drift
    result["manifest_integrity"] = "INTACT" if manifest_intact else "BROKEN"
    result["current_source_integrity"] = (
        "MATCHES" if source_matches else f"DIFFERS ({len(drift)} file(s))"
    )
    result["drifted_files"] = [d.split(": ", 1)[1] for d in drift]
    if not manifest_intact:
        result["status"] = "FAILED"
    elif manifest_only:
        result["status"] = (
            "HISTORICAL_MANIFEST_INTACT_SOURCE_MATCHES"
            if source_matches
            else "HISTORICAL_MANIFEST_INTACT_BUT_SOURCE_DIFFERS_(superseded)"
        )
    else:
        result["status"] = "ACTIVE_OK" if source_matches else "FAILED"
    result.update(
        ok=not result["problems"],
        protocol_version=m["protocol_version"],
        manifest_sha256=expected,
        source_files=len(current),
        git=m["source_checkpoint"],
    )
    return result


ACTIVE_POINTER = "results/active_protocol.json"


def activate(root: Path, out_dir: Path) -> Path:
    """Designate `out_dir` as the ACTIVE integration protocol (pointer + digest; the manifest itself is never modified)."""
    m = json.loads((out_dir / "protocol_manifest.json").read_text())
    digest = (out_dir / "protocol_manifest.sha256").read_text().split()[0]
    ptr = root / ACTIVE_POINTER
    ptr.write_text(
        json.dumps(
            {
                "version": m["protocol_version"],
                "dir": out_dir.relative_to(root).as_posix()
                if out_dir.is_relative_to(root)
                else str(out_dir),
                "manifest_sha256": digest,
            },
            indent=2,
        )
    )
    return ptr


def resolve_active(root: Path) -> Path:
    ptr = root / ACTIVE_POINTER
    if not ptr.exists():
        raise FileNotFoundError(
            "no active protocol designated (run `ecv protocol freeze ... --activate`)"
        )
    d = json.loads(ptr.read_text())
    out = Path(d["dir"])
    out = out if out.is_absolute() else root / out
    if (out / "protocol_manifest.sha256").read_text().split()[0] != d["manifest_sha256"]:
        raise ValueError("active-protocol pointer does not match the manifest digest")
    return out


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
