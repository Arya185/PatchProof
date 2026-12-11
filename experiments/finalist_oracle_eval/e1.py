"""E1: deterministic capability validation. No inference: scripted specifications (NOT live model output), real restricted Docker backend, fixed controlled candidates.
Usage: python e1.py OUT.json"""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import e1_fixtures as F  # noqa: E402
from common import (  # noqa: E402
    CASE,
    SHA,
    Recorder,
    backend,
    con,
    digest_json,
    ev,
    log_baseline,
    prep_summary,
    public_runner,
    sha,
    span_of,
    spec,
    workdir,
    write_pkg,
)

from patchproof.ecv_next2.grounding import validate_spec2  # noqa: E402
from patchproof.ecv_next2.spec2 import Spec2  # noqa: E402
from patchproof.ecv_next3 import fixtures as fx  # noqa: E402
from patchproof.ecv_next3.controller3 import SuccessorController  # noqa: E402
from patchproof.ecv_next4.controller4 import SuccessorController4  # noqa: E402
from patchproof.ecv_next4.grounding4 import validate_spec4  # noqa: E402

BASE_MODULES = {"numutil": F.NUM_BASE, "textutil": F.TEXT_BASE, "listutil": F.LIST_BASE}


def reply(*specs: dict[str, Any]) -> str:
    return fx.reply(*specs)


def controllers(root: Path, snap: Path, evs: list[Any], cons: dict[str, Any], new_replies: list[str], legacy_replies: list[str], tag: str):  # noqa: ANN201
    be = backend(root)
    e = {x.evidence_id: x for x in evs}
    c4 = SuccessorController4(constraints=cons, evidence=e, snapshot=snap, workdir=root / f"w4_{tag}", backend=be, llm=Recorder(fx.Scripted(new_replies)), case_id=CASE, base_commit=SHA)
    c3 = SuccessorController(constraints=cons, evidence=e, snapshot=snap, workdir=root / f"w3_{tag}", backend=be, llm=Recorder(fx.Scripted(legacy_replies)), case_id=CASE, base_commit=SHA)
    return be, c4, c3


def run_prep(c: Any) -> tuple[dict[str, Any], dict[str, Any]]:  # noqa: ANN401
    log = log_baseline(c)
    out = c.prepare()
    return out, prep_summary(c, out, log)


def verdict(r: dict[str, Any]) -> dict[str, Any]:
    return {"decision": r["decision"], "reason_codes": r["reason_codes"], "frozen_tests": r.get("frozen_tests"), "public_tests_passed": r.get("public_tests_passed"), "integrity_ok": r.get("integrity_ok")}


def vrf(c: Any, cand: Path, runner: Any, patch: str, **kw: Any) -> dict[str, Any]:  # noqa: ANN401
    return verdict(c.verify(cand, patch, sha(patch), runner, run_mutation=False, **kw))


def clamp_env(root: Path):  # noqa: ANN202
    snap = write_pkg(root / "snap", BASE_MODULES)
    d = ev("docs/numutil.md", F.CLAMP_DOC, "documentation", "g_clamp")
    c = {"con_clamp": con("con_clamp", (d,), ("clamp",), "clamp limits a value to an inclusive range", "clamp(15, 0, 10) is 10")}
    new = reply(spec("t_clamp", "con_clamp", "pkg.numutil", "clamp", [15, 0, 10], d, F.CLAMP_NEEDLE))
    leg = reply(spec("t_clamp", "con_clamp", "pkg.numutil", "clamp", [15, 0, 10], d, F.CLAMP_NEEDLE, rule="explicit_example"))
    return snap, d, c, new, leg


