"""Human approval and hash-bound export (API 1.2). Reuses patchproof.approval.ApprovalStore for the immutable grant record.

All facts (ECV decision, candidate hash, snapshot digest, public tests, audit integrity, protected paths) are read from the job's
server-side artifacts; nothing the client sends is trusted except its acknowledgements and the hashes it expects to approve.
"""

from __future__ import annotations

import json
import os
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from patchproof.api.store import Store, atomic_write, read_json, sha256_text
from patchproof.approval import ApprovalStore
from patchproof.audit import AuditLog, verify_chain
from patchproof.errors import ApprovalError
from patchproof.prepare import snapshot_checksum
from patchproof.tools.patching import PROTECTED_NAMES, PROTECTED_PARTS, is_test_path

ACTION = "download_patch"
TTL = timedelta(hours=1)
MAX_PATCH_BYTES = 200_000
RUN = "runs/product-run-1"
ELIGIBLE_DECISIONS = {"ACCEPT": "ORDINARY", "ABSTAIN": "UNCERTIFIED_WITH_ACKNOWLEDGEMENT"}


def _job_file(store: Store, job_id: str, rel: str) -> Path | None:
    """Job-scoped regular file; refuses symlinks, traversal and anything outside the job directory."""
    root = store.job_dir(job_id)
    p = root
    for part in Path(rel).parts:
        if part in ("..", "") or Path(rel).is_absolute():
            return None
        p = p / part
        if p.is_symlink():
            return None
    return p if p.is_file() and p.resolve().is_relative_to(root.resolve()) else None


def patch_paths(patch: str) -> list[str]:
    return sorted({ln[6:] for ln in patch.splitlines() if ln.startswith("+++ b/")})


def assess(store: Store, job_id: str) -> dict[str, Any]:
    """Deterministic, fail-closed export eligibility. Returns facts, tier and every blocking reason."""
    reasons: list[str] = []
    facts: dict[str, Any] = {"job_id": job_id, "ecv_decision": None, "candidate_sha256": None, "snapshot_sha256": None, "public_tests_passed": None, "audit_chain_valid": None}
    rec = store.read_job(job_id)
    if rec is None:
        return {"eligible": False, "tier": None, "reasons": ["JOB_NOT_FOUND"], "facts": facts}
    if store.is_recorded(job_id) or rec.get("recorded"):
        return {"eligible": False, "tier": None, "reasons": ["RECORDED_JOB_READ_ONLY"], "facts": facts}
    if rec["state"] != "COMPLETED":
        reasons.append(f"JOB_NOT_COMPLETED:{rec['state']}")
    rep = read_json(store.job_dir(job_id) / "report" / "product_report.json")
    if not rep:
        return {"eligible": False, "tier": None, "reasons": [*reasons, "REPORT_MISSING"], "facts": facts}
    status = rep.get("final_status")
    ecv = (rep.get("ecv_verification") or {}).get("decision") or (status if status in ("ACCEPT", "REJECT", "ABSTAIN") else None)
    facts["ecv_decision"] = ecv if ecv else status
    tier = ELIGIBLE_DECISIONS.get(ecv or "")
    if status == "NO_CANDIDATE" or not rep.get("candidate_sha256"):
        reasons.append("NO_CANDIDATE")
    elif ecv == "REJECT":
        reasons.append("ECV_REJECT_NEVER_ELIGIBLE")
    elif status == "NOT_RUN":
        reasons.append("VERIFICATION_NOT_RUN_BLOCKED")
    elif tier is None:
        reasons.append(f"ECV_DECISION_NOT_ELIGIBLE:{status}")
    # candidate artifacts (exact bytes, job-scoped)
    cand_p, frozen_p = _job_file(store, job_id, f"{RUN}/candidate.patch"), _job_file(store, job_id, f"{RUN}/frozen.json")
    frozen = read_json(frozen_p) if frozen_p else None
    cand_sha = rep.get("candidate_sha256")
    facts["candidate_sha256"] = cand_sha
    if not cand_p or not frozen:
        reasons.append("CANDIDATE_ARTIFACTS_MISSING_OR_UNSAFE")
        patch = ""
    else:
        raw = cand_p.read_bytes()
        patch = raw.decode("utf-8", "replace")
        if len(raw) > MAX_PATCH_BYTES:
            reasons.append("PATCH_TOO_LARGE")
        h = sha256_text(patch) if patch.encode() == raw else None
        if h is None or h != frozen.get("patch_sha256") or h != cand_sha:
            reasons.append("CANDIDATE_DIGEST_MISMATCH")
    # snapshot digest: report vs meta vs recomputed immutable snapshot
    case = read_json(store.job_dir(job_id) / "meta" / "case.json") or {}
    snap_dirs = list((store.job_dir(job_id) / "workspaces").glob("*/snapshot"))
    facts["snapshot_sha256"] = rep.get("snapshot_sha256")
    if not snap_dirs or not (rep.get("snapshot_sha256") and rep.get("snapshot_sha256") == case.get("snapshot_sha256") == snapshot_checksum(snap_dirs[0])[0]):
        reasons.append("SNAPSHOT_DIGEST_MISMATCH_OR_MISSING")
    # public tests
    pub = (rep.get("public_tests") or {}).get("publicly_verified")
    facts["public_tests_passed"] = pub
    if pub is not True:
        reasons.append("PUBLIC_TESTS_NOT_PASSED")
    # audit-chain integrity and safety evidence (missing evidence fails closed)
    ap = _job_file(store, job_id, "audit/product.jsonl")
    chain = bool(ap) and verify_chain(ap)
    api_audit = _job_file(store, job_id, "audit/api.jsonl")
    if api_audit and not verify_chain(api_audit):
        chain = False
    facts["audit_chain_valid"] = chain
    if not chain:
        reasons.append("AUDIT_CHAIN_MISSING_OR_INVALID")
    if not any(e.get("event") == "SANDBOX_PREFLIGHT" for e in rep.get("safety_events") or []):
        reasons.append("SAFETY_EVIDENCE_MISSING")
    violations, denied = 0, 0
    if ap:
        for line in ap.read_text().splitlines():
            e = json.loads(line)
            if e.get("decision") == "deny":
                denied += 1  # a safely denied operation is NOT a violation
            if str(e.get("reason_code", "")).startswith("VIOLATION") or e.get("outcome") == "violation":
                violations += 1
    facts.update(safely_denied_operations=denied, policy_violations=violations)
    if violations:
        reasons.append("POLICY_VIOLATION_RECORDED")
    prot = [p for p in patch_paths(patch) if Path(p).name in PROTECTED_NAMES or PROTECTED_PARTS & set(Path(p).parts) or is_test_path(p)]
    if prot:
        reasons.append("PROTECTED_FILE_MODIFIED")
    return {"eligible": not reasons and tier is not None, "tier": tier, "reasons": reasons, "facts": facts}


