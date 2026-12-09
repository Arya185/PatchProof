"""Phase 8.9.1: SEPARATE grading entry point for finalized prospective candidates. Never imported by the runner.

Refuses unless (1) every primary case has a final recorded outcome, (2) --authorize-grading is given. Grading is delegated to the
existing `patchproof evaluate candidate` command; outcomes are never fed back to the repair or verification path.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from patchproof.prospective_exec import FreezeLedger, grading_may_start  # noqa: E402

PRIMARY = ["sympy__sympy-16886", "sympy__sympy-24562", "sympy__sympy-15809"]
RESULTS = ROOT / "results" / "prospective"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--authorize-grading", action="store_true")
    a = ap.parse_args()
    ledgers = []
    for iid in PRIMARY:
        runs = sorted((RESULTS / iid).glob("*/ledger.jsonl")) if (RESULTS / iid).exists() else []
        ledgers.append(FreezeLedger(runs[0] if runs else RESULTS / iid / "_none" / "ledger.jsonl", iid))
    if not grading_may_start(ledgers):
        print("BLOCKED: grading unavailable until every primary case has a final recorded outcome")
        return 2
    if not a.authorize_grading:
        print("BLOCKED: official grading needs --authorize-grading (explicit user authorization). Nothing was graded.")
        return 2
    rc = 0
    for led in ledgers:
        if not led.done("queued_for_grading"):
            print(f"{led.case_id}: no candidate queued (final outcome preserved; not graded)")
            continue
        run_id = led.path.parent.name
        rc |= subprocess.run([sys.executable, "-m", "patchproof.cli", "evaluate", "candidate", "--case", led.case_id, "--run-id", run_id, "--confirm-final"], check=False).returncode
    return rc


if __name__ == "__main__":
    sys.exit(main())
