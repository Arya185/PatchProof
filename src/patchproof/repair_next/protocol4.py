"""Development protocol `repair-next-0.4` (DEVELOPMENT-ONLY; parent ecv-next-controller-0.3)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from patchproof.ecv_next3 import prompt3
from patchproof.product.config import PROJECT_ROOT
from patchproof.repair_next import feedback, orchestrator, policy

PROTOCOL = "repair-next-0.4"
PKG = Path(__file__).parent
PATH = PKG / "protocol_manifest_0_4.json"
SOURCES = ("__init__.py", "policy.py", "feedback.py", "orchestrator.py")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _ref(rel: str) -> str | None:
    p = PROJECT_ROOT / rel
    return p.read_text().strip() if p.exists() else None


def build() -> dict[str, object]:
    ap = PROJECT_ROOT / "results/active_protocol.json"
    return {"protocol": PROTOCOL, "classification": "DEVELOPMENT-ONLY; explicitly selectable; adaptive to the frozen suite (feedback influences repair) so NOT an independent held-out evaluation; not the final prospective protocol",
            "parent": {"protocol": "ecv-next-controller-0.3", "manifest_sha256": _ref("src/patchproof/ecv_next3/protocol_manifest_0_3.sha256")},
            "earlier": {"ecv-next-diagnostics-0.1": _ref("src/patchproof/ecv_next/protocol_manifest_0_1.sha256"), "ecv-next-grounding-0.2": _ref("src/patchproof/ecv_next2/protocol_manifest_0_2.sha256")},
            "historical_reference": {"protocol": "ecv-protocol-1.2.1", "active_protocol_file_sha256": _sha(ap.read_bytes()) if ap.exists() else None},
            "source_sha256": {n: _sha((PKG / n).read_bytes()) for n in SOURCES}, "verifier_prompt_hash": prompt3.prompt_hash(), "repair_prompt": "unchanged RepairAgent prompts; feedback appended through the agent's existing feedback channel",
            "feedback_schema_sha256": feedback.schema_hash(), "revision_policy": {"version": policy.POLICY_VERSION, "sha256": _sha(json.dumps({"allowed": policy.ALLOWED, "prohibited": policy.PROHIBITED}, sort_keys=True).encode())},
            "candidate_lineage_schema": ["candidate_id", "attempt", "parent_candidate_sha256", "candidate_sha256", "snapshot_digest", "frozen_suite_digest", "revision_trigger", "public_status", "decision", "reason_codes", "mutation", "budget"],
            "limits": {"max_candidates": orchestrator.MAX_CANDIDATES, "max_revisions": orchestrator.MAX_CANDIDATES - 1, "verifier_generation_after_freeze": 0, "ecv_generation_requests": 2},
            "mutation": {"min_eligible_mutants": 2, "min_mutation_score": 0.67, "attempts": 4, "operator_set": "v1.1"}, "test_configuration": {"tests": "tests/unit/test_repair_next.py", "demo": "scripts/run_repair_next_demo.py", "inference": "none (scripted)"}}  # fmt: skip


def write() -> str:
    if PATH.exists() or PATH.with_suffix(".sha256").exists():
        raise FileExistsError("manifest exists; refusing to overwrite")
    body = json.dumps(build(), indent=1, sort_keys=True)
    PATH.write_text(body)
    PATH.with_suffix(".sha256").write_text(_sha(body.encode()) + "\n")
    return _sha(body.encode())


def verify() -> dict[str, object]:
    if not PATH.exists():
        return {"ok": False}
    body = PATH.read_text()
    return {"ok": json.loads(body) == build() and _sha(body.encode()) == PATH.with_suffix(".sha256").read_text().strip(), "digest": _sha(body.encode())}
