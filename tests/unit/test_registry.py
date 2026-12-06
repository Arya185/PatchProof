import json
from pathlib import Path

import pytest

from patchproof.errors import RegistryError
from patchproof.registry import load_registry

SHA = "a" * 40


def rec(i="sympy__sympy-1", **kw):
    base = {
        "instance_id": i, "repo": "sympy/sympy", "base_commit": SHA, "version": "1.0",
        "problem_statement": "bug", "datasets": ["verified", "lite"],
    }  # fmt: skip
    base.update(kw)
    return base


def write(tmp: Path, manifest, singles=None):
    (tmp / "manifest.json").write_text(json.dumps(manifest))
    for r in singles if singles is not None else manifest:
        d = tmp / r["instance_id"]
        d.mkdir(exist_ok=True)
        (d / "case.json").write_text(json.dumps(r))
    return tmp


def test_real_public_cases_validate():
    reg = load_registry(Path(__file__).resolve().parents[2] / "cases")
    assert set(reg) == {"sympy__sympy-20590", "sympy__sympy-12419", "sympy__sympy-18199"}
    assert reg["sympy__sympy-20590"].base_commit == "cffd4e0f86fefd4802349a9f9b19ed70934ea354"


def test_valid_synthetic(tmp_path):
    assert list(load_registry(write(tmp_path, [rec()]))) == ["sympy__sympy-1"]


def test_duplicate_case_rejected(tmp_path):
    with pytest.raises(RegistryError, match="duplicate"):
        load_registry(write(tmp_path, [rec(), rec()]))


@pytest.mark.parametrize("field", ["patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS"])
def test_private_field_rejected_in_manifest(tmp_path, field):
    with pytest.raises(RegistryError, match="private fields"):
        load_registry(write(tmp_path, [{**rec(), field: "x"}], singles=[rec()]))


def test_private_field_rejected_in_case_json(tmp_path):
    write(tmp_path, [rec()])
    (tmp_path / "sympy__sympy-1" / "case.json").write_text(json.dumps({**rec(), "patch": "diff"}))
    with pytest.raises(RegistryError, match="private fields"):
        load_registry(tmp_path)


@pytest.mark.parametrize(
    "kw",
    [
        {"base_commit": "abc"},
        {"base_commit": "G" * 40},
        {"base_commit": "A" * 40},
        {"instance_id": "bad id"},
        {"repo": "nope"},
        {"problem_statement": "   "},
        {"datasets": []},
        {"datasets": ["bogus"]},
        {"repo": "other/repo"},
    ],
)
def test_field_validation(tmp_path, kw):
    r = rec(**kw)
    with pytest.raises(RegistryError):
        load_registry(
            write(tmp_path, [r], singles=[r]) if "instance_id" not in kw else _bad_id(tmp_path, r)
        )


def _bad_id(tmp_path, r):
    (tmp_path / "manifest.json").write_text(json.dumps([r]))
    return tmp_path


def test_manifest_case_disagreement(tmp_path):
    write(tmp_path, [rec()])
    (tmp_path / "sympy__sympy-1" / "case.json").write_text(json.dumps(rec(base_commit="b" * 40)))
    with pytest.raises(RegistryError, match="disagree"):
        load_registry(tmp_path)


def test_unlisted_case_rejected(tmp_path):
    write(tmp_path, [rec()])
    d = tmp_path / "sympy__sympy-2"
    d.mkdir()
    (d / "case.json").write_text(json.dumps(rec("sympy__sympy-2")))
    with pytest.raises(RegistryError, match="absent from manifest"):
        load_registry(tmp_path)


def test_missing_file_and_bad_json(tmp_path):
    with pytest.raises(RegistryError, match="missing"):
        load_registry(tmp_path)
    (tmp_path / "manifest.json").write_text("{")
    with pytest.raises(RegistryError, match="invalid JSON"):
        load_registry(tmp_path)


def test_registry_never_opens_private_dir():
    src = (Path(__file__).resolve().parents[2] / "src/patchproof/registry.py").read_text()
    assert "evaluator_private" not in src and "evaluation.json" not in src
