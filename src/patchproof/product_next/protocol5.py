"""Development protocol `patchproof-next-0.5` (DEVELOPMENT-ONLY; parent repair-next-0.4)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from patchproof.evidence.selector import Weights
from patchproof.product.config import PROJECT_ROOT
from patchproof.product_next import selector
from patchproof.retrieval_next import expand

PROTOCOL = "patchproof-next-0.5"
PKG = Path(__file__).parent
PATH = PKG / "protocol_manifest_0_5.json"
SOURCES = tuple(selector.SOURCES) + ("src/patchproof/retrieval_next/__init__.py", "src/patchproof/retrieval_next/fixture.py", "src/patchproof/product_next/__init__.py")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _ref(rel: str) -> str | None:
    p = PROJECT_ROOT / rel
    return p.read_text().strip() if p.exists() else None


def build() -> dict[str, object]:
    ap = PROJECT_ROOT / "results/active_protocol.json"
    lim = expand.Limits()
    return {"protocol": PROTOCOL, "classification": "DEVELOPMENT-ONLY; successor selectable explicitly; stable stays default; not the final prospective evaluation protocol",
            "parent": {"protocol": "repair-next-0.4", "manifest_sha256": _ref("src/patchproof/repair_next/protocol_manifest_0_4.sha256")},
            "earlier": {"ecv-next-controller-0.3": _ref("src/patchproof/ecv_next3/protocol_manifest_0_3.sha256"), "ecv-next-grounding-0.2": _ref("src/patchproof/ecv_next2/protocol_manifest_0_2.sha256"), "ecv-next-diagnostics-0.1": _ref("src/patchproof/ecv_next/protocol_manifest_0_1.sha256")},
            "historical_reference": {"ecv-protocol-1.2.1_active_file_sha256": _sha(ap.read_bytes()) if ap.exists() else None, "product-protocol-1.0": _ref("src/patchproof/product/product_protocol_manifest.sha256")},
            "source_sha256": {n: _sha((PROJECT_ROOT / n).read_bytes()) for n in SOURCES},
            "structural_expansion": {"version": expand.EXPANSION_VERSION, "max_depth": lim.max_depth, "max_additional": lim.max_additional, "per_seed": lim.per_seed, "kinds": list(expand.KIND_ORDER), "priors_heuristic_not_trained": expand.PRIOR,
                                     "unresolved_policy": "dynamic or unparseable references are reported, never added as edges"},
            "fusion_selection": {"reused": "existing BM25 + symbol localisation + SIE embedding + SIE rerank + select_evidence", "weights_defaults": asdict(Weights()), "added": "expansion at candidate-pool stage; final budget unchanged"},
            "models": {"embedding": "BAAI/bge-m3", "rerank": "Qwen/Qwen3-Reranker-0.6B", "generation": "deepseek-ai/DeepSeek-V4.1-Flash-1017 (configured; no live call during implementation)"},
            "budget": {"max_candidates": 3, "max_revisions": 2, "verifier_generation_requests": 2, "verifier_generation_after_freeze": 0, "extraction_requests": "existing retries (<=2)"},
            "selector": {"options": selector.SELECTORS, "default": selector.DEFAULT, "unknown": "rejected", "persisted_with_job": True, "successor_implementation_digest": selector.implementation_digest(selector.SUCCESSOR)},
            "api_adapter": "not implemented in this phase (CLI/script successor path only); API manifests through 1.3 untouched",
            "correction": {"id": "rejected-revision-not-duplicate-0.5", "applies_to": "repair-next-0.4 GuidedRepairAgent (module left unmodified)"}}  # fmt: skip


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
