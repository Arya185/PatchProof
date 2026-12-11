"""Phase 9.2B runner/analyzer. P0 = frozen 0.3 stack, P1 = frozen 0.4 stack, both with the same corrected input contract.
Usage: run_c.py --paid OUT.json | --analyze RAW.json OUT.json   (paid mode refuses unless the frozen protocol verifies and the readiness gate passed)"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures_c as G  # noqa: E402
from ctl_common import CASE, OUT, SHA, Recorder, backend, digest_json, workdir, write_pkg  # noqa: E402

from patchproof.agent.actions import extract_json  # noqa: E402
from patchproof.budget_next.controller import BudgetController, Limits  # noqa: E402
from patchproof.ecv_next2.grounding import validate_spec2  # noqa: E402
from patchproof.ecv_next2.rules import RULES  # noqa: E402
from patchproof.ecv_next2.spec2 import Spec2  # noqa: E402
from patchproof.ecv_next3.controller3 import SuccessorController  # noqa: E402
from patchproof.ecv_next4.controller4 import SuccessorController4  # noqa: E402
from patchproof.ecv_next4.grounding4 import validate_spec4  # noqa: E402

MODEL = "deepseek-ai/DeepSeek-V4.1-Flash-1017"
MAX_TOKENS = 640
LIMITS = dict(logical_generation=24, http_attempts=36, input_tokens=80_000, output_tokens=15_360, wall_s=45 * 60.0, max_retries_per_request=1, verifier_requests=24, credit_soft_target=2500.0)
CONTROLLERS = {"P0": SuccessorController, "P1": SuccessorController4}
VALIDATORS = {"P0": validate_spec2, "P1": validate_spec4}
RESP_CODES = ("INVALID_JSON", "INVALID_SCHEMA_MISSING_TESTS_LIST")


class Ctl(BudgetController):
    """Zero embedding and zero rerank requests are authorized in Phase 9.2B (generation only)."""

    def begin_logical(self, kind: str, role: str) -> int:
        if kind in ("embedding", "rerank"):
            self._block(f"{kind}_not_authorized", role=role, kind=kind)
        return super().begin_logical(kind, role)


def run_condition(fid: str, cond: str, llm: Any, root: Path) -> dict[str, Any]:  # noqa: ANN401
    evs, cons, contract = G.build(fid)
    snap = write_pkg(root / f"snap_{fid}_{cond}", G.MODULES)
    rec = Recorder(llm)
    c = CONTROLLERS[cond](constraints=cons, evidence={e.evidence_id: e for e in evs}, snapshot=snap, workdir=root / f"w_{fid}_{cond}", backend=backend(root), llm=rec, case_id=CASE, base_commit=SHA)
    log: list[Any] = []
    orig = c.classify_baseline

    def rc(s: Any, st: Any) -> Any:  # noqa: ANN401
        r = orig(s, st)
        log.append((s.test_id, r))
        return r

    c.classify_baseline = rc
    t0 = time.monotonic()
    err, out = None, {}
    try:
        out = c.prepare()
    except BaseException as exc:  # noqa: BLE001
        err = {"type": type(exc).__name__, "detail": str(exc)[:300]}
    return {"fixture": fid, "condition": cond, "error": err, "prepare_status": out.get("status"), "prepare_reason": out.get("reason"), "requests_counter": c.requests, "seconds": round(time.monotonic() - t0, 2),
            "calls": [{k: v for k, v in x.items() if k != "messages"} | {"request_bytes": len(json.dumps(x["messages"], ensure_ascii=False).encode()), "messages_sha256": digest_json(x["messages"])} for x in rec.calls],
            "diagnostics": [d.model_dump(mode="json") for d in c.diags], "retained": {k: {"class": v["cls"], "constraint_id": v["spec"].constraint_id, "round": next((d.round for d in c.diags if d.spec_id == k and d.baseline_ok), None)} for k, v in c.retained.items()},
            "baseline_classes": {t: {"class": r[0], "code": r[1]} for t, r in log}, "correction": c.correction, "contract": contract}


def paid(out_path: Path) -> int:
    import protocol_c

    from patchproof.budget_next.transport import GuardedLLM, guard_client
    from patchproof.config import Settings
    from patchproof.llm.client import LLMClient

    v = protocol_c.verify()
    if not v["ok"]:
        print("REFUSED: frozen protocol does not verify", v)
        return 3
    gate = json.loads((OUT / "readiness_gate.json").read_text())
    if not gate["gate_passed"]:
        print("REFUSED: readiness gate failed")
        return 3
    s = Settings()
    key, base, model = s.llm_endpoint()
    if model != MODEL:
        print("REFUSED: configured model differs from the frozen protocol", model)
        return 3
    ctl = Ctl(Limits(**LIMITS), job_dir=OUT / "budget")
    raw = LLMClient(api_key=key, base_url=base, model=model, timeout_s=s.llm_timeout_s, retry_deadline_s=s.llm_retry_deadline_s, max_tokens=MAX_TOKENS, temperature=s.llm_temperature, reasoning_effort=s.llm_reasoning_effort, check_capability=True)
    guard_client(raw._t, ctl)
    guarded = GuardedLLM(raw, ctl, raw)
    streak = {"n": 0}

    class Watch:
        def chat(self, messages: list[dict[str, str]], **kw: Any) -> Any:  # noqa: ANN401
            r = guarded.chat(messages, **kw)
            streak["n"] = streak["n"] + 1 if getattr(r, "credits_charged", None) is None else 0
            if streak["n"] >= 2:
                ctl.halt("credit_reporting_insufficient")
            return r

    root = workdir()
    runs: list[dict[str, Any]] = []
    t0 = time.monotonic()
    try:
        for fid, first in G.PLAN:
            for cond in (first, "P1" if first == "P0" else "P0"):
                r = run_condition(fid, cond, Watch(), root)
                runs.append(r)
                print(fid, cond, r["prepare_status"], r["error"], flush=True)
                if r["error"] and r["error"]["type"] == "BudgetBlocked":
                    raise SystemExit("budget gate blocked a request: stopping (predeclared stopping rule)")
                if ctl.s.halted:
                    raise SystemExit(f"halted: {ctl.s.halted}")
    except SystemExit as e:
        print("STOP:", e)
    finally:
        ctl._persist()  # noqa: SLF001
        shutil.rmtree(root, ignore_errors=True)
        out_path.write_text(json.dumps({"experiment": "Phase 9.2B corrected controlled oracle-generation evaluation", "model": MODEL, "max_tokens_each_request": MAX_TOKENS, "temperature": s.llm_temperature, "limits": LIMITS, "plan": G.PLAN,
                                        "paid_wall_seconds": round(time.monotonic() - t0, 1), "runs": runs, "budget": ctl.snapshot(), "ledger": ctl.ledger, "halted": ctl.s.halted}, indent=1, default=str))
    return 0


def parse_reply(text: str) -> tuple[list[Any], list[Any], str | None]:
    try:
        obj = extract_json(text)
    except Exception as exc:  # noqa: BLE001
        return [], [], f"unparseable:{type(exc).__name__}"
    if not isinstance(obj, dict):
        return [], [], "not_an_object"
    return (obj.get("tests") if isinstance(obj.get("tests"), list) else []), (obj.get("unsupported_constraints") if isinstance(obj.get("unsupported_constraints"), list) else []), None


def analyze(raw_path: Path, out_path: Path) -> dict[str, Any]:
    raw = json.loads(raw_path.read_text())
    root = workdir()
    rows, cross, specs_detail = [], [], []
    try:
        for r in raw["runs"]:
            fid, cond = r["fixture"], r["condition"]
            evs, cons, contract = G.build(fid)
            snap = write_pkg(root / f"s_{fid}", G.MODULES)
            emap = {e.evidence_id: e for e in evs}
            cid = next(iter(cons))
            exp = G.FIXTURES[fid]["expected"][cond]
            want = G.intended_span(fid)
            resp = [d for d in r["diagnostics"] if d["reason_codes"] and d["reason_codes"][0] in RESP_CODES]
            diags = [d for d in r["diagnostics"] if d not in resp]
            reported, resp_fail = False, Counter()
            n_spec = {"schema": 0, "module": 0, "callable": 0, "grounded": 0, "span_validator": 0, "span_exact": 0, "rule": 0}
            first_fail: Counter[str] = Counter()
            per_round: dict[int, Counter[str]] = {1: Counter(), 2: Counter()}
            for ri, call in enumerate(c for c in r["calls"] if "content" in c):
                tests, uns, bad = parse_reply(call["content"])
                if bad:
                    resp_fail[bad] += 1
                if any(isinstance(u, dict) and u.get("constraint_id") == cid for u in uns):
                    reported = True
                for t in tests:
                    try:
                        sp = Spec2.model_validate(t)
                    except Exception:  # noqa: BLE001
                        first_fail["schema"] += 1
                        per_round.setdefault(ri + 1, Counter())["schema_invalid"] += 1
                        specs_detail.append({"fixture": fid, "condition": cond, "round": ri + 1, "result": "schema-invalid"})
                        continue
                    n_spec["schema"] += 1
                    con = cons.get(sp.constraint_id)
                    if con is None:
                        first_fail["unknown_constraint"] += 1
                        continue
                    st = VALIDATORS[cond](sp, con, emap, snap, case_id=CASE, base_commit=SHA)
                    sg = st.stages
                    rid = sp.grounding[0].rule_id if sp.grounding else None
                    g0 = sp.grounding[0] if sp.grounding else None
                    mod_ok = "MODULE_NOT_IN_SNAPSHOT" not in st.codes and sg.get("module") != "NOT_RUN"
                    call_ok = sg.get("module") == "OK"
                    grounded = sg.get("evidence_identity") == "OK"
                    span_v = sg.get("span") == "OK"
                    span_x = bool(g0) and (g0.span_start, g0.span_end) == want and g0.evidence_id == contract["evidence_ids"][0]
                    rule_ok = sg.get("rule") == "OK"
                    for k, ok in (("module", mod_ok), ("callable", call_ok), ("grounded", grounded), ("span_validator", span_v), ("span_exact", span_x), ("rule", rule_ok)):
                        n_spec[k] += int(ok)
                    ff = next((k for k, v in sg.items() if v == "FAIL"), "none(all stages OK)")
                    first_fail[ff] += 1
                    per_round.setdefault(ri + 1, Counter())[ff] += 1
                    specs_detail.append({"fixture": fid, "condition": cond, "round": ri + 1, "rule_id": rid, "module": sp.approved_module, "symbol": sp.approved_symbol, "span": [g0.span_start, g0.span_end] if g0 else None, "span_exact": span_x,
                                         "validator_ok": st.ok, "codes": list(st.codes), "first_failed_stage": ff})
                    if rid in RULES:
                        a, b = validate_spec2(sp, con, emap, snap, case_id=CASE, base_commit=SHA), validate_spec4(sp, con, emap, snap, case_id=CASE, base_commit=SHA)
                        cross.append({"fixture": fid, "condition": cond, "round": ri + 1, "spec": sp.test_id, "rule_id": rid, "evaluation": "shared grammar: both validators", "legacy": {"ok": a.ok, "codes": list(a.codes)}, "new": {"ok": b.ok, "codes": list(b.codes)}, "agree": (a.ok, list(a.codes)) == (b.ok, list(b.codes))})
                    elif rid == "doc_example":
                        cross.append({"fixture": fid, "condition": cond, "round": ri + 1, "spec": sp.test_id, "rule_id": rid, "evaluation": "unavailable cross-evaluation: doc_example is not in the legacy registry (not forced)", "new": {"ok": st.ok, "codes": list(st.codes)}})
                    else:
                        cross.append({"fixture": fid, "condition": cond, "round": ri + 1, "spec": sp.test_id, "rule_id": rid, "evaluation": "rule in neither registry", "native": {"ok": st.ok, "codes": list(st.codes)}})
            reg = sum(v["class"] == "regression_preservation" for v in r["retained"].values())
            dfc = sum(v["class"] == "bug_reproducer" for v in r["retained"].values())
            actual = "usable_defect_covering" if dfc else "usable_regression" if reg else "none"
            rep_ok = reported == exp["unsupported"]
            newly = r["correction"].get("newly_usable", 0)
            rows.append({"fixture": fid, "group": G.FIXTURES[fid]["group"], "condition": cond, "specs_generated": len(diags), "response_level_failures": dict(resp_fail) | ({"response_level_diagnostics": len(resp)} if resp else {}),
                         "schema_valid": n_spec["schema"], "module_valid": n_spec["module"], "callable_valid": n_spec["callable"], "evidence_grounded": n_spec["grounded"], "span_valid_by_validator": n_spec["span_validator"], "span_exact_match": n_spec["span_exact"],
                         "supported_rule_match": n_spec["rule"], "semantically_valid_prior_to_baseline": sum(1 for d in diags if d["outcome"] in ("ACCEPTED_FOR_BASELINE", "QUARANTINED")), "usable_regression_oracles": reg, "usable_defect_covering_oracles": dfc,
                         "first_failed_stage": dict(first_fail), "first_failed_stage_by_round": {str(k): dict(v) for k, v in per_round.items()}, "unsupported_reported": reported, "unsupported_expected": exp["unsupported"], "unsupported_reporting_correct": rep_ok,
                         "expected_classification": exp["classification"], "actual_classification": actual, "expected_met": actual == exp["classification"], "incorrect_or_unsupported_acceptance": exp["classification"] == "none" and actual != "none",
                         "correction": {"requested": r["correction"].get("requests", 0), "initial_usable": r["correction"].get("initial_usable"), "final_usable": r["correction"].get("final_usable"), "newly_usable_after_correction": newly},
                         "baseline_classes": r["baseline_classes"], "calls": len(r["calls"]), "seconds": r["seconds"], "error": r["error"], "prepare_status": r["prepare_status"]})
    finally:
        shutil.rmtree(root, ignore_errors=True)
    calls = [c for r in raw["runs"] for c in r["calls"]]
    res = {"per_fixture_condition": rows, "specification_details": specs_detail, "cross_validator": cross,
           "resource_accounting": {"budget": raw.get("budget"), "calls": len(calls), "calls_with_usage": sum(c.get("prompt_tokens") is not None for c in calls), "prompt_tokens": sum(c.get("prompt_tokens") or 0 for c in calls),
                                   "completion_tokens": sum(c.get("completion_tokens") or 0 for c in calls), "reasoning_tokens": sum(c.get("reasoning_tokens") or 0 for c in calls), "credits_reported": sum(c.get("credits") or 0 for c in calls),
                                   "calls_with_credits": sum(c.get("credits") is not None for c in calls), "paid_wall_seconds": raw.get("paid_wall_seconds"), "requested_output_tokens": len(calls) * MAX_TOKENS}}
    res["analysis_digest_sha256"] = digest_json({k: v for k, v in res.items() if k != "resource_accounting"})
    out_path.write_text(json.dumps(res, indent=1, default=str))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--paid", action="store_true")
    ap.add_argument("--analyze", action="store_true")
    ap.add_argument("paths", nargs="+")
    a = ap.parse_args()
    if a.paid:
        raise SystemExit(paid(Path(a.paths[0])))
    analyze(Path(a.paths[0]), Path(a.paths[1]))
