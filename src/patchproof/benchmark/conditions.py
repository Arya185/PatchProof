"""B0 / B1 / ECV condition records and loaders over existing repair-run artefacts.

Primary comparison design (separates retrieval from verification effects):
  * B0 vs B1  : retrieval effect (lexical vs SIE), each with its OWN candidate, public tests only.
  * B1 vs ECV : verification effect, on the IDENTICAL B1 candidate hash. ECV never regenerates a candidate.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CONDITIONS = ("B0", "B1", "ECV")


@dataclass
class ConditionResult:
    condition: str  # B0 | B1 | ECV
    case_id: str
    run_id: str | None
    candidate_sha256: str | None
    candidate_origin: str  # historical_agent | synthetic_correct | synthetic_defective
    prospective: (
        bool  # True only if the verifier suite was frozen BEFORE this candidate was generated
    )
    public_decision: str  # publicly_verified | unverified | not_attempted | no_candidate
    ecv_decision: str | None = None
    ecv_reasons: list[str] = field(default_factory=list)
    retrieval_mode: str | None = None
    controller_version: str | None = None
    official: str | None = None  # resolved | unresolved | error | blocked | None (not graded)
    notes: list[str] = field(default_factory=list)


def load_run_candidate(runs_dir: Path, run_id: str) -> dict[str, Any]:
    """Read ONLY public run artefacts: frozen.json, candidate.patch, metrics.json, attempt reports."""
    d = Path(runs_dir) / run_id
    frozen = json.loads((d / "frozen.json").read_text()) if (d / "frozen.json").exists() else None
    metrics = json.loads((d / "metrics.json").read_text()) if (d / "metrics.json").exists() else {}
    if frozen is None:
        return {"run_id": run_id, "frozen": None, "patch": None, "metrics": metrics, "targets": []}
    patch = (d / "candidate.patch").read_text()
    if hashlib.sha256(patch.encode()).hexdigest() != frozen["patch_sha256"]:
        raise ValueError(f"run {run_id}: candidate.patch does not match frozen sha256")
    targets: list[str] = []
    for f in sorted(d.glob("attempt_*.json"), key=lambda p: int(p.stem.split("_")[1])):
        t = json.loads(f.read_text()).get("report", {}).get("targets")
        if t:
            targets = t
    return {
        "run_id": run_id,
        "frozen": frozen,
        "patch": patch,
        "metrics": metrics,
        "targets": targets,
    }


def public_status(loaded: dict[str, Any]) -> str:
    if loaded["frozen"] is None:
        return "no_candidate"
    return "publicly_verified" if loaded["frozen"].get("publicly_verified") else "unverified"


def official_status(runs_dir: Path, run_id: str | None) -> str | None:
    """Read only the status written by the one-way trusted evaluator (never fed back to any agent)."""
    if not run_id:
        return None
    f = Path(runs_dir) / run_id / "evaluation.json"
    if not f.exists():
        return None
    st = json.loads(f.read_text()).get("status")
    return "resolved" if st == "resolved" else st
