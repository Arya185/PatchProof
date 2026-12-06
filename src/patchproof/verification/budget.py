"""Phase 3 budget manager. Fails CLOSED: any exhausted budget raises BudgetExceeded, which callers
convert into an ABSTAIN decision (never into an accept)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from patchproof.errors import PatchProofError


class BudgetExceeded(PatchProofError):
    code = "BUDGET_EXCEEDED"

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class Phase3Budget:
    max_extraction_requests: int = 2
    max_verifier_requests: int = 2
    max_retrieval_passes: int = 1
    max_mutants: int = 3
    max_generation_tokens: int = 8000
    per_request_max_tokens: int = 4000
    max_exec_s_each: int = 180
    max_total_exec_s: int = 600
    max_credits: float | None = 8000.0  # provider credits (NOT convertible to tokens); hard stop
    used: dict[str, float] = field(default_factory=lambda: {
        "extraction_requests": 0, "verifier_requests": 0, "retrieval_passes": 0, "output_tokens": 0,
        "input_tokens": 0, "credits": 0.0, "exec_s": 0.0, "http_attempts": 0, "mutants": 0,
    })  # fmt: skip
    t0: float = field(default_factory=time.monotonic)

    def charge(self, kind: str) -> None:
        cap = {
            "extraction_requests": self.max_extraction_requests,
            "verifier_requests": self.max_verifier_requests,
            "retrieval_passes": self.max_retrieval_passes,
            "mutants": self.max_mutants,
        }[kind]
        if self.used[kind] >= cap:
            raise BudgetExceeded(f"{kind}_budget")
        self.used[kind] += 1

    def remaining_output_tokens(self) -> int:
        left = int(self.max_generation_tokens - self.used["output_tokens"])
        if left <= 0:
            raise BudgetExceeded("generation_token_budget")
        return min(left, self.per_request_max_tokens)

    def check_credits(self) -> None:
        if self.max_credits is not None and self.used["credits"] >= self.max_credits:
            raise BudgetExceeded("credit_budget")

    def record_usage(self, *, input_tokens: int | None, output_tokens: int | None, credits: float | None,
                     http_attempts: int | None) -> None:  # fmt: skip
        self.used["input_tokens"] += input_tokens or 0
        self.used["output_tokens"] += output_tokens or 0
        self.used["credits"] += credits or 0.0
        self.used["http_attempts"] += http_attempts or 0

    def exec_timeout(self, requested: int) -> int:
        """Per-execution timeout, shrunk to what the total execution budget still allows."""
        left = self.max_total_exec_s - self.used["exec_s"]
        if left <= 1:
            raise BudgetExceeded("execution_time_budget")
        return int(max(1, min(requested, self.max_exec_s_each, left)))

    def add_exec(self, seconds: float) -> None:
        self.used["exec_s"] += seconds

    def snapshot(self) -> dict[str, Any]:
        return {
            "used": dict(self.used),
            "limits": {k: v for k, v in self.__dict__.items() if k.startswith(("max_", "per_"))},
        }


class BudgetedLLM:
    """A separate LLM handle per role (extraction / verifier): its own message history is the
    caller's responsibility (each call builds fresh messages), its own request counter is here."""

    def __init__(self, llm: Any, budget: Phase3Budget, kind: str) -> None:
        self.llm, self.budget, self.kind = llm, budget, kind
        self.model = getattr(llm, "model", "unknown")
        self.request_ids: list[str] = []

    def chat(self, messages: list[dict[str, str]]):  # noqa: ANN201
        self.budget.check_credits()
        max_tokens = self.budget.remaining_output_tokens()
        self.budget.charge(self.kind)
        try:
            res = self.llm.chat(messages, max_tokens=max_tokens)
        except TypeError:  # scripted test doubles may not accept max_tokens
            res = self.llm.chat(messages)
        self.budget.record_usage(
            input_tokens=res.prompt_tokens, output_tokens=res.completion_tokens,
            credits=res.credits_charged, http_attempts=res.meta.attempts,
        )  # fmt: skip
        if res.meta.request_id:
            self.request_ids.append(res.meta.request_id)
        return res
