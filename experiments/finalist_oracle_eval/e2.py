"""E2: controlled prompt/validator comparison (P0 = native 0.3 prompt+feedback+validator, P1 = native 0.4). Paid inference only with --paid, only after the frozen protocol verifies and the E1 gate passed.
Usage: e2.py --dry OUT.json                 (scripted replies, no network, no budget controller: harness test only)
       e2.py --paid OUT.json                (live generation under the shared transport budget controller)
       e2.py --analyze RAW.json OUT.json    (offline analysis incl. cross-validator attribution; no network)"""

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

import e2_fixtures as G  # noqa: E402
from common import CASE, OUT, SHA, Recorder, backend, digest_json, workdir, write_pkg  # noqa: E402

from patchproof.agent.actions import extract_json  # noqa: E402
from patchproof.ecv_next2.grounding import validate_spec2  # noqa: E402
from patchproof.ecv_next2.rules import RULES  # noqa: E402
from patchproof.ecv_next2.spec2 import Spec2  # noqa: E402
from patchproof.ecv_next3 import fixtures as fx  # noqa: E402
from patchproof.ecv_next3.controller3 import SuccessorController  # noqa: E402
from patchproof.ecv_next4.controller4 import SuccessorController4  # noqa: E402
from patchproof.ecv_next4.grounding4 import validate_spec4  # noqa: E402

MODEL = "deepseek-ai/DeepSeek-V4.1-Flash-1017"
MAX_TOKENS = 640  # identical for every request in every condition
# Order is counterbalanced and predeclared: (fixture, first condition)
PLAN = [("G1_legacy_compatible", "P0"), ("G2_documentation_example", "P1"), ("G3_incomplete_applicability", "P0"), ("G4_unsupported_ambiguous", "P1")]
LIMITS = dict(logical_generation=24, http_attempts=36, input_tokens=60_000, output_tokens=12_000, wall_s=45 * 60.0, max_retries_per_request=1, verifier_requests=24, credit_soft_target=2500.0)
CONTROLLERS = {"P0": SuccessorController, "P1": SuccessorController4}


def run_condition(fid: str, cond: str, llm: Any, root: Path) -> dict[str, Any]:  # noqa: ANN401
    evs, cons = G.build(fid)
    snap = write_pkg(root / f"snap_{fid}_{cond}", G.MODULES)
    be = backend(root)
    rec = Recorder(llm)
    c = CONTROLLERS[cond](constraints=cons, evidence={e.evidence_id: e for e in evs}, snapshot=snap, workdir=root / f"w_{fid}_{cond}", backend=be, llm=rec, case_id=CASE, base_commit=SHA)
    log: list[Any] = []
    orig = c.classify_baseline

    def rc(s: Any, st: Any) -> Any:  # noqa: ANN401
        r = orig(s, st)
        log.append((s.test_id, r))
        return r

    c.classify_baseline = rc
    t0 = time.monotonic()
    err = None
    out: dict[str, Any] = {}
    try:
        out = c.prepare()
    except BaseException as exc:  # noqa: BLE001  (recorded; BudgetBlocked ends the experiment)
        err = {"type": type(exc).__name__, "detail": str(exc)[:300]}
    return {"fixture": fid, "condition": cond, "error": err, "prepare_status": out.get("status"), "prepare_reason": out.get("reason"), "requests": c.requests, "seconds": round(time.monotonic() - t0, 2),
            "calls": [{k: v for k, v in x.items() if k != "messages"} | {"request_bytes": len(json.dumps(x["messages"], ensure_ascii=False).encode()), "messages_sha256": digest_json(x["messages"])} for x in rec.calls],
            "diagnostics": [d.model_dump(mode="json") for d in c.diags], "retained": {k: {"class": v["cls"], "constraint_id": v["spec"].constraint_id} for k, v in c.retained.items()},
            "baseline_classes": {t: {"class": r[0], "code": r[1]} for t, r in log}, "correction": c.correction, "coverage": {k: out.get("coverage", {}).get(k) for k in ("required_uncovered", "defect_uncovered")},
            "doc_divergences": getattr(c, "doc_divergences", None), "snapshot_digest_modules": digest_json(G.MODULES)}


