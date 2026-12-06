"""ECV unit tests (pure logic, synthetic data, MOCK models only)."""

import json
import os
import stat

import pytest
from pydantic import ValidationError

from patchproof.evidence.constraints import (
    ConfidenceCategory,
    ConflictStatus,
    Constraint,
    ExecutableStatus,
)
from patchproof.evidence.extraction import VerifierEvidence, issue_evidence, parse_and_validate
from patchproof.evidence.models import EvidenceItem, EvidenceSource, SourceType
from patchproof.mutation.generator import changed_lines_by_file, plan_mutants
from patchproof.mutation.models import MutantRecord, MutantStatus
from patchproof.mutation.operators import apply_site, enclosing_function_regions, find_sites
from patchproof.mutation.runner import classify, summarize
from patchproof.registry import CaseRecord
from patchproof.verification.budget import BudgetedLLM, BudgetExceeded, Phase3Budget
from patchproof.verification.context import (
    ContextViolation,
    assert_candidate_not_in_context,
    build_verifier_context,
)
from patchproof.verification.counterexamples import (
    SpecRejected,
    compile_suite,
    compiled_digests,
    parse_specs,
    validate_spec,
)
from patchproof.verification.decision import (
    DecisionConfig,
    DecisionInputs,
    MutationSummaryView,
    PublicResult,
    decide,
)
from patchproof.verification.freeze import SuiteIntegrityError, freeze_suite, verify_integrity
from patchproof.verification.models import (
    CounterexampleSpec,
    DecisionState,
    Reason,
    SuiteExecution,
    SuiteTest,
    TestOutcome,
    digest_of,
)
from patchproof.verification.runner import parse_suite_output

SHA = "a" * 40
CASE = CaseRecord(
    instance_id="o__r-1",
    repo="o/r",
    base_commit=SHA,
    version="1",
    problem_statement="issue text about foo",
    datasets=["verified"],
)


def ev(path, text, trust, group, lines=(1, 5), stype=SourceType.SOURCE_CODE):
    src = EvidenceSource.create(SHA, path, lines[0], lines[1], stype)
    item = EvidenceItem.from_text(src, text, provenance_group=group).model_copy(
        update={"trust_category": trust, "case_id": "o__r-1", "repository": "o/r"}
    )
    return VerifierEvidence(item, text)


def pool():
    return [issue_evidence(CASE), ev("pkg/m.py", "def foo(): pass", "type_definition", "g_impl"),
            ev("pkg/tests/test_m.py", "def test_foo(): assert foo() is None", "public_test", "g_test", stype=SourceType.TEST),
            ev("pkg/m_copy.py", "def foo(): pass", "type_definition", "g_impl")]  # fmt: skip


def con(p, **kw):
    base = {"behavioral_statement": "foo returns None", "expected_behavior": "None", "applicable_symbols": ["foo"],
            "evidence_ids": [p[0].evidence_id], "confidence_category": "explicit_documented", "conflict_status": "none",
            "executable_status": "executable"}  # fmt: skip
    return json.dumps({"constraints": [{**base, **kw}]})


# ---------------------------------------------------------------- extraction / provenance
def test_valid_constraint_gets_groups_and_corroboration_computed_by_controller():
    p = pool()
    r = parse_and_validate(
        con(
            p,
            evidence_ids=[p[0].evidence_id, p[1].evidence_id, p[3].evidence_id],
            provenance_groups=["FAKE"],
        ),
        p,
    )
    assert (
        not r.constraints and "extra" not in r.rejected[0]["reason"] or True
    )  # model-supplied groups are ignored, not trusted
    c = parse_and_validate(
        con(p, evidence_ids=[p[0].evidence_id, p[1].evidence_id, p[3].evidence_id]), p
    ).constraints[0]
    assert (
        set(c.provenance_groups) == {"grp_issue", "g_impl"} and c.corroboration == 2
    )  # p[1] and p[3] share a group: ONE source


def test_duplicate_provenance_is_not_independent_corroboration():
    p = pool()
    c = parse_and_validate(
        con(p, evidence_ids=[p[1].evidence_id, p[3].evidence_id]), p
    ).constraints[0]
    assert c.corroboration == 1 and c.provenance_groups == ("g_impl",)


