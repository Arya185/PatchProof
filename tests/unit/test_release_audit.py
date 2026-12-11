"""Phase 9.6A: release-audit and claim-audit tooling behave as specified (classification, sensitive patterns, qualified-claim detection)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


RA = _load("release_audit_mod", "scripts/release_audit.py")
CA = _load("claim_audit_mod", "scripts/claim_audit.py")


def test_classification_covers_public_local_and_private_files():
    c = lambda p: RA.CLASSES[RA.classify(p)[0]]  # noqa: E731
    assert c("src/patchproof/ecv_next4/docexample.py") == "public implementation" and c("tests/unit/test_ecv_next4.py") == "public test" and c("experiments/finalist_oracle_eval/e1.py") == "public experiment harness"
    assert c("evidence/finalist/phase9_3/analysis.json") == "public sanitized evidence" and c("docs/FINALIST_RELEASE_NOTES.md") == "public documentation" and c("dashboard/src/Present.tsx") == "public dashboard asset" and c("dashboard/src/research/finalistLogic.test.ts") == "public test"
    assert c("dashboard/dist-offline/index.html") == "local-only artifact" and c("dashboard/node_modules/x/y.js") == "local-only artifact" and c("src/patchproof/__pycache__/a.pyc") == "local-only artifact"
    assert c(".env") == "excluded private or sensitive artifact" and c("product_data/jobs/job_x/api_job.json") == "excluded private or sensitive artifact" and c("workspaces/a/snapshot/x.py") == "excluded private or sensitive artifact"
    assert c("evidence/finalist/phase9_5/validation_outputs/first_attempt_log_isolation_blocked_dotenv_read.txt") == "local-only artifact"


def test_sensitive_patterns_detect_real_leaks_and_ignore_clean_text():
    pats = {k: re.compile(v) for k, v in RA.PATTERNS.items()}
    assert pats["host_path"].search("see /Users/someone/project/file") and pats["host_path"].search("/private/var/folders/xx")
    assert pats["authorization_header"].search("Authorization: Bearer abcdefghijklmnop") and pats["sk_token"].search("sk-" + "a" * 24) and pats["private_key"].search("-----BEGIN RSA PRIVATE KEY-----")
    assert pats["dotenv_line"].search("SIE_API_KEY=abc") and pats["email_address"].search("someone@gmail.com")
    clean = "relative path evidence/finalist/phase9_3/analysis.json and <repo>/scripts"
    assert not any(p.search(clean) for p in pats.values())


def test_claim_audit_flags_unqualified_claims_and_accepts_qualified_ones():
    def unqualified(text: str) -> list[str]:
        bad = []
        for name, pat in CA.NEGATED_ONLY.items():
            for m in re.finditer(pat, text, re.I):
                win = text[max(0, m.start() - 110): m.end() + 70]
                if not CA.NEG.search(win) and not CA.LIST_CONTEXT.search(text[max(0, m.start() - 450): m.start()]):
                    bad.append(name)
        return bad

    assert "outperform" in unqualified("The full pipeline outperforms BM25 on every query.")
    assert "statistical significance" in unqualified("The gain is statistically significant.")
    assert not unqualified("The full pipeline did not outperform BM25 and no significance test was run.")
    assert re.search(CA.FORBID_ALWAYS["superseded Phase 9.0 census figure 823"], "823 compilable") and not re.search(CA.FORBID_ALWAYS["superseded Phase 9.0 census figure 823"], "MRR 0.823")
