"""Phase 3.1 unit tests: semantic validity, oracle validation, v1.1 decision policy, declarative mutation (synthetic data)."""

import json

import pytest

from patchproof.evidence.constraints import ConfidenceCategory, Constraint, ExecutableStatus
from patchproof.evidence.extraction import VerifierEvidence
from patchproof.evidence.models import EvidenceItem, EvidenceSource, SourceType
from patchproof.mutation.generator import plan_mutants
from patchproof.mutation.models import MutantRecord, MutantStatus
from patchproof.mutation.operators import (
    OPERATOR_VERSIONS,
    apply_site,
    changed_statement_regions,
    find_sites,
)
from patchproof.mutation.runner import summarize
from patchproof.verification.context import ContextViolation, build_verifier_context
from patchproof.verification.counterexamples import CounterexampleSpec
from patchproof.verification.decision import (
    POLICY_V11,
    DecisionConfig,
    DecisionInputs,
    MutationSummaryView,
    PublicResult,
    decide,
)
from patchproof.verification.freeze import SuiteIntegrityError, freeze_suite, verify_integrity
from patchproof.verification.models import (
    DecisionState,
    Reason,
    SuiteExecution,
    SuiteTest,
    TestOutcome,
)
from patchproof.verification.semantic_validation import interpret_baseline, validate_semantics

SHA = "a" * 40
CASE = "o__r-1"
ISSUE_TEXT = "The function f must return the sorted distinct values. For example f([2, 1]) returns [1, 2]. Instances of W must have no __dict__. Calling g with 0 must raise ValueError. The result is the same regardless of input order."
TEST_TEXT = "def test_f():\n    assert f([2, 1]) == [1, 2]\n"


def evid(path, text, trust, group, stype=SourceType.SOURCE_CODE):
    src = EvidenceSource.create(SHA, path, 1, max(1, len(text.splitlines())), stype)
    item = EvidenceItem.from_text(src, text, provenance_group=group).model_copy(
        update={"trust_category": trust, "case_id": CASE, "repository": "o/r"}
    )
    return VerifierEvidence(item, text)


ISSUE = evid("ISSUE", ISSUE_TEXT, "public_issue", "grp_issue", SourceType.ISSUE_TEXT)
TEST = evid("pkg/tests/test_f.py", TEST_TEXT, "public_test", "g_test", SourceType.TEST)
IMPL = evid("pkg/f.py", "def f(x):\n    return sorted(x)\n", "type_definition", "g_impl")
EVMAP = {e.evidence_id: e for e in (ISSUE, TEST, IMPL)}


def constraint(ids=None, cat=ConfidenceCategory.EXPLICIT_DOCUMENTED, **kw):
    return Constraint(constraint_id="con_1", behavioral_statement="stmt", expected_behavior="x", evidence_ids=tuple(ids or (ISSUE.evidence_id, TEST.evidence_id)),
                      confidence_category=cat, executable_status=ExecutableStatus.EXECUTABLE, **kw)  # fmt: skip


def spec(**kw):
    base = {"test_id": "t1_x", "constraint_id": "con_1", "evidence_ids": [ISSUE.evidence_id], "test_category": "equality", "approved_module": "pkg.f",
            "approved_symbol": "f", "bounded_inputs": [[2, 1]], "expected_relation": {"kind": "equals", "expected": [1, 2]},
            "oracle_kind": "DOCUMENTED_LITERAL", "oracle_evidence_ids": [ISSUE.evidence_id], "oracle_derivation": "f([2, 1]) returns [1, 2]"}  # fmt: skip
    base.update(kw)
    return CounterexampleSpec.model_validate(base)


def sem(s, c=None):
    return validate_semantics(s, c or constraint(), EVMAP, case_id=CASE, base_commit=SHA)


def codes(r):
    return set(r.reason_codes)


# ---------------------------------------------------------------- semantic validity
def test_valid_same_type_equality_is_valid():
    r = sem(
        spec(
            expected_relation={"kind": "equals", "expected": [1, 2], "post": "sorted_list"},
            oracle_derivation="f([2, 1]) returns [1, 2]",
        )
    )
    assert (
        r.validation_status == "VALID"
        and r.oracle_validation_status == "VALID"
        and r.expected_operand_category == "sequence"
    )
    assert r.validator_version.startswith("semantic-1.1")


