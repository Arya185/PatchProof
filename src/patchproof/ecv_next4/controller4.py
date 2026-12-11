"""Successor controller for ecv-next-expressibility-0.4. Explicitly selected only (`select_verifier(VERSION_4)`); the stable default is untouched.

A subclass of the frozen `ecv_next3.controller3.SuccessorController`: everything not overridden (generation budget, freezing order, mutation adequacy,
decision policy, hash checks, artifact writing) is inherited unchanged. Overrides: prompt and correction feedback (prompt4/feedback4), validation
(validate_spec4), baseline classification of documentation examples, the runner used for frozen tests, and the freeze manifest (extra version fields).
The generation client is never called after freezing and never sees candidates; at most one correction round; no additional model calls."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from patchproof.ecv_next.coverage import constraint_coverage  # noqa: F401  (inherited coverage uses it)
from patchproof.ecv_next2.spec2 import Spec2
from patchproof.ecv_next3 import decision3
from patchproof.ecv_next3.controller3 import RUNNER as RUNNER3
from patchproof.ecv_next3.controller3 import SETUP_ERRORS, SuccessorController, canonical, sha_bytes
from patchproof.ecv_next4 import VERSION_4, prompt4, registry4
from patchproof.ecv_next4.analyze4 import analyze_round4
from patchproof.ecv_next4.execute4 import RUNNER as RUNNER4
from patchproof.ecv_next4.execute4 import compile_payload4, is_doc, payload_from_frozen, run_typed4
from patchproof.ecv_next4.feedback4 import build_correction_feedback4
from patchproof.prepare import snapshot_checksum
from patchproof.verification.models import sha256_text

DOC_BASELINE_DIVERGENCE = "DOC_EXAMPLE_BASELINE_DIVERGENCE"


def classify_doc_baseline(runs: list[dict[str, Any]], *, defect_linked: bool) -> tuple[str, str, dict[str, Any]]:
    """Baseline classification of a documentation-example test (pure; the controller supplies two sandbox runs).

    regression_preservation   = the baseline satisfies the documented example (valid regression coverage).
    potential_defect_unconfirmed = the baseline contradicts a documented example. This is NOT a defect-reproducing oracle: documentation can be stale,
                                   and a baseline failure alone never proves a defect. It is quarantined (not usable) and reported with a defect-relevance note.
    uncertain / invalid_generated_test / infrastructure_failure = unsupported, ambiguous or infrastructure outcomes."""
    if any(r.get("timed_out") or r["exit_code"] not in (0, 1, 2) or r.get("error") == "NO_RESULT" for r in runs):
        return "infrastructure_failure", "BASELINE_INFRASTRUCTURE_FAILURE", {}
    if runs[0]["exit_code"] != runs[1]["exit_code"]:
        return "uncertain", "BASELINE_UNSTABLE", {}
    code = runs[0]["exit_code"]
    if code == 2:
        return ("invalid_generated_test", "BASELINE_SETUP_ERROR", {}) if runs[0].get("error") in SETUP_ERRORS else ("uncertain", "EXCEPTION_IN_REPOSITORY_UNCONFIRMED", {})
    if code == 0:
        return "regression_preservation", "", {}
    return "potential_defect_unconfirmed", DOC_BASELINE_DIVERGENCE, {"defect_linked_constraint": defect_linked, "usable_for_coverage": False, "note": "documented example contradicted by the baseline; needs independent confirmation"}


class SuccessorController4(SuccessorController):
    PROTOCOL = VERSION_4

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self.doc_divergences: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ baseline classification
    def classify_baseline(self, spec: Any, staged: Any) -> tuple[str, str]:  # noqa: ANN401
        if not is_doc(spec):
            return super().classify_baseline(spec, staged)
        c = self.constraints[spec.constraint_id]
        payload = compile_payload4(spec, staged)
        runs = [run_typed4(payload, self.snapshot, self.work / "baseline" / f"{spec.test_id}_{k}", self.backend, self.timeout) for k in (1, 2)]
        cls, why, info = classify_doc_baseline(runs, defect_linked=self._is_defect(c))
        if info:
            self.doc_divergences.append({"test_id": spec.test_id, "constraint_id": spec.constraint_id, **info})
        return cls, why

    # ------------------------------------------------------------------ analysis round (validate_spec4)
    def _ingest(self, raw: str, round_no: int):  # type: ignore[no-untyped-def]  # noqa: ANN202
        ra = analyze_round4(raw, round_no=round_no, constraints=self.constraints, evidence=self.evidence, snapshot=self.snapshot, case_id=self.case_id, base_commit=self.base_commit)
        start = len(self.diags)
        self.diags += ra.diagnostics
        from patchproof.ecv_next3.controller3 import USABLE

        for spec, staged in ra.validated:
            d = next(x for x in self.diags[start:] if x.spec_id == spec.test_id and x.outcome == "ACCEPTED_FOR_BASELINE" and x.baseline_ok is None)
            if spec.test_id in self.retained:
                d.outcome, d.stage, d.rejection_kind, d.reason_codes = "REJECTED", "duplicate", "duplicate", ["DUPLICATE_OF_RETAINED_SPEC"]
                continue
            cls, why = self.classify_baseline(spec, staged)
            if cls in USABLE:
                d.baseline_ok = True
                self.retained[spec.test_id] = {"spec": spec, "staged": staged, "cls": cls, "digest": sha256_text(canonical(spec.model_dump(mode="json", exclude_none=True)))}
            else:
                d.baseline_ok, d.outcome, d.stage, d.rejection_kind, d.reason_codes = False, "QUARANTINED", "baseline", "baseline_failure", [why]
        return ra

    # ------------------------------------------------------------------ prepare (+ at most one correction) with prompt4 / feedback4
    def prepare(self) -> dict[str, Any]:
        cons, evs = self._views()
        r1 = self._ingest(self._chat(prompt4.build_messages(cons, evs)), 1)
        initial = {"generated": len(r1.diagnostics), "usable": len(self.retained)}
        cov = self.coverage()
        self.correction.update(initial_generated=initial["generated"], initial_usable=initial["usable"])
        if (cov["defect_uncovered"] or cov["required_uncovered"]) and self.requests < self.max_requests:
            fb = build_correction_feedback4([d for d in self.diags if d.baseline_ok is not True], cov["rows"], {c.constraint_id: list(c.evidence_ids) for c in self.constraints.values()})
            fb["uncovered_required_constraints"] = cov["required_uncovered"] + [c for c in cov["defect_uncovered"] if c not in cov["required_uncovered"]]
            fb["retained_valid_test_ids"] = sorted(self.retained)
            r2 = self._ingest(self._chat(prompt4.build_messages(cons, evs, fb)), 2)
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

    # ------------------------------------------------------------------ freeze (same layout as the parent plus version fields)
    def _freeze(self, cov: dict[str, Any]) -> None:
        ev_ids = sorted({g.evidence_id for t in self.retained.values() for g in t["spec"].grounding})
        tests = [{"test_id": k, "classification": v["cls"], "spec": v["spec"].model_dump(mode="json", exclude_none=True), "spec_digest": v["digest"], "inputs": v["staged"].inputs, "trusted_expected_value": v["staged"].expected_value,
                  "constraint_id": v["spec"].constraint_id} for k, v in sorted(self.retained.items())]  # fmt: skip
        from patchproof.ecv_next2 import protocol2

        m = {"protocol": self.PROTOCOL, "snapshot_sha256": snapshot_checksum(self.snapshot)[0], "evidence_sha256": {e: sha256_text(self.evidence[e].text) for e in ev_ids},
             "constraints_sha256": sha256_text(canonical([self.constraints[c].model_dump(mode="json") for c in sorted(self.constraints)])), "tests": tests,
             "rule_registry_sha256": protocol2.build()["behavioral_rule_registry"]["sha256"], "rule_registry4_sha256": registry4.registry_digest(), "typed_runner_sha256": sha_bytes(RUNNER3.read_bytes()),
             "typed_runner4_sha256": sha_bytes(RUNNER4.read_bytes()), "decision_policy": decision3.POLICY_VERSION, "budget": {"max_generation_requests": self.max_requests, "mutation_attempts": self.mutation_attempts, "exec_timeout_s": self.timeout},
             "accept_permitted": not (cov["defect_uncovered"] or cov["required_uncovered"]), "defect_constraints": cov["defect_required"], "required_constraints": cov["required"]}  # fmt: skip
        body = canonical(m)
        d = self.work / "frozen"
        d.mkdir(exist_ok=True)
        p = d / "manifest.json"
        if p.exists():
            os.chmod(p, 0o644)
        p.write_text(body)
        os.chmod(p, 0o444)
        self.manifest, self.suite_digest, self.frozen = m, sha256_text(body), True

    # ------------------------------------------------------------------ candidate verification (frozen suite only; runner4)
    def _suite(self, ws: Path, tag: str) -> dict[str, str]:
        out: dict[str, str] = {}
        for t in self.manifest["tests"]:  # type: ignore[index]
            spec = Spec2.model_validate(t["spec"])
            r = run_typed4(payload_from_frozen(spec, t["inputs"], t["trusted_expected_value"]), ws, self.work / "verify" / tag / t["test_id"], self.backend, self.timeout)
            out[t["test_id"]] = "pass" if r["exit_code"] == 0 else "fail" if r["exit_code"] == 1 else "inconclusive"
        return out

    def verify(self, candidate_dir: Path, patch_text: str, expected_patch_sha256: str, public_runner: Any, *, run_mutation: bool = True) -> dict[str, Any]:  # noqa: ANN401
        if self.frozen and self.manifest is not None and sha_bytes(RUNNER4.read_bytes()) != self.manifest.get("typed_runner4_sha256"):
            st, rs, det = decision3.decide(decision3.Inputs(suite_frozen=True, integrity_ok=False))
            return {"preparation_status": self.prep_status, "integrity_ok": False, "decision": st, "reason_codes": rs, "details": det}
        return super().verify(candidate_dir, patch_text, expected_patch_sha256, public_runner, run_mutation=run_mutation)
