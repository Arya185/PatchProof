"""Phase 9.2 harness guards: the frozen protocol verifies, a tampered protocol blocks paid execution BEFORE any provider call, and no network is used."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

EXP = Path(__file__).resolve().parents[2] / "experiments" / "finalist_oracle_eval"
sys.path.insert(0, str(EXP))


def _p92():
    """Load THIS phase's protocol module by path: several experiment directories each define a module named `protocol`, and a name clash once let the tamper test below reach a real paid run."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("protocol_phase9_2", EXP / "protocol.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_frozen_protocol_verifies_and_pins_inputs():
    protocol = _p92()

    v = protocol.verify()
    assert v["ok"]
    m = json.loads(protocol.MANIFEST.read_text())
    assert m["e3"]["decision"].startswith("NOT EXECUTED") and m["budgets"]["logical_generation_requests"] == 24 and m["budgets"]["http_attempts_incl_metadata_and_retries"] == 36
    assert m["digests"]["phase9_1_finalist_manifest_sha256"] and m["digests"]["version_manifest_0_4_sha256"]


def test_tampered_protocol_refuses_paid_execution_before_any_request(tmp_path, monkeypatch, capsys):
    import e2

    protocol = _p92()
    assert Path(protocol.__file__).resolve() == (EXP / "protocol.py").resolve()
    monkeypatch.setitem(sys.modules, "protocol", protocol)  # e2.paid() does `import protocol` at call time
    import patchproof.config as cfg
    import patchproof.llm.client as llmc

    def _no_network(*a, **k):
        raise AssertionError("this test must never reach a provider: paid execution must be refused first")

    monkeypatch.setattr(llmc, "LLMClient", _no_network)
    monkeypatch.setattr(cfg, "Settings", _no_network)
    copy = tmp_path / "protocol_manifest.json"
    shutil.copy(protocol.MANIFEST, copy)
    shutil.copy(protocol.MANIFEST.with_suffix(".sha256"), copy.with_suffix(".sha256"))
    copy.write_text(copy.read_text().replace('"max_tokens_per_request": 640', '"max_tokens_per_request": 6400'))
    monkeypatch.setattr(protocol, "MANIFEST", copy)
    assert e2.paid(tmp_path / "out.json") == 3
    assert "REFUSED" in capsys.readouterr().out and not (tmp_path / "out.json").exists()


def test_e2_conditions_use_identical_inputs_and_native_controllers():
    import e2
    import e2_fixtures as G

    a, b = G.build("G2_documentation_example"), G.build("G2_documentation_example")
    assert [x.text for x in a[0]] == [x.text for x in b[0]] and e2.CONTROLLERS["P0"].PROTOCOL != e2.CONTROLLERS["P1"].PROTOCOL
    assert e2.LIMITS["logical_generation"] == 24 and e2.LIMITS["http_attempts"] == 36 and e2.LIMITS["input_tokens"] == 60_000 and e2.LIMITS["output_tokens"] == 12_000 and e2.LIMITS["max_retries_per_request"] == 1
    assert len(e2.PLAN) * 2 * 2 * e2.MAX_TOKENS <= 12_000 and len(e2.PLAN) * 2 * 2 <= 24


def test_unsupported_reply_parsing():
    import e2

    t, u, bad = e2.parse_reply('{"tests": [], "unsupported_constraints": [{"constraint_id": "con_x", "reason": "r"}]}')
    assert t == [] and u[0]["constraint_id"] == "con_x" and bad is None
    assert e2.parse_reply("not json at all")[2] is not None


def test_budget_controller_blocks_before_dispatch_beyond_limits():
    import e2

    from patchproof.budget_next.controller import BudgetBlocked, BudgetController, Limits

    c = BudgetController(Limits(**e2.LIMITS))
    for _ in range(24):
        c.begin_logical("generation", "verifier")
    with pytest.raises(BudgetBlocked):
        c.begin_logical("generation", "verifier")