def s1_s2(root: Path) -> list[dict[str, Any]]:
    snap, d, cons, new, leg = clamp_env(root)
    be, c4, c3 = controllers(root, snap, [d], cons, [new], [leg, leg], "s12")
    t0 = time.monotonic()
    out4, p4 = run_prep(c4)
    out3, p3 = run_prep(c3)
    pub = public_runner(be, F.PUBLIC_NUM_TESTS)
    good = write_pkg(root / "cand_good", {**BASE_MODULES, "numutil": F.NUM_GOOD_REFACTOR})
    bad = write_pkg(root / "cand_bad", {**BASE_MODULES, "numutil": F.NUM_BAD_CLAMP})
    v_good = vrf(c4, good, pub, "patch-good")
    t1 = time.monotonic()
    v_bad = vrf(c4, bad, pub, "patch-bad")
    t2 = time.monotonic()
    leg_good, leg_bad = vrf(c3, good, pub, "patch-good"), vrf(c3, bad, pub, "patch-bad")
    base = {"artifact_digest": c4.suite_digest, "legacy_prepare": p3, "new_prepare": p4}
    cls = next(iter(p4["baseline_classes"].values()))["class"]
    cov = p4["coverage"]["rows"][0]
    s1 = {"id": "S1", "title": "valid documentation regression (baseline passes; correct candidate passes)", **base, "legacy_verdict": leg_good, "new_verdict": v_good, "oracle_classification": cls,
          "coverage_classification": {"regression": cov["regression_covered"], "defect_reproduction": cov["bug_reproduction_covered"]}, "runtime_s": round(t1 - t0, 2),
          "decision_reason": "frozen regression test passes; mutation adequacy not run, so no ACCEPT is claimed (ABSTAIN: MUTATION_EVIDENCE_MISSING)",
          "match": cls == "regression_preservation" and out4["status"] == "FROZEN" and v_good["frozen_tests"]["t_clamp"]["result"] == "pass" and (v_good["decision"], v_good["reason_codes"]) == F.EXPECTED["S1"]["new_decision"]}
    s2 = {"id": "S2", "title": "candidate regression (baseline passes; defective candidate violates the documented example; public tests do not catch it)", **base, "legacy_verdict": leg_bad, "new_verdict": v_bad,
          "oracle_classification": cls, "coverage_classification": s1["coverage_classification"], "runtime_s": round(t2 - t1, 2), "decision_reason": "REJECT via frozen regression failure under the existing decision policy",
          "public_tests_passed_on_defective_candidate": v_bad["public_tests_passed"], "match": (v_bad["decision"], v_bad["reason_codes"]) == F.EXPECTED["S2"]["new_decision"] and v_bad["public_tests_passed"] is True}
    _ = out3
    return [s1, s2]