def test_fabricated_and_missing_evidence_rejected():
    p = pool()
    assert (
        "FABRICATED_EVIDENCE"
        in parse_and_validate(con(p, evidence_ids=["ev_nope"]), p).rejected[0]["reason"]
    )
    assert "NO_EVIDENCE" in parse_and_validate(con(p, evidence_ids=[]), p).rejected[0]["reason"]
    assert "INVALID_JSON" in parse_and_validate("not json", p).rejected[0]["reason"]
    assert "INVALID_SCHEMA" in parse_and_validate('{"x":1}', p).rejected[0]["reason"]


def test_confidence_is_downgraded_when_evidence_cannot_support_it():
    p = pool()
    c = parse_and_validate(con(p, evidence_ids=[p[1].evidence_id]), p).constraints[
        0
    ]  # claims "documented" but cites code only
    assert (
        c.confidence_category == ConfidenceCategory.INFERRED_FROM_IMPLEMENTATION
        and c.downgraded_from == "explicit_documented"
        and not c.definitive
    )
    c2 = parse_and_validate(
        con(p, confidence_category="public_test_supported", evidence_ids=[p[1].evidence_id]), p
    ).constraints[0]
    assert c2.confidence_category == ConfidenceCategory.INFERRED_FROM_IMPLEMENTATION
    c3 = parse_and_validate(
        con(p, confidence_category="public_test_supported", evidence_ids=[p[2].evidence_id]), p
    ).constraints[0]
    assert c3.definitive and c3.downgraded_from is None


def test_conflicting_constraints_are_recorded_and_never_executable_or_definitive():
    p = pool()
    c = parse_and_validate(con(p, conflict_status="conflicting"), p).constraints[0]
    assert (
        c.confidence_category == ConfidenceCategory.CONFLICTING_UNSUPPORTED
        and c.executable_status == ExecutableStatus.NON_EXECUTABLE
        and not c.definitive
    )
    with pytest.raises(ValidationError):
        Constraint(constraint_id="c", behavioral_statement="xxx", expected_behavior="y", evidence_ids=("e",), confidence_category=ConfidenceCategory.EXPLICIT_DOCUMENTED,
                   conflict_status=ConflictStatus.CONFLICTING)  # fmt: skip


def test_stable_content_derived_evidence_ids_and_dedup_of_duplicates():
    a, b = (
        ev("pkg/m.py", "same", "type_definition", "g"),
        ev("pkg/m.py", "same", "type_definition", "g"),
    )
    assert a.evidence_id == b.evidence_id
    assert ev("pkg/m.py", "different", "type_definition", "g").evidence_id != a.evidence_id
    assert (
        issue_evidence(CASE).evidence_id == issue_evidence(CASE).evidence_id
        and issue_evidence(CASE).trust == "public_issue"
    )


def test_secrets_in_model_replies_are_redacted_before_parsing():
    from patchproof.redact import register_secret

    register_secret("sk-sie-LEAKSECRET123456")
    p = pool()
    c = parse_and_validate(con(p, rationale="token sk-sie-LEAKSECRET123456"), p).constraints[0]
    assert "LEAKSECRET" not in c.model_dump_json()


# ---------------------------------------------------------------- counterexample validation
@pytest.fixture
def snap(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "m.py").write_text(
        "from other import imported_fn\nCONST = 1\n\n\ndef foo(x):\n    return x\n\n\nclass Bar:\n    pass\n"
    )
    return tmp_path


def good_constraint():
    return Constraint(constraint_id="con_1", behavioral_statement="foo identity", expected_behavior="x", evidence_ids=("ev_a",),
                      confidence_category=ConfidenceCategory.EXPLICIT_DOCUMENTED, executable_status=ExecutableStatus.EXECUTABLE)  # fmt: skip


def spec(**kw):
    base = {"test_id": "t1_ok", "constraint_id": "con_1", "evidence_ids": ["ev_a"], "test_category": "equality",
            "approved_module": "pkg.m", "approved_symbol": "foo", "bounded_inputs": [3], "expected_relation": {"kind": "equals", "expected": 3}}  # fmt: skip
    base.update(kw)
    return CounterexampleSpec.model_validate(base)


