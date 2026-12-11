"""Offline census: static only, deterministic, exclusion rules, digest check. Newly constructed tiny snapshot; no execution, no inference."""

from __future__ import annotations

from pathlib import Path

import pytest

from patchproof.ecv_next4 import census

DOC = '''"""Module doc.

The slugify helper is documented.
"""


def clamp(v, lo, hi):
    """Clamp v.

    >>> clamp(15, 0, 10)
    10
    >>> clamp(1, 0, 10) + 1
    2
    >>> x = clamp(1, 0, 10)
    >>> clamp(lo=0, v=1, hi=2)
    1
    >>> clamp(Symbol('x'), 0, 1)
    x
    >>> clamp(1, 0, 2)
    ...
    """
    return v


def helper(v):
    """>>> helper(2)
    2.5
    """
    return v
'''


def _snap(root: Path) -> Path:
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "a.py").write_text(DOC)
    (root / "pkg" / "tests").mkdir()
    (root / "pkg" / "tests" / "test_a.py").write_text(DOC)
    (root / "pkg" / "conftest.py").write_text(DOC)
    (root / "docs").mkdir()
    (root / "docs" / "g.rst").write_text("Guide\n\n>>> clamp(3, 0, 10)\n3\n")
    return root


def test_funnel_counts_exclusions_and_sums(tmp_path):
    r = census.run(_snap(tmp_path))
    c = r["counts"]
    assert c["py_files_excluded_as_tests"] == 2 and c["raw"]["py_modules_scanned"] == 1 and r["no_execution"] and r["model_calls"] == 0
    e = c["python_docstring_examples"]
    assert e["examples"] == 7 and e["accepted_by_parser"] == 2 and e["accepted_callable_defined_in_same_module"] == 2  # clamp and helper are both top-level defs
    assert e["with_expected_output"] == 5
    assert sum(e["reject_codes"].values()) == e["examples"] - e["accepted_by_parser"]
    assert e["structure_ok_one_prompt_one_output_line"] >= e["single_expression"] >= e["eligible_single_call_plain_name"] >= e["grammar_compatible_arguments"] >= e["accepted_by_parser"]
    assert c["doc_file_examples"]["accepted_by_parser"] == 1 and c["doc_file_examples"]["accepted_callable_defined_in_same_module"] == 0


def test_deterministic_and_digest_checked_and_never_executes(tmp_path):
    s = _snap(tmp_path / "s")
    (s / "pkg" / "boom.py").write_text('import os\nos.system("touch ' + str(tmp_path / "canary") + '")\n"""x"""\n')
    a, b = census.run(s), census.run(s)
    assert a["result_digest_sha256"] == b["result_digest_sha256"] and not (tmp_path / "canary").exists()
    with pytest.raises(SystemExit):
        census.run(s, "0" * 64)
    assert census.run(s, a["snapshot"]["sha256"])["snapshot"]["digest_verified_against"] == a["snapshot"]["sha256"]


def test_legacy_prose_units_use_the_authoritative_matchers(tmp_path):
    s = tmp_path / "s"
    (s / "p").mkdir(parents=True)
    (s / "p" / "m.py").write_text('def f():\n    """slugify("Hello World") returns "hello-world".\n\n    Other text.\n    """\n')
    pr = census.run(s)["legacy_prose_rules"]
    assert pr["line"]["supported_by_any_rule"] == 1 and pr["sentence"]["supported_by_rule"] == {"explicit_example": 1}
