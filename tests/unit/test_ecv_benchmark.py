import json

from patchproof.benchmark.comparison import compare
from patchproof.benchmark.conditions import ConditionResult, load_run_candidate, official_status
from patchproof.benchmark.metrics import decision_tally, rate
from patchproof.benchmark.reporting import write_artifacts


def cond(name, sha, **kw):
    base = dict(
        condition=name,
        case_id="c",
        run_id=name.lower(),
        candidate_sha256=sha,
        candidate_origin="historical_agent",
        prospective=True,
        public_decision="unverified",
        controller_version="phase2.1",
    )
    base.update(kw)
    return ConditionResult(**base)


def test_rates_never_divide_by_zero():
    assert rate(0, 0) is None and rate(1, 2) == 0.5
    t = decision_tally([])
    assert (
        t["false_acceptance_rate"] == {"value": None, "numerator": 0, "denominator": 0}
        and t["acceptance_coverage"]["value"] is None
    )


def test_tally_denominators_and_official_breakdown():
    e = [
        {"decision": "ACCEPT", "origin": "h", "official": "resolved"}, {"decision": "ACCEPT", "origin": "h", "official": "unresolved"},
        {"decision": "REJECT", "origin": "h", "official": "resolved"}, {"decision": "ABSTAIN", "origin": "h", "official": None},
        {"decision": "ACCEPT", "origin": "h", "official": "error"},
    ]  # fmt: skip
    t = decision_tally(e)
    assert (t["accept"], t["reject"], t["abstain"], t["graded"]) == (3, 1, 1, 3)
    assert (
        t["accepted_and_resolved"],
        t["accepted_but_unresolved"],
        t["rejected_but_resolved"],
    ) == (1, 1, 1)
    assert t["false_acceptance_rate"] == {
        "value": 0.5,
        "numerator": 1,
        "denominator": 2,
    }  # the 'error' case is not graded
    assert t["acceptance_coverage"]["denominator"] == 5 and "no significance" in t["note"]


def test_b1_vs_ecv_valid_only_for_identical_candidate_hash():
    b1, ecv = (
        cond("B1", "a" * 64),
        cond("ECV", "a" * 64, ecv_decision="REJECT", ecv_reasons=["BUG_NOT_FIXED"]),
    )
    c = compare(cond("B0", "b" * 64), b1, ecv, {"outcome": "passed"})
    assert c["verification_effect"]["valid"] and c["verification_effect"][
        "b1_existing_public_tests_only"
    ] == {"outcome": "passed"}
    assert "different candidates by construction" in c["retrieval_effect"]["interpretation"]
    bad = compare(None, b1, cond("ECV", "c" * 64, ecv_decision="ACCEPT"))
    assert (
        bad["verification_effect"]["valid"] is False
        and "INVALID" in bad["verification_effect"]["interpretation"]
    )
    mixed = compare(cond("B0", "b" * 64, controller_version="phase2"), b1, ecv)
    assert "NOT a controlled comparison" in mixed["retrieval_effect"]["warning"]
    retro = compare(None, b1, cond("ECV", "a" * 64, prospective=False, ecv_decision="ACCEPT"))
    assert any("RETROSPECTIVE" in x for x in retro["caveats"])


def test_load_run_candidate_checks_hash_and_reads_only_public_artefacts(tmp_path):
    import hashlib

    d = tmp_path / "r1"
    d.mkdir()
    patch = "diff --git a/x b/x\n"
    (d / "candidate.patch").write_text(patch)
    (d / "frozen.json").write_text(
        json.dumps(
            {"patch_sha256": hashlib.sha256(patch.encode()).hexdigest(), "publicly_verified": True}
        )
    )
    (d / "attempt_1.json").write_text(json.dumps({"report": {"targets": ["t/test_a.py"]}}))
    (d / "evaluation.json").write_text(json.dumps({"status": "resolved"}))
    ld = load_run_candidate(tmp_path, "r1")
    assert ld["patch"] == patch and ld["targets"] == ["t/test_a.py"]
    assert (
        official_status(tmp_path, "r1") == "resolved" and official_status(tmp_path, "nope") is None
    )
    (d / "candidate.patch").write_text("tampered")
    import pytest

    with pytest.raises(ValueError):
        load_run_candidate(tmp_path, "r1")


def test_artifacts_are_written_and_redacted(tmp_path):
    from patchproof.redact import register_secret

    register_secret("sk-sie-ARTIFACTSECRET123456")
    written = write_artifacts(
        tmp_path,
        manifest=None,
        report=None,
        comparison={"x": "sk-sie-ARTIFACTSECRET123456"},
        metrics={"m": 1},
        summary="# s sk-sie-ARTIFACTSECRET123456",
    )
    assert set(written) == {"comparison.json", "metrics.json", "summary.md"}
    assert all("ARTIFACTSECRET" not in f.read_text() for f in tmp_path.iterdir())
