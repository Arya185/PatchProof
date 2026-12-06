"""Phase 3.1 synthetic fixtures (declarative class-attribute patch). Scripted verifier = MOCK; everything else real."""

from __future__ import annotations

import json
import re
from typing import Any

from patchproof.tools.patching import Edit, build_diff

WIDGET_ISSUE = (
    "Widget instances created by numlib.shapes.Widget have a per-instance __dict__, but the class docstring says "
    "widgets are slot-based and must have no __dict__. The size attribute must still work."
)
WIDGET_BASE = (
    '"""Shapes."""\n\n\nclass Base:\n    __slots__ = ()\n\n\nclass Widget(Base):\n    """Widgets are slot-based: instances must have no __dict__."""\n\n'
    "    def __init__(self, size):\n        self.size = size\n"
)
WIDGET_FILES = {
    "numlib/__init__.py": "",
    "numlib/shapes.py": WIDGET_BASE,
    "numlib/tests/__init__.py": "",
    "numlib/tests/test_shapes.py": "from numlib.shapes import Widget\n\n\ndef test_widget_size():\n    assert Widget(3).size == 3\n",
}
OLD_DOC = '    """Widgets are slot-based: instances must have no __dict__."""\n'


def widget_patch(snapshot, new_line: str = '    __slots__ = ("size",)\n') -> str:
    return build_diff(snapshot, [Edit("numlib/shapes.py", OLD_DOC, OLD_DOC + new_line)])


def _ids(messages: list[dict[str, str]], trust: str) -> list[str]:
    return re.findall(rf'<evidence id="(ev_[0-9a-f]+)" trust="{trust}"', messages[-1]["content"])


def _snippet(messages: list[dict[str, str]], evid: str, needle: str) -> str:
    body = messages[-1]["content"] if "id=" in messages[-1]["content"] else ""
    block = re.search(rf'<evidence id="{evid}".*?>\n(.*?)\n</evidence>', body, re.S)
    text = block.group(1) if block else ""
    i = text.find(needle)
    return text[i : i + len(needle)] if i >= 0 else needle


def widget_constraints(messages: list[dict[str, str]]) -> str:
    issue, tests = _ids(messages, "public_issue"), _ids(messages, "public_test")
    cons = [
        {
            "behavioral_statement": "Widget instances must have no per-instance __dict__",
            "preconditions": [],
            "expected_behavior": "hasattr(widget, '__dict__') is False",
            "prohibited_behavior": "a per-instance __dict__",
            "applicable_symbols": ["Widget"],
            "evidence_ids": issue[:1],
            "confidence_category": "explicit_documented",
            "conflict_status": "none",
            "executable_status": "executable",
            "rationale": "stated in the issue",
        },
        {
            "behavioral_statement": "Widget(size).size returns the size",
            "preconditions": [],
            "expected_behavior": "Widget(3).size == 3",
            "prohibited_behavior": "",
            "applicable_symbols": ["Widget"],
            "evidence_ids": (tests or issue)[:1],
            "confidence_category": "public_test_supported",
            "conflict_status": "none",
            "executable_status": "executable",
            "rationale": "asserted by a public test",
        },
    ]
    return json.dumps({"constraints": cons})


def widget_specs(
    messages: list[dict[str, str]],
    *,
    extra: list[dict[str, Any]] | None = None,
    drop_oracle: bool = False,
) -> str:
    body = messages[-1]["content"]
    cons = json.loads(body[body.index("[") : body.index("\n\n## Known")])
    c_doc = next(c for c in cons if c["category"] == "explicit_documented")
    c_test = next((c for c in cons if c["category"] == "public_test_supported"), None)
    base = {
        "approved_module": "numlib.shapes",
        "approved_symbol": "Widget",
        "bounded_inputs": [3],
        "deterministic_seed": 0,
        "execution_timeout": 10,
    }
    t1 = {**base, "test_id": "t1_no_dict", "constraint_id": c_doc["constraint_id"], "evidence_ids": c_doc["evidence_ids"][:1], "test_category": "structural",
          "expected_relation": {"kind": "no_attribute", "name": "__dict__"}, "oracle_kind": "STRUCTURAL_PROPERTY", "oracle_evidence_ids": c_doc["evidence_ids"][:1],
          "oracle_derivation": "must have no __dict__", "precondition_checks": [{"kind": "arg_int_range", "arg": 0, "lo": 0, "hi": 100}]}  # fmt: skip
    tests = [t1]
    if c_test:
        tests.append({**base, "test_id": "t2_size", "constraint_id": c_test["constraint_id"], "evidence_ids": c_test["evidence_ids"][:1], "test_category": "equality",
                      "then_member": "size", "expected_relation": {"kind": "equals", "expected": 3}, "oracle_kind": "PUBLIC_TEST_EXPECTATION",
                      "oracle_evidence_ids": c_test["evidence_ids"][:1], "oracle_derivation": "assert Widget(3).size == 3"})  # fmt: skip
    tests += extra or []
    if drop_oracle:
        for t in tests:
            for k in ("oracle_kind", "oracle_evidence_ids", "oracle_derivation"):
                t.pop(k, None)
    return json.dumps({"tests": tests})


