import { describe, expect, it } from "vitest";

import labJson from "../../public/data/lab.json";
import { STATES } from "./Prospective";
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const P = (labJson as any).prospective;

describe("prospective evaluation (curated static data)", () => {
  it("metrics keep the stated denominators and never double-count the identical 16886 patch", () => {
    const m = P.campaign.metrics;
    expect([m.distinct_cases, m.original_attempts, m.exploratory_attempts, m.total_executions]).toEqual([3, 3, 1, 4]);
    expect([m.unique_candidates_graded, m.resolved, m.unresolved, m.no_candidate_cases]).toEqual([2, 1, 1, 1]);
    expect(["candidate_generation_coverage", "resolution_among_graded_unique", "conservative_resolution_yield", "grading_infrastructure_failures", "matched_public_availability_original", "matched_public_availability_all", "frozen_suite_coverage", "ecv_evaluation_coverage"].map((k) => m[k].value)).toEqual(["2/3", "1/2", "1/3", "0/2", "1/3", "2/4", "0/4", "0/4"]);
    const g = P.independent_grading.graded;
    expect(g).toHaveLength(2);
    expect(g[0].associated_attempts).toEqual(["p16886-r1", "p16886-r2"]);
    expect(g[0].counted_as_unique_graded_candidates).toBe(1);
  });
  it("keeps original attempts separate from the exploratory rerun", () => {
    expect(P.original_attempts.map((a: { run_id: string }) => a.run_id)).toEqual(["p16886-r1", "p24562-r1", "p15809-r1"]);
    expect(P.exploratory_attempts.map((a: { run_id: string }) => a.run_id)).toEqual(["p16886-r2"]);
    expect(P.original_attempts.every((a: { classification: string }) => a.classification === "ORIGINAL_PROSPECTIVE")).toBe(true);
  });
  it("represents the no-candidate case without a grade or finalization", () => {
    const a = P.original_attempts.find((x: { run_id: string }) => x.run_id === "p15809-r1");
    expect(a.candidate_generated).toBe(false); expect(a.candidate_sha256).toBeNull(); expect(a.outcome_state).toBe("NO_CANDIDATE"); expect(a.runner_completed).toBe(false);
    expect(P.independent_grading.no_candidate).toMatchObject({ independent_grading: "NOT_APPLICABLE_NO_CANDIDATE", finalized: false });
  });
  it("ECV metrics are NOT_ESTIMABLE and no attempt has an ECV verdict", () => {
    expect(Object.values(P.campaign.not_estimable).every((v) => v === "NOT_ESTIMABLE")).toBe(true);
    expect(Object.values(P.verifier_diagnostics.ecv_metrics).every((v) => v === "NOT_ESTIMABLE")).toBe(true);
    for (const a of [...P.original_attempts, ...P.exploratory_attempts]) expect(a.ecv_decision).toBe("NOT_RUN");
  });
  it("oracle rejection totals", () => {
    const a = P.verifier_diagnostics.aggregate;
    expect([a.specifications_generated, a.schema_valid, a.evidence_span_grounded, a.semantically_valid, a.baseline_executable, a.usable]).toEqual([21, 21, 20, 0, 0, 0]);
    expect(a.oracle_rejections).toEqual({ RULE_NOT_SUPPORTED_BY_EVIDENCE: 20, IMPLEMENTATION_ONLY_EVIDENCE: 1 });
    expect(a.required_constraints).toEqual({ total: 18, covered: 0 }); expect(a.defect_constraints).toEqual({ total: 7, covered: 0 });
    expect(P.verifier_diagnostics.unavailable.run_id).toBe("p16886-r1");
  });
  it("resource totals", () => {
    const r = P.resources.aggregate_four_attempts;
    expect([r.http_attempts, r.logical_generations, r.input_tokens_committed, r.output_tokens_committed, r.credits_reported]).toEqual([79, 34, 184733, 18051, 9070]);
    expect(r.credits_unknown_calls).toBe(8);
  });
  it("seven distinct visual states, each with its own icon and text", () => {
    const keys = ["RESOLVED", "UNRESOLVED", "NO_CANDIDATE", "ABSTAIN", "NOT_RUN", "NOT_ESTIMABLE", "INFRASTRUCTURE_FAILURE"];
    expect(Object.keys(STATES)).toEqual(keys);
    expect(new Set(Object.values(STATES).map((s) => s.text)).size).toBe(7);
    expect(new Set(Object.values(STATES).map((s) => s.Icon)).size).toBe(7);
  });
  it("public derivative is publication-safe", () => {
    const t = JSON.stringify(P);
    expect(t).not.toMatch(/\/Users\/|\/var\/folders|sk-[A-Za-z0-9]{8,}|api[_-]?key|evaluator_private|PatchProof-Evaluator|diff --git|::test_/i);
  });
});
