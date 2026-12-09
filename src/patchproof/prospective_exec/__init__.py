"""Prospective execution adapter (prospective-eval-0.9 matched-candidate experiment).

Orchestration and invariants only; no verification algorithm lives here. Stage callables (retrieval, extraction, ECV prepare,
B1 repair, public tests, ECV verify) are injected, so the same adapter runs scripted (tests) or live (Phase 9.0) stages.
Guarantees: the verification suite is frozen (or its absence recorded) BEFORE candidate generation; the ECV evaluation sees the
identical candidate hash and cannot modify it; failures and abstentions are preserved; official grading is only queued after
artifacts are finalized and is unavailable until every case in the campaign has been finalized; one shared budget controller.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from patchproof.budget_next.controller import BudgetController, Limits

STAGES = (
    "protocol_verified",
    "evidence_retrieved",
    "constraints_extracted",
    "suite_frozen",
    "candidate_generated",
    "public_tests_run",
    "ecv_evaluated",
    "artifacts_finalized",
    "queued_for_grading",
)
SUITE_OUTCOMES = {
    "FROZEN",
    "ABSTAIN",
    "PREPARATION_FAILED",
}  # a missing suite is preserved, never silently skipped


class LedgerError(RuntimeError):
    pass


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class FreezeLedger:
    """Append-only, hash-chained per-case stage ledger. Refuses out-of-order, duplicate or inconsistent records."""

    def __init__(self, path: Path, case_id: str) -> None:
        self.path, self.case_id = Path(path), case_id
        self.rows: list[dict[str, Any]] = (
            [json.loads(x) for x in self.path.read_text().splitlines()]
            if self.path.exists()
            else []
        )

    def done(self, stage: str) -> dict[str, Any] | None:
        return next((r for r in self.rows if r["stage"] == stage and r["status"] != "FAILED"), None)

    def record(self, stage: str, status: str = "OK", **data: Any) -> dict[str, Any]:
        if stage not in STAGES:
            raise LedgerError(f"unknown stage {stage}")
        if self.done(stage):
            raise LedgerError(f"stage {stage} already recorded (no overwrite)")
        if status != "FAILED":
            for prior in STAGES[: STAGES.index(stage)]:
                if (
                    prior in ("public_tests_run", "ecv_evaluated")
                    and stage == "artifacts_finalized"
                ):
                    continue  # failures of these stages are preserved but do not block finalization
                if not self.done(prior):
                    raise LedgerError(f"{stage} requires {prior} first")
            if stage == "suite_frozen" and data.get("outcome") not in SUITE_OUTCOMES:
                raise LedgerError(
                    "suite_frozen needs outcome in " + ",".join(sorted(SUITE_OUTCOMES))
                )
            if stage == "candidate_generated" and len(str(data.get("candidate_sha256", ""))) != 64:
                raise LedgerError("candidate hash required")
            if stage in ("public_tests_run", "ecv_evaluated"):
                cand = self.done("candidate_generated")
                if data.get("candidate_sha256") != (cand or {}).get("candidate_sha256"):
                    raise LedgerError(
                        f"{stage}: candidate hash differs from the generated candidate"
                    )
                if stage == "ecv_evaluated" and data.get("candidate_modified") is not False:
                    raise LedgerError("ECV evaluation must not modify the candidate")
        prev = self.rows[-1]["row_sha256"] if self.rows else "0" * 64
        row = {
            "case_id": self.case_id,
            "stage": stage,
            "status": status,
            "t": time.time(),
            "prev": prev,
            **data,
        }
        row["row_sha256"] = sha(json.dumps(row, sort_keys=True, default=str).encode())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a") as fh:
            fh.write(json.dumps(row, sort_keys=True, default=str) + "\n")
        self.rows.append(row)
        return row


def _terminal(led: FreezeLedger) -> bool:
    """A case is final when finalized, or when a pre-candidate stage failed (a recorded failure is a preserved final outcome)."""
    return bool(led.done("artifacts_finalized")) or any(r["status"] == "FAILED" and r["stage"] in STAGES[:5] for r in led.rows)


def grading_may_start(ledgers: list[FreezeLedger]) -> bool:
    """Official outcomes may be requested only when EVERY case of the campaign has a final recorded outcome (finalized, abstained or failed)."""
    return bool(ledgers) and all(_terminal(x) for x in ledgers)


def queue_for_grading(
    ledger: FreezeLedger, ledgers: list[FreezeLedger], candidate_path: Path
) -> dict[str, Any]:
    cand = ledger.done("candidate_generated")
    if not cand:
        raise LedgerError("no candidate to queue")
    if not ledger.done("artifacts_finalized"):
        raise LedgerError("artifacts not finalized")
    if sha(Path(candidate_path).read_bytes()) != cand["candidate_sha256"]:
        raise LedgerError("candidate file changed after generation")
    return ledger.record(
        "queued_for_grading",
        candidate_sha256=cand["candidate_sha256"],
        grading_started=False,
        campaign_finalized=grading_may_start(ledgers),
    )


def assert_evaluator_isolated(evaluator_dir: Path, repo_root: Path, mounts: list[Path]) -> None:
    ev, root = Path(evaluator_dir).resolve(), Path(repo_root).resolve()
    if ev == root or root in ev.parents or ev in root.parents:
        raise LedgerError("evaluator directory must be disjoint from the repository")
    for m in mounts:
        m = Path(m).resolve()
        if m == ev or ev in m.parents or m in ev.parents:
            raise LedgerError(f"evaluator data reachable from mount {m}")


def new_budget(job_dir: Path | None = None) -> BudgetController:
    """ONE controller per case job; retrieval, extraction, verification preparation and repair must all use it (never reset between components)."""
    return BudgetController(Limits(), job_dir=job_dir)


def run_case(
    case_id: str, ledger: FreezeLedger, stages: dict[str, Callable[[], dict[str, Any]]]
) -> str:
    """Runs injected stages in frozen order. A stage exception is recorded as FAILED and stops the case (no silent retry)."""
    for stage in STAGES[:-2]:
        fn = stages.get(stage)
        if fn is None:
            ledger.record(stage, "FAILED", reason="stage_not_provided")
            return "FAILED_" + stage
        try:
            ledger.record(stage, **fn())
        except LedgerError:
            raise
        except Exception as exc:  # noqa: BLE001
            ledger.record(stage, "FAILED", reason=type(exc).__name__)
            if stage in ("public_tests_run", "ecv_evaluated"):
                continue  # preserved; candidate artifacts are still finalized
            return "FAILED_" + stage
    ledger.record("artifacts_finalized")
    return "FINALIZED"