def test_legitimate_cross_type_equality_is_not_categorically_rejected():
    # int vs float, bool vs int: comparable categories; and a post-transform legitimately changes the compared type
    assert (
        sem(
            spec(
                expected_relation={"kind": "equals", "expected": 2, "post": "len"},
                oracle_derivation="sorted distinct values",
            )
        ).validation_status
        != "INVALID"
    )
    assert (
        sem(
            spec(
                expected_relation={"kind": "equals", "expected": 1},
                oracle_derivation="sorted distinct values",
            )
        ).validation_status
        != "INVALID"
    )
    ok = interpret_baseline(
        spec(expected_relation={"kind": "equals", "expected": 3}),
        [TestOutcome(test_id="t", status="fail", observed_category="number")] * 2,
    )
    assert (
        ok.usable and ok.kind == "valid_behavioral_failure"
    )  # expected int vs observed float/int: comparable
    ok2 = interpret_baseline(
        spec(expected_relation={"kind": "equals", "expected": 1}),
        [TestOutcome(test_id="t", status="fail", observed_category="bool")] * 2,
    )
    assert ok2.usable


def test_unsupported_cross_type_assertions_are_rejected_or_quarantined():
    bad = sem(
        spec(expected_relation={"kind": "equals", "expected": [1, 2], "post": "len"})
    )  # len(...) can never equal a list
    assert bad.validation_status == "INVALID" and "RELATION_OPERAND_MISMATCH" in codes(bad)
    assert (
        sem(
            spec(expected_relation={"kind": "contains", "expected": 1, "post": "len"})
        ).validation_status
        == "INVALID"
    )
    # an object result compared with a builtin string: baseline failure is NOT evidence of a defect -> UNCERTAIN/quarantine
    unc = interpret_baseline(
        spec(expected_relation={"kind": "equals", "expected": "s"}),
        [TestOutcome(test_id="t", status="fail", observed_category="object")] * 2,
    )
    assert (
        not unc.usable
        and unc.kind == "uncertain"
        and unc.reasons == ["CROSS_TYPE_COMPARISON_UNSUPPORTED"]
    )


def test_valid_expected_exception_and_malformed_exception_spec():
    ok = sem(spec(test_category="exception", bounded_inputs=[0], expected_relation={"kind": "raises", "exception": "ValueError"},
                  oracle_kind="EXPECTED_EXCEPTION", oracle_derivation="must raise ValueError"))  # fmt: skip
    assert ok.validation_status == "VALID"
    bad = sem(
        spec(
            test_category="exception",
            expected_relation={"kind": "raises", "exception": "ValueError", "expected": 5},
            oracle_kind="EXPECTED_EXCEPTION",
            oracle_derivation="must raise ValueError",
        )
    )
    assert bad.validation_status == "INVALID" and "MALFORMED_EXCEPTION_SPEC" in codes(bad)
    unsupported = sem(
        spec(
            test_category="exception",
            expected_relation={"kind": "raises", "exception": "ValueError"},
            oracle_kind="EXPECTED_EXCEPTION",
            oracle_derivation="sorted distinct values",
        )
    )
    assert unsupported.validation_status == "UNCERTAIN" and "EXCEPTION_NOT_IN_DERIVATION" in codes(
        unsupported
    )


def test_violated_precondition_is_invalid_and_distinct_from_a_defect():
    chk = [{"kind": "arg_int_range", "arg": 0, "lo": 0, "hi": 10}]
    assert sem(spec(bounded_inputs=[5], precondition_checks=chk)).precondition_status == "CHECKED"
    r = sem(spec(bounded_inputs=[99], precondition_checks=chk))
    assert (
        r.validation_status == "INVALID"
        and r.precondition_status == "VIOLATED"
        and "PRECONDITION_VIOLATED:arg_int_range" in codes(r)
    )
    assert (
        sem(
            spec(bounded_inputs=[[]], precondition_checks=[{"kind": "arg_nonempty", "arg": 0}])
        ).precondition_status
        == "VIOLATED"
    )
    assert (
        sem(
            spec(bounded_inputs=[[2, 1]], precondition_checks=[{"kind": "arg_sorted", "arg": 0}])
        ).precondition_status
        == "VIOLATED"
    )
    assert (
        sem(
            spec(bounded_inputs=[1], precondition_checks=[{"kind": "arg_int_range", "arg": 3}])
        ).precondition_status
        == "VIOLATED"
    )
    unchecked = sem(spec(), constraint(preconditions=("input is a list",)))
    # 1.1.1 correction: a declared precondition we cannot verify with trusted structured checks must NOT yield VALID
    assert (
        unchecked.precondition_status == "UNCHECKED_TEXT"
        and unchecked.validation_status == "UNCERTAIN"
    )
    assert "PRECONDITIONS_UNCHECKED_REQUIRED" in codes(unchecked)
    checked = sem(
        spec(precondition_checks=[{"kind": "arg_nonempty", "arg": 0}]),
        constraint(preconditions=("input is a list",)),
    )
    assert checked.precondition_status == "CHECKED" and checked.validation_status == "VALID"