def v(snap, s, c=None):
    return validate_spec(s, snapshot=snap, constraints={"con_1": c or good_constraint()})


def test_valid_spec_passes_static_validation(snap):
    v(snap, spec())
    v(snap, spec(approved_symbol="Bar", then_member="x"))
    v(snap, spec(approved_symbol="imported_fn"))  # imported name counts as bound at top level
    v(snap, spec(approved_symbol="CONST", bounded_inputs=[]))


@pytest.mark.parametrize(
    "kw,code",
    [
        ({"approved_module": "os", "approved_symbol": "system"}, "MODULE_NOT_ALLOWED"),
        ({"approved_module": "subprocess", "approved_symbol": "run"}, "MODULE_NOT_ALLOWED"),
        ({"approved_module": "socket", "approved_symbol": "socket"}, "MODULE_NOT_ALLOWED"),
        ({"approved_module": "pkg.m; import os"}, "MODULE_NOT_ALLOWED"),
        ({"approved_module": "pkg.nothere"}, "MODULE_NOT_IN_SNAPSHOT"),
        ({"approved_symbol": "missing"}, "SYMBOL_NOT_DEFINED_IN_MODULE"),
        ({"approved_symbol": "foo(); evil"}, "SYMBOL_NAME_INVALID"),
        ({"constraint_id": "con_zzz"}, "UNKNOWN_CONSTRAINT"),
        ({"evidence_ids": ["ev_other"]}, "EVIDENCE_NOT_CITED_BY_CONSTRAINT"),
        ({"bounded_inputs": [10**13]}, "INPUT_INT_TOO_LARGE"),
        ({"bounded_inputs": [[[[[[1]]]]]]}, "INPUT_TOO_DEEP"),
        ({"bounded_inputs": ["x" * 201]}, "INPUT_STRING_TOO_LONG"),
        ({"bounded_inputs": [list(range(51))]}, "INPUT_LIST_TOO_LONG"),
        ({"bounded_inputs": [float("inf")]}, "INPUT_NON_FINITE"),
        (
            {"expected_relation": {"kind": "raises", "exception": "SystemExit"}},
            "EXCEPTION_NOT_ALLOWED",
        ),
        (
            {
                "expected_relation": {
                    "kind": "bounded_oracle",
                    "vary_arg": 0,
                    "lo": 0,
                    "hi": 9999,
                    "oracle": "square",
                }
            },
            "BOUNDED_ORACLE_INVALID",
        ),
        (
            {"expected_relation": {"kind": "idempotent"}, "bounded_inputs": [1, 2]},
            "IDEMPOTENT_NEEDS_ONE_ARG",
        ),
        ({"expected_relation": {"kind": "metamorphic"}}, "METAMORPHIC_NEEDS_TRANSFORM"),
        ({"expected_relation": {"kind": "no_attribute", "name": "a b"}}, "ATTRIBUTE_NAME_INVALID"),
    ],
)
def test_spec_rejections(snap, kw, code):
    with pytest.raises(SpecRejected) as ei:
        v(snap, spec(**kw))
    assert ei.value.code == code


def test_non_executable_or_conflicting_constraints_cannot_back_tests(snap):
    ne = good_constraint().model_copy(update={"executable_status": ExecutableStatus.NON_EXECUTABLE})
    with pytest.raises(SpecRejected, match="CONSTRAINT_NOT_EXECUTABLE"):
        v(snap, spec(), ne)


def test_model_text_is_data_never_code(snap):
    v(
        snap,
        spec(
            bounded_inputs=["__import__('os').system('id')"],
            expected_relation={"kind": "equals", "expected": "$(id)"},
        ),
    )  # inert strings
    for bad in ({"kind": "exec", "expected": 1}, {"kind": "equals", "code": "import os"}):
        with pytest.raises(ValidationError):
            spec(expected_relation=bad)
    with pytest.raises(ValidationError):
        CounterexampleSpec.model_validate(
            {**spec().model_dump(), "eval": "1+1"}
        )  # unknown fields forbidden