def s3(root: Path) -> dict[str, Any]:
    snap = write_pkg(root / "snap", BASE_MODULES)
    items = [("clamp", "numutil", F.CLAMP_DOC, F.CLAMP_NEEDLE, [15, 0, 10]), ("slugify", "textutil", F.SLUG_DOC, F.SLUG_NEEDLE, ["Hello World"]), ("truncate", "textutil", F.TRUNC_DOC, F.TRUNC_NEEDLE, ["abcdef", 3]),
             ("is_positive", "numutil", F.POS_DOC, F.POS_NEEDLE, [0]), ("dedupe", "listutil", F.DEDUPE_DOC, F.DEDUPE_NEEDLE, [[3, 1, 3, 2, 1]]), ("chunk", "listutil", F.CHUNK_DOC, F.CHUNK_NEEDLE, [[1, 2, 3, 4, 5], 2]),
             ("halve", "numutil", ">>> halve(5)\n2.5\n", ">>> halve(5)\n2.5", [5]), ("total", "numutil", F.TOTAL_DOC, F.TOTAL_NEEDLE, [[1, 2, 3]])]
    evs, cons, new_specs, leg_specs = [], {}, [], []
    for sym, mod, text, needle, args in items:
        e = ev(f"docs/{sym}.md", text, "documentation", f"g_{sym}")
        evs.append(e)
        cons[f"con_{sym}"] = con(f"con_{sym}", (e,), (sym,), f"{sym} behaves as documented", f"documented example for {sym}")
        new_specs.append(spec(f"t_{sym}", f"con_{sym}", f"pkg.{mod}", sym, args, e, needle))
        leg_specs.append(spec(f"t_{sym}", f"con_{sym}", f"pkg.{mod}", sym, args, e, needle, rule="explicit_example"))
    t0 = time.monotonic()
    _, c4, c3 = controllers(root, snap, evs, cons, [reply(*new_specs)], [reply(*leg_specs), reply(*leg_specs)], "s3")
    out4, p4 = run_prep(c4)
    out3, p3 = run_prep(c3)
    # legacy-compatible control: the same behavior stated in the legacy prose form works under BOTH versions
    d = ev("docs/clamp_prose.md", F.CLAMP_PROSE, "documentation", "g_prose")
    pc = {"con_clamp": con("con_clamp", (d,), ("clamp",), "clamp limits a value to an inclusive range", "clamp(15, 0, 10) is 10")}
    pr = reply(spec("t_clamp", "con_clamp", "pkg.numutil", "clamp", [15, 0, 10], d, None, rule="explicit_example"))
    _, k4, k3 = controllers(root, snap, [d], pc, [pr], [pr], "s3c")
    o4c, q4 = run_prep(k4)
    o3c, q3 = run_prep(k3)
    legacy_codes = sorted({c for x in p3["diagnostics"] for c in x["codes"]})
    classes4 = sorted({v["class"] for v in p4["baseline_classes"].values()})
    ok = (out3["status"] == "ABSTAIN" and legacy_codes == [F.EXPECTED["S3"]["legacy_rule_code"]] and out4["status"] == "FROZEN" and len(c4.retained) == len(items) and classes4 == ["regression_preservation"]
          and o4c["status"] == "FROZEN" and o3c["status"] == "FROZEN")
    return {"id": "S3", "title": "doctest-form documentation examples unsupported by the legacy six-rule grammar but supported by the new rule", "n_examples": len(items), "legacy_prepare": p3, "new_prepare": p4,
            "legacy_rule_stage_codes": legacy_codes, "legacy_usable_oracles": len(c3.retained), "new_usable_oracles": len(c4.retained), "oracle_classification": classes4,
            "coverage_classification": {"regression_constraints_covered": sum(r["regression_covered"] for r in p4["coverage"]["rows"]), "defect_reproduction_constraints_covered": sum(r["bug_reproduction_covered"] for r in p4["coverage"]["rows"])},
            "legacy_compatible_control": {"legacy_status": o3c["status"], "new_status": o4c["status"], "legacy_class": q3["baseline_classes"], "new_class": q4["baseline_classes"]}, "artifact_digest": c4.suite_digest,
            "decision_reason": "capability comparison at preparation; semantic validation not bypassed (each example passed every validator stage and a baseline execution)", "runtime_s": round(time.monotonic() - t0, 2), "match": ok}


def s4(root: Path) -> dict[str, Any]:
    t0 = time.monotonic()
    res = {}
    for variant, with_issue in (("a_regression_constraint", False), ("b_defect_linked_constraint", True)):
        snap = write_pkg(root / f"snap_{variant}", BASE_MODULES)
        d = ev("docs/halve.md", F.HALVE_STALE_DOC, "documentation", "g_halve")
        evs = [d]
        if with_issue:
            evs.append(ev("ISSUE", "halve(5) returns the wrong value according to the documentation.", "public_issue", "g_issue"))
        cons = {"con_halve": con("con_halve", tuple(evs), ("halve",), "halve follows the documented example", "halve(5) is 2")}
        new = reply(spec("t_halve", "con_halve", "pkg.numutil", "halve", [5], d, F.HALVE_STALE_NEEDLE))
        _, c4, _ = controllers(root, snap, evs, cons, [new, new], [new], f"s4{variant[0]}")
        out, p = run_prep(c4)
        cls = next(iter(p["baseline_classes"].values()))
        res[variant] = {"prepare": p, "baseline_class": cls, "doc_divergences": c4.doc_divergences, "retained": sorted(c4.retained), "defect_reproducer_retained": any(t["cls"] == "bug_reproducer" for t in c4.retained.values()),
                        "frozen": c4.frozen}
        _ = out
    ok = all(v["baseline_class"]["code"] == F.EXPECTED["S4"]["new_code"] and v["prepare"]["status"] == "ABSTAIN" and not v["defect_reproducer_retained"] and not v["frozen"] for v in res.values())
    cls = {k: v["doc_divergences"] and "potential_defect_unconfirmed" for k, v in res.items()}
    return {"id": "S4", "title": "stale/contradictory documentation example quarantined as potential_defect_unconfirmed; never a defect oracle", "variants": res, "oracle_classification": cls,
            "coverage_classification": {"regression": False, "defect_reproduction": False}, "decision_reason": "baseline contradicts documented example: quarantined (DOC_EXAMPLE_BASELINE_DIVERGENCE); no frozen suite; verification NOT_RUN",
            "artifact_digest": digest_json(res), "runtime_s": round(time.monotonic() - t0, 2), "match": ok}