def paid(out_path: Path) -> int:
    import protocol

    from patchproof.budget_next.controller import BudgetController, Limits
    from patchproof.budget_next.transport import GuardedLLM, guard_client
    from patchproof.config import Settings
    from patchproof.llm.client import LLMClient

    v = protocol.verify()
    if not v["ok"]:
        print("REFUSED: frozen protocol does not verify", v)
        return 3
    e1 = json.loads((OUT / "e1_results.json").read_text())
    if not e1["gate"]["mandatory_all_match"]:
        print("REFUSED: E1 gate failed")
        return 3
    s = Settings()
    key, base, model = s.llm_endpoint()
    if model != MODEL:
        print("REFUSED: configured model differs from the frozen protocol", model)
        return 3
    OUT.mkdir(parents=True, exist_ok=True)
    ctl = BudgetController(Limits(**LIMITS), job_dir=OUT / "budget")
    raw = LLMClient(api_key=key, base_url=base, model=model, timeout_s=s.llm_timeout_s, retry_deadline_s=s.llm_retry_deadline_s, max_tokens=MAX_TOKENS, temperature=s.llm_temperature, reasoning_effort=s.llm_reasoning_effort, check_capability=True)
    guard_client(raw._t, ctl)
    guarded = GuardedLLM(raw, ctl, raw)
    unknown_credit_streak = {"n": 0}

    class Watch:
        def chat(self, messages: list[dict[str, str]], **kw: Any) -> Any:  # noqa: ANN401
            r = guarded.chat(messages, **kw)
            unknown_credit_streak["n"] = unknown_credit_streak["n"] + 1 if getattr(r, "credits_charged", None) is None else 0
            if unknown_credit_streak["n"] >= 2:
                ctl.halt("credit_reporting_insufficient")
            return r

    root = workdir()
    runs: list[dict[str, Any]] = []
    t0 = time.monotonic()
    try:
        for fid, first in PLAN:
            for cond in (first, "P1" if first == "P0" else "P0"):
                r = run_condition(fid, cond, Watch(), root)
                runs.append(r)
                print(fid, cond, r["prepare_status"], r["requests"], r["error"], flush=True)
                if r["error"] and r["error"]["type"] == "BudgetBlocked":
                    raise SystemExit("budget gate blocked a request: stopping paid execution (predeclared stopping rule)")
                if ctl.s.halted:
                    raise SystemExit(f"halted: {ctl.s.halted}")
    except SystemExit as e:
        print("STOP:", e)
    finally:
        ctl._persist()
        shutil.rmtree(root, ignore_errors=True)
        data = {"experiment": "E2 controlled prompt comparison", "model": MODEL, "max_tokens_each_request": MAX_TOKENS, "temperature": s.llm_temperature, "reasoning_effort": s.llm_reasoning_effort, "limits": LIMITS, "plan": PLAN,
                "paid_wall_seconds": round(time.monotonic() - t0, 1), "runs": runs, "budget": ctl.snapshot(), "ledger": ctl.ledger, "halted": ctl.s.halted}
        out_path.write_text(json.dumps(data, indent=1, default=str))
    return 0


def dry(out_path: Path) -> int:
    """Harness test with scripted replies; never touches the network."""
    root = workdir()
    runs = []
    try:
        for fid, first in PLAN:
            evs, cons = G.build(fid)
            for cond in (first, "P1" if first == "P0" else "P0"):
                runs.append(run_condition(fid, cond, fx.Scripted(["{}", "{}"]), root))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    out_path.write_text(json.dumps({"experiment": "E2 DRY HARNESS TEST (scripted empty replies)", "runs": runs}, indent=1, default=str))
    return 0


# ---------------------------------------------------------------------------------------------------------- offline analysis (no network)
def parse_reply(text: str) -> tuple[list[Any], list[Any], str | None]:
    try:
        obj = extract_json(text)
    except Exception as exc:  # noqa: BLE001
        return [], [], f"unparseable:{type(exc).__name__}"
    if not isinstance(obj, dict):
        return [], [], "not_an_object"
    tests = obj.get("tests") if isinstance(obj.get("tests"), list) else []
    uns = obj.get("unsupported_constraints") if isinstance(obj.get("unsupported_constraints"), list) else []
    return tests, uns, None


