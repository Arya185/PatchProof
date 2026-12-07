"""Phase 4.1 bounded LIVE spec-generation smoke on the GENERIC synthetic widget fixture (no historical data).

Extraction is scripted (0 API calls); the verifier is the real SIE model. Two matched arms (same provider,
model, evidence, constraints, budgets): prompt WITHOUT the capability block (ecv-spec-v3 equivalent) and WITH
it (ecv-spec-v4). At most 2 verifier requests per arm (4 total), 2000 tokens per request."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

from patchproof.config import Settings
from patchproof.llm.client import llm_from_settings
from patchproof.verification import counterexamples as cx
from patchproof.verification.budget import BudgetedLLM, Phase3Budget
from patchproof.verification.controller import PrepareFailure
from patchproof.verification.decision import POLICY_V11, DecisionConfig
from patchproof.verification.synthetic import make_env
from patchproof.verification.synthetic_v11 import WIDGET_FILES, WIDGET_ISSUE, widget_constraints


def run_arm(name: str, with_caps: bool, out: Path) -> dict:
    settings = Settings()
    llm = llm_from_settings(settings)
    llm.max_tokens = 2000
    budget = Phase3Budget(max_verifier_requests=2, max_extraction_requests=1, per_request_max_tokens=2000,
                          max_generation_tokens=4000, max_credits=4000.0, max_mutants=3)  # fmt: skip
    real_block = cx._capability_block
    if not with_caps:
        cx._capability_block = lambda: ""  # type: ignore[assignment]
    t0 = time.monotonic()
    try:
        with tempfile.TemporaryDirectory() as td:
            env = make_env(Path(td), issue=WIDGET_ISSUE, extraction=widget_constraints, files=WIDGET_FILES,
                           cfg=DecisionConfig(policy_version=POLICY_V11), budget=budget)  # fmt: skip
            env.ctl.verifier_llm = BudgetedLLM(llm, budget, "verifier_requests")
            try:
                m = env.ctl.prepare("live-" + name)
                outcome, diag = "FROZEN", m.get("diagnostics", {})
            except PrepareFailure as exc:
                outcome, diag = f"ABSTAIN {exc.reason.value}", getattr(exc, "diagnostics", {})
    finally:
        cx._capability_block = real_block  # type: ignore[assignment]
    pol = diag.get("policy_v11", {})
    funnel = pol.get("funnel") or {}
    if not funnel and "specs" in diag:
        funnel = {"generated": diag["specs"]["valid"] + len(diag["specs"]["rejected"]), "schema_and_capability_valid": diag["specs"]["valid"]}
    return {
        "arm": name, "prompt": cx.PROMPT_VERSION_V11 if with_caps else cx.PROMPT_VERSION_V11_LEGACY + " (capability block disabled)",
        "outcome": outcome, "funnel": funnel, "static_rejected": diag.get("specs", {}).get("rejected"),
        "correction_round": diag.get("spec_correction_round"),
        "quarantine": pol.get("quarantine"), "usage": budget.snapshot()["used"], "wall_s": round(time.monotonic() - t0, 1),
    }  # fmt: skip


if __name__ == "__main__":
    out = Path(sys.argv[1])
    res = {"label": "LIVE SIE verifier on generic synthetic fixture; extraction scripted (0 calls); n=1 per arm, no significance claimed",
           "arms": [run_arm("before", False, out), run_arm("after", True, out)]}  # fmt: skip
    out.write_text(json.dumps(res, indent=2, default=str))
    print(json.dumps({a["arm"]: (a["outcome"], a["funnel"], a["usage"]) for a in res["arms"]}, indent=1, default=str))