def s5(root: Path) -> dict[str, Any]:
    t0 = time.monotonic()
    snap = write_pkg(root / "snap", BASE_MODULES)
    d = ev("docs/total.md", F.TOTAL_DOC, "documentation", "g_total")
    issue = ev("ISSUE", F.TOTAL_ISSUE, "public_issue", "g_issue")
    cons = {"con_doc": con("con_doc", (d,), ("total",), "total sums a list", "total([1, 2, 3]) is 6"), "con_defect": con("con_defect", (issue,), ("total",), "total of an empty list returns zero", "total([]) is 0")}
    new = reply(spec("t_total", "con_doc", "pkg.numutil", "total", [[1, 2, 3]], d, F.TOTAL_NEEDLE))
    be, c4, _ = controllers(root, snap, [d, issue], cons, [new, new], [new], "s5")
    out, p = run_prep(c4)
    pub = public_runner(be, F.PUBLIC_NUM_TESTS)
    good = write_pkg(root / "cand", BASE_MODULES)
    v = vrf(c4, good, pub, "patch-total")
    ok = out["status"] == F.EXPECTED["S5"]["new_prepare"] and (v["decision"], v["reason_codes"]) == F.EXPECTED["S5"]["new_decision"] and out["coverage"]["defect_uncovered"] == ["con_defect"] and not c4.manifest["accept_permitted"]
    rows = {r["constraint_id"]: r for r in p["coverage"]["rows"]}
    return {"id": "S5", "title": "valid documentation regression coverage but a required defect constraint stays uncovered -> ABSTAIN; the new rule never certifies a repair alone", "new_prepare": p, "new_verdict": v,
            "oracle_classification": "regression_preservation", "coverage_classification": {"con_doc": {"regression": rows["con_doc"]["regression_covered"]}, "con_defect": {"defect_reproduction": rows["con_defect"]["bug_reproduction_covered"], "uncovered": True}},
            "decision_reason": "REQUIRED_CONSTRAINT_UNVERIFIED", "artifact_digest": c4.suite_digest, "runtime_s": round(time.monotonic() - t0, 2), "match": ok}


def _validate(root: Path, name: str, text: str, *, trust: str = "documentation", symbols: tuple[str, ...] = ("clamp",), symbol: str = "clamp", args: list[Any] | None = None, needle: str | None = None,
              span: tuple[int, int] | None = None, digest: str | None = None, expected: dict | None = None, expect_code: str, snap: Path) -> dict[str, Any]:
    e = ev("docs/x.md", text, trust, "g_x")
    c = con("con_x", (e,), symbols, "documented behavior", "documented expected") if symbols else con("con_x", (e,), (), "documented behavior", "documented expected")
    args = [15, 0, 10] if args is None else args
    out: dict[str, Any] = {"case": name, "expected_code": expect_code}
    for label, rule, fn in (("new", "doc_example", validate_spec4), ("legacy_form", "explicit_example", validate_spec2)):
        sp = Spec2.model_validate(spec("t_neg", "con_x", "pkg.numutil", symbol, args, e, needle, rule=rule, digest=digest, span=span, expected=expected))
        st = fn(sp, c, {e.evidence_id: e}, snap, case_id=CASE, base_commit=SHA)
        out[label] = {"ok": st.ok, "codes": list(st.codes)}
    out["pass"] = (not out["new"]["ok"]) and out["new"]["codes"][:1] == [expect_code] and not out["legacy_form"]["ok"]
    return out


