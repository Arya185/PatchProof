"""Successor repair agent that REUSES the stable product adapter's schema-derived prompt, capability text and invalid-action explanations (ProductRepairAgent)
while keeping ECV-guided revision, lineage, baseline resets and the budget-gated clients. Root cause it fixes (observed live): the successor agent derived from the
base RepairAgent, whose prompt did not state that `inspect_batch` accepts ONLY read_file/search/symbol_lookup; the model nested `list_files`, the schema rejected it
5 times in a row. The prompt now advertises exactly the dispatcher's accepted actions; invalid actions are never rewritten or executed."""

from __future__ import annotations

from typing import Any

from patchproof.product.agent_adapter import ProductRepairAgent
from patchproof.product_next.job_runtime import _EmittingAgent  # noqa: PLC2701

FEEDBACK_MAX = 1400


class CompatSuccessorAgent(_EmittingAgent, ProductRepairAgent):
    def __init__(self, *args: Any, **kw: Any) -> None:  # noqa: ANN401
        kw.setdefault("mode_actions", "batch")
        super().__init__(*args, **kw)

    def _generate(self, allowed: frozenset[str]):  # noqa: ANN202
        before = self.invalid_in_row
        action = super()._generate(allowed)  # stable adapter: validates, never rewrites, replaces parser text with schema-derived feedback
        if action is None and self.invalid_in_row > before:
            left = max(0, self.limits.max_invalid_in_row - self.invalid_in_row)
            self.feedback = (self.feedback or "")[:FEEDBACK_MAX] + f" Remaining invalid-action allowance: {left} of {self.limits.max_invalid_in_row} consecutive invalid replies before the run stops."
        return action
