"""Development protocol `patchproof-next-product-0.6` (DEVELOPMENT-ONLY; parent patchproof-next-0.5): API 1.4 + engine-aware worker + successor job runtime + website integration."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from patchproof.api import app_v14
from patchproof.product.config import PROJECT_ROOT
from patchproof.product_next import selector

PROTOCOL = "patchproof-next-product-0.6"
PKG = Path(__file__).parent
PATH = PKG / "protocol_manifest_0_6.json"
SOURCES = ("src/patchproof/api/app_v14.py", "src/patchproof/api/worker_v14.py", "src/patchproof/product_next/job_runtime.py", "src/patchproof/product_next/agent.py", "src/patchproof/product_next/selector.py", "dashboard/src/product/Lineage.tsx",
           "dashboard/src/product/Workspace.tsx", "dashboard/src/product/JobDetail.tsx", "dashboard/src/product/api.ts", "dashboard/src/product/types.ts", "tests/api/test_v14.py", "tests/api/scripted_successor.py")  # fmt: skip
EVENTS = ["engine_selected", "snapshot_prepared", "repository_validated", "sandbox_preflight_passed", "indexing_completed", "structural_expansion_completed", "constraints_extracted", "verification_correction (only if executed)", "suite_frozen", "candidate_generated",
          "ecv_verification_completed", "revision_requested (only if triggered)", "mutation_verification_completed (only if run)", "final_decision", "public_tests_completed", "job_completed"]  # fmt: skip


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _ref(rel: str) -> str | None:
    p = PROJECT_ROOT / rel
    return p.read_text().strip() if p.exists() else None


def build() -> dict[str, object]:
    return {"protocol": PROTOCOL, "classification": "DEVELOPMENT-ONLY; successor engine is experimental, not live-validated; stable is the default", "api": app_v14.API_VERSION,
            "parent": {"protocol": "patchproof-next-0.5", "manifest_sha256": _ref("src/patchproof/product_next/protocol_manifest_0_5.sha256")},
            "earlier_api_manifests": {n: _ref(f"src/patchproof/api/{n}.sha256") for n in ("api_manifest", "api_manifest_1_1", "api_manifest_1_2", "api_manifest_1_2_1", "api_manifest_1_3")},
            "source_sha256": {n: _sha((PROJECT_ROOT / n).read_bytes()) for n in SOURCES},
            "runtime_selector": {"options": selector.SELECTORS, "default": selector.DEFAULT, "persisted": "protocol_selection.json, write-once, before the job record exists", "worker_verifies_digest_before_execution": True, "unknown_rejected": True},
            "budget": {"max_candidates": 3, "max_verifier_generation_requests": 2, "shared_provider_request_cap": 40, "output_token_cap": 15000, "wall_clock_s": 600, "credits": "agent hard stop reads credits reported AFTER each call (overshoot by one call possible); no prospective provider cap"},
            "approval_export": "unchanged ApprovalService/export; final-candidate hash + snapshot digest + job id + decision binding; REJECT/NOT_RUN blocked; ABSTAIN needs risk acknowledgement; earlier candidates unreachable", "event_schema": EVENTS,
            "lineage_endpoint": "/api/jobs/{id}/lineage (bounded, sanitized; stable jobs: unavailable)", "start": "python -m uvicorn patchproof.api.app_v14:default_app --factory --host 127.0.0.1 --port 8000"}  # fmt: skip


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
