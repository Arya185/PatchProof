"""repair-next-0.4: ECV-guided bounded revision around the REAL RepairAgent. The suite is prepared and frozen before the agent runs; every candidate is
verified against the exact same frozen suite; no verifier generation after freezing; global attempt budget is the agent's own Limits.max_attempts."""

from __future__ import annotations

import hashlib
import time
from typing import Any

from patchproof.agent.controller import RepairAgent, State
from patchproof.repair_next import feedback as fbmod
from patchproof.repair_next import policy

PROTOCOL = "repair-next-0.4"
MAX_CANDIDATES = 3  # one initial + at most two revisions


class CountingBackend:
    """Counts sandbox executions; delegates unchanged."""

    def __init__(self, inner: Any) -> None:  # noqa: ANN401
        self.inner, self.runs = inner, 0

    def run(self, *a: Any, **k: Any) -> Any:  # noqa: ANN401
        self.runs += 1
        return self.inner.run(*a, **k)


class GuidedRepairAgent(RepairAgent):
    def __init__(self, *args: Any, ecv: Any, public_runner: Any, **kw: Any) -> None:  # noqa: ANN401
        super().__init__(*args, **kw)
        self.ecv, self.public_runner = ecv, public_runner
        self.lineage: list[dict[str, Any]] = []
        self.feedbacks: list[dict[str, Any]] = []
        self.duplicate_count = 0
        self.no_progress = False
        self.mutation_runs = 0
        self.limits.max_attempts = min(self.limits.max_attempts, MAX_CANDIDATES)  # never looser than the global bound

    def _record(self, verdict: str, sha: str, parent: str | None, trigger: str | None) -> dict[str, Any]:
        rec = {"candidate_id": f"cand_{len(self.lineage) + 1}", "attempt": self.m.repair_attempts, "parent_candidate_sha256": parent, "candidate_sha256": sha, "snapshot_digest": (self.ecv.manifest or {}).get("snapshot_sha256"),
               "frozen_suite_digest": self.ecv.suite_digest, "revision_trigger": trigger, "public_status": "passed" if verdict == "verified" else "failed", "ecv": None, "decision": "NOT_RUN", "reason_codes": [], "mutation": None,
               "budget": {"generation_requests": self.m.llm_requests, "tool_calls": self.m.tool_calls}}  # fmt: skip
        self.lineage.append(rec)
        return rec

    def _attempt(self, a) -> str:  # noqa: ANN001
        parent = next((r["candidate_sha256"] for r in reversed(self.lineage)), None)
        trig = self.lineage[-1].get("_next_trigger") if self.lineage else None
        verdict = super()._attempt(a)
        diff = self.candidate_diff or ""
        if not diff or not self.candidate_applied:
            return verdict
        sha = hashlib.sha256(diff.encode()).hexdigest()
        if any(r["candidate_sha256"] == sha for r in self.lineage):
            self.duplicate_count += 1
            self.no_progress = True
            self.limits.max_attempts = self.m.repair_attempts  # base loop now stops; the earlier rejected candidate is NOT silently reselected
            self.candidate_verified = False
            self.last_failure_kind = "ecv_rejection"
            self._to(State.REVISE)
            return "duplicate_candidate"
        rec = self._record(verdict, sha, parent, trig)
        if verdict != "verified" or not self.ecv.frozen:
            return verdict  # public failure (agent loop owns it) or no verification suite: do not fabricate coverage
        rep = self.ecv.verify(self.ex.candidate_dir if hasattr(self.ex, "candidate_dir") else self.prep.candidate_dir(self.case.instance_id), diff, sha, self.public_runner)
        rec.update(ecv={k: v for k, v in rep.items() if k != "mutation"}, decision=rep["decision"], reason_codes=rep["reason_codes"], mutation=rep.get("mutation"))
        rec["suite_digest_consistent"] = self.ecv.suite_digest == rec["frozen_suite_digest"]
        used = self.m.repair_attempts
        ok, why = policy.revision_trigger(rep["decision"], rep["reason_codes"], used, self.limits.max_attempts)
        rec["revision_eligibility"] = {"eligible": ok, "reason": why}
        if not ok:
            return verdict
        fb = fbmod.build(rep, self.ecv.manifest, self.ecv.constraints, {"attempts_remaining": self.limits.max_attempts - used, "attempts_total": self.limits.max_attempts})
        self.feedbacks.append(fb)
        rec["_next_trigger"] = why
        self.candidate_verified = False
        self.after_verification_failure = True
        self.last_failure_kind = "ecv_rejection"
        self.feedback = fbmod.render(fb)
        self._to(State.REVISE)
        return "ecv_feedback"


def run_guided(agent: GuidedRepairAgent) -> dict[str, Any]:
    t0 = time.monotonic()
    m = agent.run()
    if agent.no_progress:
        m.termination_reason = "no_progress:duplicate_candidate:" + m.termination_reason
    final = agent.lineage[-1] if agent.lineage else None
    return {"protocol": PROTOCOL, "execution_status": agent.state.value, "repair_outcome": m.candidate_status, "termination_reason": m.termination_reason, "candidate_count": len(agent.lineage), "revision_count": max(0, agent.m.repair_attempts - 1),
            "verification_decision_initial": agent.lineage[0]["decision"] if agent.lineage else "NOT_RUN", "verification_decision_final": final["decision"] if final else "NOT_RUN", "duplicate_candidates": agent.duplicate_count,
            "no_progress": agent.no_progress, "feedback_count": len(agent.feedbacks), "lineage": [{k: v for k, v in r.items() if not k.startswith("_")} for r in agent.lineage],
            "budget": {"generation_requests": m.llm_requests, "tool_calls": m.tool_calls, "attempts": m.repair_attempts, "attempts_cap": agent.limits.max_attempts, "wall_s": round(time.monotonic() - t0, 2)}}  # fmt: skip