# ---------------------------------------------------------------- oracle validation
def test_fabricated_foreign_or_uncited_evidence_references_are_invalid():
    assert "ORACLE_EVIDENCE_FABRICATED_OR_FOREIGN" in codes(
        sem(spec(oracle_evidence_ids=["ev_deadbeefdeadbeef"]))
    )
    f0 = evid("other.py", "must return the sorted distinct values", "public_issue", "g_f")
    foreign = VerifierEvidence(f0.item.model_copy(update={"case_id": "OTHER__case-9"}), f0.text)
    em = {**EVMAP, foreign.evidence_id: foreign}
    r = validate_semantics(
        spec(oracle_evidence_ids=[foreign.evidence_id]),
        constraint(ids=(ISSUE.evidence_id, foreign.evidence_id)),
        em,
        case_id=CASE,
        base_commit=SHA,
    )
    assert r.validation_status == "INVALID" and "ORACLE_EVIDENCE_FABRICATED_OR_FOREIGN" in codes(r)
    notcited = sem(
        spec(oracle_evidence_ids=[IMPL.evidence_id])
    )  # exists, but not cited by the constraint
    assert "ORACLE_EVIDENCE_FABRICATED_OR_FOREIGN" in codes(notcited)
    assert "ORACLE_EVIDENCE_MISSING" in codes(sem(spec(oracle_evidence_ids=[])))


def test_valid_evidence_id_is_not_proof_of_support():
    nothing = sem(spec(oracle_derivation="this text is not in the evidence at all"))
    assert nothing.validation_status == "INVALID" and "DERIVATION_NOT_IN_EVIDENCE" in codes(
        nothing
    )  # id exists; support does not
    wrong = sem(
        spec(expected_relation={"kind": "equals", "expected": [7, 8, 9]})
    )  # snippet real, expected literal not in it
    assert wrong.validation_status == "UNCERTAIN" and "EXPECTED_LITERAL_NOT_IN_DERIVATION" in codes(
        wrong
    )
    assert "DERIVATION_MISSING" in codes(sem(spec(oracle_derivation="")))
    impl_only = sem(spec(oracle_kind="STRUCTURAL_PROPERTY", expected_relation={"kind": "is_sorted"}, oracle_evidence_ids=[IMPL.evidence_id], oracle_derivation="return sorted(x)"),
                    constraint(ids=(IMPL.evidence_id,)))  # fmt: skip
    assert impl_only.validation_status == "UNCERTAIN" and "IMPLEMENTATION_ONLY_EVIDENCE" in codes(
        impl_only
    )  # implementation text is not an oracle


def test_circular_and_implementation_derived_oracles_are_rejected():
    for kw in ({"oracle_kind": "TRUSTED_MATHEMATICAL_ORACLE", "oracle_template_id": "f", "expected_relation": {"kind": "bounded_oracle", "vary_arg": 0, "lo": 0, "hi": 3, "oracle": "square"}},
               {"oracle_template_id": "my_f_helper"}):  # fmt: skip
        r = sem(spec(**kw))
        assert (
            r.validation_status == "INVALID"
            and "CIRCULAR_ORACLE" in codes(r)
            and r.oracle_independence_status == "CIRCULAR"
        )
    r = sem(spec(derived_from_implementation=True))
    assert (
        r.validation_status == "INVALID"
        and r.oracle_independence_status == "IMPLEMENTATION_DERIVED"
    )
    assert "ORACLE_NOT_DECLARED" in codes(
        sem(spec(oracle_kind=None))
    )  # undeclared => UNCERTAIN, never silently valid
    assert sem(spec(oracle_kind=None)).validation_status == "UNCERTAIN"