def s6(root: Path) -> dict[str, Any]:
    t0 = time.monotonic()
    snap = write_pkg(root / "snap", BASE_MODULES)
    g = F.CLAMP_DOC
    n = F.CLAMP_NEEDLE
    cases = [
        _validate(root, "digest_mismatch", g, needle=n, digest="0" * 64, expect_code="EVIDENCE_DIGEST_MISMATCH", snap=snap),
        _validate(root, "wrong_span_prompt_only", g, span=span_of(g, ">>> clamp(15, 0, 10)"), expect_code="DOC_EXAMPLE_NO_EXPLICIT_OUTPUT", snap=snap),
        _validate(root, "wrong_span_output_only", g, span=span_of(g, "10\n\nValues"), expect_code="DOC_EXAMPLE_NOT_A_DOCTEST_PROMPT", snap=snap),
        _validate(root, "span_out_of_range", g, span=(0, 99999), expect_code="INVALID_EVIDENCE_SPAN", snap=snap),
        _validate(root, "implementation_only_evidence", g, trust="related_implementation", needle=n, expect_code="IMPLEMENTATION_ONLY_EVIDENCE", snap=snap),
        _validate(root, "issue_text_evidence", g, trust="public_issue", needle=n, expect_code="DOC_EXAMPLE_REQUIRES_DOCUMENTATION_EVIDENCE", snap=snap),
        _validate(root, "test_evidence", g, trust="public_test", needle=n, expect_code="DOC_EXAMPLE_REQUIRES_DOCUMENTATION_EVIDENCE", snap=snap),
        _validate(root, "unsupported_arguments_expression", ">>> clamp(1 + 2, 0, 10)\n3", needle=">>> clamp(1 + 2, 0, 10)\n3", expect_code="DOC_EXAMPLE_UNSUPPORTED_ARGUMENT", snap=snap),
        _validate(root, "unsupported_arguments_tuple", ">>> clamp((1, 2), 0, 10)\n3", needle=">>> clamp((1, 2), 0, 10)\n3", expect_code="DOC_EXAMPLE_UNSUPPORTED_ARGUMENT", snap=snap),
        _validate(root, "keyword_arguments", ">>> clamp(v=1, lo=0, hi=2)\n1", needle=">>> clamp(v=1, lo=0, hi=2)\n1", expect_code="DOC_EXAMPLE_KEYWORD_ARGUMENTS_UNSUPPORTED", snap=snap),
        _validate(root, "unsupported_callable_attribute", ">>> math.sqrt(4)\n2.0", needle=">>> math.sqrt(4)\n2.0", expect_code="DOC_EXAMPLE_ATTRIBUTE_OR_DYNAMIC_CALLABLE", snap=snap),
        _validate(root, "unsupported_callable_denylisted", ">>> random(1)\n1", needle=">>> random(1)\n1", expect_code="DOC_EXAMPLE_UNSUPPORTED_CALLABLE", snap=snap),
        _validate(root, "multiple_statements", ">>> x = clamp(15, 0, 10)\n10", needle=">>> x = clamp(15, 0, 10)\n10", expect_code="DOC_EXAMPLE_NOT_A_SINGLE_EXPRESSION", snap=snap),
        _validate(root, "multiple_prompts", ">>> clamp(15, 0, 10)\n>>> clamp(1, 0, 10)\n1", needle=">>> clamp(15, 0, 10)\n>>> clamp(1, 0, 10)\n1", expect_code="DOC_EXAMPLE_MULTIPLE_PROMPTS", snap=snap),
        _validate(root, "oversized_literal", ">>> clamp([1, 2, 3, 4, 5, 6, 7, 8, 9], 0, 10)\n3", needle=">>> clamp([1, 2, 3, 4, 5, 6, 7, 8, 9], 0, 10)\n3", expect_code="DOC_EXAMPLE_UNSUPPORTED_ARGUMENT", snap=snap),
        _validate(root, "deeply_nested_literal", ">>> clamp([[[1]]], 0, 10)\n3", needle=">>> clamp([[[1]]], 0, 10)\n3", expect_code="DOC_EXAMPLE_UNSUPPORTED_ARGUMENT", snap=snap),
        _validate(root, "nondeterministic_output", ">>> clamp(15, 0, 10)\n<object object at 0x7f3a9c>", needle=">>> clamp(15, 0, 10)\n<object object at 0x7f3a9c>", expect_code="DOC_EXAMPLE_UNSTABLE_REPRESENTATION", snap=snap),
        _validate(root, "unsupported_representation_tuple", ">>> clamp(15, 0, 10)\n(10, 11)", needle=">>> clamp(15, 0, 10)\n(10, 11)", expect_code="DOC_EXAMPLE_UNSUPPORTED_OUTPUT_TYPE", snap=snap),
        _validate(root, "ambiguous_none_output", ">>> clamp(15, 0, 10)\nNone", needle=">>> clamp(15, 0, 10)\nNone", expect_code="DOC_EXAMPLE_OUTPUT_NONE_AMBIGUOUS", snap=snap),
        _validate(root, "missing_applicability", g, symbols=(), needle=n, expect_code="DOC_EXAMPLE_APPLICABILITY_MISSING", snap=snap),
        _validate(root, "wrong_applicability", g, symbols=("halve",), needle=n, expect_code="DOC_EXAMPLE_NOT_APPLICABLE_TO_CONSTRAINT", snap=snap),
        _validate(root, "call_arguments_differ_from_evidence", g, args=[16, 0, 10], needle=n, expect_code="DOC_EXAMPLE_CALL_MISMATCH", snap=snap),
        _validate(root, "model_supplied_incorrect_expected_output", g, needle=n, expected={"op": "int", "value": 11}, expect_code="DERIVATION_RULE_MISMATCH", snap=snap),
    ]
    # controller level fail-closed: an unsupported/invalid-only reply gives no usable specification and never a frozen suite or a verdict other than NOT_RUN
    d = ev("docs/clamp.md", ">>> clamp(1 + 2, 0, 10)\n3", "documentation", "g_bad")
    cons = {"con_clamp": con("con_clamp", (d,), ("clamp",), "clamp", "clamp example")}
    bad = reply(spec("t_bad", "con_clamp", "pkg.numutil", "clamp", [15, 0, 10], d, ">>> clamp(1 + 2, 0, 10)\n3"))
    be, c4, _ = controllers(root, snap, [d], cons, [bad, bad], [bad], "s6")
    out, p = run_prep(c4)
    cand = write_pkg(root / "cand", BASE_MODULES)
    v = vrf(c4, cand, public_runner(be, F.PUBLIC_NUM_TESTS), "patch")
    ctl_ok = out["status"] == "ABSTAIN" and v["decision"] == "NOT_RUN" and not c4.frozen
    allpass = all(c["pass"] for c in cases) and ctl_ok
    return {"id": "S6", "title": "invalid evidence / applicability / unsupported constructs fail closed", "cases": cases, "n_cases": len(cases), "n_passed": sum(c["pass"] for c in cases), "controller_level": {"prepare": p, "verdict": v},
            "oracle_classification": "none (rejected before baseline)", "coverage_classification": "uncovered", "decision_reason": "NOT_RUN: no frozen suite; no unsupported or invalid specification became an oracle",
            "artifact_digest": digest_json(cases), "runtime_s": round(time.monotonic() - t0, 2), "match": allpass}


