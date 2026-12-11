"""E2-R: post-hoc amendment 1 (one fixture, two initial requests, no correction). Label: POST-HOC AMENDMENT AFTER OBSERVING E2 OUTCOMES (fixture defect). Reuses e2.py unmodified.
Usage: e2r.py --freeze | --verify | --paid OUT.json | --analyze RAW.json OUT.json"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import e2  # noqa: E402
import e2r_fixtures as GR  # noqa: E402
import protocol  # noqa: E402
from common import OUT, workdir  # noqa: E402

HERE = Path(__file__).resolve().parent
AMEND = HERE / "protocol_amendment_1.json"
# remaining authorization after E2, computed conservatively on REQUESTED output tokens (16 x 640 = 10,240 of 12,000 used) and reported/committed input and credits
LIMITS = dict(logical_generation=2, http_attempts=4, input_tokens=20_000, output_tokens=1_300, wall_s=600.0, max_retries_per_request=1, verifier_requests=2, credit_soft_target=1_200.0)
PLAN = [("G2R_documentation_example_module_named", "P1")]  # then P0


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build() -> dict[str, Any]:
    return {"amendment": "phase9_2-amendment-1", "label": "POST-HOC AMENDMENT AFTER OBSERVING E2 OUTCOMES (fixture defect); n=1 fixture; initial request only",
            "parent_protocol_manifest_sha256": protocol.MANIFEST.with_suffix(".sha256").read_text().strip(),
            "reason": "E2 outcome: all 12 generated specifications were rejected at the module stage because no fixture told the generator the approved module path; E2 therefore carried no information about the rule stage. The defect is in the experiment fixtures, not in ecv-next-expressibility-0.4 (unchanged).",
            "scope": "G2 only (the fixture that distinguishes the two validators), both conditions, ONE initial request each, NO correction round, identical model/settings/max_tokens=640",
            "changes_vs_E2": ["constraint statement names the module `pkg.listkit`", "no correction round (budget)"],
            "unchanged": ["evidence text and span", "approved symbol", "preconditions", "model and generation settings", "native P0/P1 controllers", "scoring definitions", "expected classifications (P0: none, P1: usable_regression), declared before any amended request"],
            "authorization_accounting": {"logical_requests": "16 used of 24; amendment <= 2", "requested_output_tokens": "10,240 used of 12,000 (16 x 640); amendment <= 1,280", "http_attempts": "17 used of 36; amendment <= 4", "limits_applied": LIMITS},
            "not_done": ["G1 re-issue and corrections (insufficient remaining requested-output budget under the conservative reading)", "any change to ecv-next-expressibility-0.4", "any manual repair of model specifications"],
            "files_sha256": {n: _sha((HERE / n).read_bytes()) for n in ("e2r.py", "e2r_fixtures.py")}, "frozen_e2_files_sha256": {n: _sha((HERE / n).read_bytes()) for n in ("e2.py", "e2_fixtures.py", "common.py")}}


def freeze() -> str:
    body = json.dumps(build(), indent=1, sort_keys=True)
    AMEND.write_text(body)
    AMEND.with_suffix(".sha256").write_text(_sha(body.encode()) + "\n")
    return _sha(body.encode())


def verify() -> bool:
    return AMEND.exists() and json.loads(AMEND.read_text()) == json.loads(json.dumps(build(), sort_keys=True)) and _sha(AMEND.read_bytes()) == AMEND.with_suffix(".sha256").read_text().strip()


def paid(out: Path) -> int:
    from patchproof.budget_next.controller import BudgetController, Limits
    from patchproof.budget_next.transport import GuardedLLM, guard_client
    from patchproof.config import Settings
    from patchproof.llm.client import LLMClient

    if not protocol.verify()["ok"] or not verify():
        print("REFUSED: protocol or amendment does not verify")
        return 3
    s = Settings()
    key, base, model = s.llm_endpoint()
    if model != e2.MODEL:
        print("REFUSED: model differs")
        return 3
    ctl = BudgetController(Limits(**LIMITS), job_dir=OUT / "budget_amendment_1")
    raw = LLMClient(api_key=key, base_url=base, model=model, timeout_s=s.llm_timeout_s, retry_deadline_s=s.llm_retry_deadline_s, max_tokens=e2.MAX_TOKENS, temperature=s.llm_temperature, reasoning_effort=s.llm_reasoning_effort, check_capability=True)
    guard_client(raw._t, ctl)
    guarded = GuardedLLM(raw, ctl, raw)

    class OneShot:  # initial request only: a second call (the controller's correction round) is refused locally, before any dispatch
        def __init__(self) -> None:
            self.n = 0

        def chat(self, messages: list[dict[str, str]], **kw: Any) -> Any:  # noqa: ANN401
            if self.n >= 1:
                raise RuntimeError("amendment 1: correction round not authorized")
            self.n += 1
            return guarded.chat(messages, **kw)

    e2.G = GR  # run_condition/analyze read fixtures through e2.G
    root = workdir()
    runs: list[dict[str, Any]] = []
    t0 = time.monotonic()
    try:
        for cond in ("P1", "P0"):
            runs.append(e2.run_condition(GR.FIXTURE_ORDER[0], cond, OneShot(), root))
            print(cond, runs[-1]["prepare_status"], runs[-1]["requests"], runs[-1]["error"], flush=True)
    finally:
        ctl._persist()
        shutil.rmtree(root, ignore_errors=True)
        out.write_text(json.dumps({"experiment": "E2-R amendment 1", "label": build()["label"], "model": e2.MODEL, "max_tokens_each_request": e2.MAX_TOKENS, "limits": LIMITS, "runs": runs, "budget": ctl.snapshot(), "ledger": ctl.ledger,
                                   "paid_wall_seconds": round(time.monotonic() - t0, 1)}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "--freeze":
        print(freeze())
    elif a[0] == "--verify":
        print(verify())
    elif a[0] == "--paid":
        raise SystemExit(paid(Path(a[1])))
    elif a[0] == "--analyze":
        e2.G = GR
        e2.analyze(Path(a[1]), Path(a[2]))
