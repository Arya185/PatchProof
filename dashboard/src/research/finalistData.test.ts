import { describe, expect, it } from "vitest";
import finalistJson from "../../public/data/finalist.json";
import rawBody from "../../public/data/finalist.json?raw";
import rawManifest from "../../public/data/finalist_manifest.json?raw";
import { CLASSIFICATIONS, splitResources } from "./finalistLogic";
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const f = finalistJson as any;
const g = f.groups;

describe("finalist.json (curated, recorded evidence)", () => {
  it("is the file described by its publication manifest", async () => {
    const man = JSON.parse(rawManifest);
    const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(rawBody)))).map((b) => b.toString(16).padStart(2, "0")).join("");
    expect(digest).toBe(man.finalist_json_sha256);
    expect(Object.keys(man.sources_sha256).length).toBeGreaterThan(15);
    expect(Object.keys(man.sources_sha256).some((k) => /incident\/.+ledger/.test(k))).toBe(true); // only the incident resource ledger, never its outputs
    expect(Object.keys(man.sources_sha256).every((k) => !/tmp|pytest/.test(k))).toBe(true);
  });
  it("carries every required classification", () => { for (const c of CLASSIFICATIONS) expect(f.classifications).toContain(c); });
  it("group 1: historical and prospective denominators stay separate", () => {
    expect(g.g1.historical_20590.arms.B1).toMatchObject({ public_tests_passed: 227, independent_outcome: "UNRESOLVED", ecv_state: "REJECT" });
    expect(g.g1.prospective).toMatchObject({ distinct_cases: 3, unique_candidates_graded: 2, resolved: 1, unresolved: 1, no_candidate_cases: 1, total_executions: 4, ecv_effectiveness: "NOT ESTIMABLE" });
    expect(g.g1.prospective.ecv_evaluations).toEqual({ numerator: 0, denominator: 4 });
  });
  it("group 2: finalized census, not the superseded figures", () => {
    expect(g2Funnel()).toEqual([856, 28994, 3972, 621, 390]); expect(g.g2.legacy_rules).toBe(6); expect(g.g2.rules_now).toBe(7); expect(g.g2.parser_compatible_percent).toBe(1.35); expect(g.g2.legacy_prose_matches).toEqual({ lines: 0, sentences: 0 });
    expect(JSON.stringify(g.g2)).not.toMatch(/\b823\b|\b19\.1/);
    expect(g.g2.label).toMatch(/not verified oracle coverage/i); expect(g.g2.classification).toBe("STATIC CENSUS");
  });
  it("groups 3 and 4: controlled scripted results", () => {
    expect(g.g3.mandatory_scenarios).toEqual({ matched: 7, of: 7 }); expect(g.g3.scripted_documentation_oracles).toEqual({ v03: { usable: 0, of: 8 }, v04: { usable: 8, of: 8 } }); expect(g.g3.invalid_input_controls).toEqual({ failed_closed: 23, of: 23 });
    expect(g.g3.tampering_variants_prevented_acceptance).toEqual({ prevented: 4, of: 4 }); expect(g.g3.missing_defect_coverage.decision).toBe("ABSTAIN");
    expect(g.g4).toMatchObject({ public_tests_detected: 2, public_plus_documentation_detected: 5, additional_detected: 3, survivors: 1 }); expect(g.g4.mutants).toEqual({ constructed: 8, predeclared_exclusions: 2, eligible: 6 }); expect(g.g4.label).toMatch(/minimal public tests/);
  });
  it("group 5: three separate live-model experiments", () => {
    const e = g.g5.experiments;
    expect(e.E2).toMatchObject({ specifications: 12, failed_module_validation: 12, usable_oracles: 0 }); expect(e.E2R).toMatchObject({ requests: 2, usable_oracles: 0 });
    expect(e.E2B).toMatchObject({ fixtures: 6, fixture_conditions: 12, requests: 18, specifications: 11, module_valid: 11, exact_span: 11, usable_oracles: { v03: 2, v04: 4 }, positive_correction_recovery: 0 });
    expect(e.E2B.shared_grammar_positive).toEqual({ v03: { met: 2, of: 2 }, v04: { met: 2, of: 2 } }); expect(e.E2B.documentation_positive).toEqual({ v03: { met: 0, of: 2 }, v04: { met: 2, of: 2 } }); expect(e.E2B.negative_controls).toEqual({ v03: { correct: 2, of: 2 }, v04: { correct: 2, of: 2 } });
    expect(e.E2B.incorrect_acceptances).toEqual({ count: 0, of: 12 });
    expect(g.g5.limitations.join(" ")).toMatch(/span computation was not evaluated/); expect(g.g5.limitations.join(" ")).toMatch(/No demonstrated improvement in shared-grammar/);
  });
  it("group 6: all three retrieval conditions, including the weaker full pipeline", () => {
    const c = g.g6.conditions;
    expect(c.B0).toMatchObject({ recall5: 0.875, recall10: 1, mrr: 0.823, ndcg10: 0.865, median_latency_ms: 1.8, mean_context_tokens: 3570 });
    expect(c.B1).toMatchObject({ recall5: 1, recall10: 1, mrr: 0.882, ndcg10: 0.912, mean_context_tokens: 3337 });
    expect(c.B2).toMatchObject({ recall5: 0.917, recall10: 0.958, mrr: 0.803, ndcg10: 0.841, mean_context_tokens: 3241 });
    expect(Math.round(c.B1.median_latency_ms)).toBe(2749); expect(Math.round(c.B2.median_latency_ms)).toBe(3569);
    expect(g.g6.corpus).toMatchObject({ chunks: 1269, files: 73 }); expect(g.g6.queries).toMatchObject({ main_paired: 24, pilot_separate: 3 }); expect(g.g6.candidate_pool).toMatchObject({ target_in_pool: 24, of: 24, bm25_rank_one: 18 });
    expect(c.B2.mrr).toBeLessThan(c.B0.mrr); expect(g.g6.not_claimed.join(" ")).toMatch(/outperformed BM25/);
    expect(g.g6.paired_mrr_recall5_ndcg["B1-B0"].mrr).toMatchObject({ improved: 5, unchanged: 14, worsened: 5 });
  });
  it("group 7 and resources: authorized and unauthorized usage are separate", () => {
    const s = splitResources(f.resources); expect(s).toMatchObject({ authorized: 4629, incident: 1263, total: 5892, consistent: true });
    expect(f.resources.authorized.map((a: { credits: number }) => a.credits)).toEqual([1417, 1866, 1346]); expect(g.g7.security_validation).toMatchObject({ expected_outcomes_met: 37, of: 37, prohibited_executed: 0 }); expect(g.g7.incident.label).toMatch(/UNAUTHORIZED/);
    expect(f.experimental_campaign).toMatch(/CLOSED/); expect(f.resources.label).toMatch(/not verified financial charges/);
  });
  it("recorded replay is labelled, read-only and its approval is expired", () => {
    const r = f.replay; expect(r.job_id).toBe("job_5bfd5d5ac54fdca5"); expect(r.label).toMatch(/RECORDED REPLAY/); expect(r.approval.status).toMatch(/EXPIRED/); expect(r.approval.status).toMatch(/no new export/); expect(r.verification.decision).toBe("ABSTAIN");
    expect(r.safety.audit_chain_verified).toBe(true); expect(r.mutation).toMatchObject({ eligible: 3, killed: 3, additional_ecv_kills: 0 });
  });
  it("contains no host paths, credentials or raw experiment outputs", () => {
    const t = JSON.stringify(f);
    expect(t).not.toMatch(/\/Users\/|\/private\/|\/var\/folders|sk-[A-Za-z0-9]{8,}|api[_-]?key|Bearer |"content"\s*:/i);
  });
});
function g2Funnel(): number[] { return g.g2.funnel.map((x: [string, number]) => x[1]); }
