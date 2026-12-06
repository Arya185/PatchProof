import json
import subprocess
from datetime import timedelta

import pytest
from pydantic import ValidationError

from patchproof.approval import ApprovalStore
from patchproof.audit import AuditEvent, AuditLog, verify_chain
from patchproof.evidence import (
    EvidenceItem,
    EvidenceSource,
    SourceType,
    content_hash,
    source_id,
)
from patchproof.prepare import Preparer, count_lines, snapshot_checksum
from patchproof.registry import CaseRecord


# ---------------------------------------------------------------- audit
def test_audit_event_schema_and_append(tmp_path):
    log = AuditLog(tmp_path / "a.jsonl", run_id="r1")
    e = log.emit(component="c", action="a", decision="allow", outcome="success",
                 reason_code="OK", case_id="x", duration_ms=1.5, model_id="m",
                 sie_request_id="rid", candidate_patch_sha256="a" * 64, test_exit_code=0,
                 approval_id="ap")  # fmt: skip
    log.emit(component="c", action="b", decision="deny", outcome="blocked", reason_code="NO")
    lines = (tmp_path / "a.jsonl").read_text().splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    for key in ("event_id", "timestamp", "run_id", "case_id", "component", "action", "decision",
                "duration_ms", "outcome", "reason_code", "model_id", "sie_request_id",
                "candidate_patch_sha256", "test_exit_code", "approval_id"):  # fmt: skip
        assert key in first
    assert e.run_id == "r1" and verify_chain(tmp_path / "a.jsonl")


def test_audit_is_append_only_across_instances(tmp_path):
    p = tmp_path / "a.jsonl"
    AuditLog(p).emit(component="c", action="a", decision="n/a", outcome="pending", reason_code="X")
    AuditLog(p).emit(component="c", action="b", decision="n/a", outcome="pending", reason_code="X")
    assert len(p.read_text().splitlines()) == 2 and verify_chain(p)


def test_audit_tamper_detected(tmp_path):
    p = tmp_path / "a.jsonl"
    log = AuditLog(p)
    for i in range(3):
        log.emit(component="c", action=str(i), decision="n/a", outcome="pending", reason_code="X")
    lines = p.read_text().splitlines()
    del lines[1]
    p.write_text("\n".join(lines) + "\n")
    assert not verify_chain(p)


def test_audit_rejects_bad_enums_and_private_keys():
    with pytest.raises(ValidationError):
        AuditEvent(
            run_id="r",
            component="c",
            action="a",
            decision="maybe",
            outcome="success",
            reason_code="x",
        )
    with pytest.raises(ValidationError):
        AuditEvent(
            run_id="r", component="c", action="a", decision="allow", outcome="done", reason_code="x"
        )
    with pytest.raises(ValidationError):
        AuditEvent(run_id="r", component="c", action="a", decision="allow", outcome="success",
                   reason_code="x", details={"patch": "diff --git"})  # fmt: skip
    with pytest.raises(ValidationError):
        AuditEvent(run_id="r", component="c", action="a", decision="allow", outcome="success",
                   reason_code="x", bogus=1)  # fmt: skip


def test_audit_redacts_secrets_and_truncates(tmp_path):
    from patchproof.redact import register_secret

    register_secret("topsecretvalue123")
    log = AuditLog(tmp_path / "a.jsonl")
    log.emit(component="c", action="a", decision="n/a", outcome="pending", reason_code="X",
             details={"msg": "x topsecretvalue123 y", "big": "z" * 5000})  # fmt: skip
    raw = (tmp_path / "a.jsonl").read_text()
    assert "topsecretvalue123" not in raw and "truncated" in raw and len(raw) < 2000


# ---------------------------------------------------------------- approval
def test_approval_bound_to_tuple_and_invalidated_by_patch_change(tmp_path):
    s = ApprovalStore(tmp_path / "ap.jsonl")
    rec = s.grant(
        case_id="c", action="apply_patch", target="t", patch_sha256="a" * 64, approver="arya"
    )
    assert s.find_valid(case_id="c", action="apply_patch", target="t", patch_sha256="a" * 64) == rec
    assert (
        s.find_valid(case_id="c", action="apply_patch", target="t", patch_sha256="b" * 64) is None
    )
    assert (
        s.find_valid(case_id="d", action="apply_patch", target="t", patch_sha256="a" * 64) is None
    )
    assert s.find_valid(case_id="c", action="git_push", target="t", patch_sha256="a" * 64) is None
    assert (
        s.find_valid(case_id="c", action="apply_patch", target="u", patch_sha256="a" * 64) is None
    )


