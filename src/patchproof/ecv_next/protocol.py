"""Development protocol `ecv-next-diagnostics-0.1` manifest. DEVELOPMENT-ONLY: not the final prospective evaluation protocol."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from patchproof.ecv_next import prompt
from patchproof.ecv_next.diagnostics import DIAG_SCHEMA, SpecDiagnostic
from patchproof.product.config import PROJECT_ROOT
from patchproof.verification.capabilities import registry_digest

PROTOCOL = "ecv-next-diagnostics-0.1"
PKG = Path(__file__).parent
PATH = PKG / "protocol_manifest_0_1.json"
SOURCES = ("__init__.py", "diagnostics.py", "analysis.py", "coverage.py", "feedback.py", "prompt.py")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build() -> dict[str, object]:
    ap = PROJECT_ROOT / "results" / "active_protocol.json"
    return {"protocol": PROTOCOL, "classification": "DEVELOPMENT-ONLY; not the final prospective evaluation protocol (that configuration is frozen later, before the fresh cohort)",
            "source_sha256": {n: _sha((PKG / n).read_bytes()) for n in SOURCES}, "prompt": {"version": prompt.PROMPT_VERSION, "guidance_sha256": _sha(prompt.successor_guidance().encode())}, "capability_registry_sha256": registry_digest(),
            "diagnostic_schema": {"id": DIAG_SCHEMA, "sha256": _sha(json.dumps(SpecDiagnostic.model_json_schema(), sort_keys=True).encode())}, "test_configuration": {"tests": "tests/unit/test_ecv_next.py", "model": "scripted responses only; no inference"},
            "historical_parent": {"protocol": "ecv-protocol-1.2.1", "active_protocol_file_sha256": _sha(ap.read_bytes()) if ap.exists() else None, "relationship": "wraps the frozen validators; no frozen file modified"}}  # fmt: skip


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