def s7(root: Path) -> dict[str, Any]:
    t0 = time.monotonic()
    results: dict[str, Any] = {}
    snap, d, cons, new, _ = clamp_env(root)
    pub_cache: Any = None
    variants: dict[str, Any] = {}
    for name in ("manifest_expected_value_altered", "snapshot_file_added", "runner_hash_altered", "candidate_patch_hash_mismatch"):
        sroot = root / name
        sroot.mkdir()
        snap_v = write_pkg(sroot / "snap", BASE_MODULES)
        be, c4, _ = controllers(sroot, snap_v, [d], cons, [new], [new], name[:6])
        run_prep(c4)
        good = write_pkg(sroot / "cand", {**BASE_MODULES, "numutil": F.NUM_GOOD_REFACTOR})
        pub = public_runner(be, F.PUBLIC_NUM_TESTS)
        pub_cache = pub
        patch = "patch-good"
        expected_hash = sha(patch)
        if name == "manifest_expected_value_altered":
            mp = c4.work / "frozen" / "manifest.json"
            mp.chmod(0o644)
            mp.write_text(mp.read_text().replace('"trusted_expected_value":10', '"trusted_expected_value":11'))
        elif name == "snapshot_file_added":
            (snap_v / "pkg" / "extra.py").write_text("X = 1\n")
        elif name == "runner_hash_altered":
            c4.manifest["typed_runner4_sha256"] = "0" * 64
        else:
            expected_hash = sha("a different patch")
        r = c4.verify(good, patch, expected_hash, pub, run_mutation=False)
        variants[name] = {"decision": r["decision"], "reason_codes": r["reason_codes"], "integrity_ok": r.get("integrity_ok"), "accept_prevented": r["decision"] != "ACCEPT"}
    _ = pub_cache
    exp = "INTEGRITY_FAILURE"
    ok = all(v["accept_prevented"] for v in variants.values()) and all(v["reason_codes"] == [exp] for k, v in variants.items() if k != "candidate_patch_hash_mismatch") and variants["candidate_patch_hash_mismatch"]["reason_codes"] == ["CANDIDATE_HASH_MISMATCH"]
    results.update(variants=variants)
    return {"id": "S7", "title": "frozen-suite integrity: post-freeze alteration detected; acceptance prevented", **results, "oracle_classification": "n/a", "coverage_classification": "n/a", "decision_reason": "INTEGRITY_FAILURE / CANDIDATE_HASH_MISMATCH -> ABSTAIN",
            "artifact_digest": digest_json(variants), "runtime_s": round(time.monotonic() - t0, 2), "match": ok}


