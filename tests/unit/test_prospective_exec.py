"""Phase 8.9 non-live validation. All providers are SCRIPTED; nothing here is live-model performance."""

import json
from pathlib import Path

import pytest

from patchproof.budget_next.controller import BudgetBlocked
from patchproof.budget_next.transport import GuardedLLM, RoleScopedSIE, guard_client
from patchproof.llm.client import LLMClient
from patchproof.prepare import snapshot_checksum
from patchproof.prospective_exec import (
    FreezeLedger,
    LedgerError,
    assert_evaluator_isolated,
    grading_may_start,
    new_budget,
    queue_for_grading,
    run_case,
    sha,
)
from patchproof.sie.client import SIEClient
from tests.budget.scripted_http import GEN, ScriptedHTTP

ROOT = Path(__file__).resolve().parents[2]
EXEC = ROOT / "prospective/execution"
H = sha(b"candidate")
ST = {"retrieval": 1}


def ledger(tmp_path, name="a"):
    return FreezeLedger(tmp_path / f"{name}.jsonl", name)


def good_stages(**over):
    s = {
        "protocol_verified": lambda: {}, "evidence_retrieved": lambda: {}, "constraints_extracted": lambda: {},
        "suite_frozen": lambda: {"outcome": "FROZEN", "suite_sha256": sha(b"suite")}, "candidate_generated": lambda: {"candidate_sha256": H},
        "public_tests_run": lambda: {"candidate_sha256": H, "outcome": "pass"}, "ecv_evaluated": lambda: {"candidate_sha256": H, "candidate_modified": False, "decision": "ABSTAIN"},
    }  # fmt: skip
    s.update(over)
    return s


def test_protocol_and_registry_integrity():
    assert (
        sha((ROOT / "prospective/registry/case_registry.json").read_bytes())
        == "5af693f4f59acf425ea43393e551c1275d7a9029ab0927e37d28d3fca0cd0038"
    )
    assert (
        ROOT / "prospective/protocol/prospective-eval-0.9.sha256"
    ).read_text().strip() == "30b31481f97f9d216bfc01eacec6703adc04a9f382f4cbe3681e9bad4dcc3b59"


def test_verification_freeze_precedes_candidate(tmp_path):
    L = ledger(tmp_path)
    for s in ("protocol_verified", "evidence_retrieved", "constraints_extracted"):
        L.record(s)
    with pytest.raises(LedgerError, match="requires suite_frozen"):
        L.record("candidate_generated", candidate_sha256=H)
    L.record(
        "suite_frozen", outcome="ABSTAIN"
    )  # absence of a suite is preserved, then B1 may proceed
    L.record("candidate_generated", candidate_sha256=H)


def test_candidate_hash_must_match_and_ecv_cannot_modify(tmp_path):
    with pytest.raises(LedgerError, match="differs"):
        run_case(
            "a",
            ledger(tmp_path),
            good_stages(
                ecv_evaluated=lambda: {
                    "candidate_sha256": sha(b"other"),
                    "candidate_modified": False,
                }
            ),
        )
    L2 = ledger(tmp_path, "b")
    for s, d in (
        ("protocol_verified", {}),
        ("evidence_retrieved", {}),
        ("constraints_extracted", {}),
        ("suite_frozen", {"outcome": "FROZEN"}),
        ("candidate_generated", {"candidate_sha256": H}),
        ("public_tests_run", {"candidate_sha256": H}),
    ):
        L2.record(s, **d)
    with pytest.raises(LedgerError, match="differs"):
        L2.record("ecv_evaluated", candidate_sha256=sha(b"x"), candidate_modified=False)
    with pytest.raises(LedgerError, match="must not modify"):
        L2.record("ecv_evaluated", candidate_sha256=H, candidate_modified=True)
    L2.record("ecv_evaluated", candidate_sha256=H, candidate_modified=False)


def test_no_overwrite_and_chain(tmp_path):
    L = ledger(tmp_path)
    assert run_case("a", L, good_stages()) == "FINALIZED"
    with pytest.raises(LedgerError, match="no overwrite"):
        L.record("candidate_generated", candidate_sha256=H)
    assert all(b["prev"] == a["row_sha256"] for a, b in zip(L.rows, L.rows[1:], strict=False))


