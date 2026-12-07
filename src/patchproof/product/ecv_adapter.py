"""Product ECV adapter: verifier guidance, conservative precondition coverage, one bounded semantic correction round.

Subclasses the unmodified ECVController and overrides only `_classify_v11` (runs inside `prepare`, strictly BEFORE
`freeze_suite` and before any candidate exists). Existing validators still run unchanged in the parent. This module only
adds stricter, fail-closed product checks and extra reason-code feedback to the verifier.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any

from patchproof.product.diagnostics import digest
from patchproof.verification.controller import ECVController
from patchproof.verification.counterexamples import (
    build_spec_messages,
    defining_module_hints,
    parse_specs,
)
from patchproof.verification.semantic_validation import check_preconditions, validate_semantics

VERIFIER_GUIDANCE_VERSION = "product-verifier-guidance-1"
COVERAGE_POLICY_VERSION = "product-precondition-coverage-1"

GUIDANCE = """
## PRODUCT RULES FOR PRECONDITIONS AND GROUNDING (these are enforced; violations are quarantined)
1. precondition_checks is REQUIRED for every test whose constraint lists any "preconditions". It is not optional there.
   Supported trusted kinds: arg_nonempty, arg_type (type: list|tuple|str|int|float|dict|bool), arg_sorted, arg_len_max (hi), arg_int_range (lo, hi).
   Each check names an argument index ("arg") of bounded_inputs. Express each precondition with the matching kind:
   "non-empty" -> arg_nonempty; "list/sequence" -> arg_type list; "sorted/ascending" -> arg_sorted; "integer" -> arg_type int or arg_int_range; "string" -> arg_type str.
   An unrelated check does not cover a precondition. A bare arg_nonempty does not establish sortedness or element types.
