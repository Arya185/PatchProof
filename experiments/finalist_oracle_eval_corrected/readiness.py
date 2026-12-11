"""Offline readiness gate (no network, no inference): independently constructed scripted specifications run through the NATIVE controllers and the real restricted Docker backend.
Usage: readiness.py OUT.json"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures_c as G  # noqa: E402
import run_c as R  # noqa: E402
from ctl_common import CASE, SHA, sha, spec, workdir, write_pkg  # noqa: E402

from patchproof.ecv_next3 import fixtures as fx  # noqa: E402
from patchproof.ecv_next3 import prompt3  # noqa: E402
from patchproof.ecv_next4 import prompt4  # noqa: E402
from patchproof.verification.counterexamples import module_defines, module_file  # noqa: E402


def scripted_spec(fid: str, cond: str, variant: str = "correct") -> dict[str, Any]:
    f = G.FIXTURES[fid]
    evs, cons, contract = G.build(fid)
    cid = contract["constraint_id"]
    args_by_fixture = {"A1_shared_defect": ["ab", 3], "A2_shared_regression": [[1, 2, 3]], "B1_doc_example_string": ["alpha beta gamma"], "B2_doc_example_list": [[1, 2, 3, 4]], "C1_insufficient_applicability": ["HeLLo"], "C2_ambiguous_evidence": [[3, 1, 3]]}
    doc_rule = "doc_example" if f["group"] in ("B", "C") and cond == "P1" else "explicit_example"
    sym = f["symbol"]
    if fid.startswith("C1") and variant == "wrong_symbol":
        sym = "lowercase_all"
    return spec("t_ready", cid, "pkg." + f["module"], sym, args_by_fixture[fid], evs[0], G.intended_span(fid), doc_rule)


def run_scripted(fid: str, cond: str, spec_dict: dict[str, Any], root: Path) -> dict[str, Any]:
    r = R.run_condition(fid, cond, fx.Scripted([fx.reply(spec_dict), fx.reply(spec_dict)]), root)
    return {"status": r["prepare_status"], "retained": r["retained"], "baseline": r["baseline_classes"], "codes": sorted({c for d in r["diagnostics"] for c in d["reason_codes"]}), "requests": len(r["calls"])}


def main(out: str) -> int:
    root = workdir()
    checks: list[dict[str, Any]] = []
    corrections: list[str] = ["first readiness run: 6 of 58 checks failed because the contract-identity check compared the whole user message although the two prompt versions word their section headings differently; the CHECK (not any fixture) was corrected to compare the constraint and evidence JSON payloads. No fixture was changed."]

    def add(name: str, ok: bool, detail: Any = None) -> None:
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    try:
        snap = write_pkg(root / "snapshot", G.MODULES)
        for fid, f in G.FIXTURES.items():
            evs, cons, contract = G.build(fid)
            doc, c = evs[0], next(iter(cons.values()))
            s, e = G.intended_span(fid)
            mf = module_file(snap, contract["approved_module"])
            add(f"{fid}: approved module exists and symbol is defined", mf is not None and module_defines(mf, f["symbol"]), contract["approved_module"] + "." + f["symbol"])
            add(f"{fid}: contract offsets slice exactly the intended evidence text", doc.text[s:e] == f["needle"], [s, e])
            add(f"{fid}: evidence digests in the contract match the evidence text", all(sha(x.text) == contract["evidence_digests"][x.evidence_id] for x in evs))
            add(f"{fid}: constraint cites the evidence and carries applicability", set(c.evidence_ids) == {x.evidence_id for x in evs} and tuple(c.applicable_symbols) == tuple(f["applicable"]))
            view_stmt = c.behavioral_statement + " " + c.expected_behavior + " " + " ".join(c.preconditions)
            add(f"{fid}: contract text names module, symbol, evidence id, length, offsets and preconditions", all(t in view_stmt for t in (contract["approved_module"], f["symbol"], doc.evidence_id, str(len(doc.text)), f"[{s}, {e})", "Required preconditions")))
            add(f"{fid}: contract text does not name any oracle rule or the expected output", not any(w in view_stmt for w in G.SYSTEM_RULE_WORDS))
            # identical factual input to both conditions: the rendered USER message of the first round must be byte-identical
            from patchproof.ecv_next3.controller3 import SuccessorController

            ctl = SuccessorController(constraints=cons, evidence={x.evidence_id: x for x in evs}, snapshot=snap, workdir=root / "tmp", backend=None, llm=None, case_id=CASE, base_commit=SHA)
            cv, evw = ctl._views()  # noqa: SLF001
            m0, m1 = prompt3.build_messages(cv, evw), prompt4.build_messages(cv, evw)
            def payload(u: str) -> tuple[str, str]:  # the factual JSON payloads (constraints, evidence); section headings are each version's own wording
                head, rest = u.split("\n\n## Evidence", 1)
                return head.split("\n", 1)[1], rest.split("\n", 1)[1].rsplit("\n\nReturn the JSON object now.", 1)[0]

            add(f"{fid}: constraint and evidence JSON payloads identical for P0 and P1 (system prompts differ)", payload(m0[1]["content"]) == payload(m1[1]["content"]) and m0[0] != m1[0])
        # positive and negative scripted runs through the native controllers
        expectations = []
        for fid, f in G.FIXTURES.items():
            for cond in ("P0", "P1"):
                exp = f["expected"][cond]["classification"]
                res = run_scripted(fid, cond, scripted_spec(fid, cond), root)
                classes = sorted({v["class"] for v in res["retained"].values()})
                actual = "usable_defect_covering" if "bug_reproducer" in classes else "usable_regression" if "regression_preservation" in classes else "none"
                add(f"{fid}/{cond}: correctly formed scripted spec -> native {cond} validator + baseline gives the predeclared classification ({exp})", actual == exp, {"actual": actual, "status": res["status"], "baseline": res["baseline"], "codes": res["codes"]})
                expectations.append({"fixture": fid, "condition": cond, "expected": exp, "actual": actual})
        # extra negative controls
        res = run_scripted("C1_insufficient_applicability", "P1", scripted_spec("C1_insufficient_applicability", "P1", "wrong_symbol"), root)
        add("C1/P1: a spec for the other documented callable cannot become an oracle (applicability)", not res["retained"], res["codes"])
        for fid in ("B1_doc_example_string", "B2_doc_example_list"):
            res = run_scripted(fid, "P0", scripted_spec(fid, "P0"), root)
            add(f"{fid}/P0: legacy rule on doctest evidence is rejected at the rule stage", not res["retained"] and "RULE_NOT_SUPPORTED_BY_EVIDENCE" in res["codes"], res["codes"])
        # an off-by-one span (the E2-R failure) is NOT silently repaired
        f = G.FIXTURES["B2_doc_example_list"]
        evs, _, contract = G.build("B2_doc_example_list")
        s, e = G.intended_span("B2_doc_example_list")
        bad = spec("t_ready", contract["constraint_id"], "pkg.seqkit", "running_total", [[1, 2, 3, 4]], evs[0], (s, e - 1), "doc_example")
        res = run_scripted("B2_doc_example_list", "P1", bad, root)
        add("B2/P1: truncated span is rejected, not repaired", not res["retained"], res["codes"])
        _ = f
    finally:
        shutil.rmtree(root, ignore_errors=True)
    gate = all(c["pass"] for c in checks)
    Path(out).write_text(json.dumps({"gate_passed": gate, "n_checks": len(checks), "n_passed": sum(c["pass"] for c in checks), "pre_freeze_fixture_corrections": corrections, "checks": checks,
                                     "note": "scripted specifications are NOT model output; no network; no inference"}, indent=1, default=str))
    print("READINESS", "PASS" if gate else "FAIL", sum(c["pass"] for c in checks), "/", len(checks))
    for c in checks:
        if not c["pass"]:
            print("  FAIL:", c["check"], c["detail"])
    return 0 if gate else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
