import { useEffect, useState, type ReactNode } from "react";
import { Card, Kv, Mono, NA } from "../product/ui";

// Curated evidence only (public/data/lab.json is built from evidence/). Every block carries an evidence classification label.
type Obj = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
export type Lab = { headline: Obj; categories: string[][]; historical: Obj; live: Obj; scripted: Obj; budget: Obj; stable_demo: Obj; security: Obj; prospective?: Obj };

export function useLab() {
  const [lab, setLab] = useState<Lab | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { fetch("/data/lab.json").then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); }).then(setLab).catch((e) => setErr(String(e))); }, []);
  return { lab, err };
}

const TONE: Record<string, string> = { HISTORICAL: "text-slate-300", LIVE: "text-accent", "POST-SMOKE EXPLORATORY": "text-[var(--warning)]", SCRIPTED: "text-slate-300", NOT_RUN: "text-slate-400", UNAVAILABLE: "text-slate-400" };
export const Tag = ({ k, children }: { k: keyof typeof TONE; children?: ReactNode }) => <span className={`badge ${TONE[k]}`} title={`Evidence classification: ${k}`}>{children ?? k}</span>;
const Val = ({ v, na = "UNAVAILABLE" }: { v: unknown; na?: string }) => (v === null || v === undefined ? <Tag k="UNAVAILABLE">{na}</Tag> : <>{String(v)}</>);
const notRun = (s: unknown) => (typeof s === "string" && s.startsWith("NOT_RUN") ? <Tag k="NOT_RUN">{s.replace("NOT_RUN", "NOT RUN")}</Tag> : <Val v={s} />);
const short = (h?: string | null) => (h ? `${h.slice(0, 10)}…` : null);

export function FinalOverview({ lab }: { lab: Lab }) {
  const h = lab.headline, hi = lab.historical;
  const stats: [string, string, string][] = [
    ["Non-live tests passing", String(h.non_live_tests), `${h.non_live_tests_note}; ${h.skipped_paid_opt_in} paid opt-in test skipped`], ["Security validation checks", h.security_checks, "real enforcement validation (Phase 8.1)"],
    ["Historical real-repository cases", String(h.historical_cases), "SymPy; 8 recorded repair attempts"], ["Successor live exploratory runs", String(h.successor_live_runs), "development-informed; not a benchmark"],
    ["Independently checked successor repairs", String(h.independently_checked_successor_repairs), "1 candidate, one tiny fixture"], ["ECV-certified live successor candidates", String(h.ecv_certified_live_successor_candidates), "ECV ABSTAINED on the one candidate"],
  ];
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 md:grid-cols-3 gap-3">{stats.map(([t, v, s]) => <div key={t} className="neu-raised p-4"><div className="text-[11px] uppercase tracking-wider text-slate-400">{t}</div><div className="text-2xl font-bold mt-1">{v}</div><div className="text-xs text-slate-400 mt-1">{s}</div></div>)}</div>
      <p className="text-xs text-slate-400">The 839 tests are software tests, not a repair benchmark. No success percentage is computed from the two development-informed live runs.</p>
      <Card title="Evidence categories (never pooled into one success rate)"><ul className="space-y-2 text-sm">{lab.categories.map(([id, name, tag]) => <li key={id} className="flex flex-wrap gap-2 items-center"><b>{id}</b> {name} <span className="badge text-slate-300">{tag}</span></li>)}</ul></Card>
      <Card title="Historical real-repository evaluation"><div className="flex gap-2 mb-2"><Tag k="HISTORICAL" /></div>
        <dl><Kv k="Cases / recorded generation runs">3 SymPy cases · 8 runs</Kv><Kv k="Candidate generation coverage">{hi.candidates_generated}/8 (4 runs produced no candidate)</Kv><Kv k="Resolved among graded candidates">1/{hi.candidates_officially_graded} (3 unresolved)</Kv>
          <Kv k="Conservative end-to-end yield">1/8</Kv><Kv k="Original ECV decisions">1 REJECT · 1 ABSTAIN · 0 ACCEPT · 2 candidates <Tag k="NOT_RUN">NOT RUN (no frozen suite)</Tag></Kv><Kv k="False-acceptance rate"><Tag k="UNAVAILABLE">UNAVAILABLE (no ECV-accepted candidate; not zero)</Tag></Kv></dl>
        <p className="text-xs text-slate-400 mt-2">1/4 is not a general repair success rate. No retrieval-superiority claim. Historical results are not reinterpreted with successor protocols.</p></Card>
    </div>
  );
}

