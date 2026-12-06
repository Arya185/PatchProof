import json

import pytest

from patchproof.errors import EvaluationError
from patchproof.evaluation.harness import (
    HeldOutResult,
    InfraValidationResult,
    SWEBenchAdapter,
    deterministic_run_id,
)


def test_run_ids_reproducible_and_distinct():
    a = deterministic_run_id("gold", "sympy__sympy-1", "gold", "ds", "3.0.17")
    assert a == deterministic_run_id("gold", "sympy__sympy-1", "gold", "ds", "3.0.17")
    assert a != deterministic_run_id("gold", "sympy__sympy-2", "gold", "ds", "3.0.17")
    assert a != deterministic_run_id("cand", "sympy__sympy-1", "gold", "ds", "3.0.17")


def test_command_uses_pinned_legacy_flags_and_no_task_repo(tmp_path):
    cmd = SWEBenchAdapter(tmp_path)._command("sympy__sympy-1", "gold", "rid")
    assert "--task-repo" not in cmd and "--task_repo" not in cmd
    assert cmd[cmd.index("--max_workers") + 1] == "1" and cmd[cmd.index("--namespace") + 1] == ""
    assert cmd[cmd.index("--dataset_name") + 1] == "SWE-bench/SWE-bench_Verified"
    assert cmd[cmd.index("--predictions_path") + 1] == "gold"


def test_wrong_swebench_version_refused(tmp_path):
    with pytest.raises(EvaluationError, match="expected pinned"):
        SWEBenchAdapter(tmp_path, expected_version="0.0.0").run_gold("sympy__sympy-1")


def test_report_parsing_reads_only_ids(tmp_path):
    rep = tmp_path / "gold.rid.json"
    rep.write_text(json.dumps({"resolved_ids": ["a"], "unresolved_ids": ["b"], "error_ids": ["c"]}))
    st = SWEBenchAdapter._status_from_report
    assert st(tmp_path, "gold", "rid", "a") == "resolved"
    assert st(tmp_path, "gold", "rid", "b") == "unresolved"
    assert st(tmp_path, "gold", "rid", "c") == "error"
    assert st(tmp_path, "gold", "rid", "zzz") == "error"
    assert st(tmp_path, "gold", "missing", "a") == "error"


def test_infra_and_heldout_results_are_distinct_and_leak_nothing():
    infra, held = InfraValidationResult(), HeldOutResult()
    assert infra.kind != held.kind and held.agent_feedback() is None
    fields = set(infra.__dataclass_fields__) | set(held.__dataclass_fields__)
    assert not fields & {"log", "traceback", "tests", "fail_to_pass", "patch", "test_names"}