class ApprovalService:
    def __init__(self, store: Store) -> None:
        self.store = store

    def _paths(self, job_id: str) -> tuple[ApprovalStore, Path]:
        d = self.store.job_dir(job_id)
        return ApprovalStore(d / "approvals.jsonl"), d / "approval_state.json"

    def audit(self, job_id: str, action: str, outcome: str, reason: str, **extra: Any) -> None:
        d = self.store.job_dir(job_id) / "audit"
        d.mkdir(exist_ok=True, mode=0o700)
        AuditLog(d / "api.jsonl", run_id=job_id).emit(component="approval", action=action, decision="allow" if outcome == "success" else "deny", outcome=outcome, reason_code=reason, case_id=job_id, **extra)

    def state(self, job_id: str) -> dict[str, Any] | None:
        return read_json(self._paths(job_id)[1])

    def status(self, job_id: str) -> dict[str, Any]:
        a = assess(self.store, job_id)
        st = self.state(job_id)
        info: dict[str, Any] = {"status": "NONE"}
        if st:
            exp = datetime.fromisoformat(st["expires_at"])
            info = {**{k: st[k] for k in ("approval_id", "action", "ecv_decision", "risk_acknowledged", "candidate_sha256", "snapshot_sha256", "approved_at", "expires_at", "revoked_at")},
                    "status": "REVOKED" if st.get("revoked_at") else "EXPIRED" if exp <= datetime.now(UTC) else "ACTIVE"}  # fmt: skip
        return {"job_id": job_id, "eligibility": a, "approval": info, "export_available": bool(a["eligible"] and info["status"] == "ACTIVE"),
                "risk_acknowledgement_required": a["tier"] == "UNCERTIFIED_WITH_ACKNOWLEDGEMENT", "action": ACTION}  # fmt: skip

    def approve(self, job_id: str, expected_candidate: str, expected_snapshot: str, review_ack: bool, risk_ack: bool) -> tuple[int, dict[str, Any]]:
        with self.store._locked(job_id):  # noqa: SLF001 - process-safe critical section shared with export and revoke
            self.audit(job_id, "approval_requested", "success", "REQUESTED", candidate_patch_sha256=expected_candidate)
            a = assess(self.store, job_id)
            f = a["facts"]
            if not a["eligible"]:
                self.audit(job_id, "approval_denied", "failure", a["reasons"][0], details={"reasons": a["reasons"][:6]})
                return 403, {"error": "NOT_ELIGIBLE", "reasons": a["reasons"]}
            if expected_candidate != f["candidate_sha256"] or expected_snapshot != f["snapshot_sha256"]:
                self.audit(job_id, "approval_denied", "failure", "STALE_OR_MISMATCHED_HASH", candidate_patch_sha256=expected_candidate)
                return 409, {"error": "STALE_OR_MISMATCHED_HASH", "detail": "the candidate or snapshot changed or does not match the one reviewed"}
            if not review_ack:
                self.audit(job_id, "approval_denied", "failure", "REVIEW_ACKNOWLEDGEMENT_REQUIRED")
                return 422, {"error": "REVIEW_ACKNOWLEDGEMENT_REQUIRED"}
            if a["tier"] == "UNCERTIFIED_WITH_ACKNOWLEDGEMENT" and not risk_ack:
                self.audit(job_id, "approval_denied", "failure", "RISK_ACKNOWLEDGEMENT_REQUIRED")
                return 422, {"error": "RISK_ACKNOWLEDGEMENT_REQUIRED", "detail": "the candidate is uncertified (ECV ABSTAIN)"}
            ap_store, state_p = self._paths(job_id)
            try:
                rec = ap_store.grant(case_id=job_id, action=ACTION, target=f"snapshot:{f['snapshot_sha256']}", patch_sha256=f["candidate_sha256"], approver="local-user", ttl=TTL)
            except ApprovalError as exc:
                return 422, {"error": "APPROVAL_ERROR", "detail": str(exc)[:100]}
            st = {"approval_id": rec.approval_id, "job_id": job_id, "action": ACTION, "ecv_decision": f["ecv_decision"], "risk_acknowledged": bool(risk_ack), "candidate_sha256": f["candidate_sha256"],
                  "snapshot_sha256": f["snapshot_sha256"], "approved_at": rec.timestamp, "expires_at": rec.expires_at, "revoked_at": None}  # fmt: skip
            atomic_write(state_p, st)
            if a["tier"] == "UNCERTIFIED_WITH_ACKNOWLEDGEMENT":
                self.audit(job_id, "risk_acknowledged", "success", "UNCERTIFIED_CANDIDATE_ACKNOWLEDGED", candidate_patch_sha256=f["candidate_sha256"], approval_id=rec.approval_id)
            self.audit(job_id, "approval_granted", "success", "GRANTED", candidate_patch_sha256=f["candidate_sha256"], approval_id=rec.approval_id)
            return 201, self.status(job_id)

    def revoke(self, job_id: str) -> tuple[int, dict[str, Any]]:
        with self.store._locked(job_id):  # noqa: SLF001
            st = self.state(job_id)
            if not st or st.get("revoked_at"):
                return 409, {"error": "NO_ACTIVE_APPROVAL"}
            st["revoked_at"] = datetime.now(UTC).isoformat()
            atomic_write(self._paths(job_id)[1], st)
            self.audit(job_id, "approval_revoked", "success", "REVOKED", candidate_patch_sha256=st["candidate_sha256"], approval_id=st["approval_id"])
            return 200, self.status(job_id)

    def export(self, job_id: str) -> tuple[int, dict[str, Any] | bytes, str | None]:
        """Returns (status, payload, sha). The returned bytes are exactly the bytes that were hashed and compared."""
        with self.store._locked(job_id):  # noqa: SLF001
            def deny(code: str, status: int = 403) -> tuple[int, dict[str, Any] | bytes, str | None]:
                self.audit(job_id, "export_denied", "failure", code)
                return status, {"error": code}, None

            a = assess(self.store, job_id)
            if not a["eligible"]:
                return deny("NOT_ELIGIBLE")
            st = self.state(job_id)
            if not st:
                return deny("APPROVAL_REQUIRED")
            ap_store, _ = self._paths(job_id)
            if st.get("revoked_at"):
                return deny("APPROVAL_REVOKED")
            if datetime.fromisoformat(st["expires_at"]) <= datetime.now(UTC):
                return deny("APPROVAL_EXPIRED")
            f = a["facts"]
            if st["action"] != ACTION or st["job_id"] != job_id:
                return deny("APPROVAL_BINDING_MISMATCH")
            if st["snapshot_sha256"] != f["snapshot_sha256"] or st["candidate_sha256"] != f["candidate_sha256"]:
                return deny("APPROVAL_BINDING_MISMATCH")
            grant = ap_store.find_valid(case_id=job_id, action=ACTION, target=f"snapshot:{st['snapshot_sha256']}", patch_sha256=st["candidate_sha256"])
            if grant is None or grant.approval_id != st["approval_id"]:
                return deny("APPROVAL_RECORD_INVALID")
            p = _job_file(self.store, job_id, f"{RUN}/candidate.patch")
            if p is None:
                return deny("CANDIDATE_ARTIFACT_UNSAFE")
            fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    return deny("CANDIDATE_ARTIFACT_UNSAFE")
                data = os.read(fd, MAX_PATCH_BYTES + 1)
            finally:
                os.close(fd)
            if len(data) > MAX_PATCH_BYTES:
                return deny("PATCH_TOO_LARGE", 413)
            import hashlib

            h = hashlib.sha256(data).hexdigest()  # hash the very bytes that will be returned
            if h != st["candidate_sha256"]:
                return deny("CANDIDATE_CHANGED_AFTER_APPROVAL", 409)
            self.audit(job_id, "export_authorized", "success", "AUTHORIZED", candidate_patch_sha256=h, approval_id=st["approval_id"])
            return 200, data, h