2. If a precondition cannot be expressed with these kinds (symbolic objects, assumptions, global state, element-level claims you cannot satisfy with literals), OMIT that test. Do not invent a weaker check.
3. The literal bounded_inputs you choose must themselves satisfy every precondition.
4. oracle_derivation must be copied VERBATIM from the text of one of the evidence items whose id you list in oracle_evidence_ids (comparison is case-insensitive with whitespace collapsed). Do not paraphrase, summarise or write your own examples as quotations. List the id of the evidence item that actually contains the quotation.
5. For oracle_kind DOCUMENTED_LITERAL the cited evidence block must itself be documentation (its trust attribute is a documentation class such as a README or docs page; a docstring inside an implementation block does not count), and for PUBLIC_TEST_EXPECTATION it must be a public test. The expected literal itself must appear inside the verbatim oracle_derivation. If the cited evidence does not state the literal value, omit that test.
6. The trusted runner can only check literal equality and the relation kinds in the CAPABILITIES block; do not claim more.
GENERIC VALID EXAMPLE (neutral names): {"test_id":"t3_example","constraint_id":"con_...","evidence_ids":["ev_..."],"test_category":"equality","approved_module":"pkg.mod","approved_symbol":"total","bounded_inputs":[[1,2,3]],"expected_relation":{"kind":"equals","expected":6},"precondition_checks":[{"kind":"arg_type","arg":0,"type":"list"},{"kind":"arg_nonempty","arg":0}],"oracle_kind":"DOCUMENTED_LITERAL","oracle_evidence_ids":["ev_..."],"oracle_derivation":"<verbatim text from that evidence>"}
"""

# ------------------------------------------------------------------ precondition coverage
_RULES: list[tuple[str, re.Pattern[str], tuple[str, ...]]] = [
    ("NONEMPTY", re.compile(r"non-?\s?empty|not empty|at least one|one or more", re.I), ("arg_nonempty",)),
    ("LIST", re.compile(r"\b(list|sequence|array|iterable|collection)\b", re.I), ("arg_type:list", "arg_type:tuple")),
    ("SORTED", re.compile(r"\bsorted\b|ascending|non-?decreasing", re.I), ("arg_sorted",)),
    ("INT", re.compile(r"\binteger\b|\bint\b", re.I), ("arg_type:int", "arg_int_range")),
    ("STR", re.compile(r"\bstring\b|\bstr\b", re.I), ("arg_type:str",)),
    ("NUMERIC_ELEMENTS", re.compile(r"\b(numbers?|numeric|floats?|reals?)\b", re.I), ()),  # no frozen predicate; checked on the literals
    ("ENVIRONMENT", re.compile(r"\bimport(ed|s)?\b|\bavailable\b|\bmodule\b|\bpackage\b|\binstalled\b|\bdefined\b", re.I), ()),  # approved module/symbol already validated against the snapshot
]


@dataclass
class Coverage:
    outcome: str  # NOT_REQUIRED | COVERED | UNCOVERED | UNSUPPORTED | VIOLATED
    detail: list[str]


def _kinds(spec: Any) -> set[str]:
    out: set[str] = set()
    for c in spec.precondition_checks:
        out.add(c.kind)
        if c.kind == "arg_type" and c.type:
            out.add(f"arg_type:{c.type}")
    return out


def _is_num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def assess_coverage(spec: Any, constraint: Any) -> Coverage:
    """Conservative, deterministic mapping of free-text preconditions to supported predicates. No natural-language entailment."""
    pres = list(constraint.preconditions)
    if not pres:
        return Coverage("NOT_REQUIRED", [])
    if not spec.precondition_checks:
        return Coverage("UNCOVERED", ["no precondition_checks supplied"])
    status, _ = check_preconditions(spec, constraint)  # the existing trusted evaluation of the executed predicates
    if status == "VIOLATED":
        return Coverage("VIOLATED", ["an executed predicate is violated by the literal inputs"])
    have = _kinds(spec)
    detail: list[str] = []
    bad = False
    unsupported = False
    for text in pres:
        matched = [(n, kinds) for n, rx, kinds in _RULES if rx.search(text)]
        if not matched:
            unsupported = True
            detail.append(f"UNSUPPORTED:{text[:60]}")
            continue
        for name, kinds in matched:
            if name == "ENVIRONMENT":
                continue
            if name == "NUMERIC_ELEMENTS":
                if not all(_is_num(v) for a in spec.bounded_inputs if isinstance(a, list) for v in a):
                    bad = True
                    detail.append("NUMERIC_ELEMENTS violated by literal list inputs")
                continue
            if kinds and not (set(kinds) & have):
                bad = True
                detail.append(f"MISSING:{'|'.join(kinds)} for {name.lower()}")
    if unsupported:
        return Coverage("UNSUPPORTED", detail)
    if bad:
        return Coverage("UNCOVERED", detail)
    return Coverage("COVERED", detail)


# ------------------------------------------------------------------ guided verifier client
class GuidedVerifierLLM:
    """Appends the product rules to the verifier's system message and records response hashes (never the text)."""

    def __init__(self, inner: Any, pdiag: dict[str, Any]) -> None:
        self._inner, self._pdiag = inner, pdiag

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def chat(self, messages: list[dict[str, str]], **kw: Any) -> Any:
        msgs = [dict(m) for m in messages]
        msgs[0]["content"] = msgs[0]["content"] + "\n" + GUIDANCE
        r = self._inner.chat(msgs, **kw)
        self._pdiag.setdefault("verifier_responses", []).append(digest(getattr(r, "content", "") or ""))
        return r


