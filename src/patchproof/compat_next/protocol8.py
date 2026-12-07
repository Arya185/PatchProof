"""Development protocol `patchproof-next-compat-0.8` (DEVELOPMENT-ONLY, POST-SMOKE; parent patchproof-next-budget-0.7)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from patchproof.agent.actions import SubRead, SubSearch, SubSymbol  # noqa: F401
from patchproof.budget_next.controller import Limits
from patchproof.compat_next import quotes
from patchproof.product.agent_adapter import AGENT_PROMPT_VERSION, nested_batch_actions
from patchproof.product.config import PROJECT_ROOT

PROTOCOL = "patchproof-next-compat-0.8"
PKG = Path(__file__).parent
PATH = PKG / "protocol_manifest_0_8.json"
SOURCES = ("src/patchproof/compat_next/__init__.py", "src/patchproof/compat_next/agent.py", "src/patchproof/compat_next/quotes.py", "src/patchproof/compat_next/runtime.py", "src/patchproof/api/worker_v16.py", "src/patchproof/api/app_v16.py",
           "tests/compat/test_compat.py", "tests/compat/test_integrated.py")  # fmt: skip


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _ref(rel: str) -> str | None:
    p = PROJECT_ROOT / rel
    return p.read_text().strip() if p.exists() else None


def build() -> dict[str, object]:
    from dataclasses import asdict

    return {"protocol": PROTOCOL, "classification": "DEVELOPMENT-ONLY, POST-SMOKE: informed by the observed exploratory failure of job_a50d9ab1958adb63; any rerun on the same fixture is NOT a fresh prospective experiment",
            "parent": {"protocol": "patchproof-next-budget-0.7", "manifest_sha256": _ref("src/patchproof/budget_next/protocol_manifest_0_7.sha256")},
            "source_sha256": {n: _sha((PROJECT_ROOT / n).read_bytes()) for n in SOURCES},
            "action_schema": {"prompt_version_reused": AGENT_PROMPT_VERSION, "inspect_batch_nested_allowed": nested_batch_actions(), "standalone_only": ["list_files", "retrieve_evidence", "inspect_diff"], "source": "derived from patchproof.agent.actions at runtime (no copy)"},
            "invalid_action_feedback": "stable adapter explain_invalid (rejected action, real reason, allowed alternatives, current allowed set) + remaining consecutive invalid-action allowance; never rewrites or executes the action; limit unchanged (5)",
            "evidence_grounding": {"mode": "optional exact quotation resolved by trusted host code", "rules": "unique exact case-sensitive match; digest verified; both quote and numeric span rejected; failures reported with distinct codes", "addendum_sha256": _sha(quotes.QUOTE_ADDENDUM.encode())},
            "preserved_budget": asdict(Limits()), "preserved_verification": ["required constraint coverage", "baseline bug reproduction", "regression invariants", "mutation adequacy", "candidate and frozen-suite integrity", "no verifier generation after freeze", "grounding rules and trusted expected values unchanged"],
            "bindings": ["engine_selection", "budget_binding", "compat_binding (new)"], "start": "python -m uvicorn patchproof.api.app_v16:default_app --factory --host 127.0.0.1 --port 8000"}  # fmt: skip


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