function Status({ k, v, tone }: { k: string; v: ReactNode; tone?: string }) { return <div className="neu-inset p-3 min-w-0"><div className="text-[11px] uppercase tracking-wider text-slate-400">{k}</div><div className={`mt-1 font-medium min-w-0 break-words [overflow-wrap:anywhere] ${tone ?? ""}`}>{v}</div></div>; }

function RunCard({ r, tag }: { r: Obj; tag: "LIVE" | "POST-SMOKE EXPLORATORY" }) {
  const c = r.candidates[0], b = r.budget, sp = r.specifications, rc = r.required_constraints;
  return (
    <Card title={`${r.label} · ${r.protocol}`}><div className="flex flex-wrap gap-2 mb-3"><Tag k={tag} /><span className="badge text-slate-300">{r.classification}</span><span className="badge text-slate-300">job …{r.job_id_suffix}</span></div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-2 mb-3">
        <Status k="Execution status" v={r.final_status === "NO_CANDIDATE" ? "COMPLETED (agent stopped: invalid-action limit)" : "COMPLETED"} />
        <Status k="Candidate availability" v={c ? <>produced · <Mono title={c.sha256}>{short(c.sha256)}</Mono></> : "none"} />
        <Status k="Public tests" v={notRun(r.public_tests)} />
        <Status k="ECV decision" v={c ? <span className="text-[var(--warning)]">{c.ecv_decision} · {c.reason_codes.join(", ")}</span> : notRun(r.ecv_decision)} />
        <Status k="Mutation" v={notRun(r.mutation)} />
        <Status k="Independent correctness" v={r.independent_correctness.status === "PASSED" ? <>PASSED <span className="text-xs text-slate-400">(separate; does not change ECV)</span></> : notRun("NOT_RUN")} />
        <Status k="Approval eligibility" v={r.approval ? <>risk acknowledgement required · not approved · not exported</> : <NA text="no candidate: not eligible" />} />
        <Status k="Required constraint coverage" v={`${rc.covered} of ${rc.total} covered · ${rc.uncovered} of ${rc.total} uncovered`} />
      </div>
      <dl>
        <Kv k="Specifications">{sp.generated} generated · {sp.grounded_for_baseline} grounded · INVALID_EVIDENCE_SPAN {sp.INVALID_EVIDENCE_SPAN}</Kv>
        <Kv k="Rejection reasons">{Object.entries(sp.rejection_reason_counts).map(([k, v]) => <Mono key={k}>{k}×{String(v)} </Mono>)}</Kv>
        <Kv k="Frozen suite digest"><Mono title={r.frozen_suite_digest}>{short(r.frozen_suite_digest)}</Mono> <span className="text-xs text-slate-400">({r.ecv_preparation})</span></Kv>
        <Kv k="Repair actions">{r.repair_actions.invalid} invalid · {r.repair_actions.executed_tools} executed tools · {r.repair_actions.generations} generations</Kv>
        <Kv k="Provider HTTP attempts">{b.http_attempts} (generation {b.http_by_kind.generation}, embedding {b.http_by_kind.embedding}, rerank {b.http_by_kind.rerank}, metadata {b.http_by_kind.metadata})</Kv>
        <Kv k="Provider-reported credits">{b.credits_reported} <span className="text-xs text-slate-400">from {b.credits_known_calls} calls; {b.credits_unknown_calls} calls reported none (unknown, not zero); not verified billing</span></Kv>
        <Kv k="Reported tokens">input {b.input_tokens_committed} · output {b.output_tokens_committed} <span className="text-xs text-slate-400">(reported/committed usage, distinct from reservations)</span></Kv>
        <Kv k="Duration">{r.duration_s} s</Kv>
      </dl>
      {r.independent_correctness.status === "PASSED" && <p className="text-xs text-slate-400 mt-2">Independent check bound to candidate <Mono title={r.independent_correctness.bound_to_candidate_sha256}>{short(r.independent_correctness.bound_to_candidate_sha256)}</Mono> via <Mono>independent_correctness_valid.json</Mono>. {r.independent_correctness.earlier_artifact}.</p>}
    </Card>
  );
}

