"""Phase 4.1: capability registry, funnel diagnostics, reproduction classification (generic, no historical data)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from patchproof.tools.reproducer import classify
from patchproof.verification import capabilities as cap
from patchproof.verification import counterexamples as cx
from patchproof.verification.controller import failure_funnel
from patchproof.verification.models import CounterexampleSpec

TB = (
    "Traceback (most recent call last):\n"
    '  File "/repro/repro.py", line 6, in <module>\n'
    "    assert widget_op(0, 3) == 0\n"
    '  File "/workspace/numlib/ops.py", line 12, in widget_op\n'
    "    return helper(a, b)\n"
    "{last}\n"
)


def test_registry_matches_runner_and_schema() -> None:
    reg = cap.registry()
    assert cap.check_against_runner(reg) == []
    assert set(reg["relation_kinds"]) == set(reg["relation_requirements"])
    assert reg["limits"]["max_int_abs"] == cx.MAX_INPUT_INT


def test_registry_detects_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    reg = {
        **cap.registry(),
        "relation_kinds": [*cap.registry()["relation_kinds"], "symbolic_equal"],
    }
    assert any("symbolic_equal" in m for m in cap.check_against_runner(reg))


def test_prompt_uses_registry_and_is_generic() -> None:
    msgs = cx.build_spec_messages([], [], v11=True)
    sysmsg = msgs[0]["content"]
    assert cap.registry_digest()[:12] in sysmsg and "UNSUPPORTED" in sysmsg
    for kind in cap.registry()["relation_kinds"]:
        assert kind in sysmsg
    for banned in ("sympy", "nthroot", "MatrixSymbol", "12419", "18199", "20590"):
        assert banned.lower() not in cap.capability_block().lower()
    legacy = cx.build_spec_messages([], [], v11=False)[0]["content"]
    assert "CAPABILITIES (registry" not in legacy  # v1.0 prompt unchanged


def test_correction_round_points_at_capabilities() -> None:
    msgs = cx.build_spec_messages(
        [], [], fix=[{"test_id": "t", "reason": "INVALID_SPEC: x"}], v11=True
    )
    assert "unsupported operation" in msgs[1]["content"]
    assert "patch" not in msgs[1]["content"].lower()


def test_unsupported_relation_and_oversized_bounds_rejected() -> None:
    base = {
        "test_id": "t1_x", "constraint_id": "con_1", "evidence_ids": ["ev_1"], "test_category": "equality",
        "approved_module": "pkg.mod", "approved_symbol": "f", "bounded_inputs": [1],
    }  # fmt: skip
    with pytest.raises(ValidationError):
        CounterexampleSpec.model_validate({**base, "expected_relation": {"kind": "symbolic_equal"}})
    with pytest.raises(ValidationError):
        CounterexampleSpec.model_validate(
            {**base, "expected_relation": {"kind": "equals", "code": "__import__('os')"}}
        )
    spec = CounterexampleSpec.model_validate(
        {
            **base,
            "expected_relation": {
                "kind": "bounded_oracle",
                "vary_arg": 0,
                "lo": 0,
                "hi": 500,
                "oracle": "square",
            },
        }
    )
    with pytest.raises(cx.SpecRejected):
        cx.validate_relation(spec)
    with pytest.raises(cx.SpecRejected):
        cx.check_json_value([0] * (cx.MAX_INPUT_LIST + 1))
    with pytest.raises(cx.SpecRejected):
        cx.check_json_value(10**13)


def test_funnel_counts_every_stage() -> None:
    q = [
        {"test_id": "a", "constraint_id": "c", "status": "INVALID", "stage": "semantic/oracle", "reason_codes": ["ORACLE_X"]},
        {"test_id": "b", "constraint_id": "c", "status": "UNCERTAIN", "stage": "baseline", "reason_codes": ["B_Y"]},
    ]  # fmt: skip
    f = failure_funnel(
        {"valid": 4, "rejected": [{"test_id": "z", "reason": "INVALID_SPEC: bad"}]}, q, 2
    )
    assert (f["generated"], f["schema_and_capability_valid"], f["semantic_oracle_valid"]) == (
        5,
        4,
        3,
    )
    assert (f["baseline_valid"], f["usable"]) == (2, 2)
    assert (
        f["reason_counts"]["semantic/oracle:ORACLE_X"] == 1
        and f["reason_counts"]["static:INVALID_SPEC"] == 1
    )


@pytest.mark.parametrize(
    ("last", "status", "detail"),
    [
        (
            "ValueError: invalid input",
            "other_error",
            "EXCEPTION_IN_REPOSITORY_UNCONFIRMED:ValueError",
        ),
        ("KeyError: 3", "other_error", "EXCEPTION_IN_REPOSITORY_UNCONFIRMED:KeyError"),
        ("TypeError: f() got 3 args", "other_error", "SETUP_ERROR:TypeError"),
        ("NameError: name 'x'", "other_error", "SETUP_ERROR:NameError"),
        ("ModuleNotFoundError: No module named 'numlib2'", "import_error", None),
        ("AssertionError", "behavioral_failure", None),
    ],
)
def test_reproduction_classification(last: str, status: str, detail: str | None) -> None:
    out = classify(1, "", TB.format(last=last), False)
    assert out.status == status
    if detail:
        assert out.detail.startswith(detail)


def test_exception_never_confirms_reproduction() -> None:
    # expected validation exception on invalid input / unknown contract / claimed-vs-executed input mismatch:
    # the classifier has no trusted way to tell them from a defect, so none may confirm
    for last in (
        "ValueError: n must be positive",
        "ZeroDivisionError: x",
        "RuntimeError: boom",
        "OverflowError: y",
    ):
        assert classify(1, "", TB.format(last=last), False).status != "behavioral_failure"
    no_assert = TB.replace("assert widget_op(0, 3) == 0", "x = widget_op(0, 3)").format(
        last="ValueError: no root"
    )
    assert classify(1, "", no_assert, False).detail == "EXCEPTION_OUTSIDE_ASSERTION"
    assert classify(None, "", "", True).status == "timeout"
    assert classify(0, "", "", False).status == "passes"
    assert classify(1, "", "SyntaxError: bad", False).status == "malformed"


def test_assertion_based_reproduction_still_confirmed() -> None:
    err = TB.format(last="AssertionError")
    assert classify(1, "", err, False).status == "behavioral_failure"