def test_metamorphic_relations_must_be_supported_and_not_self_comparisons():
    meta = dict(test_category="metamorphic", oracle_kind="METAMORPHIC_RELATION", expected_relation={"kind": "metamorphic", "transform": "reverse_arg0"},
                oracle_derivation="the same regardless of input order")  # fmt: skip
    assert sem(spec(bounded_inputs=[[3, 1, 2]], **meta)).validation_status == "VALID"
    selfcmp = sem(
        spec(bounded_inputs=[[1]], **meta)
    )  # reversing a one-element list changes nothing: compares an output with itself
    assert selfcmp.validation_status == "INVALID" and "SELF_COMPARISON" in codes(selfcmp)
    unsupported = sem(
        spec(bounded_inputs=[[3, 1, 2]], **{**meta, "oracle_derivation": "sorted distinct values"})
    )
    assert unsupported.validation_status == "UNCERTAIN" and "INVARIANCE_NOT_STATED" in codes(
        unsupported
    )
    mismatch = sem(
        spec(
            bounded_inputs=[[3, 1]],
            **{**meta, "expected_relation": {"kind": "equals", "expected": 1}},
        )
    )
    assert "ORACLE_KIND_RELATION_MISMATCH" in codes(mismatch)


def test_trusted_math_oracle_and_structural_support():
    ok = sem(spec(test_category="oracle", bounded_inputs=[0], expected_relation={"kind": "bounded_oracle", "vary_arg": 0, "lo": 0, "hi": 5, "oracle": "square"},
                  oracle_kind="TRUSTED_MATHEMATICAL_ORACLE", oracle_template_id="square", oracle_derivation="sorted distinct values"))  # fmt: skip
    assert ok.validation_status == "VALID" and ok.oracle_independence_status == "INDEPENDENT"
    mism = sem(
        spec(
            bounded_inputs=[0],
            expected_relation={
                "kind": "bounded_oracle",
                "vary_arg": 0,
                "lo": 0,
                "hi": 5,
                "oracle": "square",
            },
            oracle_kind="TRUSTED_MATHEMATICAL_ORACLE",
            oracle_template_id="double",
        )
    )
    assert "MATH_TEMPLATE_MISMATCH" in codes(mism)
    attr = sem(
        spec(
            test_category="structural",
            expected_relation={"kind": "no_attribute", "name": "__dict__"},
            oracle_kind="STRUCTURAL_PROPERTY",
            oracle_derivation="must have no __dict__",
        )
    )
    assert attr.validation_status == "VALID"
    miss = sem(
        spec(
            test_category="structural",
            expected_relation={"kind": "no_attribute", "name": "__slots__"},
            oracle_kind="STRUCTURAL_PROPERTY",
            oracle_derivation="must have no __dict__",
        )
    )
    assert miss.validation_status == "UNCERTAIN" and "ATTRIBUTE_NOT_IN_DERIVATION" in codes(miss)


def test_private_sentinels_cannot_enter_oracle_or_verifier_inputs():
    sentinel = "SENTINEL_PRIVATE_31ab"
    r = sem(spec(oracle_derivation=sentinel))
    assert r.validation_status == "INVALID" and "DERIVATION_NOT_IN_EVIDENCE" in codes(
        r
    )  # text that is not in public evidence is refused
    with pytest.raises(ContextViolation):
        build_verifier_context(
            case_id=CASE,
            repository="o/r",
            base_commit=SHA,
            snapshot_sha256="s",
            problem_statement="p",
            evidence=[ISSUE],
            template_version="t",
            FAIL_TO_PASS=[sentinel],
        )
    with pytest.raises(ContextViolation):
        build_verifier_context(
            case_id=CASE,
            repository="o/r",
            base_commit=SHA,
            snapshot_sha256="s",
            problem_statement="p",
            evidence=[ISSUE],
            template_version="t",
            reference_patch=sentinel,
        )


# ---------------------------------------------------------------- baseline interpretation
def test_baseline_interpretation_categories():
    s = spec()

    def mk(st, msg="", cat=None):
        return [TestOutcome(test_id="t", status=st, message=msg, observed_category=cat)] * 2

    assert interpret_baseline(s, mk("pass")).kind == "valid_assertion_pass"
    assert (
        interpret_baseline(
            spec(expected_relation={"kind": "raises", "exception": "ValueError"}), mk("pass")
        ).kind
        == "expected_exception"
    )
    assert (
        interpret_baseline(s, mk("fail", cat="sequence")).kind == "valid_behavioral_failure"
    )  # a real bug-reproducing failure
    assert (
        interpret_baseline(
            s, [TestOutcome(test_id="t", status="pass"), TestOutcome(test_id="t", status="fail")]
        ).kind
        == "unstable"
    )
    assert (
        interpret_baseline(s, mk("error", "unexpected KeyError: x")).kind == "uncertain"
    )  # unexpected exception is quarantined, not a defect
    assert interpret_baseline(s, mk("error", "import_error: nope")).kind == "invalid"
    assert (
        interpret_baseline(s, mk("timeout")).kind == "timeout"
        and interpret_baseline(s, mk("missing")).kind == "infrastructure"
    )
    for k in ("unstable", "uncertain", "invalid", "timeout", "infrastructure"):
        assert not interpret_baseline(s, mk("timeout")).usable


