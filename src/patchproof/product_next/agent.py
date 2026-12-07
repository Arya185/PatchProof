"""Successor agent (patchproof-next-0.5). Corrects a defect found in repair-next-0.4's `GuidedRepairAgent`: when a REVISION edit was rejected before producing a new candidate
(e.g. protected-path or out-of-workspace edit), the previous candidate's diff was still set and was misread as a duplicate (false NO_PROGRESS).
The 0.4 module is covered by its manifest and is therefore left untouched; this subclass is the explicitly versioned correction."""

from __future__ import annotations

from typing import Any

from patchproof.repair_next.orchestrator import GuidedRepairAgent

CORRECTION = "rejected-revision-not-duplicate-0.5"


class SuccessorRepairAgent(GuidedRepairAgent):
    def _attempt(self, a: Any) -> str:  # noqa: ANN401
        stash = (self.candidate_diff, self.candidate_applied, self.candidate_verified)
        self.candidate_diff, self.candidate_applied = None, False  # a rejected edit must never be mistaken for a new candidate
        verdict = super()._attempt(a)
        if verdict == "rejected":  # the earlier applied candidate is still the workspace state
            self.candidate_diff, self.candidate_applied, self.candidate_verified = stash
        return verdict
