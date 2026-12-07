"""Versioned product execution protocol (separate from historical protocol 1.2.1, which is only referenced)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from patchproof.agent.controller import CONTROLLER_VERSION
from patchproof.product import agent_adapter, ecv_adapter
from patchproof.product.config import PROJECT_ROOT

PRODUCT_PROTOCOL = "product-protocol-1.0"
PKG = Path(__file__).parent
MANIFEST_PATH = PKG / "product_protocol_manifest.json"
SOURCES = ("agent_adapter.py", "ecv_adapter.py", "diagnostics.py", "runtime.py", "safety.py", "result.py", "case_factory.py", "ingest.py", "environment.py", "config.py", "jobs.py")
CORRECTION_BUDGET = {"agent_invalid_in_row": "unchanged (engine default 5)", "ecv_verifier_requests_total": 2, "ecv_semantic_correction_rounds_max": 1}


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build_manifest(action_mode: str = "batch") -> dict[str, Any]:
    active = PROJECT_ROOT / "results" / "active_protocol.json"
    hist = json.loads(active.read_text()) if active.exists() else {}
    allowed = frozenset({"read_file", "list_files", "search", "symbol_lookup", "retrieve_evidence", "inspect_batch", "inspect_diff", "create_reproducer", "abstain"})
    return {
        "protocol": PRODUCT_PROTOCOL, "kind": "product execution protocol; not a benchmark protocol",
        "historical_protocol_reference": {"active_protocol_file": "results/active_protocol.json", "content_sha256": _sha(active.read_bytes()) if active.exists() else None, "fields": {k: hist.get(k) for k in ("version", "digest", "manifest_sha256") if k in hist}},
        "engine_versions": {"agent_controller": CONTROLLER_VERSION, "ecv_policy": "ecv-v1.1"},
        "source_sha256": {n: _sha((PKG / n).read_bytes()) for n in SOURCES},
        "prompts": {"agent": {"version": agent_adapter.AGENT_PROMPT_VERSION, "sha256": _sha(agent_adapter.product_system_prompt(action_mode).encode()), "action_mode": action_mode},
                    "verifier_guidance": {"version": ecv_adapter.VERIFIER_GUIDANCE_VERSION, "sha256": _sha(ecv_adapter.GUIDANCE.encode())}},
        "action_capabilities": {"nested_batch_actions": agent_adapter.nested_batch_actions(), "default_mode": action_mode,
                                "capability_text_sha256": _sha(agent_adapter.capability_text(allowed, action_mode).encode())},
        "precondition_coverage_policy": {"version": ecv_adapter.COVERAGE_POLICY_VERSION, "rules": [n for n, _r, _k in ecv_adapter._RULES], "unmapped": "UNSUPPORTED -> quarantine", "fail_closed": True},
        "correction_budgets": CORRECTION_BUDGET,
        "model_configuration": "taken from Settings at run time (embedding BAAI/bge-m3, rerank Qwen/Qwen3-Reranker-0.6B, generation via SIE, reasoning_effort=none); recorded in each product report",
        "safety": {"sandbox": "network none, read-only root, caps dropped, non-root, job-only mounts", "credentials": "controller process only", "diagnostics": "hashes, lengths, codes; no raw provider text"},
    }


def write_manifest(action_mode: str = "batch") -> str:
    m = build_manifest(action_mode)
    body = json.dumps(m, indent=1, sort_keys=True)
    MANIFEST_PATH.write_text(body)
    d = _sha(body.encode())
    MANIFEST_PATH.with_suffix(".sha256").write_text(d + "\n")
    return d


def verify_manifest() -> dict[str, Any]:
    if not MANIFEST_PATH.exists():
        return {"ok": False, "reason": "manifest missing"}
    body = MANIFEST_PATH.read_text()
    stored = json.loads(body)
    digest = _sha(body.encode())
    recorded = MANIFEST_PATH.with_suffix(".sha256").read_text().strip() if MANIFEST_PATH.with_suffix(".sha256").exists() else None
    live = build_manifest(stored["prompts"]["agent"]["action_mode"])
    drift = sorted(k for k in live["source_sha256"] if live["source_sha256"][k] != stored["source_sha256"].get(k))
    ok = digest == recorded and live == stored
    return {"ok": ok, "digest": digest, "digest_matches_file": digest == recorded, "source_drift": drift, "protocol": stored["protocol"]}