export function LiveExperiments({ lab }: { lab: Lab }) {
  const L = lab.live, r1 = L.run1, r2 = L.run2;
  const row = (k: string, a: ReactNode, b: ReactNode) => <tr key={k} className="border-t border-[#262626]"><td className="py-1 pr-3 text-slate-400">{k}</td><td className="pr-3">{a}</td><td>{b}</td></tr>;
  return (
    <div className="space-y-4">
      <div className="neu-inset px-3 py-2 text-sm"><b>Recorded live provider runs on one tiny public fixture</b> (tallylib, 6 files; <Mono>{L.fixture.commit.slice(0, 10)}</Mono>). Exploratory; not the large-repository evaluation. Run 2 was informed by Run 1 and is not a prospective experiment.</div>
      <RunCard r={r1} tag="LIVE" /><RunCard r={r2} tag="POST-SMOKE EXPLORATORY" />
      <Card title="Descriptive comparison (same fixture; no causal or statistical claim)">
        <div className="overflow-x-auto"><table className="w-full text-sm min-w-[520px]"><thead className="text-left text-slate-400"><tr><th /><th>Run 1 (protocol 0.7)</th><th>Run 2 (protocol 0.8)</th></tr></thead><tbody>
          {row("Classification", r1.classification, r2.classification)}{row("Generated / grounded specifications", `${r1.specifications.generated} / ${r1.specifications.grounded_for_baseline}`, `${r2.specifications.generated} / ${r2.specifications.grounded_for_baseline}`)}
          {row("INVALID_EVIDENCE_SPAN (corrected count)", r1.specifications.INVALID_EVIDENCE_SPAN, r2.specifications.INVALID_EVIDENCE_SPAN)}{row("Required constraints uncovered", "2 of 3", "2 of 3")}
          {row("Invalid repair actions", r1.repair_actions.invalid, r2.repair_actions.invalid)}{row("Executed tools", r1.repair_actions.executed_tools, r2.repair_actions.executed_tools)}{row("Candidate", "none", "1 frozen")}
          {row("Public tests", <Tag k="NOT_RUN">NOT RUN</Tag>, "verified")}{row("ECV decision", <Tag k="NOT_RUN">NOT RUN</Tag>, "ABSTAIN")}{row("Mutation", <Tag k="NOT_RUN">NOT RUN</Tag>, <Tag k="NOT_RUN">NOT RUN</Tag>)}
          {row("Independent correctness", <Tag k="NOT_RUN">NOT RUN</Tag>, "PASSED")}{row("HTTP attempts", r1.budget.http_attempts, r2.budget.http_attempts)}{row("Reported credits", `${r1.budget.credits_reported} (+${r1.budget.credits_unknown_calls} unknown calls)`, `${r2.budget.credits_reported} (+${r2.budget.credits_unknown_calls} unknown calls)`)}{row("Duration", `${r1.duration_s} s`, `${r2.duration_s} s`)}
        </tbody></table></div>
        <p className="text-xs text-slate-400 mt-2">{L.comparison.quotation_grounding}. Single stochastic runs.</p></Card>
      <Card title="Event delivery order"><p className="text-sm text-slate-300">{L.timeline_note}</p><ol className="text-xs text-slate-400 mt-2 flex flex-wrap gap-x-3">{r2.events_in_delivery_order.map((e: string, i: number) => <li key={i}><Mono>{e}</Mono></li>)}</ol></Card>
    </div>
  );
}

