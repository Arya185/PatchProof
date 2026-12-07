"""ECV controller: prepare (extract -> specify -> classify on base -> FREEZE) and verify (candidate)."""

from __future__ import annotations

import shutil
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from patchproof.agent.controller import parse_pytest
from patchproof.audit import AuditLog
from patchproof.errors import PatchProofError, SIEError
from patchproof.evidence.constraints import Constraint, ExecutableStatus
from patchproof.evidence.extraction import (
    PROMPT_VERSION as EXTRACT_PROMPT,
)
from patchproof.evidence.extraction import (
    build_evidence_pool,
    extract_constraints,
)
from patchproof.llm.client import LLMError
from patchproof.mutation.generator import plan_mutants
from patchproof.mutation.runner import run_mutants
from patchproof.prepare import Preparer, snapshot_checksum
from patchproof.redact import redact
from patchproof.registry import CaseRecord
from patchproof.retrieval.pipeline import Retriever
from patchproof.tools.docker_backend import ExecutionBackend
from patchproof.tools.executor import ToolExecutor
from patchproof.tools.patching import patch_sha256, validate_patch_text
from patchproof.tools.policy import ActionPolicy
from patchproof.verification.budget import BudgetedLLM, BudgetExceeded, Phase3Budget
from patchproof.verification.context import build_verifier_context
from patchproof.verification.counterexamples import (
    PROMPT_VERSION as SPEC_PROMPT,
)
from patchproof.verification.counterexamples import (
    PROMPT_VERSION_V11 as SPEC_PROMPT_V11,
)
from patchproof.verification.counterexamples import (
    build_spec_messages,
    defining_module_hints,
    parse_specs,
)
from patchproof.verification.decision import (
    POLICY_V11,
    SUPPORTED_POLICIES,
    Decision,
    DecisionConfig,
    DecisionInputs,
    PublicResult,
    decide,
)
from patchproof.verification.freeze import SuiteIntegrityError, freeze_suite, verify_integrity
from patchproof.verification.models import (
    DecisionState,
    Reason,
    SuiteExecution,
    SuiteTest,
    canonical_json,
)
from patchproof.verification.runner import run_suite

ECV_VERSION = "ecv-1.0"


class PrepareFailure(PatchProofError):
    code = "ECV_PREPARE_FAILURE"

    def __init__(self, reason: Reason, detail: str) -> None:
        super().__init__(f"{reason.value}: {detail}")
        self.reason = reason
        self.diagnostics: dict[str, Any] = {}


def failure_funnel(
    specs: dict[str, Any], quarantine: list[dict[str, Any]], usable: int
) -> dict[str, Any]:
    """Per-stage counts and per-reason-code counts for the specification funnel (public, candidate-free)."""
    rejected = len(specs.get("rejected", []))
    valid_schema = int(specs.get("valid", 0))
    sem = [q for q in quarantine if q["stage"] == "semantic/oracle"]
    base = [q for q in quarantine if q["stage"] == "baseline"]
    codes: dict[str, int] = {}
    for q in quarantine:
        for c in q["reason_codes"]:
            codes[f"{q['stage']}:{c}"] = codes.get(f"{q['stage']}:{c}", 0) + 1
    for r in specs.get("rejected", []):
        code = str(r.get("reason", "")).split(":")[0] or "UNKNOWN"
        codes[f"static:{code}"] = codes.get(f"static:{code}", 0) + 1
    return {
        "generated": valid_schema + rejected, "schema_and_capability_valid": valid_schema,
        "semantic_oracle_valid": valid_schema - len(sem), "baseline_valid": valid_schema - len(sem) - len(base),
        "usable": usable, "reason_counts": dict(sorted(codes.items())),
    }  # fmt: skip


def resolve_frozen_policy(manifest: dict[str, Any]) -> str:
    """The policy a frozen suite is judged under comes ONLY from its (hash-verified) manifest. Fail closed."""
    ver = (manifest.get("config", {}).get("decision", {}) or {}).get("policy_version", "ecv-v1.0")
    if ver not in SUPPORTED_POLICIES:
        raise SuiteIntegrityError(
            f"unsupported policy version {ver!r} recorded in the frozen suite"
        )
    if ver == POLICY_V11 and not manifest.get("policy"):
        raise SuiteIntegrityError("an ecv-v1.1 suite must carry its frozen policy block")
    if ver != POLICY_V11 and manifest.get("policy"):
        raise SuiteIntegrityError("a v1.0 suite must not carry a v1.1 policy block")
    return ver


