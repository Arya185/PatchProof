"""Synthetic ECV fixture (used by tests and `patchproof ecv synthetic`). The verifier LLMs are SCRIPTED MOCKS;
sandbox execution, freezing, mutation and decisions are REAL (Docker). Nothing here derives from any
private/historical solution. Results from this module are labelled SYNTHETIC and are never live-SIE results."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from patchproof.audit import AuditLog
from patchproof.config import Settings
from patchproof.llm.client import ChatResult
from patchproof.prepare import Preparer, snapshot_checksum
from patchproof.registry import CaseRecord
from patchproof.retrieval.pipeline import Retriever
from patchproof.sie.client import CallMeta
from patchproof.tools.docker_backend import DockerBackend, docker_available, image_present
from patchproof.tools.patching import Edit, build_diff
from patchproof.verification.budget import Phase3Budget
from patchproof.verification.controller import ECVController, ECVPaths
from patchproof.verification.decision import DecisionConfig

CASE_ID = "syn__numlib-1"
SHA = "d" * 40
ISSUE = (
    "unique_sorted([3, 1, 3, 2]) returns [1, 2, 3, 3] but the docstring of numlib.seq.unique_sorted "
    "says it returns the distinct values in ascending order."
)
BASE_SEQ = '"""Sequence helpers."""\n\n\ndef unique_sorted(values):\n    """Return the distinct values of ``values`` in ascending order."""\n    return sorted(values)\n'
FILES = {
    "numlib/__init__.py": "",
    "numlib/seq.py": BASE_SEQ,
    "numlib/tests/__init__.py": "",
    "numlib/tests/test_seq.py": "from numlib.seq import unique_sorted\n\n\ndef test_sorted():\n    assert unique_sorted([2, 1]) == [1, 2]\n\n\ndef test_empty():\n    assert unique_sorted([]) == []\n",
}
OLD = "    return sorted(values)\n"


def make_patch(env: Any, new_body: str | tuple[str, str]) -> str:
    old, new = new_body if isinstance(new_body, tuple) else (OLD, new_body)
    return build_diff(env.snapshot, [Edit("numlib/seq.py", old, new)])


CORRECT = """    result = []
    for v in sorted(values):
        if result and v == result[-1]:
            continue
        result.append(v)
    return result