# ---------------------------------------------------------------- v1.1 decision policy
def st(tid, kind="regression_preservation", cls="definitive", material=True, cid="con_1"):
    return SuiteTest(spec=spec(test_id=tid, constraint_id=cid), kind=kind, strength="definitive" if cls == "definitive" else "advisory", baseline_status="pass",
                     evidence_class=cls, material=material, oracle_status="VALID")  # fmt: skip


def run(**s):
    return SuiteExecution(outcomes=[TestOutcome(test_id=k, status=v) for k, v in s.items()])


def inputs(**kw):
    base = dict(integrity_ok=True, security_violation=None, failure=None, public=PublicResult(True, [], "passed", "passed", 5),
                suite_tests=[st("t_bug", "bug_reproducing"), st("t_reg")], suite_run=run(t_bug="pass", t_reg="pass"), constraints=[constraint()],
                mutation=MutationSummaryView(3, 3, 3, 0, 1.0), policy={"required_constraints": ["con_1"], "constraint_materiality": {"con_1": True}})  # fmt: skip
    base.update(kw)
    return DecisionInputs(**base)


V11 = DecisionConfig(policy_version=POLICY_V11)


def test_v11_accept_and_core_rejections():
    assert decide(inputs(), V11).state == DecisionState.ACCEPT
    assert decide(inputs(security_violation="x"), V11).reasons == [Reason.SECURITY_POLICY_VIOLATION]
    assert decide(
        inputs(public=PublicResult(True, ["t::a"], "failed", "passed", 3)), V11
    ).reasons == [Reason.PUBLIC_REGRESSION]
    assert decide(inputs(suite_run=run(t_bug="fail", t_reg="pass")), V11).reasons == [
        Reason.BUG_NOT_FIXED
    ]
    assert decide(inputs(suite_run=run(t_bug="pass", t_reg="fail")), V11).reasons == [
        Reason.INVARIANT_VIOLATED
    ]


def test_required_constraint_left_uncovered_after_quarantine_prevents_acceptance():
    pol = {
        "required_constraints": ["con_1", "con_2"],
        "constraint_materiality": {},
        "quarantine_counts": {"quarantined": 1},
    }
    d = decide(inputs(policy=pol), V11)
    assert d.state == DecisionState.ABSTAIN and d.reasons == [Reason.REQUIRED_CONSTRAINT_UNVERIFIED]
    assert (
        d.details["uncovered_required_constraints"] == ["con_2"]
        and d.details["required_constraints"] == 2
    )  # denominator includes the uncovered one
    assert decide(inputs(policy={"required_constraints": []}), V11).reasons == [
        Reason.REQUIRED_CONSTRAINT_UNVERIFIED
    ]  # nothing verifiable => no ACCEPT


def test_material_advisory_and_corroborative_failures_abstain_but_preclassified_nonmaterial_only_warns():
    adv_m = [st("t_bug", "bug_reproducing"), st("t_adv", cls="advisory", material=True)]
    d = decide(inputs(suite_tests=adv_m, suite_run=run(t_bug="pass", t_adv="fail")), V11)
    assert d.state == DecisionState.ABSTAIN and d.reasons == [
        Reason.MATERIAL_ADVISORY_FAILURE
    ]  # never REJECT
    cor = [st("t_bug", "bug_reproducing"), st("t_c", cls="corroborative", material=True)]
    assert decide(
        inputs(suite_tests=cor, suite_run=run(t_bug="pass", t_c="fail")), V11
    ).reasons == [Reason.MATERIAL_CORROBORATIVE_FAILURE]
    non = [st("t_bug", "bug_reproducing"), st("t_adv", cls="advisory", material=False)]
    d2 = decide(inputs(suite_tests=non, suite_run=run(t_bug="pass", t_adv="fail")), V11)
    assert d2.state == DecisionState.ACCEPT and d2.details["warnings_nonmaterial_failures"] == [
        "t_adv"
    ]  # reported, never hidden
    assert (
        decide(inputs(suite_tests=adv_m, suite_run=run(t_bug="pass", t_adv="pass")), V11).state
        == DecisionState.ACCEPT
    )


