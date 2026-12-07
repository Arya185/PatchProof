import { describe, expect, it } from "vitest";

import labJson from "../../public/data/lab.json";
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const lab = labJson as any;

describe("curated lab data (public derivative)", () => {
  it("headline metrics are the verified ones", () => {
    expect(lab.headline).toMatchObject({ non_live_tests: 839, skipped_paid_opt_in: 1, security_checks: "37/37", historical_cases: 3, successor_live_runs: 2, independently_checked_successor_repairs: 1, ecv_certified_live_successor_candidates: 0 });
  });
  it("live runs keep NOT_RUN and unknown separate from zero", () => {
    const { run1, run2 } = lab.live;
    expect(run1.ecv_decision).toBe("NOT_RUN"); expect(run1.candidates).toEqual([]); expect(run1.independent_correctness.status).toBe("NOT_RUN");
    expect(run2.candidates[0].ecv_decision).toBe("ABSTAIN"); expect(run2.mutation.startsWith("NOT_RUN")).toBe(true);
    expect(run2.independent_correctness.status).toBe("PASSED"); expect(run2.approval.exported).toBe(false); expect(run2.approval.risk_acknowledgement_required).toBe(true);
    expect(run1.budget.credits_unknown_calls).toBe(2); expect(run2.budget.credits_unknown_calls).toBe(2);
    expect(run1.specifications.INVALID_EVIDENCE_SPAN).toBe(6); expect(run2.specifications.INVALID_EVIDENCE_SPAN).toBe(0);
    expect(run2.required_constraints).toEqual({ total: 3, covered: 1, uncovered: 2 });
  });
  it("historical denominators", () => { expect(lab.historical.candidates_generated).toBe(4); expect(lab.historical.candidates_officially_graded).toBe(4); expect(lab.historical.conservative_descriptive_yield).toMatch(/1 resolved of 8/); });
  it("constructed mutation fixture is labelled and uses a common denominator", () => {
    const m = lab.scripted.constructed_mutation_experiment; expect([m.eligible_mutants_common_denominator, m.killed_by_public_tests, m.killed_by_combined_verification]).toEqual([4, 0, 4]); expect(m.label).toMatch(/CONSTRUCTED/);
  });
  it("security summary", () => { const s = lab.security.summary; expect([s.total_tests, s.prohibited_correctly_denied_or_blocked, s.legitimate_correctly_allowed, s.prohibited_operations_executed]).toEqual([37, 29, 8, 0]); });
  it("no host paths or secrets in the public derivative", () => { const t = JSON.stringify(lab); expect(t).not.toMatch(/\/Users\/|\/var\/folders|sk-[A-Za-z0-9]{8,}|api[_-]?key/i); });
});
