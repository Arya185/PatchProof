"""Execute the FROZEN suite inside the restricted sandbox and parse structured results."""

from __future__ import annotations

import json
import time
from pathlib import Path

from patchproof.tools.executor import ToolExecutor
from patchproof.verification.budget import Phase3Budget
from patchproof.verification.freeze import verify_integrity
from patchproof.verification.models import SuiteExecution, TestOutcome

PREFIX = "ECV_RESULT "


def parse_suite_output(
    stdout: str,
    expected_ids: list[str],
    *,
    exit_code: int | None,
    timed_out: bool,
    stderr: str = "",
) -> SuiteExecution:
    seen: dict[str, TestOutcome] = {}
    for line in stdout.splitlines():
        if line.startswith(PREFIX):
            try:
                d = json.loads(line[len(PREFIX) :])
                seen[d["test_id"]] = TestOutcome(
                    test_id=d["test_id"],
                    status=d["status"],
                    message=str(d.get("message", ""))[:300],
                    observed_category=d.get("observed_category"),
                )
            except (ValueError, KeyError, TypeError):
                continue
    outcomes = [seen.get(t) or TestOutcome(test_id=t, status="missing") for t in expected_ids]
    infra = None
    if "ECV_FATAL" in stdout:
        infra = "runner could not load the suite"
    elif exit_code not in (0, None) and not seen:
        infra = f"runner exited {exit_code}: {stderr[-200:]}"
    return SuiteExecution(
        outcomes=outcomes, exit_code=exit_code, timed_out=timed_out, infrastructure_error=infra
    )


def run_suite(
    executor: ToolExecutor,
    suite_dir: Path,
    which: str,
    budget: Phase3Budget,
    *,
    expected_digest: str | None = None,
) -> SuiteExecution:
    """Integrity is verified immediately before EVERY execution; any mismatch raises SuiteIntegrityError."""
    manifest = verify_integrity(suite_dir, expected_digest=expected_digest)
    ids = [t["spec"]["test_id"] for t in manifest["tests"]]
    timeout = budget.exec_timeout(
        sum(t["spec"]["execution_timeout"] for t in manifest["tests"]) + 20
    )
    t0 = time.perf_counter()
    r = executor.run_ecv_suite(which, suite_dir, timeout_s=timeout)
    dur = time.perf_counter() - t0
    budget.add_exec(dur)
    if not r.decision.allowed:
        return SuiteExecution(
            infrastructure_error=f"blocked: {r.decision.reason_code}", duration_s=dur
        )
    run = parse_suite_output(
        r.output,
        ids,
        exit_code=r.exit_code,
        timed_out=bool(r.meta.get("timed_out")),
        stderr=r.meta.get("stderr", ""),
    )
    run.duration_s = round(dur, 2)
    return run