def analyze(raw_path: Path, out_path: Path) -> None:
    raw = json.loads(raw_path.read_text())
    root = workdir()
    rows, cross = [], []
    try:
        for r in raw["runs"]:
            fid, cond = r["fixture"], r["condition"]
            evs, cons = G.build(fid)
            snap = write_pkg(root / f"s_{fid}", G.MODULES)
            emap = {e.evidence_id: e for e in evs}
            cid = next(iter(cons))
            exp = G.FIXTURES[fid]["expected"][cond]
            all_diags = r["diagnostics"]
            resp_level = [d for d in all_diags if d["reason_codes"] and d["reason_codes"][0] in ("INVALID_JSON", "INVALID_SCHEMA_MISSING_TESTS_LIST")]
            diags = [d for d in all_diags if d not in resp_level]  # specification-level records only
            retained = r["retained"]
            reported = False
            resp_fail = Counter()
            for call in r["calls"]:
                if "content" not in call:
                    resp_fail["no_response"] += 1
                    continue
                tests, uns, bad = parse_reply(call["content"])
                if bad:
                    resp_fail[bad] += 1
                if any(isinstance(u, dict) and u.get("constraint_id") == cid for u in uns):
                    reported = True
            sch = sum(d["schema_outcome"] == "OK" for d in diags if d.get("schema_outcome"))
            grounded = sum(d["evidence_identity_outcome"] == "OK" and d["span_outcome"] == "OK" for d in diags)
            rule_ok = sum(d["rule_outcome"] == "OK" for d in diags)
            sem_ok = sum(1 for d in diags if d["outcome"] in ("ACCEPTED_FOR_BASELINE", "QUARANTINED"))
            rule_stage = Counter(d["reason_codes"][0] for d in diags if d["stage"] == "oracle" and d["reason_codes"])
            all_codes = Counter(d["reason_codes"][0] for d in diags if d["outcome"] == "REJECTED" and d["reason_codes"])
            pre = sum(1 for d in diags if d["precondition_outcome"] == "FAIL")
            reg = sum(v["class"] == "regression_preservation" for v in retained.values())
            dfc = sum(v["class"] == "bug_reproducer" for v in retained.values())
            actual = "usable_defect_covering" if dfc else "usable_regression" if reg else "none"
            rep_ok = None if exp["should_report_unsupported"] is None else reported == exp["should_report_unsupported"]
            rows.append({"fixture": fid, "condition": cond, "specs_generated": len(diags), "schema_valid": sch, "evidence_grounded": grounded, "supported_rule_match": rule_ok, "semantically_valid_prior_to_baseline": sem_ok,
                         "usable_regression_oracles": reg, "usable_defect_covering_oracles": dfc, "unsupported_reported_for_constraint": reported, "unsupported_reporting_expected": exp["should_report_unsupported"], "unsupported_reporting_correct": rep_ok,
                         "rule_stage_rejections": dict(rule_stage), "rejection_codes": dict(all_codes), "missing_precondition_rejections": pre, "response_level_failures": dict(resp_fail) | ({"response_level_diagnostics": len(resp_level)} if resp_level else {}),
                         "correction": r["correction"], "expected_classification": exp["classification"], "actual_classification": actual, "classification_met": actual == exp["classification"],
                         "incorrect_or_unsupported_acceptance": (exp["classification"] == "none" and actual != "none") or (actual == "usable_defect_covering" and exp["classification"] != "usable_defect_covering"),
                         "requests": r["requests"], "seconds": r["seconds"], "error": r["error"], "prepare_status": r["prepare_status"], "baseline_classes": r["baseline_classes"]})
            # ---- attribution: schema-compatible specs evaluated offline against both validators when the rule exists in both registries
            for ri, call in enumerate(c for c in r["calls"] if "content" in c):
                tests, _, _ = parse_reply(call["content"])
                for t in tests:
                    try:
                        sp = Spec2.model_validate(t)
                    except Exception:  # noqa: BLE001
                        cross.append({"fixture": fid, "condition": cond, "round": ri + 1, "spec_id": str(t.get("test_id") if isinstance(t, dict) else "?")[:40], "evaluation": "schema-invalid: not evaluated by either validator"})
                        continue
                    rid = sp.grounding[0].rule_id if sp.grounding else None
                    con = cons.get(sp.constraint_id)
                    row = {"fixture": fid, "condition": cond, "round": ri + 1, "spec_id": sp.test_id, "rule_id": rid}
                    if con is None:
                        row["evaluation"] = "unknown constraint: not evaluated"
                    elif rid in RULES:
                        a = validate_spec2(sp, con, emap, snap, case_id=CASE, base_commit=SHA)
                        b = validate_spec4(sp, con, emap, snap, case_id=CASE, base_commit=SHA)
                        row.update(evaluation="shared grammar: both validators", legacy_validator={"ok": a.ok, "codes": list(a.codes)}, new_validator={"ok": b.ok, "codes": list(b.codes)}, agree=(a.ok, list(a.codes)) == (b.ok, list(b.codes)))
                    elif rid == "doc_example":
                        b = validate_spec4(sp, con, emap, snap, case_id=CASE, base_commit=SHA)
                        row.update(evaluation="unavailable cross-evaluation: rule doc_example does not exist in the legacy registry (not forced through the legacy validator)", new_validator={"ok": b.ok, "codes": list(b.codes)})
                    else:
                        a = validate_spec2(sp, con, emap, snap, case_id=CASE, base_commit=SHA)
                        row.update(evaluation="rule in neither registry: legacy validator verdict only", legacy_validator={"ok": a.ok, "codes": list(a.codes)})
                    cross.append(row)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    pooled: dict[str, dict[str, int]] = {}
    for cond in ("P0", "P1"):
        rs = [x for x in rows if x["condition"] == cond]
        pooled[cond] = {k: sum(x[k] for x in rs) for k in ("specs_generated", "schema_valid", "evidence_grounded", "supported_rule_match", "semantically_valid_prior_to_baseline", "usable_regression_oracles", "usable_defect_covering_oracles", "missing_precondition_rejections", "requests")}
        pooled[cond]["fixtures_classification_met"] = sum(x["classification_met"] for x in rs)
        pooled[cond]["fixtures"] = len(rs)
        pooled[cond]["incorrect_or_unsupported_acceptances"] = sum(x["incorrect_or_unsupported_acceptance"] for x in rs)
        scored = [x for x in rs if x["unsupported_reporting_correct"] is not None]
        pooled[cond]["unsupported_reporting_correct"] = sum(x["unsupported_reporting_correct"] for x in scored)
        pooled[cond]["unsupported_reporting_scored_fixtures"] = len(scored)
        rc: Counter[str] = Counter()
        for x in rs:
            rc.update(x["rule_stage_rejections"])
        pooled[cond]["rule_stage_rejections_total"] = sum(rc.values())
    calls = [c for r in raw["runs"] for c in r["calls"]]
    res = {"per_fixture_condition": rows, "pooled_counts_with_denominators": pooled, "attribution_cross_evaluation": cross, "resource_accounting": {"budget": raw.get("budget"), "calls": len(calls), "calls_with_usage": sum(c.get("prompt_tokens") is not None for c in calls),
           "prompt_tokens": sum(c.get("prompt_tokens") or 0 for c in calls), "completion_tokens": sum(c.get("completion_tokens") or 0 for c in calls), "reasoning_tokens": sum(c.get("reasoning_tokens") or 0 for c in calls),
           "credits_reported": sum(c.get("credits") or 0 for c in calls), "calls_with_credits": sum(c.get("credits") is not None for c in calls), "paid_wall_seconds": raw.get("paid_wall_seconds")}}
    res["analysis_digest_sha256"] = digest_json({k: v for k, v in res.items() if k != "resource_accounting"})
    out_path.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(pooled, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--paid", action="store_true")
    ap.add_argument("--analyze", action="store_true")
    ap.add_argument("paths", nargs="+")
    a = ap.parse_args()
    if a.dry:
        raise SystemExit(dry(Path(a.paths[0])))
    if a.paid:
        raise SystemExit(paid(Path(a.paths[0])))
    if a.analyze:
        analyze(Path(a.paths[0]), Path(a.paths[1]))
        raise SystemExit(0)
    ap.error("choose --dry, --paid or --analyze")