def test_failures_and_abstentions_are_recorded_not_dropped(tmp_path):
    def boom():
        raise TimeoutError("x")

    L = ledger(tmp_path)
    assert run_case("a", L, good_stages(candidate_generated=boom)) == "FAILED_candidate_generated"
    assert [r["status"] for r in L.rows][-1] == "FAILED" and not L.done("ecv_evaluated")
    L2 = ledger(tmp_path, "b")
    assert (
        run_case("b", L2, good_stages(ecv_evaluated=boom)) == "FINALIZED"
    )  # candidate artifacts preserved even if ECV evaluation failed
    assert any(r["stage"] == "ecv_evaluated" and r["status"] == "FAILED" for r in L2.rows)
    L3 = ledger(tmp_path, "c")
    run_case("c", L3, good_stages(suite_frozen=lambda: {"outcome": "ABSTAIN"}))
    assert L3.done("suite_frozen")["outcome"] == "ABSTAIN" and L3.done("candidate_generated")


def test_grading_isolated_until_campaign_finalized(tmp_path):
    a, b = ledger(tmp_path, "a"), ledger(tmp_path, "b")
    run_case("a", a, good_stages())
    cand = tmp_path / "cand.patch"
    cand.write_bytes(b"candidate")
    assert grading_may_start([a, b]) is False
    queued = queue_for_grading(a, [a, b], cand)
    assert queued["grading_started"] is False and queued["campaign_finalized"] is False
    cand.write_bytes(b"tampered")
    with pytest.raises(LedgerError):
        queue_for_grading(ledger(tmp_path, "z"), [a], cand)
    run_case(
        "b", b, good_stages(candidate_generated=lambda: (_ for _ in ()).throw(RuntimeError("fail")))
    )
    assert grading_may_start([a, b]) is True  # a recorded failure is a final outcome


def test_evaluator_isolation(tmp_path):
    repo = tmp_path / "repo"
    ev = tmp_path / "ev"
    repo.mkdir()
    ev.mkdir()
    assert_evaluator_isolated(ev, repo, [repo / "workspaces"])
    with pytest.raises(LedgerError):
        assert_evaluator_isolated(repo / "inside", repo, [])
    with pytest.raises(LedgerError):
        assert_evaluator_isolated(ev, repo, [tmp_path])  # mount that contains the evaluator dir


def test_baseline_snapshots_unchanged_and_public_report_clean():
    rep = json.loads((EXEC / "environment_readiness_snapshots.json").read_text())
    assert len(rep["cases"]) == 3
    for c in rep["cases"]:
        snap = ROOT / "workspaces/prospective_0_9" / c["instance_id"] / "snapshot"
        digest, n = snapshot_checksum(snap)
        assert (
            digest == c["snapshot_sha256"]
            and n == c["snapshot_files"]
            and not list(snap.rglob(".git"))
        )
        assert (
            c["private_text_hits_in_public_artifacts"] == 0
            and c["evaluator_record"]["values_printed"] is False
        )
    text = "".join(p.read_text() for p in EXEC.rglob("*.json"))
    assert "diff --git" not in text and 'FAIL_TO_PASS":' not in text and '"patch":' not in text


def test_budget_is_shared_across_components_and_blocks_before_transport():
    http = ScriptedHTTP()
    ctl = new_budget()
    raw = LLMClient(
        api_key="k",
        base_url="http://scripted.invalid",
        model=GEN,
        session=http,
        sleep=lambda s: None,
    )
    sie = SIEClient(
        api_key="k",
        base_url="http://scripted.invalid",
        session=http,
        sleep=lambda s: None,
        backoff_base_s=0.0,
    )
    guard_client(raw._t, ctl)
    guard_client(sie, ctl)
    llm, _ = GuardedLLM(raw, ctl, raw), RoleScopedSIE(sie, ctl)
    msgs = [{"role": "system", "content": "repair agent"}, {"role": "user", "content": "u"}]
    for _ in range(20):
        llm.chat(
            msgs, max_tokens=64
        )  # repair, verification preparation and extraction draw on the SAME 20 logical generations
    n = len(http.calls)
    with pytest.raises(BudgetBlocked):
        llm.chat(msgs, max_tokens=64)
    assert len(http.calls) == n and ctl.s.logical_gen == 20
