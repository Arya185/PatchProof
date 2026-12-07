"""Budgeted successor runtime: SuccessorProductRuntime whose EVERY provider client (extraction, verifier generation, correction, repair generation/revision, embedding, reranking, metadata)
shares one BudgetController through a guarded transport. Limits are fixed constants (never user-supplied) and persisted before execution."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from patchproof.budget_next.controller import BudgetController, Limits
from patchproof.budget_next.transport import GuardedLLM, RoleScopedSIE, guard_client
from patchproof.config import Settings
from patchproof.llm.client import LLMClient, llm_from_settings
from patchproof.product_next.job_runtime import SuccessorProductRuntime
from patchproof.sie.client import SIEClient, client_from_settings

ACTIVE: list[BudgetController] = []  # controllers of running jobs in this process (signal handler cancels them)


def limits_digest(lim: Limits) -> str:
    from dataclasses import asdict

    return hashlib.sha256(json.dumps(asdict(lim), sort_keys=True).encode()).hexdigest()


def persist_config_once(job_dir: Path, ctl: BudgetController) -> None:
    from dataclasses import asdict

    p = Path(job_dir) / "report" / "budget_config.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    cfg = {"protocol": "patchproof-next-budget-0.7", "limits": asdict(ctl.limits), "limits_sha256": limits_digest(ctl.limits), "classification": "hard local limits except credits (soft target on provider-reported usage)"}
    if p.exists():
        if json.loads(p.read_text()) != cfg:
            raise RuntimeError("budget configuration already persisted with different limits")
        return
    p.write_text(json.dumps(cfg, indent=1, sort_keys=True))


class BudgetedSuccessorRuntime(SuccessorProductRuntime):
    def __init__(self, paths: Any, case: Any, settings: Settings, *, llm_client: LLMClient | None = None, sie_client: SIEClient | None = None, limits: Limits | None = None, mocked: bool = False, **kw: Any) -> None:  # noqa: ANN401
        self.budget = BudgetController(limits or Limits(), job_dir=paths.root)
        persist_config_once(paths.root, self.budget)  # persisted BEFORE any execution
        raw = llm_client or llm_from_settings(settings)
        sie = sie_client or client_from_settings(settings)
        guard_client(raw._t, self.budget)
        guard_client(sie, self.budget)
        lim = self.budget.limits
        guarded = GuardedLLM(raw, self.budget, raw)
        super().__init__(paths, case, settings, mode="sie", live=True, llm_factory=lambda: guarded, sie_client=RoleScopedSIE(sie, self.budget), mocked=mocked, max_output_tokens=lim.output_tokens, max_requests=lim.logical_generation,
                         max_seconds=lim.wall_s, max_credits=lim.credit_soft_target, max_attempts=lim.candidates, **kw)  # fmt: skip
        ACTIVE.append(self.budget)

    def run(self, *a: Any, **k: Any) -> Any:  # noqa: ANN401
        try:
            return super().run(*a, **k)
        finally:
            self.budget._persist()  # noqa: SLF001