def test_v10_policy_semantics_are_unchanged_by_the_v11_introduction():
    adv = [SuiteTest(spec=spec(test_id="t_bug"), kind="bug_reproducing", strength="definitive", baseline_status="fail"),
           SuiteTest(spec=spec(test_id="t_adv"), kind="regression_preservation", strength="advisory", baseline_status="pass")]  # fmt: skip
    i = inputs(suite_tests=adv, suite_run=run(t_bug="pass", t_adv="fail"))
    assert decide(i, DecisionConfig()).reasons == [
        Reason.ADVISORY_INVARIANT_FAILED
    ]  # legacy name and rule
    assert (
        decide(i, V11).state == DecisionState.ABSTAIN
    )  # v1.1 abstains too, under its own reason for MATERIAL advisory failures


def test_exact_two_thirds_threshold_vs_legacy_decimal():
    m = MutationSummaryView(3, 3, 2, 1, round(2 / 3, 4))
    assert (
        decide(inputs(mutation=m), V11).state == DecisionState.ACCEPT
    )  # 2/3 satisfies an exact 2/3 ratio
    assert decide(inputs(mutation=m), DecisionConfig()).reasons == [
        Reason.INSUFFICIENT_ADEQUACY
    ]  # legacy 0.67 > 0.6667: the inconsistency being fixed
    low = MutationSummaryView(3, 3, 1, 2, 0.3333)
    assert decide(inputs(mutation=low), V11).reasons == [Reason.INSUFFICIENT_ADEQUACY]
    assert decide(inputs(mutation=MutationSummaryView(1, 1, 1, 0, 1.0)), V11).reasons == [
        Reason.ADEQUACY_UNAVAILABLE
    ]  # < min eligible


def test_material_conflict_abstains_nonmaterial_does_not():
    from patchproof.evidence.constraints import ConflictStatus

    c2 = Constraint(constraint_id="con_x", behavioral_statement="xxx", expected_behavior="y", evidence_ids=("e",), confidence_category=ConfidenceCategory.CONFLICTING_UNSUPPORTED,
                    conflict_status=ConflictStatus.CONFLICTING)  # fmt: skip
    pol = {
        "required_constraints": ["con_1"],
        "constraint_materiality": {"con_1": True, "con_x": True},
    }
    assert decide(inputs(constraints=[constraint(), c2], policy=pol), V11).reasons == [
        Reason.EVIDENCE_CONFLICT
    ]
    pol["constraint_materiality"]["con_x"] = False
    assert (
        decide(inputs(constraints=[constraint(), c2], policy=pol), V11).state
        == DecisionState.ACCEPT
    )


# ---------------------------------------------------------------- v1.1 manifest: frozen classifications cannot be modified
def test_v11_policy_block_is_frozen_and_tampering_is_detected(tmp_path):
    t = st("t_bug", "bug_reproducing")
    policy = {
        "decision_policy_version": POLICY_V11,
        "evidence_classes": {"t_bug": {"class": "advisory", "material": False}},
        "required_constraints": ["con_1"],
    }
    m = freeze_suite(suite_dir=tmp_path / "s", suite_id="s", case_id=CASE, repository="o/r", base_commit=SHA, snapshot_sha256="x", pool=[ISSUE, TEST], constraints=[constraint()],
                     tests=[t], models={}, prompt_versions={}, config={"decision": {"policy_version": POLICY_V11}}, diagnostics={}, policy=policy)  # fmt: skip
    assert (
        m["policy"]["decision_policy_version"] == POLICY_V11
        and verify_integrity(tmp_path / "s")["suite_digest"] == m["suite_digest"]
    )
    d = tmp_path / "s"
    d.chmod(0o755)
    f = d / "freeze_manifest.json"
    f.chmod(0o644)
    mm = json.loads(f.read_text())
    mm["policy"]["evidence_classes"]["t_bug"] = {
        "class": "definitive",
        "material": True,
    }  # reclassify AFTER seeing a candidate
    f.write_text(json.dumps(mm))
    with pytest.raises(SuiteIntegrityError):
        verify_integrity(d)


# ---------------------------------------------------------------- declarative mutation operators
DECL = 'class C:\n    __slots__ = ("a", "b")\n    NAME = "x"\n    N = 3\n\n\nCONFIG = {"k": 1}\nITEMS = [1, 2, 3]\nvalue = compute()\n'