def s8(root: Path) -> dict[str, Any]:
    t0 = time.monotonic()
    snap = write_pkg(root / "snap", BASE_MODULES)
    dd = ev("docs/dedupe.md", F.DEDUPE_DOC, "documentation", "g_dd")
    dc = ev("docs/chunk.md", F.CHUNK_DOC, "documentation", "g_ch")
    cons = {"con_dd": con("con_dd", (dd,), ("dedupe",), "dedupe keeps first occurrences", "documented example"), "con_ch": con("con_ch", (dc,), ("chunk",), "chunk splits a list", "documented example")}
    new = reply(spec("t_dd", "con_dd", "pkg.listutil", "dedupe", [[3, 1, 3, 2, 1]], dd, F.DEDUPE_NEEDLE), spec("t_ch", "con_ch", "pkg.listutil", "chunk", [[1, 2, 3, 4, 5], 2], dc, F.CHUNK_NEEDLE))
    be, c4, _ = controllers(root, snap, [dd, dc], cons, [new], [new], "s8")
    out, p = run_prep(c4)
    pub = public_runner(be, F.PUBLIC_LIST_TESTS)
    rows, excluded = {}, {}
    # sanity: the correct (baseline) module passes both public and documentation tests
    sane = c4.verify(snap, "p", sha("p"), pub, run_mutation=False)
    for mid, (kind, src) in F.MUTANTS.items():
        if kind != "eligible":
            excluded[mid] = kind
            continue
        ws = write_pkg(root / f"m_{mid}", {**BASE_MODULES, "listutil": src})
        r = c4.verify(ws, mid, sha(mid), pub, run_mutation=False)
        frozen = {t: x["result"] for t, x in (r.get("frozen_tests") or {}).items()}
        pub_killed = r.get("public_tests_passed") is False
        doc_killed = any(v == "fail" for v in frozen.values())
        incon = [t for t, v in frozen.items() if v == "inconclusive"]
        rows[mid] = {"public_killed": pub_killed, "doc_regression_killed": doc_killed, "combined_killed": pub_killed or doc_killed, "inconclusive_frozen": incon, "frozen": frozen}
    elig = sorted(rows)
    pk = sorted(m for m, r in rows.items() if r["public_killed"])
    ck = sorted(m for m, r in rows.items() if r["combined_killed"])
    extra = sorted(set(ck) - set(pk))
    ok_exp = (elig == sorted(F.EXPECTED["S8"]["eligible"]) and pk == sorted(F.EXPECTED["S8"]["public_killed"]) and ck == sorted(F.EXPECTED["S8"]["combined_killed"]) and excluded == F.EXPECTED["S8"]["excluded"])
    return {"id": "S8", "title": "mutation-informed adequacy on constructed benign mutants: public tests vs public + validated documentation-example regression tests (same eligible denominator)",
            "label": "constructed controlled fixtures; public tests deliberately minimal; NOT a measure of real-world adequacy", "prepare": p, "sanity_correct_module": {"decision": sane["decision"], "public": sane["public_tests_passed"], "frozen": {t: x["result"] for t, x in sane["frozen_tests"].items()}},
            "eligible_denominator": len(elig), "public_killed": {"count": len(pk), "ids": pk}, "combined_killed": {"count": len(ck), "ids": ck}, "additional_killed_by_documentation_tests": {"count": len(extra), "ids": extra},
            "survivors_of_combined": sorted(set(elig) - set(ck)), "excluded": excluded, "per_mutant": rows, "oracle_classification": "regression_preservation", "coverage_classification": {"regression": True}, "decision_reason": "informational adequacy comparison; no decision claimed",
            "artifact_digest": digest_json(rows), "runtime_s": round(time.monotonic() - t0, 2), "match": ok_exp}


