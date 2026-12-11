"""Phase 9.2 predeclared protocol: builds, freezes and verifies the protocol manifest. The manifest must be frozen BEFORE any model request; e2.py --paid refuses to run unless `verify()` is OK."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import e1_fixtures as F1  # noqa: E402
import e2_fixtures as F2  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
MANIFEST = HERE / "protocol_manifest.json"
FILES = ("common.py", "e1_fixtures.py", "e1.py", "e2_fixtures.py", "e2.py", "protocol.py")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _file(rel: str) -> str | None:
    p = REPO / rel
    return _sha(p.read_bytes()) if p.exists() else None


def build() -> dict[str, object]:
    return {
        "protocol": "phase9_2-finalist-oracle-eval-1", "version_under_test": "ecv-next-expressibility-0.4 (frozen; not modified after observing outcomes; any defect found => stop and report)",
        "evaluation_types": {"E1": "deterministic capability validation (no inference; scripted specifications)", "E2": "controlled model evaluation (live generation; development fixtures)", "E3": "exploratory historical-input evaluation: POST-HOC EXPLORATORY, INFORMED BY PHASE 8 DIAGNOSTICS (optional)"},
        "objective": "Establish controlled capabilities of 0.4; measure the effect of the grammar-aware prompt/feedback/validator versus the native 0.3 stack on newly constructed fixtures; check whether the rule-stage bottleneck is reduced. Negative and inconclusive outcomes are reported.",
        "hypotheses": ["H1 (E1): documentation-example regression coverage is accepted, candidate regressions are detected, stale/contradictory examples are quarantined and never become defect oracles, and every invalid input fails closed.",
                       "H2 (E2): on the doctest-form fixture (G2) P1 retains a usable regression oracle and P0 cannot (validator expressibility), while on the legacy-compatible fixture (G1) P1 is not worse than P0.",
                       "H3 (E2): P1 does not increase incorrect acceptances on unsupported/ambiguous fixtures (G3, G4).",
                       "Null/negative outcomes (no difference, P1 worse, all specifications rejected) are valid results and are reported as such. No significance testing; n=4 fixtures x 2 conditions."],
        "conditions": {"P0": "native ecv-next-controller-0.3: prompt3 + feedback of frozen ecv_next + validate_spec2 (SuccessorController)", "P1": "native ecv-next-expressibility-0.4: prompt4 + feedback4 + validate_spec4 (SuccessorController4)"},
        "attribution_note": "P0 vs P1 changes guidance AND validator expressibility together; differences are not attributed solely to the prompt. Offline cross-validation is run only where a rule exists in both registries; unavailable cross-evaluations are recorded, not forced.",
        "e1": {"fixtures": "small benign synthetic Python packages (numutil, textutil, listutil), public-doc style examples, independently specified expected behavior", "expected_behaviors": F1.EXPECTED, "mutants": {k: v[0] for k, v in F1.MUTANTS.items()},
               "gate": "all mandatory scenarios (S1-S7) match their predeclared expectations; otherwise NO-GO and no paid experiment", "no_claim": "no complete ACCEPT verdict is claimed from regression coverage alone; mutation adequacy is run only in S8 on predeclared constructed mutants"},
        "e2": {"fixtures": {k: {kk: (list(map(list, vv)) if kk == "docs" else vv) for kk, vv in v.items()} for k, v in F2.FIXTURES.items()}, "selection_criteria": "one legacy-compatible, one explicit doctest example, one with incomplete applicability information, one unsupported/ambiguous; chosen before any model response; evidence spans equal the whole evidence text to remove span-arithmetic as a confound (a limitation: real evidence is longer)",
               "identical_across_conditions": ["evidence text and spans", "constraint descriptions", "preconditions", "approved symbols", "model", "generation settings", "max_tokens", "context"], "order": F2.FIXTURE_ORDER, "counterbalanced_condition_order": [list(x) for x in __import__("e2").PLAN],
               "snapshot_modules_sha256": _sha(json.dumps(F2.MODULES, sort_keys=True).encode()),
               "metrics_primary": ["schema-valid specifications", "evidence-grounded specifications (identity+span ok)", "supported oracle-rule matches (rule stage ok)", "semantically valid specifications (passed all pre-baseline stages)", "usable regression oracles", "usable defect-covering oracles", "correct unsupported-constraint reporting (parsed from the raw reply; the controllers themselves do not consume it)"],
               "metrics_secondary": ["rule-stage rejection counts", "missing-precondition rejections", "correction-round recovery", "incorrect or unsupported acceptance", "logical requests", "HTTP attempts", "input/output tokens", "reported credits", "missing usage records", "runtime"],
               "reporting": "counts with denominators, fixture-level outcomes beside pooled counts; a larger specification count is not treated as better by itself",
               "model": {"id": "deepseek-ai/DeepSeek-V4.1-Flash-1017", "temperature": 0.0, "reasoning_effort": "none (dropped by the client when the model has no effort control)", "max_tokens_per_request": 640, "provider": "SIE serverless chat completions via the shared guarded transport"},
               "correction_policy": "controller-native: at most one correction response per condition and fixture, triggered by the controller when a required constraint is uncovered; no manual repair of model specifications; no retry of malformed responses beyond the transport's one eligible transient retry"},
        "budgets": {"logical_generation_requests": 24, "http_attempts_incl_metadata_and_retries": 36, "input_tokens_reserved": 60000, "output_tokens_requested": 12000, "sie_credits_reported": 2500, "retries_per_logical_request": 1, "paid_wall_minutes": 45,
                    "e2_planned": "4 fixtures x 2 conditions x up to 2 requests = 16 logical requests; 16 x 640 = 10240 requested output tokens", "enforcement": "patchproof.budget_next.BudgetController via guarded transport; blocks before dispatch; credits are a soft target on provider-reported usage, not a financial cap"},
        "stopping_rules": ["any BudgetBlocked or halted controller state ends paid execution immediately", "two consecutive generation calls without reported credits halt paid execution", "a failed E1 gate prevents any paid request", "a failed protocol verification prevents any paid request", "an implementation defect in 0.4 stops the phase; remediation needs a separate version and authorization"],
        "e3": {"decision": "NOT EXECUTED (predeclared)", "reasons": ["output-token arithmetic: E2 requests up to 10,240 of the 12,000 authorized output tokens, leaving no room for 8 further requests at the same per-request cap without selectively changing budgets",
                                                                       "the Phase 8 runs persisted prompt hashes and evidence metadata but not the exact generation messages (constraint texts and evidence text as shown to the model), so a verifiably faithful replay of the original inputs is not available; reconstructed inputs would not be described as exact replays"]},
        "analysis_plan": "e2.py --analyze: per fixture/condition table, pooled counts with denominators, rule-stage rejection counts, cross-validator attribution table, resource accounting; distinguishes static grammar compatibility (Phase 9.1 census), implemented capability, deterministic controlled verification (E1), model behavior (E2), exploratory (none), real-world effectiveness (unestablished).",
        "restrictions": ["no held-out SWE-bench tests, official solutions or previously graded patches as fixture material", "no arbitrary generated code execution (only validated typed specs run in the restricted sandbox)", "no repair runs, no grading, no historical artifact modification", "no commit/push/deploy; no dashboard change; no Phase 9.3"],
        "pre_freeze_development_disclosure": "Before freezing, the E1 harness was dry-run once and the E2 harness was dry-run with scripted empty replies to debug the harness itself. No model output had been observed. The dry-run results are not used.",
        "digests": {"experiment_files_sha256": {n: _sha((HERE / n).read_bytes()) for n in FILES if n != "protocol.py"}, "version_manifest_0_4_sha256": _file("src/patchproof/ecv_next4/protocol_manifest_0_4.sha256"),
                    "phase9_1_finalist_manifest_sha256": _file("evidence/finalist/MANIFEST.sha256"), "original_evidence_manifest_sha256": _file("evidence/MANIFEST.json"),
                    "frozen_parent_manifests": {n: _file(f"src/patchproof/{n}") for n in ("ecv_next/protocol_manifest_0_1.sha256", "ecv_next2/protocol_manifest_0_2.sha256", "ecv_next3/protocol_manifest_0_3.sha256", "ecv_next4/protocol_manifest_0_4.sha256")},
                    "ecv_next4_source_sha256": {p.name: _sha(p.read_bytes()) for p in sorted((REPO / "src/patchproof/ecv_next4").glob("*.py"))}},
        "parent_manifest": "evidence/finalist/MANIFEST.json (Phase 9.1)",
    }


def freeze() -> str:
    body = json.dumps(build(), indent=1, sort_keys=True)
    MANIFEST.write_text(body)
    MANIFEST.with_suffix(".sha256").write_text(_sha(body.encode()) + "\n")
    return _sha(body.encode())


def verify() -> dict[str, object]:
    if not MANIFEST.exists():
        return {"ok": False, "why": "not frozen"}
    body = MANIFEST.read_text()
    now = build()
    return {"ok": json.loads(body) == json.loads(json.dumps(now, sort_keys=True)) and _sha(body.encode()) == MANIFEST.with_suffix(".sha256").read_text().strip(), "digest": _sha(body.encode())}


if __name__ == "__main__":
    print(freeze() if "--freeze" in sys.argv else json.dumps(verify()))
