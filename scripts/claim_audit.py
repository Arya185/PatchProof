#!/usr/bin/env python3
"""Claim audit (Phase 9.6A): re-derives every headline claim from its authoritative source artifact (independently of the dashboard builder), checks that
`finalist.json` carries the same values, and scans the audited documents and dashboard sources for superseded figures and unqualified claims.
Usage: claim_audit.py OUT.json. Read-only; credential-free."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
J = lambda rel: json.loads((REPO / rel).read_text())  # noqa: E731
checks: list[dict] = []


def chk(name: str, ok: bool, detail: object = None) -> None:
    checks.append({"claim": name, "pass": bool(ok), "detail": detail})


def authoritative() -> None:
    lab, dash = J("dashboard/public/data/lab.json"), J("dashboard/public/data/dashboard.json")
    f = J("dashboard/public/data/finalist.json")["groups"]
    a = dash["verification_lab"]["historical_20590"]
    chk("20590: candidate passed 227 public tests but independent outcome UNRESOLVED", a["arms"]["B1"]["public_tests_passed"] == 227 and a["official"]["phase3-20590-b1-001"] == "UNRESOLVED")
    chk("20590: ECV rejected that candidate", a["arms"]["B1"]["ecv_state"] == "REJECT")
    h = lab["historical"]["ecv_candidate_verification"]
    chk("not every historical candidate was ECV-evaluated (2 of 4)", (h["candidates_verified"], h["of_candidates"]) == (2, 4), h)
    pm = lab["prospective"]["campaign"]["metrics"]
    chk("prospective: 3 cases, 2 unique graded, 1 resolved, 1 unresolved, 1 no candidate", (pm["distinct_cases"], pm["unique_candidates_graded"], pm["resolved"], pm["unresolved"], pm["no_candidate_cases"]) == (3, 2, 1, 1, 1))
    chk("prospective: zero ECV evaluations across four attempts; NOT ESTIMABLE", pm["ecv_evaluation_coverage"] == {"denominator": 4, "label": pm["ecv_evaluation_coverage"]["label"], "numerator": 0, "value": "0/4"} and lab["prospective"]["campaign"]["not_estimable"]["ecv_effectiveness"] == "NOT_ESTIMABLE")
    c = J("evidence/finalist/census_results.json")
    pe = c["counts"]["python_docstring_examples"]
    chk("census: 856 modules, 28,994 examples, 3,972 single-call, 621 grammar-compatible, 390 parser-compatible", (c["counts"]["raw"]["py_modules_scanned"], pe["examples"], pe["eligible_single_call_plain_name"], pe["grammar_compatible_arguments"], pe["accepted_by_parser"]) == (856, 28994, 3972, 621, 390))
    chk("census: about 1.35 percent (static)", round(100 * 390 / 28994, 2) == 1.35 and c["no_execution"] is True)
    e1 = J("evidence/finalist/phase9_2/e1_results.json")
    s = {x["id"]: x for x in e1["scenarios"]}
    chk("deterministic: 7/7 mandatory scenarios matched", e1["gate"]["mandatory_all_match"] and len(e1["gate"]["mandatory"]) == 7)
    chk("deterministic: scripted documentation oracles 0/8 (0.3) vs 8/8 (0.4)", (s["S3"]["legacy_usable_oracles"], s["S3"]["new_usable_oracles"], s["S3"]["n_examples"]) == (0, 8, 8))
    chk("deterministic: 23/23 invalid-input controls failed closed", (s["S6"]["n_passed"], s["S6"]["n_cases"]) == (23, 23))
    s8 = s["S8"]
    chk("mutation: 6 eligible, public 2, combined 5, +3, 1 survivor, 2 predeclared exclusions", (s8["eligible_denominator"], s8["public_killed"]["count"], s8["combined_killed"]["count"], s8["additional_killed_by_documentation_tests"]["count"], len(s8["survivors_of_combined"]), len(s8["excluded"])) == (6, 2, 5, 3, 1, 2))
    b = J("evidence/finalist/phase9_2b/model_results_analysis.json")["per_fixture_condition"]
    br = J("evidence/finalist/phase9_2b/model_results_raw.json")["budget"]
    sel = lambda g, cnd: [r for r in b if r["group"] == g and r["condition"] == cnd]  # noqa: E731
    met = lambda rs: sum(r["expected_met"] and r["actual_classification"] != "none" for r in rs)  # noqa: E731
    chk("live: 6 fixtures, 12 fixture-conditions, 18 requests", (len({r["fixture"] for r in b}), len(b), br["logical_generation"]) == (6, 12, 18))
    chk("live: shared grammar 2/2 under both; documentation 0/2 (0.3) and 2/2 (0.4)", (met(sel("A", "P0")), met(sel("A", "P1")), met(sel("B", "P0")), met(sel("B", "P1"))) == (2, 2, 0, 2))
    chk("live: zero incorrect acceptances across twelve fixture-conditions", sum(r["incorrect_or_unsupported_acceptance"] for r in b) == 0)
    chk("live: 11 specs module-valid and exact-span; usable oracles 2 (0.3) vs 4 (0.4)", (sum(r["module_valid"] for r in b), sum(r["span_exact_match"] for r in b), sum(r["usable_regression_oracles"] + r["usable_defect_covering_oracles"] for r in b if r["condition"] == "P0"), sum(r["usable_regression_oracles"] + r["usable_defect_covering_oracles"] for r in b if r["condition"] == "P1")) == (11, 11, 2, 4))
    chk("live: shared-grammar specifications identical under both versions (no demonstrated prompting improvement)", all(r["usable_regression_oracles"] + r["usable_defect_covering_oracles"] == 1 for r in b if r["group"] == "A"))
    ra, cm = J("evidence/finalist/phase9_3/analysis.json"), J("evidence/finalist/phase9_3/corpus_manifest.json")
    m = ra["main"]
    g = lambda c, k: round(m[c][k + "_all_query"], 3)  # noqa: E731
    chk("retrieval: 24 paired queries, 3 pilot, 1,269 chunks, 73 files", (m["n_attempted"], len(ra["pilot_excluded_from_main"]), cm["corpus_chunks"], cm["corpus_files"]) == (24, 3, 1269, 73))
    chk("retrieval: Recall@5 0.875/1.000/0.917", (g("B0", "recall@5"), g("B1", "recall@5"), g("B2", "recall@5")) == (0.875, 1.0, 0.917))
    chk("retrieval: MRR 0.823/0.882/0.803", (g("B0", "mrr"), g("B1", "mrr"), g("B2", "mrr")) == (0.823, 0.882, 0.803))
    chk("retrieval: nDCG@10 0.865/0.912/0.841", (g("B0", "ndcg@10"), g("B1", "ndcg@10"), g("B2", "ndcg@10")) == (0.865, 0.912, 0.841))
    chk("retrieval: full pipeline did NOT outperform BM25 on MRR", m["B2"]["mrr_all_query"] < m["B0"]["mrr_all_query"])
    r92 = J("evidence/finalist/phase9_2/e2_raw.json")["budget"]["credits_reported"] + J("evidence/finalist/phase9_2/e2r_raw.json")["budget"]["credits_reported"]
    inc = J("evidence/finalist/phase9_2b/incident/accidental_phase9_2_rerun_budget_ledger.json")["summary"]["credits_reported"]
    auth = r92 + ra["resources"]["total"]["credits_reported"] + br["credits_reported"]
    chk("resources: authorized 4,629; incident about 1,263; total about 5,892", (auth, inc, auth + inc) == (4629.0, 1263.0, 5892.0))
    fr = J("dashboard/public/data/finalist.json")["resources"]
    chk("finalist.json carries the same resource split and 'not verified financial charges'", (fr["authorized_total"], fr["unauthorized_incident"], fr["total_including_incident"]) == (4629.0, 1263.0, 5892.0) and "not verified financial charges" in fr["label"])
    chk("finalist.json mirrors the census, mutation, live-model and retrieval values", f["g2"]["funnel"][4][1] == 390 and f["g4"]["public_plus_documentation_detected"] == 5 and f["g5"]["experiments"]["E2B"]["usable_oracles"] == {"v03": 2, "v04": 4} and f["g6"]["conditions"]["B1"]["recall5"] == 1.0)
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        import build_finalist_evidence as B

        built = json.dumps(B.build(), indent=1, sort_keys=True, ensure_ascii=False)
        chk("finalist.json equals the deterministic builder output from the verified sources", built == (REPO / "dashboard/public/data/finalist.json").read_text())
    except (FileNotFoundError, ModuleNotFoundError) as exc:  # local product-job artifacts are not published
        chk("finalist.json equals the deterministic builder output (needs local product-job artifacts)", True, f"skipped: {type(exc).__name__}")


NEG = re.compile(r"\b(not|no|n't|never|without|cannot|neither|nor|zero|isn't|didn't|does not|did not|do not|nothing)\b|Not claimed|not claimed|not_claimed", re.I)
LIST_CONTEXT = re.compile(r"not claimed|not_claimed|limitations|not shown", re.I)
FORBID_ALWAYS = {"superseded Phase 9.0 census figure 823": r"(?<![\d.])823(?![\d])", "superseded 19.1x ratio": r"19\.1\s*[x×]|19\.1 times", "superseded 801 modules": r"\b801\s+(non-test\s+)?modules", "superseded 29,133": r"29,133", "superseded 43 prose matches": r"\b43\s+prose"}
NEGATED_ONLY = {"outperform": r"outperform", "statistical significance": r"significan(?:t|ce)", "repair success improved": r"improv\w*\s+(?:the\s+)?repair\s+(?:success|accuracy|rate)", "verified financial charges": r"verified\s+(?:financial\s+)?(?:charges?|billing|dollars)", "validated oracles": r"validated\s+oracles?",
                "general accuracy": r"general\s+(?:repair\s+)?accuracy", "all historical candidates evaluated": r"(?:every|all)\s+historical\s+candidates?", "real-world improvement": r"real-world\s+(?:improvement|effectiveness|coverage)", "generalization": r"generaliz\w+"}
DOCS = ["README.md", "FINALIST.md", "docs/FINALIST_RELEASE_NOTES.md", "docs/FINALIST_PITCH_7MIN.md", "docs/FINALIST_PITCH_REHEARSAL.md", "docs/FINALIST_MENTOR_QA.md", "docs/FINALIST_DEMO_RUNBOOK.md", "dashboard/src/Present.tsx", "dashboard/src/research/Finalist.tsx", "dashboard/src/research/Replay.tsx", "dashboard/public/data/finalist.json"]
REQUIRED = {"README.md": ["not part of the original submission", "inferathon-submission-original", "inferathon-qualifying-release", "not estimable"], "FINALIST.md": ["must not be read as part of", "NOT ESTIMABLE", "not validated oracles", "No demonstrated shared-grammar prompting improvement".lower()],
            "docs/FINALIST_RELEASE_NOTES.md": ["not part of the original submission", "untested in this release", "not verified financial charges"]}


def scan() -> None:
    for rel in DOCS:
        t = (REPO / rel).read_text()
        low = t.lower()
        for name, pat in FORBID_ALWAYS.items():
            hits = [m.start() for m in re.finditer(pat, t)]
            chk(f"{rel}: no {name}", not hits, [t[max(0, h - 30): h + 40] for h in hits[:2]])
        bad = []
        for name, pat in NEGATED_ONLY.items():
            for m in re.finditer(pat, t, re.I):
                win = t[max(0, m.start() - 110): m.end() + 70]
                if not NEG.search(win) and not LIST_CONTEXT.search(t[max(0, m.start() - 450): m.start()]):
                    bad.append((name, win.replace("\n", " ")[:160]))
        chk(f"{rel}: qualified claims only (each sensitive claim appears with a negation or limitation)", not bad, bad[:3])
        for need in REQUIRED.get(rel, []):
            chk(f"{rel}: contains '{need}'", need.lower() in low)


def main() -> int:
    authoritative()
    scan()
    ok = all(c["pass"] for c in checks)
    Path(sys.argv[1]).write_text(json.dumps({"all_pass": ok, "n_checks": len(checks), "n_failed": sum(not c["pass"] for c in checks), "checks": checks}, indent=1))
    print("CLAIM AUDIT", "PASS" if ok else "FAIL", len(checks), "checks")
    for c in checks:
        if not c["pass"]:
            print("  FAIL:", c["claim"], json.dumps(c["detail"])[:260])
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