# --------------------------------------------------------------------------- Phase 3.1 report generation
def semantic_oracle_table() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deterministic semantic + oracle validation scenarios (pure; no sandbox)."""
    from patchproof.evidence.constraints import ConfidenceCategory, Constraint, ExecutableStatus
    from patchproof.evidence.extraction import VerifierEvidence
    from patchproof.evidence.models import EvidenceItem, EvidenceSource, SourceType
    from patchproof.verification.counterexamples import CounterexampleSpec
    from patchproof.verification.models import TestOutcome
    from patchproof.verification.semantic_validation import interpret_baseline, validate_semantics

    sha, case = "a" * 40, "syn__t-1"

    def ev(path, text, trust, st=SourceType.SOURCE_CODE):
        item = EvidenceItem.from_text(EvidenceSource.create(sha, path, 1, 3, st, ), text, provenance_group=f"g_{trust}").model_copy(
            update={"trust_category": trust, "case_id": case, "repository": "o/r"})  # fmt: skip
        return VerifierEvidence(item, text)

    issue = ev(
        "ISSUE",
        "f must return sorted values. f([2, 1]) returns [1, 2]. Calling g with 0 must raise ValueError. The result is the same regardless of input order.",
        "public_issue",
        SourceType.ISSUE_TEXT,
    )
    impl = ev("pkg/f.py", "def f(x):\n    return sorted(x)\n", "type_definition")
    em = {e.evidence_id: e for e in (issue, impl)}
    con = Constraint(constraint_id="con_1", behavioral_statement="stmt", expected_behavior="x", evidence_ids=(issue.evidence_id,), confidence_category=ConfidenceCategory.EXPLICIT_DOCUMENTED,
                     executable_status=ExecutableStatus.EXECUTABLE)  # fmt: skip

    def sp(**kw: Any) -> Any:
        base = {"test_id": "t1_x", "constraint_id": "con_1", "evidence_ids": [issue.evidence_id], "test_category": "equality", "approved_module": "pkg.f", "approved_symbol": "f",
                "bounded_inputs": [[2, 1]], "expected_relation": {"kind": "equals", "expected": [1, 2]}, "oracle_kind": "DOCUMENTED_LITERAL",
                "oracle_evidence_ids": [issue.evidence_id], "oracle_derivation": "f([2, 1]) returns [1, 2]"}  # fmt: skip
        base.update(kw)
        return CounterexampleSpec.model_validate(base)

    rows = [
        ("valid_same_type_equality", sp(), "VALID"),
        (
            "legitimate_cross_type_equality_via_len_transform",
            sp(
                expected_relation={"kind": "equals", "expected": 2, "post": "len"},
                oracle_derivation="f([2, 1]) returns [1, 2]",
            ),
            "VALID",
        ),
        (
            "unsupported_operand_relation",
            sp(expected_relation={"kind": "equals", "expected": [1, 2], "post": "len"}),
            "INVALID",
        ),
        (
            "valid_expected_exception",
            sp(
                test_category="exception",
                bounded_inputs=[0],
                expected_relation={"kind": "raises", "exception": "ValueError"},
                oracle_kind="EXPECTED_EXCEPTION",
                oracle_derivation="must raise ValueError",
            ),
            "VALID",
        ),
        (
            "malformed_exception_spec",
            sp(
                test_category="exception",
                expected_relation={"kind": "raises", "exception": "ValueError", "expected": 1},
                oracle_kind="EXPECTED_EXCEPTION",
                oracle_derivation="must raise ValueError",
            ),
            "INVALID",
        ),
        (
            "violated_precondition",
            sp(
                bounded_inputs=[99],
                precondition_checks=[{"kind": "arg_int_range", "arg": 0, "lo": 0, "hi": 10}],
            ),
            "INVALID",
        ),
        (
            "fabricated_evidence_reference",
            sp(oracle_evidence_ids=["ev_deadbeefdeadbeef"]),
            "INVALID",
        ),
        (
            "valid_id_unsupported_expected_behaviour",
            sp(expected_relation={"kind": "equals", "expected": [7, 8, 9]}),
            "UNCERTAIN",
        ),
        ("circular_oracle", sp(oracle_template_id="f"), "INVALID"),
        ("implementation_derived_oracle", sp(derived_from_implementation=True), "INVALID"),
        (
            "supported_metamorphic_relation",
            sp(
                test_category="metamorphic",
                bounded_inputs=[[3, 1, 2]],
                expected_relation={"kind": "metamorphic", "transform": "reverse_arg0"},
                oracle_kind="METAMORPHIC_RELATION",
                oracle_derivation="the same regardless of input order",
            ),
            "VALID",
        ),
        (
            "self_comparison_metamorphic",
            sp(
                test_category="metamorphic",
                bounded_inputs=[[1]],
                expected_relation={"kind": "metamorphic", "transform": "reverse_arg0"},
                oracle_kind="METAMORPHIC_RELATION",
                oracle_derivation="the same regardless of input order",
            ),
            "INVALID",
        ),
        (
            "implementation_only_evidence",
            sp(
                oracle_kind="STRUCTURAL_PROPERTY",
                expected_relation={"kind": "is_sorted"},
                oracle_evidence_ids=[impl.evidence_id],
                oracle_derivation="return sorted(x)",
            ),
            "UNCERTAIN",
        ),
    ]
    sem_rows, oracle_rows = [], []
    for name, spec, expected in rows:
        c = (
            con
            if name != "implementation_only_evidence"
            else con.model_copy(update={"evidence_ids": (impl.evidence_id,)})
        )
        r = validate_semantics(spec, c, em, case_id=case, base_commit=sha)
        d = {
            "scenario": name,
            "expected": expected,
            "observed": r.validation_status,
            "match": r.validation_status == expected,
            **{k: v for k, v in r.model_dump().items() if k not in ("evidence_ids",)},
        }
        sem_rows.append(d)
        oracle_rows.append(
            {
                "scenario": name,
                "oracle_validation_status": r.oracle_validation_status,
                "oracle_independence_status": r.oracle_independence_status,
                "reason_codes": r.reason_codes,
            }
        )

    # baseline interpretation
    def mk(st: str, cat: str | None = None, msg: str = "") -> list[Any]:
        return [TestOutcome(test_id="t", status=st, observed_category=cat, message=msg)] * 2

    base = [
        (
            "baseline_valid_bug_reproducing_failure",
            interpret_baseline(sp(), mk("fail", "sequence")).kind,
            "valid_behavioral_failure",
        ),
        (
            "baseline_cross_type_failure_quarantined",
            interpret_baseline(
                sp(expected_relation={"kind": "equals", "expected": "s"}), mk("fail", "object")
            ).kind,
            "uncertain",
        ),
        (
            "baseline_unexpected_exception_quarantined",
            interpret_baseline(sp(), mk("error", None, "unexpected KeyError")).kind,
            "uncertain",
        ),
        (
            "baseline_unstable",
            interpret_baseline(
                sp(),
                [TestOutcome(test_id="t", status="pass"), TestOutcome(test_id="t", status="fail")],
            ).kind,
            "unstable",
        ),
    ]
    for n, obs, exp in base:
        sem_rows.append({"scenario": n, "expected": exp, "observed": obs, "match": obs == exp})
    return sem_rows, oracle_rows


def run_v11_reports(root: Any) -> dict[str, Any]:
    """Run the Phase 3.1 synthetic workflows in the real sandbox; returns report sections (JSON-able)."""
    from pathlib import Path

    from patchproof.verification.decision import POLICY_V10, POLICY_V11, DecisionConfig
    from patchproof.verification.synthetic import make_env

    root = Path(root)
    sem_rows, oracle_rows = semantic_oracle_table()
    v11, v10 = DecisionConfig(policy_version=POLICY_V11), DecisionConfig(policy_version=POLICY_V10)
    targets = ["numlib/tests/test_shapes.py"]

    def env(
        name: str, cfg: Any, specs: Any = widget_specs, extraction: Any = widget_constraints
    ) -> Any:
        return make_env(
            root / name,
            issue=WIDGET_ISSUE,
            extraction=extraction,
            specs=specs,
            files=WIDGET_FILES,
            cfg=cfg,
        )

    def verify(e: Any, patch: str | None = None) -> Any:
        return e.verify(
            None, suite_id="s", patch=patch or widget_patch(e.snapshot), targets=targets, vid="v"
        )

    policy_rows: list[dict[str, Any]] = []

    def pol(name: str, expected: tuple[str, str], rep: Any) -> None:
        obs = (rep.decision.state.value, rep.decision.reasons[0].value)
        policy_rows.append(
            {
                "scenario": name,
                "expected": list(expected),
                "observed": list(obs),
                "match": obs == expected,
            }
        )

    e11 = env("a", v11)
    e11.prepare("s")
    good = verify(e11)
    pol("v1.1_declarative_patch_accepted", ("ACCEPT", "ALL_CHECKS_PASSED"), good)
    mutation = {"policy": "ecv-v1.1", "operator_set": "v1.1", **{k: good.mutation.get(k) for k in (
        "attempted", "eligible", "killed", "survived", "invalid", "timeouts", "errors", "suspected_equivalent", "public_mutation_score", "combined_mutation_score",
        "additional_ecv_kills", "mutation_score_delta", "paired_population_note")}, "mutants": good.mutation["mutants"]}  # fmt: skip
    e10 = env("b", v10)
    e10.prepare("s")
    legacy = verify(e10)
    pol("v1.0_same_patch_adequacy_unavailable", ("ABSTAIN", "ADEQUACY_UNAVAILABLE"), legacy)
    mutation["legacy_v1_0_same_patch"] = {
        "eligible": legacy.mutation["eligible"],
        "mutation_score": legacy.mutation["mutation_score"],
        "unavailable_reason": legacy.mutation["unavailable_reason"],
    }
    e = env("c", v11)
    e.prepare("s")
    pol(
        "v1.1_defective_candidate_rejected",
        ("REJECT", "BUG_NOT_FIXED"),
        verify(e, widget_patch(e.snapshot, "    # no-op\n")),
    )

    def bad_oracle(messages: list[dict[str, str]]) -> str:
        b = json.loads(widget_specs(messages))
        b["tests"][0]["derived_from_implementation"] = True
        return json.dumps(b)

    e = env("d", v11, specs=bad_oracle)
    mq = e.prepare("s")
    pol(
        "v1.1_invalid_spec_excluded_required_uncovered",
        ("ABSTAIN", "REQUIRED_CONSTRAINT_UNVERIFIED"),
        verify(e),
    )
    quarantine = {
        "counts": mq["policy"]["quarantine_counts"],
        "records": mq["policy"]["quarantine"],
        "uncovered_required_at_freeze": mq["policy"]["uncovered_required_at_freeze"],
    }
    e = env("e", v10)
    e.prepare("s")
    from dataclasses import replace

    e.ctl.cfg = replace(e.ctl.cfg, policy_version=POLICY_V11)
    pol(
        "v1.0_suite_retains_v1.0_semantics_under_v1.1_controller",
        ("ABSTAIN", "ADEQUACY_UNAVAILABLE"),
        verify(e),
    )
    return {"semantic": sem_rows, "oracle": oracle_rows, "mutation": mutation, "policy": policy_rows, "quarantine": quarantine,
            "label": "SYNTHETIC (scripted mock verifier; real sandbox/freeze/mutation/decision). No historical data, no live provider, no official grading."}  # fmt: skip