def sites_by_op(src=DECL):
    out = {}
    for s in find_sites(src, operator_set="v1.1"):
        out.setdefault(s.operator, []).append(s)
    return out


def test_declarative_operators_produce_exact_valid_python():
    ops = sites_by_op()
    assert {
        "class_attr_omission",
        "assignment_omission",
        "collection_element_omission",
        "empty_collection",
        "string_literal",
        "numeric_constant",
    } <= set(ops)
    omit = next(s for s in ops["class_attr_omission"] if "__slots__" in s.description)
    assert apply_site(DECL, omit).splitlines()[1] == "    pass"
    el = [
        apply_site(DECL, s).splitlines()[1]
        for s in ops["collection_element_omission"]
        if s.lineno == 2
    ]
    assert "    __slots__ = ('b',)" in el and "    __slots__ = ('a',)" in el
    assert any(
        apply_site(DECL, s).splitlines()[1] == "    __slots__ = ()" for s in ops["empty_collection"]
    )
    assert any('NAME = ""' in apply_site(DECL, s) for s in ops["string_literal"])
    assert all(
        compile(apply_site(DECL, s), "<m>", "exec") for v in ops.values() for s in v
    )  # every splice is valid Python
    assert not any(
        "compute" in s.description for v in ops.values() for s in v
    )  # side-effecting calls are left alone


def test_declarative_operators_only_in_v11_and_legacy_set_unchanged():
    legacy = {s.operator for s in find_sites(DECL)}
    assert not legacy & {
        "class_attr_omission",
        "assignment_omission",
        "collection_element_omission",
        "empty_collection",
        "string_literal",
    }
    assert (
        set(OPERATOR_VERSIONS["v1.0"]) < set(OPERATOR_VERSIONS["v1.1"])
        and OPERATOR_VERSIONS["v1.1"]["class_attr_omission"] == "1.1"
    )


def test_declarative_patch_has_no_function_region_but_a_statement_region(tmp_path):
    (tmp_path / "m.py").write_text(DECL)
    patch = 'diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -1,2 +1,3 @@\n class C:\n+    __slots__ = ("a", "b")\n     NAME = \'x\'\n'
    assert changed_statement_regions(DECL, {2}) == [(2, 2)]
    assert (
        plan_mutants(tmp_path, patch, max_attempts=6) == []
    )  # legacy operator set: nothing to mutate (ADEQUACY_UNAVAILABLE)
    plans = plan_mutants(tmp_path, patch, max_attempts=6, operator_set="v1.1")
    assert (
        plans
        and all(p.site.lineno == 2 for p in plans)
        and len({p.mutant_id for p in plans}) == len(plans)
    )  # deduplicated, deterministic ids
    assert [p.mutant_id for p in plans] == [
        p.mutant_id for p in plan_mutants(tmp_path, patch, max_attempts=6, operator_set="v1.1")
    ]


def rec(status, by=None):
    return MutantRecord(
        mutant_id=f"m{status}{by}",
        candidate_digest="c",
        mutation_operator="op",
        relative_path="p",
        source_location="1:0",
        mutation_digest="d",
        execution_status=status,
        killed_by=by,
    )


def test_paired_mutation_scores_share_one_population_and_invalid_mutants_are_excluded():
    s = summarize(
        [
            rec(MutantStatus.KILLED, "both"),
            rec(MutantStatus.KILLED, "ecv"),
            rec(MutantStatus.SURVIVED),
            rec(MutantStatus.INVALID),
            rec(MutantStatus.TIMEOUT),
            rec(MutantStatus.ERROR),
        ]
    )
    assert (
        s.eligible == 3
        and s.public_mutation_score == round(1 / 3, 4)
        and s.combined_mutation_score == round(2 / 3, 4)
    )
    assert (
        s.additional_ecv_kills == 1
        and s.mutation_score_delta == round(1 / 3, 4)
        and "identical eligible mutant set" in s.paired_population_note
    )
    none = summarize([rec(MutantStatus.INVALID)])
    assert (
        none.public_mutation_score is None
        and none.combined_mutation_score is None
        and none.additional_ecv_kills is None
        and none.mutation_score_delta is None
    )  # N/A, not 0


