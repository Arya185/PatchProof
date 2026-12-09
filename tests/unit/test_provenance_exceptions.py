"""Phase 8.15: the historical security source-provenance exception is recorded without altering the historical evidence entry."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MAN = json.loads((ROOT / "evidence/MANIFEST.json").read_text())["files"]
DER = "evidence/security/security_validation.json"
REC = json.loads((ROOT / "evidence/provenance_exceptions.json").read_text())["exceptions"][0]


def sha(p: str) -> str:
    return hashlib.sha256((ROOT / p).read_bytes()).hexdigest()


def test_historical_entry_is_unchanged_and_the_exception_is_registered_separately():
    hist = next(e for e in MAN if e["derivative"] == DER)
    assert hist["sources"][0]["sha256"] == REC["original_expected_source_sha256"] == "f1a5a5791e6c7f2cb769a68d0f462092a5e12fe66e8435c0ac18ecb2fd300664"
    assert hist["derivative_sha256"] == REC["published_derivative_sha256"] == sha(DER)
    reg = next(e for e in MAN if e["derivative"] == "evidence/provenance_exceptions.json")
    assert reg["derivative_sha256"] == sha("evidence/provenance_exceptions.json") and reg is not hist


def test_record_states_mismatch_and_derivative_integrity_separately():
    assert REC["original_source_verification_status"].startswith("MISMATCH") and REC["derivative_verification_status"].startswith("VERIFIED")
    assert REC["original_expected_source_sha256"] != REC["current_observed_source_sha256"]
    assert REC["original_content_preserved_in_derivative"] is True and "not reconstructed" in REC["original_source_verification_status"]
    assert REC["aggregate_security_outcomes_identical"] is True and REC["observed_differences"]["differing_summary_fields"] == ["duration_s"]
    assert (REC["observed_differences"]["original_duration_s"], REC["observed_differences"]["current_duration_s"]) == (5.3, 5.7)
    assert "Derivative integrity" in REC["distinction"] and "source provenance" in REC["distinction"]
    assert REC["outcome_summary"]["total_tests"] == 37 and REC["outcome_summary"]["prohibited_operations_executed"] == 0


def test_current_source_digest_matches_when_the_local_original_exists():
    src = ROOT / REC["source_artifact"]
    if not src.exists():
        pytest.skip("private security source not present (expected on a fresh clone)")
    assert sha(REC["source_artifact"]) == REC["current_observed_source_sha256"]


def test_record_is_publication_safe():
    t = (ROOT / "evidence/provenance_exceptions.json").read_text()
    for bad in ("/Users/", "/private/", "/var/folders", "sk-", "Bearer "):
        assert bad not in t
