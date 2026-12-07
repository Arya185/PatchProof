"""Explicit protocol selector. Unknown identifiers are rejected; there is no silent fallback. The selection is persisted write-once with the job BEFORE execution
and bound to the implementation digest, so a recorded job cannot be reinterpreted as a successor job."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from patchproof.product.config import PROJECT_ROOT

STABLE, SUCCESSOR = "stable", "successor"
SELECTORS = {STABLE: "product-protocol-1.0", SUCCESSOR: "patchproof-next-0.5"}
DEFAULT = STABLE  # stays stable until the successor has passed a live smoke run
SOURCES = ("src/patchproof/retrieval_next/expand.py", "src/patchproof/retrieval_next/retriever.py", "src/patchproof/retrieval_next/scripted_sie.py", "src/patchproof/product_next/selector.py", "src/patchproof/product_next/runtime.py", "src/patchproof/product_next/agent.py",
           "src/patchproof/repair_next/orchestrator.py", "src/patchproof/repair_next/policy.py", "src/patchproof/repair_next/feedback.py")  # fmt: skip


class ProtocolSelectionError(ValueError):
    pass


def resolve(selector: str | None) -> str:
    s = DEFAULT if selector is None else selector
    if not isinstance(s, str) or s not in SELECTORS:
        raise ProtocolSelectionError(f"unknown protocol selector {str(s)[:40]!r}; allowed: {sorted(SELECTORS)}")
    return s


def implementation_digest(selector: str) -> str:
    if selector == STABLE:
        p = PROJECT_ROOT / "src/patchproof/product/product_protocol_manifest.sha256"
        return p.read_text().strip()
    return hashlib.sha256(json.dumps({r: hashlib.sha256((PROJECT_ROOT / r).read_bytes()).hexdigest() for r in SOURCES}, sort_keys=True).encode()).hexdigest()


def persist(job_dir: Path, selector: str) -> dict[str, str]:
    sel = resolve(selector)
    rec = {"selector": sel, "protocol": SELECTORS[sel], "implementation_digest": implementation_digest(sel)}
    p = Path(job_dir) / "protocol_selection.json"
    if p.exists():
        if json.loads(p.read_text()) != rec:
            raise ProtocolSelectionError("job already bound to a different protocol/implementation; refusing to reinterpret")
        return rec
    p.write_text(json.dumps(rec, sort_keys=True))
    return rec


def load(job_dir: Path) -> dict[str, str]:
    """A job without a persisted selection is a historical job: it keeps its original (stable) interpretation."""
    p = Path(job_dir) / "protocol_selection.json"
    return json.loads(p.read_text()) if p.exists() else {"selector": STABLE, "protocol": SELECTORS[STABLE], "implementation_digest": implementation_digest(STABLE), "note": "no persisted selection: historical job"}
