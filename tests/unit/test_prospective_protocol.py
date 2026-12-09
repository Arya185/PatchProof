"""Phase 8.8: frozen prospective-evaluation protocol integrity and leakage checks (offline, no inference)."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
P = ROOT / "prospective"
MANIFEST = json.loads((P / "protocol/prospective-eval-0.9.json").read_text())
REGISTRY = json.loads((P / "registry/case_registry.json").read_text())
USED = {"sympy__sympy-20590", "sympy__sympy-18199", "sympy__sympy-12419"}
FORBIDDEN = ["patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS", "hints_text", "gold", "diff --git", "@@ -"]


def _digest(m: dict) -> str:
    body = {k: v for k, v in m.items() if k not in ("sha256", "digest_rule")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def test_manifest_digest_matches_file_and_content():
    assert _digest(MANIFEST) == MANIFEST["sha256"] == (P / "protocol/prospective-eval-0.9.sha256").read_text().strip()


def test_registry_digest_bound_to_manifest():
    assert hashlib.sha256((P / "registry/case_registry.json").read_bytes()).hexdigest() == MANIFEST["case_selection"]["registry_sha256"]


def test_pool_is_three_primary_three_ordered_reserve_and_fresh():
    cases = REGISTRY["cases"]
    assert [c["role"] for c in cases] == ["PRIMARY"] * 3 + ["RESERVE"] * 3
    assert [c["rank"] for c in cases if c["role"] == "RESERVE"] == [1, 2, 3]
    ids = [c["instance_id"] for c in cases]
    assert len(set(ids)) == 6 and not set(ids) & USED
    assert MANIFEST["case_selection"]["primary"] == ids[:3] and MANIFEST["case_selection"]["reserve_order"] == ids[3:]


def test_cases_meet_size_and_status_rules():
    for c in REGISTRY["cases"]:
        assert c["baseline_python_lines"] > 50_000 and len(c["base_commit"]) == 40 and c["status"] == "UNEXECUTED"


def test_no_evaluator_only_content_in_public_artifacts():
    for f in (P / "registry/case_registry.json", P / "feasibility_report.json", P / "protocol/prospective-eval-0.9.json"):
        data = json.loads(f.read_text())
        keys = set()

        def walk(o):
            if isinstance(o, dict):
                keys.update(o)
                [walk(v) for v in o.values()]
            elif isinstance(o, list):
                [walk(v) for v in o]

        walk(data)
        assert not keys & {"patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS", "hints_text"}, f.name
        text = f.read_text()
        assert "diff --git" not in text and "@@ -" not in text


def test_replacement_rules_forbid_outcome_based_swaps():
    r = MANIFEST["exclusion_and_replacement"]
    assert any("model failed" in x for x in r["replacement_forbidden_for"]) and any("ECV abstained" in x for x in r["replacement_forbidden_for"])


def test_linked_protocol_digests_still_current():
    link = MANIFEST["linked_protocols"]
    assert link["historical_ecv"]["manifest_sha256"] == json.loads((ROOT / "results/active_protocol.json").read_text())["manifest_sha256"]
    for key, rel in (("successor_compat", "src/patchproof/compat_next/protocol_manifest_0_8.sha256"), ("successor_budget", "src/patchproof/budget_next/protocol_manifest_0_7.sha256")):
        assert link[key]["manifest_sha256"] == (ROOT / rel).read_text().split()[0]


def test_builder_is_write_once():
    spec = importlib.util.spec_from_file_location("bpp", ROOT / "scripts/build_prospective_protocol.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with pytest.raises(FileExistsError):
        mod.write_once(P / "protocol/prospective-eval-0.9.json", b"x")
    assert mod.SAFE_COLUMNS and not set(mod.SAFE_COLUMNS) & set(mod.FORBIDDEN_COLUMNS)


def test_unavailable_measurements_are_not_zero():
    assert "NOT_RUN" in MANIFEST["metric_rules"] and "never zero" in MANIFEST["metric_rules"]
    assert json.loads((P / "feasibility_report.json").read_text())["paid_inference_in_phase_8_8"] == 0