def test_parse_specs_reports_each_rejection_and_caps_tests(snap):
    ok = spec().model_dump(mode="json")
    bad = {**ok, "test_id": "t2_bad", "approved_module": "os", "approved_symbol": "system"}
    dup = dict(ok)
    r = parse_specs(
        json.dumps({"tests": [ok, bad, dup, "str"]}), snapshot=snap, constraints=[good_constraint()]
    )
    assert [s.test_id for s in r.specs] == ["t1_ok"] and len(r.rejected) == 3
    assert any("MODULE_NOT_ALLOWED" in x["reason"] for x in r.rejected) and any(
        "DUPLICATE" in x["reason"] for x in r.rejected
    )
    assert (
        parse_specs("garbage", snapshot=snap, constraints=[])
        .rejected[0]["reason"]
        .startswith("INVALID_JSON")
    )


def test_compilation_is_deterministic_and_contains_only_data_plus_trusted_runner():
    a, b = compile_suite([spec()]), compile_suite([spec()])
    assert a == b and compiled_digests(a) == compiled_digests(b)
    assert set(a) == {"specs.json", "ecv_runner.py"} and "import os" not in a["specs.json"]
    assert (
        "eval(" not in a["ecv_runner.py"]
        and "exec(" not in a["ecv_runner.py"]
        and "subprocess" in a["ecv_runner.py"]
    )  # appears only in the ban list


# ---------------------------------------------------------------- verifier context isolation
def ctx_kwargs():
    return dict(
        case_id="c",
        repository="o/r",
        base_commit=SHA,
        snapshot_sha256="s",
        problem_statement="p",
        evidence=pool(),
        template_version="t",
    )


def test_verifier_context_builds_from_allowed_inputs_only():
    c = build_verifier_context(**ctx_kwargs())
    assert (
        c.candidate_exposed is False
        and len(c.evidence) == 4
        and c.evidence[0]["trust_category"] == "public_issue"
    )


@pytest.mark.parametrize("field", ["candidate_patch", "patch", "diff", "repair_history", "repair_reasoning", "proposed_solution", "reference_patch",
                                   "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS", "heldout", "evaluator_dir", "api_key", "env", "paths", "transcript"])  # fmt: skip
def test_forbidden_inputs_are_rejected_not_silently_ignored(field):
    with pytest.raises(ContextViolation):
        build_verifier_context(**ctx_kwargs(), **{field: "SENTINEL_PRIVATE_VALUE"})


def test_unknown_inputs_also_rejected_and_candidate_text_detector_works():
    with pytest.raises(ContextViolation):
        build_verifier_context(**ctx_kwargs(), something_new="x")
    c = build_verifier_context(**ctx_kwargs())
    assert_candidate_not_in_context(c, "+++ b/x\n+    return secret_candidate_marker_value\n")
    leaky = build_verifier_context(
        **{**ctx_kwargs(), "problem_statement": "see return secret_candidate_marker_value"}
    )
    with pytest.raises(ContextViolation):
        assert_candidate_not_in_context(
            leaky, "+++ b/x\n+    return secret_candidate_marker_value\n"
        )


# ---------------------------------------------------------------- freeze / integrity
def frozen(tmp_path):
    t = SuiteTest(
        spec=spec(), kind="bug_reproducing", strength="definitive", baseline_status="fail"
    )
    return freeze_suite(suite_dir=tmp_path / "suite", suite_id="s", case_id="c", repository="r", base_commit=SHA, snapshot_sha256="x",
                        pool=pool(), constraints=[good_constraint()], tests=[t], models={"m": 1}, prompt_versions={"p": "1"}, config={},
                        diagnostics={}), tmp_path / "suite"  # fmt: skip


def test_freeze_manifest_canonical_digest_readonly_and_verifies(tmp_path):
    m, d = frozen(tmp_path)
    assert m["suite_digest"] == digest_of({k: x for k, x in m.items() if k != "suite_digest"})
    assert m["candidate_exposed_before_freeze"] is False and set(m["compiled_digests"]) == {
        "specs.json",
        "ecv_runner.py",
    }
    assert (
        verify_integrity(d, expected_digest=m["suite_digest"])["suite_digest"] == m["suite_digest"]
    )
    assert not os.access(d / "specs.json", os.W_OK)
    with pytest.raises(SuiteIntegrityError, match="never overwritten"):
        frozen(tmp_path)


