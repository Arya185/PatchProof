"""Versioned API manifest (api-1.0). Separate from product-protocol-1.0, whose covered sources are unchanged by the API layer."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from patchproof.product.protocol import PRODUCT_PROTOCOL, verify_manifest

API_VERSION = "api-1.0"
PKG = Path(__file__).parent
PATH = PKG / "api_manifest.json"
SOURCES = ("app.py", "schemas.py", "scheduler.py", "store.py", "worker.py")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build() -> dict[str, object]:
    pm = verify_manifest()
    return {"api": API_VERSION, "source_sha256": {n: _sha((PKG / n).read_bytes()) for n in SOURCES}, "product_protocol": PRODUCT_PROTOCOL, "product_manifest_sha256": pm.get("digest"),
            "note": "API modules wrap the unmodified product runtime; execution behaviour is governed by the product protocol manifest"}  # fmt: skip


def write() -> str:
    body = json.dumps(build(), indent=1, sort_keys=True)
    PATH.write_text(body)
    PATH.with_suffix(".sha256").write_text(_sha(body.encode()) + "\n")
    return _sha(body.encode())


def verify() -> dict[str, object]:
    if not PATH.exists():
        return {"ok": False, "reason": "missing"}
    stored = PATH.read_text()
    live = build()
    return {"ok": json.loads(stored) == live and _sha(stored.encode()) == PATH.with_suffix(".sha256").read_text().strip(), "digest": _sha(stored.encode())}
