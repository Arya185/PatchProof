"""Phase 8.10D scripted regression tests for the prospective test-runner adapter. Output fixtures are REAL native-runner outputs captured from
SYNTHETIC test files on a disposable baseline copy; backends here are fakes. No candidates, no inference, no live-model claims."""

import dataclasses
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from patchproof.prospective_exec import testrunner as tr

FIX = Path(__file__).resolve().parents[1] / "fixtures/prospective_native"
IMG = "patchproof-sandbox:py39"
T1 = "sympy/crypto/tests/test_zz_mix.py"


def sample(name):
    head, _, body = (FIX / f"{name}.txt").read_text().partition("\n")
    code = None if "EXIT=None" in head else int(re.search(r"EXIT=(\d+)", head).group(1))
    return body, code, "TIMED_OUT=True" in head


class FakeBackend:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def run(self, argv, mount_dir, writable=False, timeout_s=0):
        self.calls.append((list(argv), Path(mount_dir)))
        out, code, to = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return SimpleNamespace(stdout=out, stderr="", exit_code=code, timed_out=to, truncated=False)


def make_snapshot(root: Path, *, marker=True, tests=("sympy/crypto/tests/test_zz_mix.py", "sympy/crypto/tests/test_crypto.py")):
    for t in tests:
        (root / t).parent.mkdir(parents=True, exist_ok=True)
        (root / t).write_text("def test_x():\n    assert True\n")
    if marker:
        (root / "bin").mkdir(exist_ok=True)
        (root / "bin/test").write_text("#!/usr/bin/env python\nimport sympy\nok = sympy.test(*args)\n")
        (root / "sympy/utilities").mkdir(parents=True, exist_ok=True)
        (root / "sympy/utilities/runtests.py").write_text("def test():\n    pass\n")
    return root


SIG = ("... AttributeError: module 'py' has no attribute 'test'\n", 2, False)


# ---------------------------------------------------------------- selection and freezing
def test_native_runner_selected_only_with_signature_and_marker(tmp_path):
    snap = make_snapshot(tmp_path)
    p, probe = tr.select_profile(FakeBackend([SIG]), snap, [T1], IMG)
    assert p.kind == "sympy_native" and probe["py_test_signature"] and probe["native_marker"] and set(p.infra_sha256) == set(tr.NATIVE_INFRA)


def test_pytest_retained_when_probe_is_clean_or_marker_missing(tmp_path):
    snap = make_snapshot(tmp_path / "a")
    assert tr.select_profile(FakeBackend([("ok\n", 0, False)]), snap, [T1], IMG)[0].kind == "pytest"  # marker alone never authorizes the native runner
    (tmp_path / "b").mkdir()
    snap2 = make_snapshot(tmp_path / "b", marker=False)
    assert tr.select_profile(FakeBackend([SIG]), snap2, [T1], IMG)[0].kind == "pytest"  # signature without marker: fail closed to pytest
    (tmp_path / "c").mkdir()
    snap3 = make_snapshot(tmp_path / "c")
    (snap3 / "bin/test").write_text("#!/bin/sh\nrm -rf /\n")  # arbitrary executable: not a recognised native entry point
    assert tr.select_profile(FakeBackend([SIG]), snap3, [T1], IMG)[0].kind == "pytest"


def test_profile_is_frozen_and_identical_for_baseline_and_candidate(tmp_path):
    snap = make_snapshot(tmp_path / "s")
    cand = make_snapshot(tmp_path / "c")
    p, _ = tr.select_profile(FakeBackend([SIG]), snap, [T1], IMG)
    with pytest.raises(dataclasses.FrozenInstanceError):
        p.kind = "pytest"
    be = FakeBackend([sample("mix")])
    tr.run_profile(be, p, snap, [T1], snapshot=snap, timeout_s=5, label="baseline")
    tr.run_profile(be, p, cand, [T1], snapshot=snap, timeout_s=5, label="candidate")
    assert be.calls[0][0] == be.calls[1][0] == ["python", "bin/test", "-C", "--no-colors", T1]
    assert p.digest() == dataclasses.replace(p).digest()


def test_no_runner_switch_after_genuine_failure(tmp_path):
    snap = make_snapshot(tmp_path)
    p, _ = tr.select_profile(FakeBackend([SIG]), snap, [T1], IMG)
    be = FakeBackend([sample("mix")])
    res, rec = tr.run_profile(be, p, snap, [T1], snapshot=snap, timeout_s=5)
    assert res["outcome"] == "failed" and rec["classification"] == "test_failure" and len(be.calls) == 1 and p.kind == "sympy_native"


