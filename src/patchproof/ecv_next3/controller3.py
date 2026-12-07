"""Successor ECV controller (ecv-next-controller-0.3): prepare, validate, one bounded correction, baseline classification, freeze, candidate
verification, mutation adequacy and a deterministic decision. Reuses ecv_next (diagnostics, coverage, feedback), ecv_next2 (typed specs, grounding,
trusted runner) and the frozen mutation planner. The generation client is never called after freezing and never sees candidates."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

from patchproof.ecv_next.coverage import constraint_coverage
from patchproof.ecv_next.feedback import build_correction_feedback
from patchproof.ecv_next2.analyze2 import Round2, Spec2Diagnostic, analyze_round2
from patchproof.ecv_next2.execute import RUNNER, compile_payload, run_typed
from patchproof.ecv_next3 import decision3, prompt3
from patchproof.evidence.constraints import Constraint, ExecutableStatus
from patchproof.mutation.generator import plan_mutants
from patchproof.prepare import snapshot_checksum
from patchproof.verification.models import sha256_text

SETUP_ERRORS = {"ImportError", "ModuleNotFoundError", "AttributeError", "TypeError", "NameError", "SyntaxError"}
USABLE = ("bug_reproducer", "regression_preservation")
MAX_EVIDENCE_CHARS = 3500


class BudgetExceeded(RuntimeError):
    pass


class FrozenError(RuntimeError):
    pass


def canonical(o: Any) -> str:
    return json.dumps(o, sort_keys=True, separators=(",", ":"))


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class SuccessorController:
    PROTOCOL = "ecv-next-controller-0.3"

    def __init__(self, *, constraints: dict[str, Constraint], evidence: dict[str, Any], snapshot: Path, workdir: Path, backend: Any, llm: Any, case_id: str, base_commit: str,
                 max_requests: int = 2, mutation_attempts: int = 4, exec_timeout_s: int = 60) -> None:  # noqa: ANN401
        self.constraints, self.evidence, self.snapshot, self.work, self.backend, self.llm = constraints, evidence, Path(snapshot), Path(workdir), backend, llm
        self.case_id, self.base_commit, self.max_requests, self.mutation_attempts, self.timeout = case_id, base_commit, max_requests, mutation_attempts, exec_timeout_s
        self.work.mkdir(parents=True, exist_ok=True)
        self.requests = 0
        self.frozen = False
        self.diags: list[Spec2Diagnostic] = []
        self.unsupported: list[dict[str, str]] = []
        self.retained: dict[str, dict[str, Any]] = {}  # test_id -> {spec, staged, cls}
        self.correction: dict[str, Any] = {"requests": 0}
        self.manifest: dict[str, Any] | None = None
        self.suite_digest: str | None = None
        self.prep_status = "NOT_PREPARED"
        self.t0 = time.monotonic()

    # ------------------------------------------------------------------ generation (blocked after freezing; bounded)
    def _chat(self, messages: list[dict[str, str]]) -> str:
        if self.frozen:
            raise FrozenError("no generation calls after the suite is frozen")
        if self.requests >= self.max_requests:
            raise BudgetExceeded(f"generation request budget {self.max_requests} exhausted")
        self.requests += 1
        return self.llm.chat(messages).content

    def _views(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        cons, evs, seen = [], [], set()
        for c in self.constraints.values():
            cons.append({"constraint_id": c.constraint_id, "status": "required" if c.definitive and c.executable_status == ExecutableStatus.EXECUTABLE else "advisory", "statement": c.behavioral_statement,
                         "expected": c.expected_behavior, "preconditions": list(c.preconditions), "evidence_ids": list(c.evidence_ids)})  # fmt: skip
            for e in c.evidence_ids:
                if e in self.evidence and e not in seen:
                    seen.add(e)
                    ev = self.evidence[e]
                    evs.append({"evidence_id": e, "sha256": sha256_text(ev.text), "trust": ev.trust, "text": ev.text[:MAX_EVIDENCE_CHARS], "text_truncated": len(ev.text) > MAX_EVIDENCE_CHARS})
        return cons, evs

    # ------------------------------------------------------------------ baseline classification (real restricted backend, run twice for stability)
    def _is_defect(self, c: Constraint) -> bool:
        return any(self.evidence[e].trust == "public_issue" for e in c.evidence_ids if e in self.evidence)

    def classify_baseline(self, spec: Any, staged: Any) -> tuple[str, str]:  # noqa: ANN401
        c = self.constraints[spec.constraint_id]
        payload = compile_payload(spec, staged)
        runs = [run_typed(payload, self.snapshot, self.work / "baseline" / f"{spec.test_id}_{k}", self.backend, self.timeout) for k in (1, 2)]
        if any(r.get("timed_out") or r["exit_code"] not in (0, 1, 2) or r.get("error") == "NO_RESULT" for r in runs):
            return "infrastructure_failure", "BASELINE_INFRASTRUCTURE_FAILURE"
        if runs[0]["exit_code"] != runs[1]["exit_code"]:
            return "uncertain", "BASELINE_UNSTABLE"
        code = runs[0]["exit_code"]
        if code == 2:
            return ("invalid_generated_test", "BASELINE_SETUP_ERROR") if runs[0].get("error") in SETUP_ERRORS else ("uncertain", "EXCEPTION_IN_REPOSITORY_UNCONFIRMED")
        if code == 0:
            return "regression_preservation", ""
        required = bool(c.definitive and c.executable_status == ExecutableStatus.EXECUTABLE)
        if staged.ok and required and self._is_defect(c):
            return "bug_reproducer", ""
        return "invalid_generated_test", "BASELINE_FAILURE_NOT_GROUNDED_DEFECT"  # a failing baseline assertion alone is not reproduction

    # ------------------------------------------------------------------ analysis round
    def _ingest(self, raw: str, round_no: int) -> Round2:
        ra = analyze_round2(raw, round_no=round_no, constraints=self.constraints, evidence=self.evidence, snapshot=self.snapshot, case_id=self.case_id, base_commit=self.base_commit)
        start = len(self.diags)
        self.diags += ra.diagnostics
        by_id = {id(d): d for d in ra.diagnostics}
        for spec, staged in ra.validated:
            d = next(x for x in self.diags[start:] if x.spec_id == spec.test_id and x.outcome == "ACCEPTED_FOR_BASELINE" and x.baseline_ok is None)
            if spec.test_id in self.retained:  # never overwrite earlier retained specs
                d.outcome, d.stage, d.rejection_kind, d.reason_codes = "REJECTED", "duplicate", "duplicate", ["DUPLICATE_OF_RETAINED_SPEC"]
                continue
            cls, why = self.classify_baseline(spec, staged)
            if cls in USABLE:
                d.baseline_ok = True
                self.retained[spec.test_id] = {"spec": spec, "staged": staged, "cls": cls, "digest": sha256_text(canonical(spec.model_dump(mode="json", exclude_none=True)))}
            else:
                d.baseline_ok, d.outcome, d.stage, d.rejection_kind, d.reason_codes = False, "QUARANTINED", "baseline", "baseline_failure", [why]
        _ = by_id
        return ra

    def coverage(self) -> dict[str, Any]:
        rows = constraint_coverage(self.constraints, self.diags, self.unsupported)
        bug = {t["spec"].constraint_id for t in self.retained.values() if t["cls"] == "bug_reproducer"}
        reg = {t["spec"].constraint_id for t in self.retained.values() if t["cls"] == "regression_preservation"}
        for r in rows:
            r["bug_reproduction_covered"] = r["constraint_id"] in bug
            r["regression_covered"] = r["constraint_id"] in reg
        required = [c.constraint_id for c in self.constraints.values() if c.definitive and c.executable_status == ExecutableStatus.EXECUTABLE]
        defect = [c.constraint_id for c in self.constraints.values() if c.constraint_id in required and self._is_defect(c)]
        return {"rows": rows, "required": required, "defect_required": defect, "required_uncovered": [c for c in required if c not in bug | reg],
                "defect_uncovered": [c for c in defect if c not in bug]}  # an unrelated regression test never covers a defect constraint

    # ------------------------------------------------------------------ prepare (+ at most one correction) and freeze
    def prepare(self) -> dict[str, Any]:
        cons, evs = self._views()
        r1 = self._ingest(self._chat(prompt3.build_messages(cons, evs)), 1)
        initial = {"generated": len(r1.diagnostics), "usable": len(self.retained)}
        cov = self.coverage()
        self.correction.update(initial_generated=initial["generated"], initial_usable=initial["usable"])
        if (cov["defect_uncovered"] or cov["required_uncovered"]) and self.requests < self.max_requests:
            fb = build_correction_feedback([d for d in self.diags if d.baseline_ok is not True], cov["rows"], {c.constraint_id: list(c.evidence_ids) for c in self.constraints.values()})  # type: ignore[arg-type]
            fb["uncovered_required_constraints"] = cov["required_uncovered"] + [c for c in cov["defect_uncovered"] if c not in cov["required_uncovered"]]
            fb["retained_valid_test_ids"] = sorted(self.retained)  # tells the model not to resend them; they are never removed
            r2 = self._ingest(self._chat(prompt3.build_messages(cons, evs, fb)), 2)
            self.correction.update(requests=1, corrected_generated=len(r2.diagnostics), newly_usable=len(self.retained) - initial["usable"])
            for d in self.diags:
                if d.round == 1 and d.baseline_ok is not True:
                    d.correction_attempted, d.correction_outcome = True, "STILL_REJECTED"
        cov = self.coverage()
        self.correction.update(final_usable=len(self.retained), remaining_uncovered=cov["required_uncovered"] + [c for c in cov["defect_uncovered"] if c not in cov["required_uncovered"]])
        if not self.retained:
            self.prep_status = "ABSTAIN"
            return {"status": "ABSTAIN", "reason": "NO_USABLE_SPECIFICATION", "coverage": cov}
        self._freeze(cov)
        self.prep_status = "FROZEN" if not (cov["defect_uncovered"] or cov["required_uncovered"]) else "FROZEN_INCOMPLETE_COVERAGE"
        return {"status": self.prep_status, "suite_digest": self.suite_digest, "coverage": cov}

    def _freeze(self, cov: dict[str, Any]) -> None:
        ev_ids = sorted({g.evidence_id for t in self.retained.values() for g in t["spec"].grounding})
        tests = [{"test_id": k, "classification": v["cls"], "spec": v["spec"].model_dump(mode="json", exclude_none=True), "spec_digest": v["digest"], "inputs": v["staged"].inputs, "trusted_expected_value": v["staged"].expected_value, "constraint_id": v["spec"].constraint_id}
                 for k, v in sorted(self.retained.items())]  # fmt: skip
        from patchproof.ecv_next2 import protocol2

        m = {"protocol": self.PROTOCOL, "snapshot_sha256": snapshot_checksum(self.snapshot)[0], "evidence_sha256": {e: sha256_text(self.evidence[e].text) for e in ev_ids}, "constraints_sha256": sha256_text(canonical([self.constraints[c].model_dump(mode="json") for c in sorted(self.constraints)])),
             "tests": tests, "rule_registry_sha256": protocol2.build()["behavioral_rule_registry"]["sha256"], "typed_runner_sha256": sha_bytes(RUNNER.read_bytes()), "decision_policy": decision3.POLICY_VERSION,
             "budget": {"max_generation_requests": self.max_requests, "mutation_attempts": self.mutation_attempts, "exec_timeout_s": self.timeout}, "accept_permitted": not (cov["defect_uncovered"] or cov["required_uncovered"]),
             "defect_constraints": cov["defect_required"], "required_constraints": cov["required"]}  # fmt: skip
        body = canonical(m)
        d = self.work / "frozen"
        d.mkdir(exist_ok=True)
        p = d / "manifest.json"
        if p.exists():
            os.chmod(p, 0o644)
        p.write_text(body)
        os.chmod(p, 0o444)
        self.manifest, self.suite_digest, self.frozen = m, sha256_text(body), True

    # ------------------------------------------------------------------ candidate verification (no LLM; frozen suite only)
    def _suite(self, ws: Path, tag: str) -> dict[str, str]:
        out: dict[str, str] = {}
        for t in self.manifest["tests"]:  # type: ignore[index]
            spec = __import__("patchproof.ecv_next2.spec2", fromlist=["Spec2"]).Spec2.model_validate(t["spec"])
            payload = {"module": spec.approved_module, "symbol": spec.approved_symbol, "inputs": t["inputs"], "actual": spec.assertion.actual.model_dump(exclude_none=True), "relation": spec.assertion.relation,
                       "expected": t["trusted_expected_value"], "rel_tol": spec.assertion.rel_tol or 1e-9, "abs_tol": spec.assertion.abs_tol or 0.0}  # fmt: skip
            r = run_typed(payload, ws, self.work / "verify" / tag / t["test_id"], self.backend, self.timeout)
            out[t["test_id"]] = "pass" if r["exit_code"] == 0 else "fail" if r["exit_code"] == 1 else "inconclusive"
        return out

    def verify(self, candidate_dir: Path, patch_text: str, expected_patch_sha256: str, public_runner: Any, *, run_mutation: bool = True) -> dict[str, Any]:  # noqa: ANN401
        if not self.frozen or self.manifest is None:
            i = decision3.Inputs(suite_frozen=False)
            st, rs, det = decision3.decide(i)
            return {"decision": st, "reason_codes": rs, "details": det, "preparation_status": self.prep_status}
        mpath = self.work / "frozen" / "manifest.json"
        integrity = sha256_text(mpath.read_text()) == self.suite_digest and snapshot_checksum(self.snapshot)[0] == self.manifest["snapshot_sha256"] and sha_bytes(RUNNER.read_bytes()) == self.manifest["typed_runner_sha256"]
        hash_ok = hashlib.sha256(patch_text.encode()).hexdigest() == expected_patch_sha256
        rep: dict[str, Any] = {"preparation_status": self.prep_status, "integrity_ok": integrity, "candidate_hash_ok": hash_ok, "generation_calls_after_freeze": 0}
        if not (integrity and hash_ok):
            st, rs, det = decision3.decide(decision3.Inputs(suite_frozen=True, integrity_ok=integrity, candidate_hash_ok=hash_ok))
            return {**rep, "decision": st, "reason_codes": rs, "details": det}
        cls = {t["test_id"]: t["classification"] for t in self.manifest["tests"]}
        res = self._suite(Path(candidate_dir), "candidate")
        pub = bool(public_runner(Path(candidate_dir)))
        inp = decision3.Inputs(suite_frozen=True, public_tests_passed=pub, defect_constraints_uncovered=[] if self.manifest["accept_permitted"] else list(self.manifest["defect_constraints"]) or ["INCOMPLETE_COVERAGE"],
                               required_uncovered=[] if self.manifest["accept_permitted"] else ["INCOMPLETE_COVERAGE"] if not self.manifest["defect_constraints"] else [],
                               reproducer_failures=[t for t, r in res.items() if r == "fail" and cls[t] == "bug_reproducer"], regression_failures=[t for t, r in res.items() if r == "fail" and cls[t] != "bug_reproducer"],
                               inconclusive=[t for t, r in res.items() if r == "inconclusive"])  # fmt: skip
        pre = decision3.decide(inp)
        mut: dict[str, Any] = {"status": "NOT_RUN"}
        if run_mutation and pre[0] == "ABSTAIN" and pre[1] in (["MUTATION_EVIDENCE_MISSING"],) or (run_mutation and pre[0] == "ACCEPT") or (run_mutation and pre[0] == "ABSTAIN" and pre[1][0] in ("ADEQUACY_UNAVAILABLE", "INSUFFICIENT_ADEQUACY")):
            mut = self._mutation(Path(candidate_dir), patch_text, public_runner)
        elif run_mutation:
            mut = {"status": "SKIPPED", "reason": "decided earlier by a failing or inconclusive mandatory check"}
        inp.mutation = mut
        # with no mutation evidence the policy can still only reach MUTATION_EVIDENCE_MISSING
        st, rs, det = decision3.decide(inp)
        return {**rep, "decision": st, "reason_codes": rs, "details": det, "public_tests_passed": pub, "frozen_tests": {t: {"classification": cls[t], "result": r} for t, r in res.items()}, "mutation": mut}

    def _mutation(self, cand: Path, patch: str, public_runner: Any) -> dict[str, Any]:  # noqa: ANN401
        plans = plan_mutants(cand, patch, max_attempts=self.mutation_attempts, operator_set="v1.1")
        rows, excluded = [], []
        for p in plans:
            if p.mutated_source is None or p.suspected_equivalent:
                excluded.append({"mutant_id": p.mutant_id, "reason": p.invalid_reason or "suspected_equivalent"})
                continue
            ws = self.work / "mutants" / p.mutant_id
            if ws.exists():
                shutil.rmtree(ws)
            shutil.copytree(cand, ws)  # fresh isolated workspace per mutant
            (ws / p.path).write_text(p.mutated_source)
            pub_killed = not public_runner(ws)
            ecv_killed = any(r == "fail" for r in self._suite(ws, p.mutant_id).values())
            rows.append({"mutant_id": p.mutant_id, "public_killed": pub_killed, "ecv_killed": ecv_killed, "combined_killed": pub_killed or ecv_killed})
        e = len(rows)
        return {"status": "RAN", "attempted": len(plans), "eligible": e, "excluded": excluded, "public_killed": sum(r["public_killed"] for r in rows), "combined_killed": sum(r["combined_killed"] for r in rows),
                "additional_ecv_only_kills": sum(r["combined_killed"] and not r["public_killed"] for r in rows), "surviving": e - sum(r["combined_killed"] for r in rows), "mutants": rows, "denominator_note": "public and combined kills use the same eligible mutant set"}  # fmt: skip

    # ------------------------------------------------------------------ interfaces and artifacts
    @staticmethod
    def feedback_for_repair(report: dict[str, Any], remaining: dict[str, Any] | None = None) -> dict[str, Any]:
        """Bounded structured feedback for a future repair loop (Phase 8.3): no suite internals, held-out tests or raw provider text."""
        return {"format": "ecv-next-verification-feedback-1", "decision": report["decision"], "reason_codes": report["reason_codes"][:4], "failed_required_constraints": (report.get("details") or {}).get("failed", [])[:6] + (report.get("details") or {}).get("defect_uncovered", [])[:6],
                "public_regression_status": report.get("public_tests_passed"), "remaining_budget": remaining or {}}  # fmt: skip

    def write_artifacts(self, out: Path, report: dict[str, Any] | None = None) -> None:
        out.mkdir(parents=True, exist_ok=True)
        cov = self.coverage()
        files = {"preparation_report.json": {"status": self.prep_status, "suite_digest": self.suite_digest, "generation_requests": self.requests, "unsupported_reported": self.unsupported}, "diagnostics.json": [d.model_dump(mode="json") for d in self.diags],
                 "constraint_coverage.json": cov, "correction_report.json": self.correction, "frozen_manifest.json": self.manifest, **({"verification_report.json": report} if report else {})}  # fmt: skip
        for n, o in files.items():
            (out / n).write_text(json.dumps(o, indent=1, sort_keys=True, default=str))
