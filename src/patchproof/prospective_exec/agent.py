"""B1 repair agent for the prospective evaluation: the unmodified stable ProductRepairAgent with ONLY public-test execution routed through the
frozen repository-aware runner profile (prospective-testrunner-1). Policy gating and audit events are preserved; the profile is never switched."""

from __future__ import annotations

import time
from typing import Any

from patchproof.product.agent_adapter import ProductRepairAgent
from patchproof.prospective_exec.testrunner import RunnerProfile, run_profile
from patchproof.tools.policy import ActionRequest, ActionType


class ProspectiveRepairAgent(ProductRepairAgent):
    def __init__(self, *args: Any, profile: RunnerProfile, snapshot_dir: Any, test_records: list[dict[str, Any]], **kw: Any) -> None:  # noqa: ANN401
        super().__init__(*args, **kw)
        self.profile, self.snapshot_dir, self.test_records = profile, snapshot_dir, test_records

    def _run_tests(self, which: str, targets: list[str]) -> dict[str, Any]:
        self._tool()
        req = ActionRequest(ActionType.RUN_TEST, self.case.instance_id, " ".join(targets), flags=("-q", "--tb=short", "-rf"))
        d = self.ex._gate(req)  # noqa: SLF001 - same policy gate the stable executor uses
        if not d.allowed:
            return {"outcome": "blocked", "detail": d.reason_code, "failed": [], "passed": 0, "passed_known": False}
        t0 = time.perf_counter()
        res, rec = run_profile(self.ex.backend, self.profile, self.ex._root(which), list(targets), snapshot=self.snapshot_dir, timeout_s=self.limits.public_test_timeout_s, label=which)  # noqa: SLF001
        self.test_records.append(rec)
        self.ex._done(req, d, t0, "failure" if res["outcome"] == "timed_out" else "success", test_exit_code=res["exit_code"], details={"runner": self.profile.kind, "classification": rec.get("classification")})  # noqa: SLF001
        return res