export function SecurityBudget({ lab }: { lab: Lab }) {
  const s = lab.security.summary, B = lab.budget, lim = B.limits, sc = lab.scripted;
  return (
    <div className="space-y-4">
      <Card title="Real security validation (sec-validation-1.0)"><div className="flex gap-2 mb-2"><Tag k="LIVE">LIVE-LOCAL</Tag><span className="badge text-slate-300">API candidates are scripted fixtures</span></div>
        <dl><Kv k="Expected outcomes met">{s.total_tests} of {s.total_tests}</Kv><Kv k="Prohibited operations blocked">{s.prohibited_correctly_denied_or_blocked} of {s.prohibited_attempted} (executed: {s.prohibited_operations_executed})</Kv><Kv k="Legitimate operations allowed">{s.legitimate_correctly_allowed} of {s.legitimate_attempted} (wrongly denied: {s.legitimate_unexpectedly_denied})</Kv>
          <Kv k="Integrity failures">{s.fixture_integrity_failures}</Kv><Kv k="Audit chains verified">{Object.keys(s.audit_chains_verified).length} of {Object.keys(s.audit_chains_verified).length}</Kv></dl>
        <div className="mt-3 text-sm"><b>Checks by layer</b><ul className="list-disc ml-5 text-slate-300">{Object.entries(lab.security.layers).map(([k, v]) => <li key={k}>{k}: {String(v)}{k.includes("CONFIGURATION") ? " (configuration inspection only: resource exhaustion was not tested)" : ""}</li>)}</ul></div>
        <p className="text-xs text-slate-400 mt-2">Not claimed: {lab.security.not_claimed}. The earlier counting-stub demonstration is historical and is not the headline security evidence.</p></Card>
      <Card title="Global inference budget (patchproof-next-budget-0.7)"><div className="flex gap-2 mb-2"><Tag k="SCRIPTED">SCRIPTED enforcement tests</Tag><Tag k="LIVE">LIVE observed usage</Tag></div>
        <dl><Kv k="Candidate attempts / verifier generations">{lim.candidates} / {lim.verifier_requests}</Kv><Kv k="Logical generations / HTTP attempts">{lim.logical_generation} / {lim.http_attempts}</Kv><Kv k="Input-token reservations">{lim.input_tokens.toLocaleString()} (conservative byte-based heuristic)</Kv>
          <Kv k="Output-token reservations + consumption">{lim.output_tokens.toLocaleString()}</Kv><Kv k="Deadline / retries per request / job retries">{lim.wall_s} s / {lim.max_retries_per_request} / {lim.job_retries}</Kv><Kv k="Credit soft target">{lim.credit_soft_target.toLocaleString()} provider-reported credits</Kv></dl>
        <ul className="list-disc ml-5 mt-2 text-xs text-slate-400 space-y-1"><li>{B.input_reservation}</li><li>{B.reported_vs_reserved}</li><li>{B.credits}</li></ul></Card>
      <Card title="Controlled scripted experiments"><div className="flex gap-2 mb-2"><Tag k="SCRIPTED" /></div><p className="text-xs text-slate-400 mb-2">{sc.note}</p>
        <dl><Kv k="Typed verifier fixtures (8.2C)">{sc.typed_verifier_fixtures_8_2C.matched_expectation} of {sc.typed_verifier_fixtures_8_2C.fixtures} matched · {JSON.stringify(sc.typed_verifier_fixtures_8_2C.decision_counts)}</Kv>
          <Kv k="Constructed mutation fixture"><b>public tests {sc.constructed_mutation_experiment.killed_by_public_tests} of {sc.constructed_mutation_experiment.eligible_mutants_common_denominator} killed · combined {sc.constructed_mutation_experiment.killed_by_combined_verification} of {sc.constructed_mutation_experiment.eligible_mutants_common_denominator}</b></Kv>
          <Kv k="Budget exhaustion">{sc.budget_exhaustion_8_4_3.exhausted_generation_limit_4.final_status}; transport calls after block: {sc.budget_exhaustion_8_4_3.exhausted_generation_limit_4.transport_calls_after_block}</Kv></dl>
        <p className="text-xs text-slate-400 mt-2">{sc.constructed_mutation_experiment.label}. No live successor mutation verification and no live successor revision loop occurred.</p>
        <ul className="text-sm mt-2 space-y-1">{sc.repair_revision_REJECT_to_ACCEPT_8_3.map((x: Obj) => <li key={x.scenario}><Mono>{x.scenario}</Mono>: {x.initial} → {x.final} ({x.candidates} candidate{x.candidates === 1 ? "" : "s"})</li>)}</ul></Card>
    </div>
  );
}