def _rmtree(path: Path) -> None:
    for p in [path, *path.rglob("*")]:
        if not p.is_symlink() and p.exists():
            p.chmod(p.stat().st_mode | stat.S_IWUSR)
    shutil.rmtree(path, ignore_errors=True)


@dataclass
class ECVPaths:
    runs_dir: (
        Path  # mounted read-only at /repro for suites (must be the backend's extra_mount_root)
    )
    workspace_dir: Path
    results_dir: Path

    def suite_dir(self, suite_id: str) -> Path:
        return self.runs_dir / "ecv" / suite_id

    def ws(self, case_id: str, name: str) -> Path:
        return self.workspace_dir / case_id / name


@dataclass
class VerificationReport:
    verification_id: str
    suite_id: str
    suite_digest: str | None
    case_id: str
    candidate_sha256: str
    decision: Decision
    public: dict[str, Any] = field(default_factory=dict)
    frozen: dict[str, Any] = field(default_factory=dict)
    mutation: dict[str, Any] = field(default_factory=dict)
    integrity: dict[str, Any] = field(default_factory=dict)
    suite_frozen_at: str | None = None
    policy_version: str | None = None
    budget: dict[str, Any] = field(default_factory=dict)
    duration_s: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        d = {k: v for k, v in self.__dict__.items() if k != "decision"}
        d["decision"] = self.decision.as_dict()
        d["ecv_version"] = ECV_VERSION
        d["note"] = (
            "ACCEPT = verified under the implemented checks; not proof of correctness; does not authorise merging"
        )
        return d


