"""Phase 9.5: finalist evidence builder (determinism, provenance, denominators, separation of authorized and incident usage) and the validation-isolation tool. Offline; no network, no Docker."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
LOCAL_ONLY_SOURCES = not (REPO / "product_data/jobs/job_5bfd5d5ac54fdca5").exists()  # the recorded job artifacts are local-only and not published
needs_local = pytest.mark.skipif(LOCAL_ONLY_SOURCES, reason="local-only recorded-job artifacts absent (public checkout): the committed finalist.json is verified through its manifest instead")


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _load("build_finalist_evidence", "scripts/build_finalist_evidence.py")
ISO = _load("validate_isolated", "scripts/validate_isolated.py")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if LOCAL_ONLY_SOURCES:
        pytest.skip("local-only sources absent")
    out = tmp_path_factory.mktemp("ff")
    B.sys.argv = ["x", str(out)]
    assert B.main() == 0
    return out


@needs_local
def test_builder_is_deterministic_and_matches_the_published_file(built, tmp_path):
    B.sys.argv = ["x", str(tmp_path)]
    B.main()
    assert (built / "finalist.json").read_bytes() == (tmp_path / "finalist.json").read_bytes() and (built / "finalist_manifest.json").read_bytes() == (tmp_path / "finalist_manifest.json").read_bytes()
    pub = REPO / "dashboard/public/data/finalist.json"
    assert pub.read_bytes() == (built / "finalist.json").read_bytes()  # the published derivative is exactly what the builder produces from the verified sources


@needs_local
def test_every_source_is_allowlisted_and_digest_pinned(built):
    man = json.loads((built / "finalist_manifest.json").read_text())
    assert set(man["sources_sha256"]) == set(B.ALLOW)
    for rel, digest in man["sources_sha256"].items():
        assert hashlib.sha256((REPO / rel).read_bytes()).hexdigest() == digest
    assert not any("pytest" in r or "/tmp" in r for r in man["sources_sha256"])  # no temporary or incident-run output is a source
    assert [r for r in man["sources_sha256"] if "incident" in r] == ["evidence/finalist/phase9_2b/incident/accidental_phase9_2_rerun_budget_ledger.json"]
    assert man["finalist_json_sha256"] == hashlib.sha256((built / "finalist.json").read_bytes()).hexdigest()


def test_original_and_phase9_manifests_are_not_modified_by_the_builder():
    man = json.loads((REPO / "dashboard/public/data/finalist_manifest.json").read_text())
    assert man["preserved_parents"]["original_evidence_manifest_sha256"] == hashlib.sha256((REPO / "evidence/MANIFEST.json").read_bytes()).hexdigest()
    for name, rel in (("phase9_1", "evidence/finalist/MANIFEST.sha256"), ("phase9_2", "evidence/finalist/phase9_2/MANIFEST.sha256"), ("phase9_2b", "evidence/finalist/phase9_2b/MANIFEST.sha256"), ("phase9_3", "evidence/finalist/phase9_3/MANIFEST.sha256")):
        assert man["preserved_parents"][name] == (REPO / rel).read_text().strip()


@needs_local
def test_metrics_and_denominators(built):
    d = json.loads((built / "finalist.json").read_text())["groups"]
    assert d["g2"]["funnel"] == [["Non-test modules scanned", 856], ["Complete documentation examples", 28994], ["Eligible single-call examples", 3972], ["Grammar-compatible arguments", 621], ["Parser-compatible", 390]]
    assert d["g2"]["parser_compatible_percent"] == 1.35 and d["g2"]["classification"] == "STATIC CENSUS"
    assert d["g4"]["mutants"] == {"constructed": 8, "predeclared_exclusions": 2, "eligible": 6} and (d["g4"]["public_tests_detected"], d["g4"]["public_plus_documentation_detected"]) == (2, 5)
    e = d["g5"]["experiments"]
    assert (e["E2"]["specifications"], e["E2"]["failed_module_validation"], e["E2R"]["requests"], e["E2B"]["requests"], e["E2B"]["specifications"]) == (12, 12, 2, 18, 11)
    assert e["E2B"]["usable_oracles"] == {"v03": 2, "v04": 4} and e["E2B"]["incorrect_acceptances"] == {"count": 0, "of": 12}
    c = d["g6"]["conditions"]
    assert (c["B0"]["mrr"], c["B1"]["mrr"], c["B2"]["mrr"]) == (0.823, 0.882, 0.803) and (c["B0"]["recall5"], c["B1"]["recall5"], c["B2"]["recall5"]) == (0.875, 1.0, 0.917)
    assert d["g6"]["corpus"]["chunks"] == 1269 and d["g6"]["corpus"]["files"] == 73 and d["g6"]["candidate_pool"]["bm25_rank_one"] == 18


@needs_local
def test_authorized_and_unauthorized_usage_are_separate(built):
    r = json.loads((built / "finalist.json").read_text())["resources"]
    assert [x["credits"] for x in r["authorized"]] == [1417.0, 1866.0, 1346.0] and r["authorized_total"] == 4629.0 and r["unauthorized_incident"] == 1263.0 and r["total_including_incident"] == 5892.0
    assert r["authorized_total"] == sum(x["credits"] for x in r["authorized"]) and "not verified financial charges" in r["label"]


@needs_local
def test_published_data_has_no_host_paths_credentials_or_raw_outputs(built):
    t = (built / "finalist.json").read_text()
    assert not re.search(r"/Users/|/private/|/var/folders|sk-[A-Za-z0-9]{8,}|api[_-]?key|Bearer |\"content\"\s*:", t, re.I)
    assert "RECORDED REPLAY" in t and "EXPIRED" in t


def test_builder_fails_closed_on_a_cross_check_mismatch():
    with pytest.raises(SystemExit):
        B.need(False, "synthetic mismatch")


def test_isolation_profile_denies_network_credentials_and_historical_paths():
    p = ISO.profile((), Path("/tmp/x"))
    assert "(deny network*)" in p and 'network-outbound (remote ip "localhost:*")' in p
    assert "(allow network* (local ip" not in p  # that rule let outbound connects through in the first draft
    assert r"\.env" in p and f'(deny file-write* (subpath "{ISO.REPO}"))' in p
    for e in ISO.BLOCKED_ENTRYPOINTS:
        assert e in p
    env = ISO.clean_env(Path("/tmp/x"))
    assert not [k for k in env if any(t in k.upper() for t in ("KEY", "TOKEN", "SECRET", "SIE_", "LLM_"))] and env["PP_VALIDATION_ISOLATED"] == "1"


def test_recorded_isolation_verification_passed():
    v = json.loads((REPO / "evidence/finalist/phase9_5/isolation_verification.json").read_text())
    assert v["isolation_verified"] is True and not v["probe_leftover_files"] and not v["probe_results"]["credential_like_env_vars"]
    assert v["probe_results"]["connect_public_ip_443_TEST_NET"]["error"] == "PermissionError" and v["probe_results"]["loopback_http_fetch"]["result"] == "allowed"


def test_committed_finalist_json_matches_its_publication_manifest():
    """Works in a public checkout: the committed derivative must equal the digest in its separate manifest and carry the authorized/unauthorized split."""
    man = json.loads((REPO / "dashboard/public/data/finalist_manifest.json").read_text())
    body = (REPO / "dashboard/public/data/finalist.json").read_bytes()
    assert hashlib.sha256(body).hexdigest() == man["finalist_json_sha256"]
    d = json.loads(body)
    assert d["resources"]["authorized_total"] == 4629.0 and d["resources"]["unauthorized_incident"] == 1263.0 and d["resources"]["total_including_incident"] == 5892.0
    assert not re.search(r"/Users/|/private/|/var/folders|api[_-]?key|Bearer ", body.decode(), re.I)
