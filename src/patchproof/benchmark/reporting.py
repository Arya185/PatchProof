from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from patchproof.redact import redact
from patchproof.verification.models import canonical_json


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(redact(json.dumps(obj, indent=2, sort_keys=True, default=str)))


def write_artifacts(out_dir: Path, *, manifest: dict[str, Any] | None, report: dict[str, Any] | None, comparison: dict[str, Any] | None,
                    metrics: dict[str, Any] | None, synthetic: dict[str, Any] | None = None, summary: str = "") -> list[str]:  # fmt: skip
    """Public-safe artefacts only: no keys, env, held-out names, reference patches or private traces are ever passed in."""
    written = []

    def put(name: str, obj: Any) -> None:
        if obj is not None:
            write_json(out_dir / name, obj)
            written.append(name)

    if manifest:
        put("freeze_manifest.json", manifest)
        put("constraints.json", {"suite_id": manifest["suite_id"], "constraints": manifest["constraints"], "evidence": manifest["evidence"],
                                 "rejected": manifest.get("diagnostics", {}).get("extraction", {}).get("rejected", [])})  # fmt: skip
    if report:
        put("verification_results.json", report)
        put("mutation_results.json", report.get("mutation"))
    put("comparison.json", comparison)
    put("metrics.json", metrics)
    put("synthetic_results.json", synthetic)
    if summary:
        (out_dir / "summary.md").write_text(redact(summary))
        written.append("summary.md")
    return written


def render_summary(
    title: str, report: dict[str, Any] | None, comparison: dict[str, Any] | None, notes: list[str]
) -> str:
    lines = [f"# {title}", ""]
    if report:
        d = report["decision"]
        lines += [f"- Decision: **{d['state']}** ({', '.join(d['reason_codes'])})",
                  f"- Candidate sha256: `{report['candidate_sha256']}`", f"- Suite digest: `{report.get('suite_digest')}`",
                  f"- Public tests: {report.get('public', {}).get('candidate_outcome')} (new failures: {report.get('public', {}).get('new_failures')})"]  # fmt: skip
        mu = report.get("mutation", {})
        lines.append(
            f"- Mutation: eligible={mu.get('eligible')} killed={mu.get('killed')} survived={mu.get('survived')} score={mu.get('mutation_score')} (unavailable: {mu.get('unavailable_reason')})"
        )
    if comparison:
        ve = comparison["verification_effect"]
        lines += [
            "",
            "## Verification effect (B1 vs ECV)",
            f"- {ve['interpretation']}",
            f"- B1 public decision: {ve['b1_public_decision']}; ECV: {ve['ecv_decision']} {ve['ecv_reason_codes']}",
        ]
    lines += [
        "",
        "## Notes",
        *[f"- {n}" for n in notes],
        "",
        "ACCEPT means verified under the implemented checks; it is not a proof of correctness.",
        "",
    ]
    return "\n".join(lines)


__all__ = ["write_json", "write_artifacts", "render_summary", "canonical_json"]


def aggregate(results_dir: Path) -> dict[str, Any]:
    """Aggregate stored per-verification artefacts into results/phase3/metrics.json + summary.md (public-safe)."""
    from patchproof.benchmark.metrics import decision_tally, ecv_case_metrics

    hist: list[dict[str, Any]] = []
    rows: list[str] = []
    latest: dict[tuple[str, str | None], Path] = {}
    for vd in sorted(Path(results_dir).glob("*/verification_results.json")):
        r0 = json.loads(vd.read_text())
        latest[(r0["candidate_sha256"], r0.get("suite_digest"))] = (
            vd  # re-verifications of the same (candidate, suite) count ONCE
        )
    for vd in sorted(latest.values()):
        rep = json.loads(vd.read_text())
        man_f = vd.parent / "freeze_manifest.json"
        met = ecv_case_metrics(json.loads(man_f.read_text()), rep) if man_f.exists() else None
        hist.append(
            {
                "decision": rep["decision"]["state"],
                "origin": "historical_agent",
                "official": None,
                "id": vd.parent.name,
            }
        )
        rows.append(
            f"| {vd.parent.name} | {rep['case_id']} | {rep['candidate_sha256'][:12]} | {rep['decision']['state']} | {', '.join(rep['decision']['reason_codes'])} | {rep.get('mutation', {}).get('eligible')} |"
        )
        hist[-1]["metrics"] = met
    syn_f = Path(results_dir) / "synthetic" / "synthetic_results.json"
    syn = json.loads(syn_f.read_text()) if syn_f.exists() else None
    out = {
        "historical_ecv_verifications": hist,
        "historical_tally": decision_tally(
            [{k: h[k] for k in ("decision", "origin", "official")} for h in hist]
        ),
        "synthetic_tally": syn["tally"] if syn else None,
        "synthetic_all_match": syn["all_match"] if syn else None,
        "official_grading": "NOT RUN (requires explicit authorisation); all official-correctness rates are therefore unavailable (denominator 0)",
        "note": "synthetic and historical results are reported separately and never pooled",
    }
    write_json(Path(results_dir) / "metrics.json", out)
    md = ["# Phase 3 results summary (generated)", "", "## Historical ECV verifications (sympy__sympy-20590 smoke; NOT graded by the official harness)", "",
          "| id | case | candidate | decision | reasons | eligible mutants |", "|---|---|---|---|---|---|", *rows, ""]  # fmt: skip
    if syn:
        md += [
            "## Synthetic scenarios (scripted verifier; real sandbox/freeze/mutation/decision)",
            "",
            f"all match expectations: **{syn['all_match']}**",
            "",
        ]
        md += [
            f"- {r['scenario']}: {r['observed'][0]} / {r['observed'][1]} (expected {r['expected'][0]} / {r['expected'][1]})"
            for r in syn["scenarios"]
        ]
    md += ["", out["official_grading"], ""]
    (Path(results_dir) / "summary.md").write_text(redact("\n".join(md)))
    return out
