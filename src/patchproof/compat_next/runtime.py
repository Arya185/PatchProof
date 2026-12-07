"""Runtime = BudgetedSuccessorRuntime (unchanged budget gate, one shared controller) with the compatibility agent and quotation-aware verifier controller substituted for the
duration of `_pipeline` only (explicit, lock-protected, restored in `finally`)."""

from __future__ import annotations

import threading
from typing import Any

from patchproof.budget_next.runtime import BudgetedSuccessorRuntime
from patchproof.compat_next.agent import CompatSuccessorAgent
from patchproof.compat_next.quotes import QuoteController
from patchproof.product_next import job_runtime

_MU = threading.Lock()


class CompatBudgetedRuntime(BudgetedSuccessorRuntime):
    def _pipeline(self, *a: Any, **k: Any) -> Any:  # noqa: ANN401
        with _MU:
            saved = (job_runtime._EmittingAgent, job_runtime.EvidenceBoundController)  # noqa: SLF001
            job_runtime._EmittingAgent, job_runtime.EvidenceBoundController = CompatSuccessorAgent, QuoteController  # noqa: SLF001
            try:
                return super()._pipeline(*a, **k)
            finally:
                job_runtime._EmittingAgent, job_runtime.EvidenceBoundController = saved  # noqa: SLF001