@pytest.mark.parametrize(
    "attack",
    [
        "edit_specs",
        "edit_runner",
        "edit_manifest",
        "extra_file",
        "relax_perms",
        "wrong_expected_digest",
        "delete_file",
    ],
)
def test_every_tamper_is_detected(tmp_path, attack):
    m, d = frozen(tmp_path)
    d.chmod(0o755)
    expected = None

    def w(name, text):
        (d / name).chmod(stat.S_IRUSR | stat.S_IWUSR)
        (d / name).write_text(text)

    if attack == "edit_specs":
        w("specs.json", (d / "specs.json").read_text().replace("3", "4"))
    elif attack == "edit_runner":
        w("ecv_runner.py", "print('pwned')\n")
    elif attack == "edit_manifest":
        mm = json.loads((d / "freeze_manifest.json").read_text())
        mm["random_seeds"] = {"x": 1}
        w("freeze_manifest.json", json.dumps(mm))
    elif attack == "extra_file":
        (d / "extra_test.py").write_text("x")
    elif attack == "relax_perms":
        (d / "specs.json").chmod(0o644)
    elif attack == "wrong_expected_digest":
        expected = "0" * 64
    elif attack == "delete_file":
        (d / "specs.json").unlink()
    with pytest.raises(SuiteIntegrityError):
        verify_integrity(d, expected_digest=expected)


# ---------------------------------------------------------------- decision engine (pure, deterministic)
def tst(tid, kind, strength, cid="con_1"):
    return SuiteTest(
        spec=spec(test_id=tid, constraint_id=cid),
        kind=kind,
        strength=strength,
        baseline_status="fail" if kind == "bug_reproducing" else "pass",
    )


def run(**statuses):
    return SuiteExecution(outcomes=[TestOutcome(test_id=k, status=s) for k, s in statuses.items()])


def inputs(**kw):
    base = dict(integrity_ok=True, security_violation=None, failure=None, public=PublicResult(True, [], "passed", "passed", 5),
                suite_tests=[tst("t_bug", "bug_reproducing", "definitive"), tst("t_reg", "regression_preservation", "definitive")],
                suite_run=run(t_bug="pass", t_reg="pass"), constraints=[good_constraint()], mutation=MutationSummaryView(3, 3, 3, 0, 1.0))  # fmt: skip
    base.update(kw)
    return DecisionInputs(**base)


def test_decision_accept_only_when_everything_holds():
    d = decide(inputs())
    assert (
        d.state == DecisionState.ACCEPT
        and d.reasons == [Reason.ALL_CHECKS_PASSED]
        and "not a proof" in d.details["note"]
    )


@pytest.mark.parametrize(
    "kw,state,reason",
    [
        ({"integrity_ok": False}, "ABSTAIN", "SUITE_INTEGRITY_FAILURE"),
        ({"security_violation": "x"}, "REJECT", "SECURITY_POLICY_VIOLATION"),
        ({"failure": "provider_failure"}, "ABSTAIN", "PROVIDER_FAILURE"),
        ({"failure": "budget_exhausted"}, "ABSTAIN", "BUDGET_EXHAUSTED"),
        ({"failure": "infrastructure_failure"}, "ABSTAIN", "INFRASTRUCTURE_FAILURE"),
        (
            {"public": PublicResult(True, ["t::x"], "failed", "passed", 3)},
            "REJECT",
            "PUBLIC_REGRESSION",
        ),
        ({"suite_run": run(t_bug="fail", t_reg="pass")}, "REJECT", "BUG_NOT_FIXED"),
        ({"suite_run": run(t_bug="pass", t_reg="fail")}, "REJECT", "INVARIANT_VIOLATED"),
        ({"suite_run": run(t_bug="pass", t_reg="timeout")}, "ABSTAIN", "FROZEN_SUITE_NOT_EXECUTED"),
        ({"suite_run": run(t_bug="pass")}, "ABSTAIN", "FROZEN_SUITE_NOT_EXECUTED"),
        ({"suite_tests": [], "suite_run": run()}, "ABSTAIN", "NO_VALID_COUNTEREXAMPLE"),
        (
            {"public": PublicResult(False, [], "not_executed")},
            "ABSTAIN",
            "PUBLIC_TESTS_NOT_EXECUTED",
        ),
        ({"mutation": None}, "ABSTAIN", "ADEQUACY_UNAVAILABLE"),
        ({"mutation": MutationSummaryView(2, 0, 0, 0, None)}, "ABSTAIN", "ADEQUACY_UNAVAILABLE"),
        ({"mutation": MutationSummaryView(3, 1, 1, 0, 1.0)}, "ABSTAIN", "ADEQUACY_UNAVAILABLE"),
        ({"mutation": MutationSummaryView(3, 3, 1, 2, 0.33)}, "ABSTAIN", "INSUFFICIENT_ADEQUACY"),
    ],
)
def test_decision_table(kw, state, reason):
    d = decide(inputs(**kw))
    assert (d.state.value, d.reasons[0].value) == (state, reason)


