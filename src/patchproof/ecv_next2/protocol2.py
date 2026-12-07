"""Development protocol `ecv-next-grounding-0.2` (DEVELOPMENT-ONLY; parent ecv-next-diagnostics-0.1)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import TypeAdapter

from patchproof.ecv_next2 import rules, typed
from patchproof.ecv_next2.spec2 import Spec2
from patchproof.product.config import PROJECT_ROOT
from patchproof.verification.capabilities import registry_digest

PROTOCOL = "ecv-next-grounding-0.2"
PKG = Path(__file__).parent
PATH = PKG / "protocol_manifest_0_2.json"
SOURCES = ("__init__.py", "typed.py", "spec2.py", "rules.py", "grounding.py", "analyze2.py", "execute.py", "typed_runner.py")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build() -> dict[str, object]:
    parent = PROJECT_ROOT / "src/patchproof/ecv_next/protocol_manifest_0_1.sha256"
    ap = PROJECT_ROOT / "results/active_protocol.json"
    return {"protocol": PROTOCOL, "classification": "DEVELOPMENT-ONLY; not the final prospective evaluation protocol", "parent": {"protocol": "ecv-next-diagnostics-0.1", "manifest_sha256": parent.read_text().strip() if parent.exists() else None},
            "historical_reference": {"protocol": "ecv-protocol-1.2.1", "active_protocol_file_sha256": _sha(ap.read_bytes()) if ap.exists() else None},
            "typed_schema_sha256": _sha(json.dumps({"spec": Spec2.model_json_schema(), "expr": TypeAdapter(typed.Expr).json_schema()}, sort_keys=True).encode()), "source_sha256": {n: _sha((PKG / n).read_bytes()) for n in SOURCES},
            "behavioral_rule_registry": {"rules": sorted(rules.RULES), "sha256": _sha(json.dumps(sorted(rules.RULES)).encode() + (PKG / "rules.py").read_bytes())}, "capability_registry_sha256": registry_digest(),
            "limits": {"max_depth": typed.MAX_DEPTH, "max_nodes": typed.MAX_NODES, "max_collection": typed.MAX_COLLECTION, "max_string": typed.MAX_STRING, "max_int": typed.MAX_INT, "max_steps": typed.MAX_STEPS, "max_span": 512},
            "grounding_semantics": "span extracted by the trusted validator from the original evidence (unicode code points, half-open); model quote text is never trusted; expected value built from the registered rule; staged outcomes are independent",
            "test_configuration": {"tests": "tests/unit/test_ecv_next2.py", "inference": "none (scripted)", "sandbox": "restricted Docker backend for the runner test"}}  # fmt: skip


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