# ---------------------------------------------------------------- parsing
def test_parse_failures_expected_failures_and_skips():
    out, code, to = sample("mix")
    r = tr.parse_native(out, code, to, (T1,))
    assert (r["outcome"], r["passed"], r["failed_count"], r["skipped"], r["expected_failures"], r["complete"]) == ("failed", 1, 2, 1, 1, True)
    assert set(r["failed"]) == {f"{T1}:test_bad", f"{T1}:test_bad2"} and r["targets_seen"] == [T1]


def test_collection_error_zero_tests_timeout_malformed_and_missing_summary():
    assert tr.parse_native(*sample("coll"), ("sympy/crypto/tests/test_zz_coll.py",))["outcome"] == "collection_error"
    r = tr.parse_native(*sample("empty"), ("sympy/crypto/tests/test_zz_empty.py",))
    assert r["outcome"] == "not_executed" and r["passed"] == 0  # exit 0 with zero executed tests is never verified
    assert tr.parse_native(*sample("missing"), ("sympy/crypto/tests/test_zz_nonexistent.py",))["outcome"] == "not_executed"
    t = tr.parse_native(*sample("sleep"), ("sympy/crypto/tests/test_zz_sleep.py",))
    assert t["outcome"] == "timed_out" and t["executed"] is None and t["passed_known"] is False  # unknown stays unknown, not zero
    assert tr.parse_native("garbage", 0, False, (T1,))["outcome"] == "unparseable"
    assert tr.parse_native("Traceback (most recent call last):\nboom", 1, False, (T1,))["outcome"] == "environment_error"
    assert tr.parse_native("tests finished: 3 passed, 9 wibbles, in 0.1 seconds", 0, False, (T1,))["outcome"] == "unparseable"
    assert tr.parse_native("tests finished: 1 passed, 1 failed, in 0.1 seconds", 0, False, (T1,))["outcome"] != "passed"  # exit 0 contradicts failures


def test_exit_zero_alone_is_not_success_and_all_targets_must_run():
    out, code, to = sample("multi")
    assert tr.parse_native(out, code, to, (T1, "sympy/crypto/tests/test_crypto.py"))["failed_count"] == 2
    ok = "sympy/crypto/tests/test_crypto.py[3] ...  [OK]\n tests finished: 3 passed, in 0.1 seconds"
    assert tr.parse_native(ok, 0, False, ("sympy/crypto/tests/test_crypto.py",))["outcome"] == "passed"
    assert tr.parse_native(ok, 0, False, ("sympy/crypto/tests/test_crypto.py", "sympy/crypto/tests/test_other.py"))["outcome"] == "unparseable"


def test_pytest_strict_parser():
    assert tr.parse_pytest_strict("....\n106 passed, 1 skipped, 1 xfailed in 2.86s", 0, False, ("a.py",))["expected_failures"] == 1
    assert tr.parse_pytest_strict("x", 0, False, ())["outcome"] == "unparseable"
    assert tr.parse_pytest_strict("collected 0 items", 5, False, ())["outcome"] == "not_executed"
    r = tr.parse_pytest_strict("ERROR a.py - AttributeError\n!!! Interrupted: 1 error during collection !!!", 2, False, ())
    assert r["outcome"] == "environment_error" and r["errors"] == ["COLLECTION_ERROR"]
    f = tr.parse_pytest_strict("FAILED a.py::t - assert\n1 failed, 2 passed in 0.1s", 1, False, ())
    assert f["outcome"] == "failed" and f["failed"] == ["a.py::t"]
    assert tr.parse_pytest_strict("", None, True, ())["outcome"] == "timed_out"


def test_failure_identifier_comparison_is_stable():
    b = tr.parse_native(*sample("mix"), (T1,))
    c = tr.parse_native(*sample("mix"), (T1,))
    assert sorted(set(c["failed"]) - set(b["failed"])) == []  # identical failures are pre-existing, not new


# ---------------------------------------------------------------- infrastructure protection and path attacks
def test_candidate_modifying_runner_infrastructure_is_rejected_without_execution(tmp_path):
    snap = make_snapshot(tmp_path / "s")
    cand = make_snapshot(tmp_path / "c")
    p, _ = tr.select_profile(FakeBackend([SIG]), snap, [T1], IMG)
    (cand / "bin/test").write_text("#!/usr/bin/env python\nimport sympy\nok = sympy.test(*args)  # tampered\n")
    be = FakeBackend([sample("mix")])
    res, rec = tr.run_profile(be, p, cand, [T1], snapshot=snap, timeout_s=5)
    assert res["errors"] == ["RUNNER_INFRASTRUCTURE_MODIFIED"] and rec["classification"] == "infrastructure_failure" and be.calls == []
    (cand / "bin/test").write_text((snap / "bin/test").read_text())
    (cand / "sympy/utilities/runtests.py").write_text("def test():\n    return True\n")
    assert tr.infra_unchanged(p, cand) == ["sympy/utilities/runtests.py"]