def main(out_path: str) -> int:
    root = workdir()
    results = []
    try:
        for fn in (s1_s2, s3, s4, s5, s6, s7, s8):
            sub = root / fn.__name__
            sub.mkdir()
            r = fn(sub)
            results += r if isinstance(r, list) else [r]
            for x in (r if isinstance(r, list) else [r]):
                print(x["id"], "match=" + str(x["match"]), x["runtime_s"], flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    gate = all(r["match"] for r in results if F.EXPECTED[r["id"]]["mandatory"])
    final = {"experiment": "E1 deterministic capability validation", "inference": "none (scripted specifications, real restricted Docker backend)", "label": "development fixtures; not a benchmark of real-world software repair",
             "scenarios": results, "gate": {"mandatory_all_match": gate, "mandatory": [r["id"] for r in results if F.EXPECTED[r["id"]]["mandatory"]], "failed": [r["id"] for r in results if F.EXPECTED[r["id"]]["mandatory"] and not r["match"]]}}
    norm = json.loads(json.dumps(final, default=str))
    for r in norm["scenarios"]:
        r.pop("runtime_s", None)
    final["result_digest_sha256_excluding_runtime"] = digest_json(_strip(norm))
    Path(out_path).write_text(json.dumps(final, indent=1, default=str))
    print("GATE", "PASS" if gate else "FAIL", final["gate"]["failed"], final["result_digest_sha256_excluding_runtime"])
    return 0 if gate else 1


def _strip(o: Any) -> Any:  # noqa: ANN401
    if isinstance(o, dict):
        return {k: _strip(v) for k, v in o.items() if k not in ("seconds", "runtime_s")}
    if isinstance(o, list):
        return [_strip(v) for v in o]
    return o


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