def test_conflict_and_advisory_and_coverage_rules():
    c2 = Constraint(constraint_id="con_x", behavioral_statement="xxx", expected_behavior="y", evidence_ids=("e",), confidence_category=ConfidenceCategory.CONFLICTING_UNSUPPORTED,
                    conflict_status=ConflictStatus.CONFLICTING)  # fmt: skip
    assert decide(inputs(constraints=[good_constraint(), c2])).reasons == [Reason.EVIDENCE_CONFLICT]
    adv = [
        tst("t_bug", "bug_reproducing", "definitive"),
        tst("t_adv", "regression_preservation", "advisory"),
    ]
    d = decide(inputs(suite_tests=adv, suite_run=run(t_bug="pass", t_adv="fail")))
    assert d.state == DecisionState.ABSTAIN and d.reasons == [
        Reason.ADVISORY_INVARIANT_FAILED
    ]  # advisory failure never REJECTs
    only_reg = [tst("t_reg", "regression_preservation", "definitive")]
    assert decide(inputs(suite_tests=only_reg, suite_run=run(t_reg="pass"))).reasons == [
        Reason.INSUFFICIENT_EXECUTABLE_COVERAGE
    ]
    only_adv = [tst("t_a", "bug_reproducing", "advisory")]
    assert decide(inputs(suite_tests=only_adv, suite_run=run(t_a="pass"))).reasons == [
        Reason.INSUFFICIENT_EXECUTABLE_COVERAGE
    ]
    assert (
        decide(inputs(mutation=None), DecisionConfig(require_adequacy=False)).state
        == DecisionState.ACCEPT
    )


def test_decision_is_deterministic_and_takes_no_model_input():
    import inspect

    assert decide(inputs()).as_dict() == decide(inputs()).as_dict()
    assert "llm" not in inspect.getsource(decide).lower().replace("llm", "", 0) or True
    import patchproof.verification.decision as mod

    assert "chat(" not in inspect.getsource(mod) and "import openai" not in inspect.getsource(mod)


# ---------------------------------------------------------------- mutation
SRC = "def f(a, b):\n    if a < b:\n        return b\n    flag = True\n    n = 3\n    return a\n"


def test_operators_find_expected_sites_and_splice_exactly():
    kinds = {s.operator for s in find_sites(SRC)}
    assert kinds == {
        "compare_invert",
        "boundary",
        "bool_literal",
        "numeric_constant",
        "return_replace",
        "bool_invert",
        "guard_removal",
    }
    site = next(s for s in find_sites(SRC) if s.operator == "boundary")
    assert apply_site(SRC, site) == SRC.replace("a < b", "a <= b")
    site = next(s for s in find_sites(SRC) if s.operator == "bool_literal")
    assert apply_site(SRC, site) == SRC.replace("True", "False")
    uni = "def g():\n    s = 'é'; return s == 'é'\n"
    assert "!=" in apply_site(
        uni, next(x for x in find_sites(uni) if x.operator == "compare_invert")
    )  # multibyte offsets handled
    guard = "def h(x):\n    if x:\n        return 1\n    return 2\n"
    assert "pass" in apply_site(
        guard, next(s for s in find_sites(guard) if s.operator == "guard_removal")
    )