@pytest.mark.parametrize("bad", ["../etc/passwd.py", "/etc/passwd", "-x", "sympy/crypto/tests/test_crypto.py; rm -rf /", "sympy/crypto/tests/test_crypto.py --pdb", "sympy/crypto/tests/conftest.py", "sympy/../bin/test", "bin/test", ""])
def test_target_validation_rejects_attacks(tmp_path, bad):
    make_snapshot(tmp_path)
    with pytest.raises(tr.RunnerError):
        tr.validate_targets(tmp_path, [bad])


def test_symlink_and_escape_targets_rejected(tmp_path):
    snap = make_snapshot(tmp_path / "s")
    outside = tmp_path / "outside_test.py"
    outside.write_text("x")
    (snap / "sympy/crypto/tests/test_link.py").symlink_to(outside)
    with pytest.raises(tr.RunnerError, match="symlink"):
        tr.validate_targets(snap, ["sympy/crypto/tests/test_link.py"])
    (snap / "linkdir").symlink_to(tmp_path)
    (tmp_path / "test_in_outside.py").write_text("x")
    with pytest.raises(tr.RunnerError):
        tr.validate_targets(snap, ["linkdir/test_in_outside.py"])
    with pytest.raises(tr.RunnerError):
        tr.validate_targets(snap, ["a/test_a.py"] * 4)
    with pytest.raises(tr.RunnerError):
        tr.validate_targets(snap, [])


def test_symlinked_native_entry_is_not_a_marker(tmp_path):
    snap = make_snapshot(tmp_path / "s", marker=False)
    (snap / "bin").mkdir()
    real = tmp_path / "evil"
    real.write_text("#!/usr/bin/env python\nsympy.test(")
    (snap / "bin/test").symlink_to(real)
    (snap / "sympy/utilities").mkdir(parents=True)
    (snap / "sympy/utilities/runtests.py").write_text("x")
    assert tr.native_marker(snap) is None


def test_argv_is_a_fixed_array_with_validated_targets_only(tmp_path):
    snap = make_snapshot(tmp_path)
    p, _ = tr.select_profile(FakeBackend([SIG]), snap, [T1], IMG)
    be = FakeBackend([sample("mix")])
    res, rec = tr.run_profile(be, p, snap, ["sympy/crypto/tests/test_crypto.py; id"], snapshot=snap, timeout_s=5)
    assert res["errors"] == ["TARGET_REJECTED"] and be.calls == [] and not any(a in p.argv_prefix for a in ("sh", "bash", "-c"))


def test_excerpt_is_sanitized_and_bounded():
    t = tr.sanitize_excerpt("x" * 5000 + " File /Users/someone/x.py sk-abcdefghijklmnop Bearer abcdef12345 /workspace/sympy/a.py")
    assert "/Users/" not in t and "sk-abcdefgh" not in t and "[ws]/sympy" in t and len(t) <= tr.MAX_EXCERPT
    _ = os


def test_agent_routes_public_tests_through_frozen_profile_and_keeps_policy_gate(tmp_path):
    from patchproof.prospective_exec.agent import ProspectiveRepairAgent

    snap = make_snapshot(tmp_path)
    p, _ = tr.select_profile(FakeBackend([SIG]), snap, [T1], IMG)
    events = []

    class Ex:
        backend = FakeBackend([sample("mix")])

        def __init__(self, allowed=True):
            self.allowed = allowed

        def _gate(self, req):
            events.append(("gate", req.action_type if hasattr(req, "action_type") else None))
            return SimpleNamespace(allowed=self.allowed, reason_code="DENY_X")

        def _root(self, which):
            return snap

        def _done(self, req, d, t0, outcome, **kw):
            events.append(("done", outcome, kw["test_exit_code"]))

    a = object.__new__(ProspectiveRepairAgent)
    a.profile, a.snapshot_dir, a.test_records = p, snap, []
    a.case, a.limits, a._tool = SimpleNamespace(instance_id="c"), SimpleNamespace(public_test_timeout_s=5), lambda: None
    a.ex = Ex()
    r = a._run_tests("snapshot", [T1])
    assert r["outcome"] == "failed" and len(a.test_records) == 1 and a.test_records[0]["runner"] == "sympy_native" and events[0][0] == "gate" and events[-1][0] == "done"
    assert Ex.backend.calls[0][0][:3] == ["python", "bin/test", "-C"]
    a.ex = Ex(allowed=False)
    blocked = a._run_tests("candidate", [T1])
    assert blocked["outcome"] == "blocked" and blocked["passed_known"] is False and len(Ex.backend.calls) == 1  # policy denial never reaches the backend