class ECVController:
    def __init__(
        self, *, case: CaseRecord, prep: Preparer, backend: ExecutionBackend, audit: AuditLog, paths: ECVPaths,
        evaluator_dir: Path | None, budget: Phase3Budget, decision_cfg: DecisionConfig | None = None,
        retriever: Retriever | None = None, extraction_llm: Any = None, verifier_llm: Any = None, mode: str = "sie",
        test_timeout_s: int = 300,
    ) -> None:  # fmt: skip
        if (decision_cfg or DecisionConfig()).policy_version not in SUPPORTED_POLICIES:
            raise PatchProofError(
                f"unsupported ECV policy version {(decision_cfg or DecisionConfig()).policy_version!r}"
            )  # fail closed
        self.case, self.prep, self.backend, self.audit, self.paths = (
            case,
            prep,
            backend,
            audit,
            paths,
        )
        self.evaluator_dir, self.budget, self.cfg, self.mode = (
            evaluator_dir,
            budget,
            decision_cfg or DecisionConfig(),
            mode,
        )
        self.retriever = retriever
        # SEPARATE handles, request counters and (per-call) fresh message lists for the two roles
        self.extraction_llm = (
            BudgetedLLM(extraction_llm, budget, "extraction_requests")
            if extraction_llm is not None
            else None
        )
        self.verifier_llm = (
            BudgetedLLM(verifier_llm, budget, "verifier_requests")
            if verifier_llm is not None
            else None
        )
        self.test_timeout_s = test_timeout_s

    # ------------------------------------------------------------------ helpers
    def _ev(self, action: str, outcome: str = "success", reason: str = "OK", **kw: Any) -> None:
        self.audit.emit(
            component="ecv", action=action, decision="n/a", outcome=outcome, reason_code=reason,
            case_id=self.case.instance_id, **kw,
        )  # fmt: skip

    def _executor(self, snapshot: Path, candidate: Path) -> ToolExecutor:
        return ToolExecutor(
            case_id=self.case.instance_id, snapshot_dir=snapshot, candidate_dir=candidate,
            policy=ActionPolicy(candidate, evaluator_dir=self.evaluator_dir), audit=self.audit, backend=self.backend,
            timeout_s=self.test_timeout_s,
        )  # fmt: skip

    # ------------------------------------------------------------------ PREPARE (no candidate exists here)
    def prepare(self, suite_id: str) -> dict[str, Any]:
        """Build and FREEZE the verification suite. This method has no candidate parameter by design."""
        snap_manifest = self.prep.verify(self.case)
        snap = self.prep.snapshot_dir(self.case.instance_id)
        base_ex = self._executor(snap, snap)
        diagnostics: dict[str, Any] = {}
        try:
            if self.retriever is None or self.extraction_llm is None or self.verifier_llm is None:
                raise PrepareFailure(
                    Reason.INFRASTRUCTURE_FAILURE, "retriever and both LLM handles are required"
                )
            self.budget.charge("retrieval_passes")
            t = self.audit.timer()
            out = self.retriever.retrieve(self.case.problem_statement, self.mode)
            pool = build_evidence_pool(self.case, out.selection)
            self._ev(
                "evidence_selection",
                duration_ms=t.ms(),
                details={"items": len(pool), "mode": self.mode},
            )
            diagnostics["retrieval"] = {
                k: v for k, v in out.metrics.items() if k != "sie_request_ids"
            }
            diagnostics["evidence_count"] = len(pool)
            diagnostics["unique_evidence"] = len({e.evidence_id for e in pool})
            diagnostics["provenance_groups"] = len({e.item.provenance_group for e in pool})
            ctx = build_verifier_context(
                case_id=self.case.instance_id, repository=self.case.repo, base_commit=self.case.base_commit,
                snapshot_sha256=snap_manifest["snapshot_sha256"], problem_statement=self.case.problem_statement,
                evidence=pool, template_version=f"{EXTRACT_PROMPT}/{SPEC_PROMPT}",
            )  # fmt: skip
            self._ev(
                "verifier_context_created",
                details={"evidence": len(ctx.evidence), "candidate_exposed": ctx.candidate_exposed},
            )

            ext = extract_constraints(self.extraction_llm, pool)
            diagnostics["extraction"] = {
                "constraints": len(ext.constraints),
                "rejected": ext.rejected,
            }
            diagnostics["constraints"] = [c.model_dump(mode="json") for c in ext.constraints]
            self._ev(
                "constraint_extraction",
                details={"constraints": len(ext.constraints), "rejected": len(ext.rejected)},
            )
            if not ext.constraints:
                raise PrepareFailure(
                    Reason.NO_VALID_COUNTEREXAMPLE, "no valid constraint could be extracted"
                )
            executable = [
                c
                for c in ext.constraints
                if c.executable_status == ExecutableStatus.EXECUTABLE
                and c.conflict_status.value == "none"
            ]
            if not executable:
                raise PrepareFailure(
                    Reason.INSUFFICIENT_EXECUTABLE_COVERAGE,
                    "no executable, non-conflicting constraint",
                )

            paths = [e.item.source.path for e in pool]
            syms = sorted({s for c in executable for s in c.applicable_symbols})
            hints = defining_module_hints(snap, paths, syms)
            v11 = self.cfg.policy_version == POLICY_V11
            reply = self.verifier_llm.chat(build_spec_messages(executable, hints, v11=v11))
            specs_res = parse_specs(reply.content, snapshot=snap, constraints=executable)
            if (specs_res.rejected or not specs_res.specs) and self.budget.used[
                "verifier_requests"
            ] < self.budget.max_verifier_requests:
                # ONE bounded correction round: the model sees only validator reason codes (public, candidate-free)
                reply2 = self.verifier_llm.chat(
                    build_spec_messages(executable, hints, fix=specs_res.rejected, v11=v11)
                )
                res2 = parse_specs(reply2.content, snapshot=snap, constraints=executable)
                have = {s.test_id for s in specs_res.specs}
                new = [s for s in res2.specs if s.test_id not in have]
                specs_res.specs += new
                specs_res.rejected += [{**r, "round": "2"} for r in res2.rejected]
                diagnostics["spec_correction_round"] = {"accepted_after_correction": len(new)}
            diagnostics["specs"] = {"valid": len(specs_res.specs), "rejected": specs_res.rejected}
            if not specs_res.specs:
                raise PrepareFailure(
                    Reason.NO_VALID_COUNTEREXAMPLE, "no valid counterexample specification"
                )

            policy_block: dict[str, Any] | None = None
            if v11:
                tests, policy_block = self._classify_v11(
                    suite_id, specs_res, ext.constraints, executable, pool, base_ex, diagnostics
                )
            else:
                tests = self._classify_on_base(
                    suite_id, specs_res.specs, executable, base_ex, diagnostics
                )
            if not tests:
                raise PrepareFailure(
                    Reason.NO_VALID_COUNTEREXAMPLE, "no spec survived baseline validation"
                )
            manifest = freeze_suite(
                suite_dir=self.paths.suite_dir(suite_id), suite_id=suite_id, case_id=self.case.instance_id,
                repository=self.case.repo, base_commit=self.case.base_commit, snapshot_sha256=snap_manifest["snapshot_sha256"],
                pool=pool, constraints=ext.constraints, tests=tests,
                models={"extraction": self.extraction_llm.model, "verifier": self.verifier_llm.model,
                        "embedding": getattr(self.retriever, "embed_model", None), "rerank": getattr(self.retriever, "rerank_model", None)},
                prompt_versions={"extraction": EXTRACT_PROMPT, "specs": SPEC_PROMPT_V11 if v11 else SPEC_PROMPT, "ecv": ECV_VERSION},
                policy=policy_block,
                config={"decision": self.cfg.__dict__, "mode": self.mode, "budget": self.budget.snapshot()["limits"]},
                diagnostics={**diagnostics, "extraction_request_ids": self.extraction_llm.request_ids,
                             "verifier_request_ids": self.verifier_llm.request_ids},
            )  # fmt: skip
            self._ev(
                "suite_freeze",
                details={
                    "suite_id": suite_id,
                    "digest": manifest["suite_digest"][:16],
                    "tests": len(tests),
                    "policy_version": self.cfg.policy_version,
                },
            )
            return manifest
        except PrepareFailure as exc:
            exc.diagnostics = (
                diagnostics  # public, candidate-free; persisted by the CLI for transparency
            )
            self._ev("prepare_failed", "failure", exc.reason.value)
            raise
        except (LLMError, SIEError) as exc:
            self._ev("prepare_failed", "failure", "PROVIDER_FAILURE")
            raise PrepareFailure(
                Reason.PROVIDER_FAILURE, f"{getattr(exc, 'kind', 'error')}"
            ) from exc
        except BudgetExceeded as exc:
            self._ev("prepare_failed", "failure", "BUDGET_EXHAUSTED")
            raise PrepareFailure(Reason.BUDGET_EXHAUSTED, exc.reason) from exc

    def _baseline_runs(
        self, suite_id: str, specs: list, base_ex: ToolExecutor
    ) -> list[SuiteExecution]:
        from patchproof.verification.counterexamples import compile_suite
        from patchproof.verification.runner import parse_suite_output

        draft = self.paths.runs_dir / "ecv" / f"{suite_id}.draft"
        if draft.exists():
            _rmtree(draft)
        draft.mkdir(parents=True)
        try:
            for name, text in compile_suite(specs).items():
                (draft / name).write_text(text)
            runs = []
            for _ in range(2):  # repeated base execution (stability)
                t0 = time.perf_counter()
                r = base_ex.run_ecv_suite(
                    "baseline",
                    draft,
                    timeout_s=self.budget.exec_timeout(
                        sum(s.execution_timeout for s in specs) + 20
                    ),
                )
                self.budget.add_exec(time.perf_counter() - t0)
                runs.append(
                    parse_suite_output(
                        r.output,
                        [s.test_id for s in specs],
                        exit_code=r.exit_code,
                        timed_out=bool(r.meta.get("timed_out")),
                    )
                )
            return runs
        finally:
            _rmtree(draft)

    def _classify_v11(self, suite_id: str, specs_res: Any, all_constraints: list[Constraint], executable: list[Constraint],
                      pool: list, base_ex: ToolExecutor, diagnostics: dict[str, Any]) -> tuple[list[SuiteTest], dict[str, Any]]:  # fmt: skip
        """Semantic + oracle gate, baseline interpretation, evidence classes and materiality — ALL before freeze."""
        from patchproof.mutation.operators import OPERATOR_VERSIONS
        from patchproof.verification.oracle_validation import ORACLE_VALIDATOR_VERSION
        from patchproof.verification.semantic_validation import (
            SEMANTIC_VALIDATOR_VERSION,
            interpret_baseline,
            validate_semantics,
        )

        ev_map = {e.evidence_id: e for e in pool}
        cons = {c.constraint_id: c for c in executable}
        quarantine: list[dict[str, Any]] = []
        sem: list[dict[str, Any]] = []
        gated = []
        for sp in specs_res.specs:
            r = validate_semantics(
                sp,
                cons[sp.constraint_id],
                ev_map,
                case_id=self.case.instance_id,
                base_commit=self.case.base_commit,
            )
            sem.append(r.model_dump(mode="json"))
            if r.validation_status == "VALID":
                gated.append(sp)
            else:
                quarantine.append({"test_id": sp.test_id, "constraint_id": sp.constraint_id, "status": r.validation_status, "stage": "semantic/oracle",
                                   "reason_codes": r.reason_codes, "evidence_ids": r.evidence_ids})  # fmt: skip
        tests: list[SuiteTest] = []
        baseline: dict[str, Any] = {}
        if gated:
            runs = self._baseline_runs(suite_id, gated, base_ex)
            for sp in gated:
                o = [next(x for x in run.outcomes if x.test_id == sp.test_id) for run in runs]
                bi = interpret_baseline(sp, o)
                baseline[sp.test_id] = {
                    "interpretation": bi.kind,
                    "reasons": bi.reasons,
                    "observed_category": bi.observed_category,
                }
                if not bi.usable:
                    quarantine.append({"test_id": sp.test_id, "constraint_id": sp.constraint_id, "status": "INVALID" if bi.kind == "invalid" else "UNCERTAIN",
                                       "stage": "baseline", "reason_codes": bi.reasons, "evidence_ids": list(sp.evidence_ids)})  # fmt: skip
                    continue
                con = cons[sp.constraint_id]
                cls = (
                    "definitive"
                    if con.definitive
                    else "corroborative"
                    if con.corroboration >= 2
                    else "advisory"
                )
                trusts = {ev_map[e].trust for e in con.evidence_ids if e in ev_map}
                material = (
                    "public_issue" in trusts or con.corroboration >= 2
                )  # frozen rule; never consults a candidate
                tests.append(SuiteTest(spec=sp, kind="bug_reproducing" if o[0].status == "fail" else "regression_preservation",
                                       strength="definitive" if cls == "definitive" else "advisory", baseline_status=o[0].status,
                                       evidence_class=cls, material=material, oracle_status="VALID"))  # fmt: skip
        cmat = {
            c.constraint_id: (
                "public_issue" in {ev_map[e].trust for e in c.evidence_ids if e in ev_map}
                or c.corroboration >= 2
            )
            for c in all_constraints
        }
        required = sorted(c.constraint_id for c in executable if c.definitive)
        covered = {t.spec.constraint_id for t in tests if t.evidence_class == "definitive"}
        n_inv = sum(q["status"] == "INVALID" for q in quarantine)
        n_unc = sum(q["status"] == "UNCERTAIN" for q in quarantine)
        policy = {
            "decision_policy_version": POLICY_V11,
            "semantic_validator_version": SEMANTIC_VALIDATOR_VERSION,
            "oracle_validator_version": ORACLE_VALIDATOR_VERSION,
            "mutation_operator_set": "v1.1",
            "mutation_operator_versions": OPERATOR_VERSIONS["v1.1"],
            "materiality_rule": "a non-definitive test/constraint is MATERIAL iff its constraint cites public_issue evidence or has >=2 distinct provenance groups; fixed before candidate exposure",
            "evidence_classes": {t.spec.test_id: {"class": t.evidence_class, "material": t.material} for t in tests},
            "constraint_materiality": cmat,
            "required_constraints": required,
            "uncovered_required_at_freeze": sorted(set(required) - covered),
            "quarantine": quarantine,
            "quarantine_counts": {"generated": diagnostics["specs"]["valid"] + len(diagnostics["specs"]["rejected"]), "static_rejected": len(diagnostics["specs"]["rejected"]),
                                  "valid_frozen": len(tests), "invalid": n_inv, "uncertain": n_unc, "quarantined": len(quarantine)},
            "semantic_results": sem,
            "baseline_interpretation": baseline,
        }  # fmt: skip
        diagnostics["policy_v11"] = {
            k: policy[k] for k in ("quarantine_counts", "uncovered_required_at_freeze")
        }
        diagnostics["policy_v11"]["funnel"] = failure_funnel(
            diagnostics["specs"], quarantine, len(tests)
        )
        diagnostics["policy_v11"]["quarantine"] = [
            {k: q[k] for k in ("test_id", "constraint_id", "status", "stage", "reason_codes")}
            for q in quarantine
        ]  # public-safe: ids and stable reason codes only
        self._ev("semantic_validation", details=policy["quarantine_counts"])
        return tests, policy

    def _classify_on_base(self, suite_id: str, specs: list, executable: list[Constraint], base_ex: ToolExecutor,
                          diagnostics: dict[str, Any]) -> list[SuiteTest]:  # fmt: skip
        """Run on the historical base TWICE (stability), separate bug-reproducing from regression-preserving."""
        from patchproof.verification.counterexamples import compile_suite

        draft = self.paths.runs_dir / "ecv" / f"{suite_id}.draft"
        if draft.exists():
            _rmtree(draft)
        draft.mkdir(parents=True)
        try:
            for name, text in compile_suite(specs).items():
                (draft / name).write_text(text)
            runs = []
            for _ in range(2):
                t0 = time.perf_counter()
                r = base_ex.run_ecv_suite(
                    "baseline",
                    draft,
                    timeout_s=self.budget.exec_timeout(
                        sum(s.execution_timeout for s in specs) + 20
                    ),
                )
                self.budget.add_exec(time.perf_counter() - t0)
                from patchproof.verification.runner import parse_suite_output

                runs.append(
                    parse_suite_output(
                        r.output,
                        [s.test_id for s in specs],
                        exit_code=r.exit_code,
                        timed_out=bool(r.meta.get("timed_out")),
                    )
                )
        finally:
            _rmtree(draft)
        cons = {c.constraint_id: c for c in executable}
        tests: list[SuiteTest] = []
        dropped: list[dict[str, str]] = []
        for spec in specs:
            o1 = next(o for o in runs[0].outcomes if o.test_id == spec.test_id)
            o2 = next(o for o in runs[1].outcomes if o.test_id == spec.test_id)
            if o1.status != o2.status:
                dropped.append({"test_id": spec.test_id, "reason": "UNSTABLE_ON_BASE"})
            elif o1.status not in ("pass", "fail"):
                dropped.append(
                    {
                        "test_id": spec.test_id,
                        "reason": f"BASELINE_{o1.status.upper()}: {o1.message[:80]}",
                    }
                )
            else:
                strength = "definitive" if cons[spec.constraint_id].definitive else "advisory"
                tests.append(SuiteTest(spec=spec, kind="bug_reproducing" if o1.status == "fail" else "regression_preservation",
                                       strength=strength, baseline_status=o1.status))  # fmt: skip
        diagnostics["baseline_classification"] = {
            "bug_reproducing": sum(t.kind == "bug_reproducing" for t in tests),
            "regression_preservation": sum(t.kind == "regression_preservation" for t in tests),
            "dropped": dropped,
        }
        self._ev(
            "baseline_validation",
            details=diagnostics["baseline_classification"] | {"dropped": len(dropped)},
        )
        return tests

    # ------------------------------------------------------------------ VERIFY
    def verify(
        self,
        suite_id: str,
        candidate_patch: str,
        *,
        public_targets: list[str],
        verification_id: str,
    ) -> VerificationReport:
        t0 = time.monotonic()
        sdir = self.paths.suite_dir(suite_id)
        cand_sha = patch_sha256(candidate_patch)
        rep = VerificationReport(verification_id, suite_id, None, self.case.instance_id, cand_sha,
                                 Decision(DecisionState.ABSTAIN, [Reason.INFRASTRUCTURE_FAILURE]))  # fmt: skip
        snap = self.prep.snapshot_dir(self.case.instance_id)
        ws_root = self.paths.ws(self.case.instance_id, f"ecv-{verification_id}")
        cand_dir = ws_root / "candidate"
        inputs = DecisionInputs(True, None, None, PublicResult(), [], None, [], None)
        self._eff_cfg = self.cfg
        try:
            manifest = verify_integrity(sdir)
            rep.suite_digest = manifest["suite_digest"]
            rep.suite_frozen_at = manifest["frozen_at"]
            self._ev(
                "integrity_verified", details={"digest": rep.suite_digest[:16], "when": "pre-run"}
            )
            snap_sha, _ = snapshot_checksum(snap)
            if (
                manifest["base_commit"] != self.case.base_commit
                or manifest["snapshot_sha256"] != snap_sha
            ):
                raise SuiteIntegrityError("suite was frozen for a different base snapshot")
            # a frozen suite is ALWAYS judged under the policy version it was frozen with (v1.0 manifests keep v1.0 semantics)
            from dataclasses import replace

            from patchproof.verification.models import SuiteTest as _ST

            frozen_ver = resolve_frozen_policy(
                manifest
            )  # unknown / inconsistent policy => SuiteIntegrityError => ABSTAIN
            rep.policy_version = frozen_ver
            self._ev(
                "policy_resolved",
                details={"policy_version": frozen_ver, "origin": "frozen manifest"},
            )
            self._eff_cfg = replace(self.cfg, policy_version=frozen_ver)
            inputs.policy = manifest.get("policy")
            tests = [_ST.model_validate(t) for t in manifest["tests"]]
            cons = [Constraint.model_validate(c) for c in manifest["constraints"]]
            inputs.suite_tests, inputs.constraints = tests, cons

            if ws_root.exists():
                _rmtree(ws_root)
            ws_root.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(snap, cand_dir, symlinks=True)
            for p in [cand_dir, *cand_dir.rglob("*")]:
                if not p.is_symlink():
                    p.chmod(p.stat().st_mode | stat.S_IWUSR)
            try:
                validate_patch_text(candidate_patch, cand_dir)
            except ValueError as exc:
                inputs.security_violation = str(exc)[:200]
                self._ev(
                    "candidate_rejected_security",
                    "blocked",
                    "SECURITY_POLICY_VIOLATION",
                    candidate_patch_sha256=cand_sha,
                )
                return self._finish(rep, inputs, t0)
            ex = self._executor(snap, cand_dir)
            applied = ex.apply_patch(candidate_patch)
            self._ev(
                "candidate_application",
                "success" if applied.ok else "failure",
                "APPLIED" if applied.ok else "APPLY_FAILED",
                candidate_patch_sha256=cand_sha,
            )
            if not applied.ok:
                if applied.decision.reason_code == "PATCH_PATH_REJECTED":
                    inputs.security_violation = applied.output[:200]
                else:
                    inputs.failure = "infrastructure_failure"
                return self._finish(rep, inputs, t0)

            # public tests: baseline vs candidate
            inputs.public, public_failed_base = self._public(ex, public_targets)
            rep.public = {"targets": public_targets, **inputs.public.__dict__}
            self._ev("public_tests", "success", inputs.public.candidate_outcome.upper())
            # frozen suite on candidate
            inputs.suite_run = run_suite(
                ex, sdir, "candidate", self.budget, expected_digest=rep.suite_digest
            )
            rep.frozen = {"outcomes": [o.model_dump() for o in inputs.suite_run.outcomes], "timed_out": inputs.suite_run.timed_out,
                          "infrastructure_error": inputs.suite_run.infrastructure_error}  # fmt: skip
            self._ev(
                "counterexample_execution",
                details={
                    "failed": [o.test_id for o in inputs.suite_run.outcomes if o.status == "fail"]
                },
            )
            # mutation adequacy (skipped when a definitive failure already determines REJECT: saves budget)
            already_rejected = bool(inputs.public.new_failures) or any(
                o.status == "fail" and t.strength == "definitive"
                for t in inputs.suite_tests
                for o in inputs.suite_run.outcomes
                if o.test_id == t.spec.test_id
            )
            if already_rejected:
                from patchproof.mutation.models import MutationSummary

                summary = MutationSummary(
                    unavailable_reason="skipped: a definitive failure already determines REJECT"
                )
                inputs.mutation = summary.as_view()
                rep.mutation = summary.model_dump(mode="json")
                verify_integrity(sdir, expected_digest=rep.suite_digest)
                rep.integrity = {
                    "suite_digest_before_and_after": rep.suite_digest,
                    "snapshot_sha256": manifest["snapshot_sha256"],
                    "ok": True,
                }
                return self._finish(rep, inputs, t0)
            plans = plan_mutants(
                cand_dir,
                candidate_patch,
                max_attempts=2 * self.budget.max_mutants,
                operator_set="v1.1" if self._eff_cfg.policy_version == POLICY_V11 else "v1.0",
            )
            summary = run_mutants(
                plans, candidate_dir=cand_dir, mutants_root=ws_root / "mutants",
                make_executor=lambda d: self._executor(snap, d), suite_dir=sdir, expected_digest=rep.suite_digest,
                public_targets=public_targets, public_baseline_failed=public_failed_base,
                candidate_ecv=inputs.suite_run, budget=self.budget,
            )  # fmt: skip
            inputs.mutation = summary.as_view()
            rep.mutation = summary.model_dump(mode="json")
            self._ev(
                "mutation_execution",
                details={
                    "eligible": summary.eligible,
                    "killed": summary.killed,
                    "score": summary.mutation_score,
                },
            )
            # integrity AFTER execution (suite and historical base unchanged)
            verify_integrity(sdir, expected_digest=rep.suite_digest)
            if snapshot_checksum(snap)[0] != manifest["snapshot_sha256"]:
                raise SuiteIntegrityError("historical base snapshot changed during verification")
            rep.integrity = {
                "suite_digest_before_and_after": rep.suite_digest,
                "snapshot_sha256": manifest["snapshot_sha256"],
                "ok": True,
            }
        except SuiteIntegrityError as exc:
            inputs.integrity_ok = False
            rep.integrity = {"ok": False, "error": str(exc)[:200]}
            self._ev("integrity_failure", "failure", "SUITE_INTEGRITY_FAILURE")
        except BudgetExceeded as exc:
            inputs.failure = "budget_exhausted"
            rep.budget["exhausted"] = exc.reason
            self._ev("budget_exhausted", "failure", exc.reason.upper())
        except PatchProofError as exc:
            inputs.failure = "infrastructure_failure"
            self._ev("verification_error", "failure", getattr(exc, "code", "ERROR"))
        finally:
            if ws_root.exists():
                _rmtree(ws_root)
        return self._finish(rep, inputs, t0)

    def _public(self, ex: ToolExecutor, targets: list[str]) -> tuple[PublicResult, set[str]]:
        if not targets:
            return PublicResult(), set()
        base = parse_pytest(*self._pytest(ex, targets, "snapshot"))
        cand = parse_pytest(*self._pytest(ex, targets, "candidate"))
        new_fail = sorted(set(cand["failed"]) - set(base["failed"]))
        ok = (
            cand["outcome"] in ("passed", "failed")
            and cand["passed"] > 0
            and base["outcome"] in ("passed", "failed")
        )
        return PublicResult(ok, new_fail, cand["outcome"], base["outcome"], cand["passed"]), set(
            base["failed"]
        )

    def _pytest(
        self, ex: ToolExecutor, targets: list[str], which: str
    ) -> tuple[str, int | None, bool]:
        t0 = time.perf_counter()
        r = ex.run_tests(
            targets,
            flags=("-q", "--tb=short", "-rf"),
            workspace=which,
            timeout_s=self.test_timeout_s,
        )
        self.budget.add_exec(time.perf_counter() - t0)
        return r.output, r.exit_code, bool(r.meta.get("timed_out"))

    def _finish(
        self, rep: VerificationReport, inputs: DecisionInputs, t0: float
    ) -> VerificationReport:
        rep.decision = decide(inputs, getattr(self, "_eff_cfg", self.cfg))
        rep.budget = {**rep.budget, **self.budget.snapshot()}
        rep.duration_s = round(time.monotonic() - t0, 2)
        out = self.paths.results_dir / rep.verification_id
        out.mkdir(parents=True, exist_ok=True)
        (out / "verification_results.json").write_text(redact(canonical_json(rep.as_dict())))
        if rep.mutation:
            (out / "mutation_results.json").write_text(canonical_json(rep.mutation))
        self.audit.emit(
            component="ecv", action="decision", decision={"ACCEPT": "allow", "REJECT": "deny", "ABSTAIN": "abstain"}[rep.decision.state.value],
            outcome="success", reason_code=rep.decision.reasons[0].value, case_id=self.case.instance_id,
            candidate_patch_sha256=rep.candidate_sha256, details={"state": rep.decision.state.value, "reasons": [r.value for r in rep.decision.reasons]},
        )  # fmt: skip
        return rep


def abstain_from_prepare_failure(exc: PrepareFailure) -> Decision:
    return Decision(
        DecisionState.ABSTAIN, [exc.reason], {"stage": "prepare", "detail": str(exc)[:200]}
    )