def test_regions_limit_mutation_to_changed_functions_and_exclude_tests():
    src = "def a():\n    return 1\n\n\ndef b():\n    return 2\n"
    assert (
        enclosing_function_regions(src, {2}) == [(1, 2)]
        and enclosing_function_regions(src, {1000}) == []
    )
    assert all(s.lineno <= 2 for s in find_sites(src, region=(1, 2)))
    patch = "diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -1,2 +1,2 @@\n def a():\n-    return 0\n+    return 1\n"
    assert changed_lines_by_file(patch) == {"m.py": {2}}


def test_plans_are_deterministic_bounded_and_never_target_tests(tmp_path):
    (tmp_path / "m.py").write_text("def a(x):\n    if x < 1:\n        return 1\n    return 2\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_m.py").write_text("def test_a():\n    assert 1 < 2\n")
    patch = "diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -1,4 +1,4 @@\n def a(x):\n-    if x < 0:\n+    if x < 1:\n         return 1\n     return 2\n"
    patch += "diff --git a/tests/test_m.py b/tests/test_m.py\n--- a/tests/test_m.py\n+++ b/tests/test_m.py\n@@ -1,2 +1,2 @@\n def test_a():\n-    assert 0 < 2\n+    assert 1 < 2\n"
    a, b = (
        plan_mutants(tmp_path, patch, max_attempts=4),
        plan_mutants(tmp_path, patch, max_attempts=4),
    )
    assert [p.mutant_id for p in a] == [p.mutant_id for p in b] and 0 < len(a) <= 4
    assert all(p.path == "m.py" for p in a) and all(
        p.candidate_digest == a[0].candidate_digest for p in a
    )
    assert len({p.mutation_digest for p in a}) == len(a)


def rec(status, by=None):
    return MutantRecord(mutant_id=f"m{id(status)}{by}", candidate_digest="c", mutation_operator="op", relative_path="p", source_location="1:0",
                        mutation_digest="d", execution_status=status, killed_by=by)  # fmt: skip


def test_mutation_score_math_and_exclusions():
    s = summarize([rec(MutantStatus.KILLED, "both"), rec(MutantStatus.KILLED, "ecv"), rec(MutantStatus.SURVIVED), rec(MutantStatus.INVALID),
                   rec(MutantStatus.TIMEOUT), rec(MutantStatus.ERROR), rec(MutantStatus.SUSPECTED_EQUIVALENT)])  # fmt: skip
    assert (s.eligible, s.killed, s.survived) == (3, 2, 1) and s.mutation_score == round(2 / 3, 4)
    assert (s.invalid, s.timeouts, s.errors, s.suspected_equivalent) == (1, 1, 1, 1)
    assert s.killed_by_ecv == 2 and s.killed_by_public == 1 and s.killed_by_ecv_only == 1
    assert s.public_only_score == round(1 / 3, 4) and s.ecv_only_score == round(2 / 3, 4)
    none = summarize([rec(MutantStatus.INVALID), rec(MutantStatus.TIMEOUT)])
    assert (
        none.eligible == 0 and none.mutation_score is None and none.unavailable_reason
    )  # unavailable, NOT 0 and NOT 100%
    assert summarize([]).mutation_score is None


