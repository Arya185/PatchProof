"""Phase 8.9: run the repository's EXISTING public test files at the frozen baseline (network-less, read-only snapshot mount).
Records exit code, duration and summary counters only. Evaluator-only data is not mounted. No inference."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMG = "sweb.env.py.arm64.c795f4b88616b8462021ed:latest"
TESTS = {  # public test modules chosen from the issue text (module named by the issue), not from held-out data
    "sympy__sympy-16886": "sympy/crypto/tests/test_crypto.py",
    "sympy__sympy-24562": "sympy/core/tests/test_numbers.py",
    "sympy__sympy-15809": "sympy/functions/elementary/tests/test_miscellaneous.py",
}  # fmt: skip
SCRIPT = "source /opt/miniconda3/bin/activate && conda activate testbed && PYTHONDONTWRITEBYTECODE=1 python bin/test -C --no-colors {t}"


def main() -> int:
    out, res = ROOT / "prospective/execution/baseline_public_tests.json", []
    for iid, t in TESTS.items():
        snap = (ROOT / "workspaces/prospective_0_9" / iid / "snapshot").resolve()
        assert (snap / t).is_file()
        cmd = ["docker", "run", "--rm", "--network", "none", "--memory", "2g", "--cpus", "2", "--pids-limit", "512", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
               "-v", f"{snap}:/snap:ro", "-w", "/snap", IMG, "bash", "-lc", SCRIPT.format(t=t)]  # fmt: skip
        t0 = time.monotonic()
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
            rc, text = p.returncode, p.stdout + p.stderr
        except subprocess.TimeoutExpired:
            rc, text = None, ""
        fin = [ln for ln in text.splitlines() if "tests finished" in ln]
        tail = fin[-1:] or (text.strip().splitlines()[-1:] if text else [])
        m = re.search(r"(\d+) passed", text)
        res.append({"instance_id": iid, "public_test_module": t, "exit_code": rc, "timed_out": rc is None, "duration_s": round(time.monotonic() - t0, 1),
                    "passed_count": int(m.group(1)) if m else "UNKNOWN", "summary_line": tail[-1][:160] if tail else "NOT_RUN", "mounted": ["snapshot (read-only)"], "evaluator_data_mounted": False})  # fmt: skip
        print(iid, rc, res[-1]["duration_s"], res[-1]["summary_line"])
    with open(out, "x") as fh:
        fh.write(json.dumps({"report_version": "prospective-baseline-public-tests-1", "image": IMG, "results": res}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