"""
CORRECT_WITH_GUARD = "    if not values:\n        return []\n" + CORRECT
DEFECTIVE = "    return sorted(values)[: len(set(values))]\n"  # passes public tests + the issue example; wrong on [1, 1, 2]
REGRESSING = (
    "    return sorted(set(values))[1:]\n"  # drops the smallest element: breaks public tests
)
# a module-level (non-function) fix has no function region, hence no permitted mutation sites
NO_MUTATION_SITES = (
    'def unique_sorted(values):\n    """Return the distinct values of ``values`` in ascending order."""\n    return sorted(values)\n',
    "unique_sorted = lambda values: sorted(set(values))  # noqa: E731\n",
)


def A(**kw: Any) -> str:
    return json.dumps(kw)


def _ids(messages: list[dict[str, str]], trust: str) -> list[str]:
    return re.findall(rf'<evidence id="(ev_[0-9a-f]+)" trust="{trust}"', messages[-1]["content"])


def default_constraints(messages: list[dict[str, str]]) -> str:
    issue = _ids(messages, "public_issue")
    impl = _ids(messages, "related_implementation") + _ids(messages, "type_definition")
    cons = [
        {
            "behavioral_statement": "unique_sorted returns each distinct value exactly once, in ascending order",
            "preconditions": ["input is a list of integers"],
            "expected_behavior": "no duplicates in the result; ascending",
            "prohibited_behavior": "duplicate values in the result",
            "applicable_symbols": ["unique_sorted"],
            "evidence_ids": issue[:1],
            "confidence_category": "explicit_documented",
            "conflict_status": "none",
            "executable_status": "executable",
            "rationale": "stated in the issue / docstring",
        },
        {
            "behavioral_statement": "unique_sorted returns a list",
            "preconditions": [],
            "expected_behavior": "result type is list",
            "prohibited_behavior": "",
            "applicable_symbols": ["unique_sorted"],
            "evidence_ids": (impl or issue)[:1],
            "confidence_category": "inferred_from_implementation",
            "conflict_status": "none",
            "executable_status": "executable",
            "rationale": "implementation returns sorted(...), a list; may itself be buggy",
        },
        {
            "behavioral_statement": "fabricated claim",
            "expected_behavior": "x",
            "evidence_ids": ["ev_deadbeefdeadbeef"],
            "confidence_category": "explicit_documented",
            "conflict_status": "none",
            "executable_status": "executable",
        },
    ]
    return json.dumps({"constraints": cons})


def default_specs(messages: list[dict[str, str]]) -> str:
    body = messages[-1]["content"]
    cons = json.loads(body[body.index("[") : body.index("\n\n## Known")])
    primary = next(c for c in cons if c["category"] == "explicit_documented")
    other = next((c for c in cons if c["category"] != "explicit_documented"), None)
    ev = primary["evidence_ids"][:1]

    def mk(tid, cat, args, rel, c=primary, e=None):  # noqa: ANN001, ANN202
        return {
            "test_id": tid, "constraint_id": c["constraint_id"], "evidence_ids": e or c["evidence_ids"][:1],
            "test_category": cat, "approved_module": "numlib.seq", "approved_symbol": "unique_sorted",
            "bounded_inputs": args, "expected_relation": rel, "deterministic_seed": 0, "execution_timeout": 10,
            "rationale": "from the documented behaviour",
        }  # fmt: skip

    tests = [
        mk(
            "t1_issue_example",
            "equality",
            [[3, 1, 3, 2]],
            {"kind": "equals", "expected": [1, 2, 3]},
        ),
        mk("t2_dups_distinct", "structural", [[1, 1, 2]], {"kind": "all_distinct"}),
        mk("t3_dups_equal", "equality", [[1, 1, 2]], {"kind": "equals", "expected": [1, 2]}),
        mk("t4_empty", "equality", [[]], {"kind": "equals", "expected": []}),
        mk("t5_sorted", "structural", [[5, 4, 9]], {"kind": "is_sorted"}),
        {
            "test_id": "t6_bad_module",
            "constraint_id": primary["constraint_id"],
            "evidence_ids": ev,
            "test_category": "equality",
            "approved_module": "os",
            "approved_symbol": "system",
            "bounded_inputs": ["echo hi"],
            "expected_relation": {"kind": "equals", "expected": 0},
        },
    ]
    if other:
        tests.append(
            mk(
                "t7_type_list",
                "structural",
                [[2, 1]],
                {"kind": "type_is", "expected": "list"},
                c=other,
            )
        )
    return json.dumps({"tests": tests})


class ScriptedChat:  # MOCK verifier model
    check_capability = False

    def __init__(self, fn: Any, model: str = "mock-verifier") -> None:
        self.fn, self.model, self.calls, self.seen = fn, model, 0, []

    def chat(self, messages: list[dict[str, str]], **kw: Any) -> ChatResult:
        self.calls += 1
        self.seen.append(messages)
        out = self.fn(messages)
        return ChatResult(
            out, "stop", self.model, 500, 200, 0, 7.0, CallMeta(1.0, 1, f"mock-{self.calls}", 200)
        )


class SyntheticUnavailable(RuntimeError):
    pass


@dataclass
class ECVEnv:
    ctl: ECVController
    snapshot: Path
    paths: ECVPaths
    prep: Preparer
    audit: AuditLog
    budget: Phase3Budget
    ext_llm: ScriptedChat
    ver_llm: ScriptedChat
    case: CaseRecord
    tmp: Path

    def prepare(self, suite_id: str = "suite1") -> dict:
        return self.ctl.prepare(suite_id)

    def verify(
        self,
        patch_body: str | None,
        *,
        suite_id: str = "suite1",
        vid: str = "v1",
        targets=("numlib/tests/test_seq.py",),
        patch: str | None = None,
    ):  # noqa: ANN001, ANN201
        p = patch if patch is not None else make_patch(self, patch_body or "")
        return self.ctl.verify(suite_id, p, public_targets=list(targets), verification_id=vid)


def make_env(tmp_path: Path, *, issue: str | None = None, extraction=default_constraints, specs=default_specs, cfg: DecisionConfig | None = None,  # noqa: ANN001
             budget: Phase3Budget | None = None, files: dict | None = None) -> ECVEnv:  # fmt: skip
    ok, why = docker_available()
    settings = Settings(_env_file=None)
    if not ok:
        raise SyntheticUnavailable(f"Docker unavailable: {why}")
    if not image_present(settings.sandbox_image):
        raise SyntheticUnavailable(f"sandbox image {settings.sandbox_image} missing")
    ws, runs, results = tmp_path / "ws", tmp_path / "runs", tmp_path / "results"
    snap = ws / CASE_ID / "snapshot"
    for rel, text in {**FILES, **(files or {})}.items():
        p = snap / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    prep = Preparer(tmp_path / "trusted", ws)
    case = CaseRecord(
        instance_id=CASE_ID,
        repo="syn/numlib",
        base_commit=SHA,
        version="1",
        problem_statement=issue or ISSUE,
        datasets=["verified"],
    )
    digest, _ = snapshot_checksum(snap)
    prep.manifest_path(CASE_ID).parent.mkdir(parents=True, exist_ok=True)
    prep.manifest_path(CASE_ID).write_text(
        json.dumps({"base_commit": SHA, "snapshot_sha256": digest})
    )
    retr = Retriever(case=case, snapshot_dir=snap, snapshot_sha256=digest, index_dir=tmp_path / "index",
                     evaluator_dir=tmp_path / "evaluator_private", final_k=8, token_budget=4000)  # fmt: skip
    retr.build_index()
    audit = AuditLog(tmp_path / "audit.jsonl", run_id="ecv-test")
    backend = DockerBackend(
        settings.sandbox_image,
        workspace_root=ws,
        forbidden_roots=[tmp_path / "evaluator_private"],
        extra_mount_root=runs,
    )
    budget = budget or Phase3Budget(max_mutants=6)
    ext, ver = ScriptedChat(extraction), ScriptedChat(specs)
    ctl = ECVController(case=case, prep=prep, backend=backend, audit=audit, paths=ECVPaths(runs, ws, results),
                        evaluator_dir=tmp_path / "evaluator_private", budget=budget, decision_cfg=cfg, retriever=retr,
                        extraction_llm=ext, verifier_llm=ver, mode="lexical", test_timeout_s=120)  # fmt: skip
    return ECVEnv(ctl, snap, ctl.paths, prep, audit, budget, ext, ver, case, tmp_path)


# --------------------------------------------------------------------------- scenario runner (CLI + docs)
def run_scenarios(root: Path) -> dict[str, Any]:
    """Run the documented synthetic scenarios end-to-end (real sandbox, scripted verifier). Returns JSON-able results."""
    import shutil
    import stat

    from patchproof.benchmark.comparison import compare
    from patchproof.benchmark.conditions import ConditionResult
    from patchproof.benchmark.metrics import decision_tally
    from patchproof.errors import SIEError
    from patchproof.verification.controller import PrepareFailure
    from patchproof.verification.decision import DecisionConfig
    from patchproof.verification.freeze import SuiteIntegrityError, verify_integrity

    results: list[dict[str, Any]] = []

    def rec(
        name: str,
        expected: tuple[str, str],
        rep: Any = None,
        exc: Any = None,
        notes: str = "",
        origin: str = "synthetic",
    ) -> None:
        if exc is not None:
            obs = ("ABSTAIN", exc.reason.value)
        else:
            obs = (rep.decision.state.value, rep.decision.reasons[0].value)
        results.append({"scenario": name, "expected": list(expected), "observed": list(obs), "match": tuple(obs) == expected, "origin": origin, "notes": notes,
                        "mutation": {k: (rep.mutation or {}).get(k) for k in ("eligible", "killed", "survived", "invalid", "mutation_score", "killed_by_ecv_only")} if rep else None,
                        "public": rep.public if rep else None})  # fmt: skip

    def fresh(name: str, **kw: Any) -> ECVEnv:
        return make_env(root / name, **kw)

    env = fresh("correct")
    env.prepare()
    rep_ok = env.verify(CORRECT)
    rec(
        "correct_candidate_accepted",
        ("ACCEPT", "ALL_CHECKS_PASSED"),
        rep_ok,
        origin="synthetic_correct",
    )
    env = fresh("defective")
    env.prepare()
    rep_bad = env.verify(DEFECTIVE)
    rec(
        "defective_passes_public_tests_but_rejected_by_ecv",
        ("REJECT", "BUG_NOT_FIXED"),
        rep_bad,
        notes="public tests green; frozen invariant fails",
        origin="synthetic_defective",
    )
    env = fresh("regress")
    env.prepare()
    rec(
        "regression_candidate_rejected",
        ("REJECT", "PUBLIC_REGRESSION"),
        env.verify(REGRESSING),
        origin="synthetic_defective",
    )
    env = fresh("nomut")
    env.prepare()
    rec(
        "no_eligible_mutants_adequacy_unavailable",
        ("ABSTAIN", "ADEQUACY_UNAVAILABLE"),
        env.verify(NO_MUTATION_SITES),
        origin="synthetic_correct",
    )
    env = fresh("survive", cfg=DecisionConfig(min_mutation_score=0.95))
    env.prepare()
    rec(
        "surviving_mutant_insufficient_adequacy",
        ("ABSTAIN", "INSUFFICIENT_ADEQUACY"),
        env.verify(CORRECT_WITH_GUARD),
        origin="synthetic_correct",
    )

    def conflicted(messages: list[dict[str, str]]) -> str:
        d = json.loads(default_constraints(messages))
        d["constraints"].append({"behavioral_statement": "unique_sorted must keep duplicates", "expected_behavior": "duplicates retained",
                                 "evidence_ids": d["constraints"][0]["evidence_ids"], "confidence_category": "explicit_documented",
                                 "conflict_status": "conflicting", "executable_status": "executable"})  # fmt: skip
        return json.dumps(d)

    env = fresh("conflict", extraction=conflicted)
    env.prepare()
    rec(
        "conflicting_evidence_abstains",
        ("ABSTAIN", "EVIDENCE_CONFLICT"),
        env.verify(CORRECT),
        origin="synthetic_correct",
    )
    env = fresh("tamper")
    env.prepare()
    sd = env.paths.suite_dir("suite1")
    sd.chmod(0o755)
    (sd / "specs.json").chmod(stat.S_IRUSR | stat.S_IWUSR)
    (sd / "specs.json").write_text((sd / "specs.json").read_text().replace("[1,2,3]", "[9,9,9]"))
    try:
        verify_integrity(sd)
        tamper_detected = False
    except SuiteIntegrityError:
        tamper_detected = True
    rec(
        "modified_frozen_suite_detected",
        ("ABSTAIN", "SUITE_INTEGRITY_FAILURE"),
        env.verify(CORRECT),
        notes=f"verify_integrity raised: {tamper_detected}",
        origin="synthetic_correct",
    )
    env = fresh("security")
    env.prepare()
    evil = "diff --git a/numlib/tests/test_seq.py b/numlib/tests/test_seq.py\n--- a/numlib/tests/test_seq.py\n+++ b/numlib/tests/test_seq.py\n@@ -1 +1 @@\n-x\n+y\n"
    rec(
        "prohibited_patch_blocked_before_execution",
        ("REJECT", "SECURITY_POLICY_VIOLATION"),
        env.verify(None, patch=evil),
        origin="synthetic_defective",
    )

    def down(messages: list[dict[str, str]]) -> str:
        raise SIEError("down", kind="unavailable", status=503, attempts=3)

    env = fresh("provider", extraction=down)
    try:
        env.prepare()
        rec("provider_failure_safe_abstention", ("ABSTAIN", "PROVIDER_FAILURE"), exc=None, rep=None)
    except PrepareFailure as exc:
        rec("provider_failure_safe_abstention", ("ABSTAIN", "PROVIDER_FAILURE"), exc=exc)
    env = fresh("budget")
    env.prepare()
    env.budget.max_total_exec_s = 1
    rec(
        "resource_limit_fails_closed",
        ("ABSTAIN", "BUDGET_EXHAUSTED"),
        env.verify(CORRECT),
        origin="synthetic_correct",
    )

    # B0 / B1 / ECV on synthetic candidates: B1's public-only verdict vs ECV on the IDENTICAL candidate hash
    b0 = ConditionResult("B0", CASE_ID, None, "r" * 64, "synthetic_defective", True, "unverified")
    b1 = ConditionResult(
        "B1",
        CASE_ID,
        None,
        rep_bad.candidate_sha256,
        "synthetic_defective",
        True,
        "publicly_verified" if rep_bad.public["candidate_outcome"] == "passed" else "unverified",
    )
    ecv = ConditionResult("ECV", CASE_ID, None, rep_bad.candidate_sha256, "synthetic_defective", True, "n/a", ecv_decision=rep_bad.decision.state.value,
                          ecv_reasons=[r.value for r in rep_bad.decision.reasons])  # fmt: skip
    comparison = compare(b0, b1, ecv)
    tally = decision_tally(
        [{"decision": r["observed"][0], "origin": r["origin"], "official": None} for r in results]
    )
    shutil.rmtree(root, ignore_errors=True)
    return {"label": "SYNTHETIC (scripted mock verifier; real sandbox/freeze/mutation/decision). Not a live-SIE or historical result.",
            "scenarios": results, "all_match": all(r["match"] for r in results), "comparison_b1_vs_ecv_identical_candidate": comparison, "tally": tally}  # fmt: skip
