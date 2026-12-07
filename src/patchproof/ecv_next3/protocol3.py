"""Development protocol `ecv-next-controller-0.3` (DEVELOPMENT-ONLY; parents ecv-next-diagnostics-0.1 and ecv-next-grounding-0.2)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from patchproof.ecv_next3 import decision3, prompt3
from patchproof.product.config import PROJECT_ROOT
from patchproof.verification.decision import DecisionConfig

PROTOCOL = "ecv-next-controller-0.3"
PKG = Path(__file__).parent
PATH = PKG / "protocol_manifest_0_3.json"
SOURCES = ("__init__.py", "prompt3.py", "decision3.py", "controller3.py", "fixtures.py")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _parent(rel: str) -> str | None:
    p = PROJECT_ROOT / rel
    return p.read_text().strip() if p.exists() else None


def build() -> dict[str, object]:
    ap = PROJECT_ROOT / "results/active_protocol.json"
    cfg = DecisionConfig()
    return {"protocol": PROTOCOL, "classification": "DEVELOPMENT-ONLY; explicitly selectable; not the final prospective evaluation protocol",
            "parents": {"ecv-next-diagnostics-0.1": _parent("src/patchproof/ecv_next/protocol_manifest_0_1.sha256"), "ecv-next-grounding-0.2": _parent("src/patchproof/ecv_next2/protocol_manifest_0_2.sha256")},
            "historical_reference": {"protocol": "ecv-protocol-1.2.1", "active_protocol_file_sha256": _sha(ap.read_bytes()) if ap.exists() else None},
            "source_sha256": {n: _sha((PKG / n).read_bytes()) for n in SOURCES}, "prompt_hash": prompt3.prompt_hash(), "decision_policy": decision3.POLICY_VERSION,
            "frozen_thresholds": {"min_eligible_mutants": cfg.min_eligible_mutants, "min_mutation_score": cfg.min_mutation_score},
            "budgets": {"max_generation_requests": 2, "correction_rounds": 1, "mutation_attempts": 4, "exec_timeout_s": 60},
            "invariants": ["no generation after freeze", "candidate never shown to generator", "NOT_RUN separate from ABSTAIN", "missing mutation evidence prevents ACCEPT", "unrelated regression does not cover a defect constraint"],
            "test_configuration": {"tests": "tests/unit/test_ecv_next3.py", "fixtures": "scripted synthetic, real Docker; never live", "inference": "none"}}  # fmt: skip


def write() -> str:
    body = json.dumps(build(), indent=1, sort_keys=True)
    PATH.write_text(body)
    PATH.with_suffix(".sha256").write_text(_sha(body.encode()) + "\n")
    return _sha(body.encode())


def verify() -> dict[str, object]:
    if not PATH.exists():
        return {"ok": False}
    body = PATH.read_text()
    return {"ok": json.loads(body) == build() and _sha(body.encode()) == PATH.with_suffix(".sha256").read_text().strip(), "digest": _sha(body.encode())}
