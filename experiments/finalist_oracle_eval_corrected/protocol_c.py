"""Phase 9.2B protocol: build/freeze/verify. run_c.py --paid refuses unless verify() is OK and readiness_gate.json passed."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures_c as G  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = REPO / "evidence/finalist/phase9_2b"
MANIFEST = HERE / "protocol_manifest.json"
FILES = ("ctl_common.py", "fixtures_c.py", "readiness.py", "run_c.py")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _f(rel: str) -> str | None:
    p = REPO / rel
    return _sha(p.read_bytes()) if p.exists() else None


def build() -> dict:
    gate = json.loads((OUT / "readiness_gate.json").read_text())
    return {
        "protocol": "phase9_2b-corrected-oracle-generation-1",
        "objective": "Under a corrected input contract, determine whether the 0.4 grammar-aware prompt/feedback plus documentation-example grammar produces usable model-generated specifications, compared with the frozen 0.3 stack. Negative and inconclusive results are valid.",
        "prior_defects": ["Phase 9.2 E2: no fixture told the generator the approved module path (the frozen controllers show only constraint id/status/statement/expected/preconditions/evidence ids and evidence id/digest/trust/text); 12 of 12 specifications failed at the module stage; E2 carried no information about later stages.",
                          "Phase 9.2 E2-R (post-hoc, 1 fixture, initial request only): the 0.4 specification had span_end one code point short (rejected fail-closed); the 0.3 specification chose an unsupported rule."],
        "input_contract": {"carrier": "existing constraint fields (statement, expected_behavior, preconditions) of the frozen controllers; no verifier code modified", "fields": ["approved module path", "approved symbol (the only callable specifications may call)", "applicability", "evidence ids and the document name", "evidence length in code points",
                           "exact half-open offsets [start, end) of the relevant evidence text (deterministically derived from the evidence)", "required preconditions", "supported expression types: given by each condition's own native prompt"],
                           "not_provided": ["the oracle rule to use", "the expected output (only what the public evidence itself contains)", "any corrected or pre-built specification"], "identical_for_conditions": "constraint and evidence JSON payloads are byte-identical for P0 and P1 (checked in the readiness gate)",
                           "label": "EXPERIMENTAL INPUT-CONTEXT IMPROVEMENT; results are not comparable to E2 solely as a verifier effect"},
        "fixtures": {k: {kk: (list(vv) if isinstance(vv, tuple) else vv) for kk, vv in v.items()} for k, v in G.FIXTURES.items()}, "fixture_modules_sha256": _sha(json.dumps(G.MODULES, sort_keys=True).encode()), "intended_spans": {k: list(G.intended_span(k)) for k in G.ORDER},
        "groups": {"A": "shared legacy grammar (prose explicit example); A1 has a defect constraint (issue evidence + baseline bug), A2 regression only", "B": "documentation (doctest) examples supported only by 0.4; expected regression coverage only", "C": "negative controls: C1 insufficient applicability (the evidence documents a different callable than the approved symbol), C2 ambiguous/non-guaranteed evidence"},
        "conditions": {"P0": "frozen ecv-next-controller-0.3 prompt3 + frozen feedback + validate_spec2 (SuccessorController)", "P1": "frozen ecv-next-expressibility-0.4 prompt4 + feedback4 + validate_spec4 (SuccessorController4)"},
        "model": {"id": "deepseek-ai/DeepSeek-V4.1-Flash-1017", "temperature": 0.0, "max_tokens_per_request": 640, "reasoning_effort": "none (as configured)", "provider": "SIE serverless chat completions through the guarded transport"},
        "order": [list(x) for x in G.PLAN], "order_note": "counterbalanced: the first condition alternates per fixture",
        "correction_policy": "controller-native: at most one correction response per condition and fixture (triggered when a required constraint is uncovered); no manual repair; no automatic span repair; no retry beyond the transport's single eligible transient retry; no added requests",
        "limits": {"logical_generation_requests": 24, "http_attempts_incl_metadata_and_retries": 36, "input_tokens_reserved": 80000, "output_tokens_requested": 15360, "output_tokens_per_request": 640, "credits_reported_threshold": 2500, "retries_per_request": 1,
                   "embedding_requests": 0, "rerank_requests": 0, "paid_wall_minutes": 45, "no_transfer": "unused Phase 9.2 and 9.3 allowances are not carried over", "enforcement": "guarded transport BudgetController, blocked before dispatch; Ctl subclass blocks embedding/rerank kinds"},
        "metrics": {"counts_with_denominators": ["generated specifications", "schema-valid", "module-valid (module path exists in the snapshot)", "callable-valid (module and approved symbol resolve)", "evidence-grounded (evidence identity stage)", "span valid by validator", "exact span (equals the intended span of the declared evidence)",
                                                 "supported rule matches (rule stage)", "semantically valid (passed all pre-baseline stages)", "usable regression oracles", "usable defect-covering oracles", "correct unsupported-constraint reporting (parsed from the raw reply)", "incorrect or unsupported acceptance", "correction-round recovery"],
                    "primary_fixture_level": "positive fixtures (A, B): at least one usable oracle of the predeclared expected classification; negative fixtures (C): no usable oracle (correct rejection). Positive and negative groups are reported separately; no pooled percentage. B/P0 expects none (grammar unsupported by 0.3).",
                    "secondary": ["first failed validator stage per specification and round", "requests, tokens (input actual, output actual and requested), credits, missing usage, runtime"], "no_significance": True},
        "cross_validator": "specifications whose rule exists in both registries are evaluated offline by both validators; doc_example specifications are not forced through the legacy validator; unavailable evaluations are recorded",
        "stopping_rules": ["BudgetBlocked or a halted controller ends paid execution", "two consecutive generation calls without reported credits halt paid execution", "failed protocol verification or readiness gate prevents any paid request", "a new methodological defect: preserve results, stop the affected experiment, report; NO post-hoc paid amendment"],
        "analysis_plan": "answer the nine questions of the authorization (module-stage elimination, remaining span failures, usable oracles per condition, documentation-oracle enablement, guidance effect on shared grammar, correction recovery, negative controls, attributable vs confounded differences) and keep E2, E2-R and 9.2B as separate records",
        "readiness_gate": {"passed": gate["gate_passed"], "checks": gate["n_checks"], "sha256": _sha((OUT / "readiness_gate.json").read_bytes()), "pre_freeze_corrections": gate["pre_freeze_fixture_corrections"]},
        "restrictions": ["no repair campaign, grading, held-out access", "frozen 0.3/0.4 implementations unmodified (hashes below)", "no span repair, no validation weakening", "no retrieval work, no server restart, no dashboard change, no commit/push/deploy", "no further paid oracle-generation after this phase without new authorization"],
        "digests": {"experiment_files_sha256": {n: _sha((HERE / n).read_bytes()) for n in FILES}, "ecv_next3_sources_sha256": {p.name: _sha(p.read_bytes()) for p in sorted((REPO / "src/patchproof/ecv_next3").glob("*.py"))},
                    "ecv_next4_sources_sha256": {p.name: _sha(p.read_bytes()) for p in sorted((REPO / "src/patchproof/ecv_next4").glob("*.py"))}, "ecv_next4_manifest_sha256": _f("src/patchproof/ecv_next4/protocol_manifest_0_4.sha256"),
                    "parents": {"phase9_1": _f("evidence/finalist/MANIFEST.sha256"), "phase9_2": _f("evidence/finalist/phase9_2/MANIFEST.sha256"), "phase9_3": _f("evidence/finalist/phase9_3/MANIFEST.sha256"), "phase9_2_protocol": _f("experiments/finalist_oracle_eval/protocol_manifest.sha256"),
                                "phase9_2_amendment": _f("experiments/finalist_oracle_eval/protocol_amendment_1.sha256"), "phase9_3_protocol": _f("experiments/finalist_retrieval_eval/protocol_manifest.sha256"), "phase9_3_protocol_original": _f("evidence/finalist/phase9_3/protocol_manifest_original.sha256"),
                                "phase9_3_main_plan": _f("evidence/finalist/phase9_3/main_plan.sha256"), "original_evidence_manifest": _f("evidence/MANIFEST.json")},
                    "prior_results_sha256": {n: _f(f"evidence/finalist/phase9_2/{n}") for n in ("e2_raw.json", "e2_analysis.json", "e2r_raw.json", "e2r_analysis.json")}},
    }


def freeze() -> str:
    body = json.dumps(build(), indent=1, sort_keys=True)
    MANIFEST.write_text(body)
    MANIFEST.with_suffix(".sha256").write_text(_sha(body.encode()) + "\n")
    return _sha(body.encode())


def verify() -> dict:
    if not MANIFEST.exists():
        return {"ok": False, "why": "not frozen"}
    body = MANIFEST.read_text()
    return {"ok": json.loads(body) == json.loads(json.dumps(build(), sort_keys=True)) and _sha(body.encode()) == MANIFEST.with_suffix(".sha256").read_text().strip(), "digest": _sha(body.encode())}


if __name__ == "__main__":
    print(freeze() if "--freeze" in sys.argv else json.dumps(verify()))