class ProductECVController(ECVController):
    def __init__(self, *args: Any, pdiag: dict[str, Any] | None = None, **kw: Any) -> None:
        self.pdiag: dict[str, Any] = pdiag if pdiag is not None else {}
        if kw.get("verifier_llm") is not None:
            kw["verifier_llm"] = GuidedVerifierLLM(kw["verifier_llm"], self.pdiag)
        super().__init__(*args, **kw)

    # -- helpers
    def _assess_all(self, specs: list[Any], cons: dict[str, Any], ev_map: dict[str, Any]) -> list[dict[str, Any]]:
        rows = []
        for sp in specs:
            c = cons[sp.constraint_id]
            sem = validate_semantics(sp, c, ev_map, case_id=self.case.instance_id, base_commit=self.case.base_commit)
            cov = assess_coverage(sp, c)
            rows.append({"test_id": sp.test_id, "constraint_id": sp.constraint_id, "semantic": sem.validation_status, "semantic_reasons": list(sem.reason_codes),
                         "coverage": cov.outcome, "coverage_detail": cov.detail, "executed_predicates": sorted(_kinds(sp)), "spec": sp})  # fmt: skip
        return rows

    @staticmethod
    def _pub_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{k: v for k, v in r.items() if k != "spec"} for r in rows]

    def _classify_v11(self, suite_id: str, specs_res: Any, all_constraints: list[Any], executable: list[Any], pool: list, base_ex: Any, diagnostics: dict[str, Any]):  # noqa: ANN202
        pd = self.pdiag
        ev_map = {e.evidence_id: e for e in pool}
        cons = {c.constraint_id: c for c in executable}
        pd["evidence"] = [{"evidence_id": e.evidence_id, "provenance_group": getattr(e.item, "provenance_group", None)} for e in pool][:60]
        pd["constraints"] = [{"constraint_id": c.constraint_id, "required_preconditions": list(c.preconditions), "evidence_ids": list(c.evidence_ids)} for c in executable]
        pd["schema_valid_specs"] = len(specs_res.specs)
        rows = self._assess_all(specs_res.specs, cons, ev_map)
        pd["first_pass"] = self._pub_rows(rows)

        def ok(r: dict[str, Any]) -> bool:
            return r["semantic"] == "VALID" and r["coverage"] in ("COVERED", "NOT_REQUIRED")

        failing = [r for r in rows if not ok(r)]
        used, cap = self.budget.used["verifier_requests"], self.budget.max_verifier_requests
        pd["correction"] = {"attempted": False, "verifier_requests_used_before": used, "cap": cap}
        if failing and used < cap:
            snap = self.prep.snapshot_dir(self.case.instance_id)
            hints = defining_module_hints(snap, [e.item.source.path for e in pool], sorted({s for c in executable for s in c.applicable_symbols}))
            fix = [{"test_id": r["test_id"], "reason": ",".join(r["semantic_reasons"] + [f"PRODUCT_COVERAGE:{r['coverage']}"] + r["coverage_detail"])[:300]} for r in failing]
            t0 = time.monotonic()
            reply = self.verifier_llm.chat(build_spec_messages(executable, hints, fix=fix, v11=True))
            res2 = parse_specs(reply.content, snapshot=snap, constraints=executable)
            have = {s.test_id for s in specs_res.specs}
            new = [s for s in res2.specs if s.test_id not in have]
            specs_res.specs = [*specs_res.specs, *new]
            specs_res.rejected = [*specs_res.rejected, *({**r, "round": "product-2"} for r in res2.rejected)]
            rows = self._assess_all(specs_res.specs, cons, ev_map)
            pd["correction"] = {"attempted": True, "feedback_codes": [f["reason"][:120] for f in fix], "new_specs": len(new), "parse_rejected": len(res2.rejected),
                                "accepted_after_correction": sum(1 for r in rows if r["test_id"] in {s.test_id for s in new} and ok(r)), "seconds": round(time.monotonic() - t0, 3),
                                "before_suite_freeze": True}  # fmt: skip
        pd["final_assessment"] = self._pub_rows(rows)
        keep_ids = {r["test_id"] for r in rows if r["coverage"] in ("COVERED", "NOT_REQUIRED")}
        dropped = [r for r in rows if r["test_id"] not in keep_ids]
        specs_res.specs = [s for s in specs_res.specs if s.test_id in keep_ids]
        pd["product_quarantined"] = [{"test_id": r["test_id"], "coverage": r["coverage"], "detail": r["coverage_detail"]} for r in dropped]
        out = super()._classify_v11(suite_id, specs_res, all_constraints, executable, pool, base_ex, diagnostics)
        pd["frozen_candidate_tests"] = len(out[0])
        pd["parent_funnel"] = (diagnostics.get("policy_v11") or {}).get("funnel")
        return out