# ---------------------------------------------------------------- protocol freeze
def test_protocol_freeze_verify_and_tamper_detection(tmp_path):
    from patchproof.config import PROJECT_ROOT
    from patchproof.verification import protocol

    mf, digest = protocol.freeze(PROJECT_ROOT, tmp_path)
    m = json.loads(mf.read_text())
    assert (
        m["protocol_version"] == "ecv-protocol-1.1"
        and m["decision_policy_version"] == POLICY_V11
        and m["developed_after_observing_public_phase3_pilot"] is True
    )
    assert (
        m["mutation_adequacy_threshold"]["ratio"] == [2, 3]
        and m["minimum_eligible_mutants"] == 2
        and m["maximum_mutants"]["historical"] == 3
    )
    assert (
        "DOCUMENTED_LITERAL" in m["supported_oracle_kinds"]
        and m["source_checkpoint"]["dirty"] in (True, False)
        and "git_head" in m["source_checkpoint"]
    )
    assert (
        "protocol_manifest" not in json.dumps(m) and digest not in mf.read_text()
    )  # detached digest: the manifest does not contain its own hash
    assert "sk-" not in mf.read_text() and "evaluator_private" not in mf.read_text()
    r = protocol.verify(PROJECT_ROOT, tmp_path)
    assert r["ok"], r["problems"]
    with pytest.raises(FileExistsError):
        protocol.freeze(PROJECT_ROOT, tmp_path)  # never overwritten
    mf.chmod(0o644)
    mf.write_text(mf.read_text().replace("ecv-v1.1", "ecv-v9.9", 1))
    bad = protocol.verify(PROJECT_ROOT, tmp_path)
    assert not bad["ok"] and any("detached sha256" in p for p in bad["problems"])


def test_threshold_is_stored_as_an_exact_ratio_not_a_rounded_decimal():
    cfg = DecisionConfig(policy_version=POLICY_V11)
    assert cfg.min_mutation_ratio == (2, 3)
    num, den = cfg.min_mutation_ratio
    assert 2 * den >= num * 3 and not (
        1 * den >= num * 3
    )  # 2/3 passes, 1/3 fails, evaluated with integers only


def test_historical_manifest_integrity_is_reported_separately_from_current_source(tmp_path):
    from patchproof.verification import protocol

    root = tmp_path / "root"
    (root / "src/patchproof").mkdir(parents=True)
    (root / "src/patchproof/cli.py").write_text("x = 1\n")
    out = root / "results/p1"
    protocol.freeze(root, out, version="ecv-protocol-test-1")
    ok = protocol.verify(root, out)
    assert (
        ok["status"] == "ACTIVE_OK"
        and ok["manifest_integrity"] == "INTACT"
        and ok["current_source_integrity"] == "MATCHES"
    )
    (root / "src/patchproof/cli.py").write_text("x = 2\n")  # source moves on
    strict = protocol.verify(root, out)
    assert (
        not strict["ok"]
        and strict["status"] == "FAILED"
        and strict["manifest_integrity"] == "INTACT"
        and strict["current_source_integrity"].startswith("DIFFERS")
    )
    hist = protocol.verify(root, out, manifest_only=True)
    assert (
        hist["ok"]
        and hist["status"].startswith("HISTORICAL_MANIFEST_INTACT_BUT_SOURCE_DIFFERS")
        and hist["drifted_files"] == ["src/patchproof/cli.py"]
    )  # never reported as matching
    # a child protocol records the parent digest and fails if the parent file is altered
    child = root / "results/p2"
    protocol.freeze(root, child, version="ecv-protocol-test-2", parent_dir=out)
    assert protocol.verify(root, child)["status"] == "ACTIVE_OK"
    (out / "protocol_manifest.sha256").chmod(0o644)
    (out / "protocol_manifest.sha256").write_text("0" * 64 + "  protocol_manifest.json\n")
    assert any("parent protocol digest" in p for p in protocol.verify(root, child)["problems"])


def test_active_protocol_pointer_resolution_fails_closed(tmp_path):
    from patchproof.verification import protocol

    root = tmp_path / "root"
    (root / "src/patchproof").mkdir(parents=True)
    (root / "src/patchproof/cli.py").write_text("x = 1\n")
    (root / "results").mkdir()
    with pytest.raises(FileNotFoundError):
        protocol.resolve_active(root)
    out = root / "results/p1"
    protocol.freeze(root, out, version="ecv-protocol-test-1")
    protocol.activate(root, out)
    assert protocol.resolve_active(root) == out
    (out / "protocol_manifest.sha256").chmod(0o644)
    (out / "protocol_manifest.sha256").write_text("1" * 64 + "  protocol_manifest.json\n")
    with pytest.raises(ValueError):
        protocol.resolve_active(root)