def test_approval_expiry_and_identity(tmp_path):
    s = ApprovalStore(tmp_path / "ap.jsonl")
    s.grant(
        case_id="c",
        action="a",
        target="t",
        patch_sha256="a" * 64,
        approver="x",
        ttl=timedelta(seconds=-1),
    )
    assert s.find_valid(case_id="c", action="a", target="t", patch_sha256="a" * 64) is None
    with pytest.raises(Exception, match="approver"):
        s.grant(case_id="c", action="a", target="t", patch_sha256="a" * 64, approver=" ")


# ---------------------------------------------------------------- evidence / hashing
def test_source_hash_and_ids_deterministic():
    assert content_hash("a\r\nb") == content_hash("a\nb")
    assert content_hash("a") != content_hash("b")
    c = "a" * 40
    assert source_id(c, "x.py", 1, 5) == source_id(c, "x.py", 1, 5) != source_id(c, "x.py", 1, 6)
    src = EvidenceSource.create(c, "x.py", 1, 5, SourceType.SOURCE_CODE)
    i1 = EvidenceItem.from_text(src, "hello", 0.5, "g1")
    assert i1 == EvidenceItem.from_text(src, "hello", 0.5, "g1")
    assert i1.evidence_id != EvidenceItem.from_text(src, "hello!", 0.5, "g1").evidence_id
    with pytest.raises(ValidationError):
        EvidenceSource.create(c, "x.py", 5, 1, SourceType.TEST)


# ---------------------------------------------------------------- source preparation (synthetic repo)
def _make_repo(tmp_path):
    repo = tmp_path / "origin"
    repo.mkdir()
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(tmp_path)}  # fmt: skip

    def git(*a):
        return subprocess.run(
            ["git", *a], cwd=repo, env=env, check=True, capture_output=True, text=True
        ).stdout.strip()

    git("init", "-q", "-b", "main")
    (repo / "pkg").mkdir()
    (repo / "pkg" / "a.py").write_text("x = 1\n\ny = 2\n")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_a.py").write_text("def test():\n    pass")
    git("add", "-A")
    git("commit", "-qm", "one")
    first = git("rev-parse", "HEAD")
    (repo / "pkg" / "future.py").write_text("SECRET_FUTURE = 1\n")
    git("add", "-A")
    git("commit", "-qm", "two")
    return repo, first


def test_prepare_exports_exact_commit_without_git_or_future(tmp_path):
    repo, first = _make_repo(tmp_path)
    case = CaseRecord(instance_id="o__r-1", repo="o/r", base_commit=first, version="1",
                      problem_statement="p", datasets=["verified"])  # fmt: skip
    prep = Preparer(tmp_path / "trusted", tmp_path / "ws")
    m = prep.prepare(case, remote=str(repo))
    snap = prep.snapshot_dir("o__r-1")
    assert m["base_commit"] == first and (snap / "pkg" / "a.py").exists()
    assert not (snap / "pkg" / "future.py").exists()
    assert not list(snap.rglob(".git")) and not list(prep.candidate_dir("o__r-1").rglob(".git"))
    assert (
        m["line_count"]["total_python_lines"] == 3 + 2 and m["line_count"]["test_python_lines"] == 2
    )
    assert m["line_count"]["meets_threshold_total"] is False  # honest: tiny repo
    again = prep.prepare(case, remote=str(repo))  # idempotent
    assert again["snapshot_sha256"] == m["snapshot_sha256"]
    assert prep.verify(case)["snapshot_sha256"] == m["snapshot_sha256"]


def test_prepare_rejects_missing_commit(tmp_path):
    repo, _ = _make_repo(tmp_path)
    case = CaseRecord(instance_id="o__r-1", repo="o/r", base_commit="0" * 40, version="1",
                      problem_statement="p", datasets=["verified"])  # fmt: skip
    with pytest.raises(Exception, match="git"):
        Preparer(tmp_path / "t", tmp_path / "w").prepare(case, remote=str(repo))


def test_snapshot_checksum_detects_changes(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    (d / "a.py").write_text("1\n")
    h1, n = snapshot_checksum(d)
    assert n == 1 and snapshot_checksum(d)[0] == h1
    (d / "a.py").write_text("2\n")
    assert snapshot_checksum(d)[0] != h1
    assert count_lines(d)["total_python_lines"] == 1


def test_prepare_refuses_tampered_snapshot(tmp_path):
    repo, first = _make_repo(tmp_path)
    case = CaseRecord(instance_id="o__r-1", repo="o/r", base_commit=first, version="1",
                      problem_statement="p", datasets=["verified"])  # fmt: skip
    prep = Preparer(tmp_path / "trusted", tmp_path / "ws")
    prep.prepare(case, remote=str(repo))
    f = prep.snapshot_dir("o__r-1") / "pkg" / "a.py"
    f.chmod(0o644)
    f.write_text("tampered\n")
    with pytest.raises(Exception, match="checksum|trusted manifest"):
        prep.verify(case)