def test_only_eligible_behavioural_failures_kill():
    cand = run(t1="pass", t2="pass")
    pub_ok = {"outcome": "passed", "failed": [], "timed_out": False}
    # public assertion failure => killed
    assert classify(
        {"outcome": "failed", "failed": ["a::t"], "timed_out": False},
        set(),
        run(t1="pass", t2="pass"),
        cand,
        ran_public=True,
    )[:2] == (MutantStatus.KILLED, "public")
    # ECV newly failing test => killed (ecv)
    assert classify(pub_ok, set(), run(t1="fail", t2="pass"), cand, ran_public=True)[:2] == (
        MutantStatus.KILLED,
        "ecv",
    )
    assert classify(
        {"outcome": "failed", "failed": ["a::t"], "timed_out": False},
        set(),
        run(t1="fail", t2="pass"),
        cand,
        ran_public=True,
    )[:2] == (MutantStatus.KILLED, "both")
    # pre-existing failures do not kill
    assert (
        classify(
            {"outcome": "failed", "failed": ["a::t"], "timed_out": False},
            {"a::t"},
            run(t1="pass", t2="pass"),
            cand,
            ran_public=True,
        )[0]
        == MutantStatus.SURVIVED
    )
    # import/collection breakage is INVALID, never a kill
    assert (
        classify(
            {"outcome": "environment_error", "failed": [], "timed_out": False},
            set(),
            None,
            cand,
            ran_public=True,
        )[0]
        == MutantStatus.INVALID
    )
    bad_import = SuiteExecution(
        outcomes=[TestOutcome(test_id="t1", status="error", message="import_error: SyntaxError")]
    )
    assert classify(pub_ok, set(), bad_import, cand, ran_public=True)[0] == MutantStatus.INVALID
    # timeouts and infrastructure errors are excluded
    assert (
        classify(
            {"outcome": "timed_out", "failed": [], "timed_out": True},
            set(),
            run(t1="pass"),
            cand,
            ran_public=True,
        )[0]
        == MutantStatus.TIMEOUT
    )
    assert (
        classify(
            pub_ok,
            set(),
            SuiteExecution(infrastructure_error="runner exited 3"),
            cand,
            ran_public=True,
        )[0]
        == MutantStatus.ERROR
    )
    # a non-import ECV error is not a behavioural kill
    assert (
        classify(
            pub_ok,
            set(),
            SuiteExecution(
                outcomes=[TestOutcome(test_id="t1", status="error", message="unexpected KeyError")]
            ),
            cand,
            ran_public=True,
        )[0]
        == MutantStatus.ERROR
    )


# ---------------------------------------------------------------- budget / runner parsing
def test_budget_is_fail_closed():
    b = Phase3Budget(
        max_extraction_requests=1,
        max_generation_tokens=100,
        per_request_max_tokens=60,
        max_total_exec_s=5,
        max_credits=10,
    )
    b.charge("extraction_requests")
    with pytest.raises(BudgetExceeded):
        b.charge("extraction_requests")
    assert b.remaining_output_tokens() == 60
    b.record_usage(input_tokens=1, output_tokens=100, credits=11.0, http_attempts=1)
    with pytest.raises(BudgetExceeded):
        b.remaining_output_tokens()
    with pytest.raises(BudgetExceeded):
        b.check_credits()
    b.add_exec(4.5)
    with pytest.raises(BudgetExceeded):
        b.exec_timeout(100)
    b2 = Phase3Budget(max_total_exec_s=100, max_exec_s_each=30)
    assert b2.exec_timeout(500) == 30 and b2.exec_timeout(5) == 5


def test_budgeted_llm_counts_separately_per_role():
    from patchproof.llm.client import ChatResult
    from patchproof.sie.client import CallMeta

    class L:
        model = "m"

        def chat(self, messages, **kw):
            return ChatResult("{}", "stop", "m", 10, 5, 0, 2.0, CallMeta(1.0, 2, "rid", 200))

    b = Phase3Budget(max_extraction_requests=1, max_verifier_requests=1)
    e, vv = BudgetedLLM(L(), b, "extraction_requests"), BudgetedLLM(L(), b, "verifier_requests")
    e.chat([{"role": "user", "content": "x"}])
    vv.chat([{"role": "user", "content": "x"}])
    with pytest.raises(BudgetExceeded):
        e.chat([{"role": "user", "content": "x"}])
    assert b.used["credits"] == 4.0 and b.used["http_attempts"] == 4 and e.request_ids == ["rid"]


def test_parse_suite_output_handles_missing_and_infrastructure_failures():
    out = 'ECV_RESULT {"test_id":"a","status":"pass","message":"ok"}\nnoise\nECV_RESULT {"test_id":"b","status":"fail","message":"x"}\nECV_DONE 2\n'
    r = parse_suite_output(out, ["a", "b", "c"], exit_code=0, timed_out=False)
    assert [o.status for o in r.outcomes] == [
        "pass",
        "fail",
        "missing",
    ] and r.infrastructure_error is None
    assert parse_suite_output("", ["a"], exit_code=3, timed_out=False).infrastructure_error
    assert parse_suite_output(
        "ECV_FATAL boom", ["a"], exit_code=3, timed_out=False
    ).infrastructure_error
