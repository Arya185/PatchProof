"""Development protocol `patchproof-next-budget-0.7` (DEVELOPMENT-ONLY; parent patchproof-next-product-0.6)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from patchproof.budget_next.controller import Limits
from patchproof.product.config import PROJECT_ROOT

PROTOCOL = "patchproof-next-budget-0.7"
PKG = Path(__file__).parent
PATH = PKG / "protocol_manifest_0_7.json"
SOURCES = ("src/patchproof/budget_next/__init__.py", "src/patchproof/budget_next/controller.py", "src/patchproof/budget_next/transport.py", "src/patchproof/budget_next/runtime.py", "src/patchproof/api/worker_v15.py", "src/patchproof/api/app_v15.py",
           "tests/budget/test_budget_next.py", "tests/budget/scripted_http.py", "tests/budget/test_integrated.py")  # fmt: skip


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _ref(rel: str) -> str | None:
    p = PROJECT_ROOT / rel
    return p.read_text().strip() if p.exists() else None


def build() -> dict[str, object]:
    return {"protocol": PROTOCOL, "classification": "DEVELOPMENT-ONLY; scripted-transport tested; no live validation", "api": "api-1.5", "parent": {"protocol": "patchproof-next-product-0.6", "manifest_sha256": _ref("src/patchproof/product_next/protocol_manifest_0_6.sha256")},
            "source_sha256": {n: _sha((PROJECT_ROOT / n).read_bytes()) for n in SOURCES}, "limits": asdict(Limits()),
            "transport": "every provider HTTP attempt crosses one gated session.request on a genuine requests.Session (no redirects, adapter max_retries=0); metadata, embedding, rerank, generation and retries all counted; unknown endpoints refused",
            "input_token_method": "conservative upper bound = UTF-8 byte length of the serialized request body + 512 per attempt (a token covers >= 1 byte); reconciled to provider-reported prompt_tokens when present; reservation retained when usage is missing or the request failed after dispatch; exceeding the reservation halts the job",
            "output_token_method": "max_tokens clamped to the remaining budget and reserved before dispatch; reconciled to reported completion_tokens; retained when uncertain",
            "retry_policy": "max 2 retries per logical request (generation: only 429/503 with Retry-After and no fallback header; 401/402/403/4xx never retried); every retry is a gated HTTP attempt; sleeps refuse to cross the deadline",
            "credit_semantics": "soft target 15000 on provider-reported credits across all roles; unknown credits reported as unknown (null), never zero; an already dispatched request may exceed it; not a financial cap",
            "deadline": "one monotonic 600 s job deadline checked before every request/retry; request timeouts clamped to the remaining time", "cancellation": "SIGTERM handler cancels the job's controller before the process exits; a cancelled controller dispatches nothing",
            "verifier_after_freeze": "0 (SuccessorController refuses; verifier role also capped at 2 logical requests)", "binding": "budget_binding.json written write-once at job creation (api-1.5) and verified by worker_v15; successor jobs without it are refused"}  # fmt: skip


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
