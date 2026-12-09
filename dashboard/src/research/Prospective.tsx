import type { ReactNode } from "react";
import { AlertTriangle, Ban, CheckCircle2, CircleDashed, CircleHelp, ServerCrash, XCircle } from "lucide-react";
import { Card, Kv, Mono } from "../product/ui";
import type { Lab } from "./FinalEvidence";

// Prospective evaluation view. Static curated data only (lab.json built from evidence/prospective/); no API call is made here.
type Obj = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

export const STATES = {
  RESOLVED: { Icon: CheckCircle2, cls: "text-[var(--success)]", dashed: false, text: "RESOLVED" },
  UNRESOLVED: { Icon: XCircle, cls: "text-[var(--danger)]", dashed: false, text: "UNRESOLVED" },
  NO_CANDIDATE: { Icon: Ban, cls: "text-slate-300", dashed: false, text: "NO CANDIDATE" },
  ABSTAIN: { Icon: AlertTriangle, cls: "text-[var(--warning)]", dashed: false, text: "ABSTAIN" },
  NOT_RUN: { Icon: CircleDashed, cls: "text-slate-400", dashed: true, text: "NOT RUN" },
  NOT_ESTIMABLE: { Icon: CircleHelp, cls: "text-accent", dashed: true, text: "NOT ESTIMABLE" },
  INFRASTRUCTURE_FAILURE: { Icon: ServerCrash, cls: "text-[var(--warning)]", dashed: true, text: "INFRASTRUCTURE FAILURE" },
} as const;
export type StateKey = keyof typeof STATES;

/** Icon + text state chip (never colour alone). Each of the seven states has its own icon and text. */
export function State({ k, note }: { k: StateKey; note?: string }) {
  const s = STATES[k];
  return <span className={`badge inline-flex items-center gap-1 ${s.cls} ${s.dashed ? "border border-dashed border-current" : ""}`} data-state={k} title={note}><s.Icon size={12} aria-hidden />{s.text}</span>;
}

const short = (h?: string | null) => (h ? `${h.slice(0, 10)}…` : null);
const Stat = ({ t, v, s }: { t: string; v: ReactNode; s?: string }) => <div className="neu-raised p-4 min-w-0"><div className="text-[11px] uppercase tracking-wider text-slate-400">{t}</div><div className="text-2xl font-bold mt-1 tabular">{v}</div>{s && <div className="text-xs text-slate-400 mt-1">{s}</div>}</div>;
const Cell = ({ k, v }: { k: string; v: ReactNode }) => <div className="neu-inset p-3 min-w-0"><div className="text-[11px] uppercase tracking-wider text-slate-400">{k}</div><div className="mt-1 font-medium break-words [overflow-wrap:anywhere]">{v}</div></div>;
const Scroll = ({ children }: { children: ReactNode }) => <div className="overflow-x-auto"><table className="w-full text-sm min-w-[640px] [overflow-wrap:normal]">{children}</table></div>;

function gradeState(a: Obj): StateKey { return a.outcome_state === "RESOLVED" ? "RESOLVED" : a.outcome_state === "UNRESOLVED" ? "UNRESOLVED" : "NO_CANDIDATE"; }
function publicCell(m: Obj) {
  if (!m.available) return m.verified === "NOT_RUN" ? <><State k="NOT_RUN" /> <span className="text-xs text-slate-400">no candidate</span></> : <><State k="INFRASTRUCTURE_FAILURE" /> <span className="text-xs text-slate-400">original runner incompatible with pinned pytest</span></>;
  return m.verified ? <>verified · {m.candidate.passed}/{m.candidate.executed} passed, baseline {m.baseline.passed}/{m.baseline.executed}</> : <>not verified · candidate {m.candidate.passed}/{m.candidate.executed} passed ({m.new_failures_count} new failures), baseline {m.baseline.passed}/{m.baseline.executed}</>;
}

function AttemptCard({ a, kind }: { a: Obj; kind: "ORIGINAL" | "EXPLORATORY" }) {
  return (
    <Card title={`${a.case_id} · ${a.run_id}`}>
      <div className="flex flex-wrap gap-2 mb-3"><span className="badge text-slate-300">{kind === "ORIGINAL" ? "ORIGINAL PROSPECTIVE ATTEMPT" : "EXPLORATORY RERUN (post infrastructure fix)"}</span><State k={gradeState(a)} /></div>
      <div className="grid grid-cols-2 lg:grid-cols-3 gap-2 mb-3">
        <Cell k="Runner status" v={<>{a.runner_status}<div className="text-xs text-slate-400 font-normal">{a.runner_completed ? "runner completed; this is not repair correctness" : "execution incomplete; not finalized"}</div></>} />
        <Cell k="Candidate" v={a.candidate_generated ? <Mono title={a.candidate_sha256}>{short(a.candidate_sha256)}</Mono> : <State k="NO_CANDIDATE" />} />
        <Cell k="Frozen suite" v={<><State k="ABSTAIN" /> <span className="text-xs text-slate-400">{a.suite.reason}</span></>} />
        <Cell k="ECV decision" v={<><State k="NOT_RUN" /> <span className="text-xs text-slate-400">{a.ecv_reason}</span></>} />
        <Cell k="Matched public tests" v={publicCell(a.matched_public)} />
        <Cell k="Independent grading" v={a.independent_grading} />
      </div>
      <dl><Kv k="Evidence / constraints">{a.evidence_count} evidence items · {a.constraints_extracted} constraints extracted · {a.constraints_rejected} rejected</Kv><Kv k="Runner profile">{a.runner_profile}</Kv><Kv k="Execution manifest">{a.execution_manifest}</Kv><Kv k="Live inference duration">{a.duration_s} s</Kv></dl>
    </Card>
  );
}

export default function Prospective({ lab }: { lab: Lab }) {
  const P = lab.prospective as Obj | undefined;
  if (!P) return <p className="text-slate-400" role="status">Prospective evidence unavailable.</p>;
  const m = P.campaign.metrics as Obj, G = P.independent_grading as Obj, V = P.verifier_diagnostics as Obj, R = P.resources as Obj, ag = V.aggregate as Obj, ra = R.aggregate_four_attempts as Obj;
  const funnel: [string, number][] = [["Specifications generated", ag.specifications_generated], ["Schema-valid", ag.schema_valid], ["Evidence and span grounded", ag.evidence_span_grounded], ["Semantically valid", ag.semantically_valid], ["Baseline-executable", ag.baseline_executable], ["Usable oracles", ag.usable]];
  const gr = (g: Obj) => g.aggregate_test_counts;
  return (
    <div className="space-y-4 break-words [overflow-wrap:anywhere]" data-testid="prospective">
      <div className="neu-inset px-3 py-2 text-sm"><b>Prospective evaluation: recorded results from curated static data.</b> {P.campaign.headline} Three distinct cases; four executions that are not four independent cases. {P.campaign.protocol}, manifest chain through {P.campaign.execution_manifest_chain_head}.</div>

      <Card title="Overview">
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Stat t="Distinct cases" v={m.distinct_cases} s="SymPy" />
          <Stat t="Total executions" v={m.total_executions} s={`${m.original_attempts} original + ${m.exploratory_attempts} exploratory rerun`} />
          <Stat t="Unique graded candidates" v={m.unique_candidates_graded} s="identical 16886 patch graded once" />
          <Stat t="Independently resolved" v={m.resolved} s={`${m.unresolved} unresolved · ${m.no_candidate_cases} no-candidate case`} />
          <Stat t="Candidate generation" v={m.candidate_generation_coverage.value} s="original attempts" />
          <Stat t="Conservative resolution yield" v={m.conservative_resolution_yield.value} s="15809 counted as not resolved" />
          <Stat t="Frozen-suite coverage" v={m.frozen_suite_coverage.value} s="all attempts" />
          <Stat t="Prospective ECV coverage" v={m.ecv_evaluation_coverage.value} s="no ECV verdicts" />
        </div>
        <dl className="mt-3"><Kv k="Resolution among graded unique">{m.resolution_among_graded_unique.value} <span className="text-xs text-slate-400">{m.resolution_among_graded_unique.note}</span></Kv>
          <Kv k="Matched public availability">{m.matched_public_availability_original.value} original attempts · {m.matched_public_availability_all.value} all attempts</Kv>
          <Kv k="Grading infrastructure failures">{m.grading_infrastructure_failures.value}</Kv></dl>
        <div className="mt-3 flex flex-wrap gap-2 items-center text-sm"><b>ECV metrics:</b>{Object.keys(P.campaign.not_estimable).map((k) => <span key={k} className="inline-flex items-center gap-1">{k.replace(/^ecv_/, "").replace(/_/g, " ")} <State k="NOT_ESTIMABLE" /></span>)}</div>
        <p className="text-xs text-slate-400 mt-2">{P.campaign.not_estimable_reason}. 1/2 is not a general repair accuracy.</p>
        <p className="text-sm text-slate-300 mt-3">{P.campaign.conclusion}</p>
      </Card>

      <Card title="Research limitations"><div className="neu-inset px-3 py-2 text-sm mb-2">These limitations are part of the result.</div>
        <ul className="space-y-2 text-sm">{(P.limitations as Obj[]).map((l) => <li key={l.id}><b>{l.title}.</b> <span className="text-slate-300">{l.detail}</span></li>)}</ul></Card>

      <h3 className="text-lg font-semibold pt-2">Original prospective attempts</h3>
      {(P.original_attempts as Obj[]).map((a) => <AttemptCard key={a.run_id} a={a} kind="ORIGINAL" />)}

      <h3 className="text-lg font-semibold pt-2">Exploratory rerun</h3>
      {(P.exploratory_attempts as Obj[]).map((a) => <AttemptCard key={a.run_id} a={a} kind="EXPLORATORY" />)}
      <Card title="Identical-patch association"><p className="text-sm">p16886-r2 produced a patch byte-identical to the original attempt p16886-r1 (<Mono title={G.graded[0].candidate_sha256}>{short(G.graded[0].candidate_sha256)}</Mono>). It was graded <b>once</b> and counts as <b>one</b> unique candidate; the outcome is associated with both attempts.</p></Card>

      <h3 className="text-lg font-semibold pt-2">Independent grading</h3>
      <Card title="SWE-bench Verified official harness (separate from ECV)">
        <Scroll><thead className="text-left text-slate-400"><tr><th className="py-1 pr-3">Case</th><th className="pr-3">Outcome</th><th className="pr-3">Patch applied</th><th className="pr-3">FAIL_TO_PASS (pass/fail)</th><th className="pr-3">PASS_TO_PASS (pass/fail)</th><th>Duration</th></tr></thead>
          <tbody>{(G.graded as Obj[]).map((g) => <tr key={g.case_id} className="border-t border-[#262626]"><td className="py-1 pr-3">{g.case_id}<div className="text-xs text-slate-400">{g.associated_attempts.join(" + ")}</div></td><td className="pr-3"><State k={g.resolved ? "RESOLVED" : "UNRESOLVED"} /></td><td className="pr-3">{String(g.patch_applied)}</td>
            <td className="pr-3 tabular">{gr(g).FAIL_TO_PASS.passed} / {gr(g).FAIL_TO_PASS.failed}</td><td className="pr-3 tabular">{gr(g).PASS_TO_PASS.passed} / {gr(g).PASS_TO_PASS.failed}</td><td className="tabular">{g.duration_s} s</td></tr>)}
            <tr className="border-t border-[#262626]"><td className="py-1 pr-3">{G.no_candidate.case_id}<div className="text-xs text-slate-400">{G.no_candidate.run_id}</div></td><td className="pr-3"><State k="NO_CANDIDATE" /></td><td colSpan={4} className="text-slate-400">{G.no_candidate.independent_grading} · {G.no_candidate.original_execution_status} · {G.no_candidate.reproduction_status} · not finalized</td></tr></tbody></Scroll>
        <p className="text-xs text-slate-400 mt-2">Grading infrastructure failures {G.grading_infrastructure_failures.value}. Only aggregate counts are shown; held-out test names and reference patches are never published. {G.deviation}</p>
        <p className="text-xs text-slate-400 mt-1">24562 candidate failed the matched public tests before grading (2 new failures) and was independently UNRESOLVED; the 16886 candidate was independently RESOLVED although ECV abstained. ECV did not evaluate either candidate.</p></Card>

      <h3 className="text-lg font-semibold pt-2">Oracle diagnostics</h3>
      <Card title="Verifier specification funnel (3 diagnostic-enabled runs, 21 specifications)">
        <div className="space-y-1.5">{funnel.map(([k, n]) => <div key={k} className="flex items-center gap-3 text-sm"><div className="w-48 shrink-0 text-slate-300">{k}</div><div className="flex-1 neu-inset h-3 rounded overflow-hidden"><div className="h-3 bg-[var(--accent)]" style={{ width: `${(n / ag.specifications_generated) * 100}%` }} /></div><div className="w-10 text-right tabular">{n}</div></div>)}</div>
        <dl className="mt-3"><Kv k="Rejection distribution">{Object.entries(ag.oracle_rejections).map(([k, v]) => <div key={k}><Mono>{k}</Mono> × {String(v)}</div>)}</Kv>
          <Kv k="Required-constraint coverage">{ag.required_constraints.covered}/{ag.required_constraints.total}</Kv><Kv k="Defect-constraint coverage">{ag.defect_constraints.covered}/{ag.defect_constraints.total}</Kv>
          <Kv k="Frozen suites"><State k="ABSTAIN" /> in all four attempts (0/4)</Kv></dl>
        <Scroll><thead className="text-left text-slate-400"><tr><th className="py-1 pr-3">Run</th><th className="pr-3">Generated</th><th className="pr-3">Grounded</th><th className="pr-3">Usable</th><th className="pr-3">Required cov.</th><th>Defect cov.</th></tr></thead>
          <tbody>{(V.per_run as Obj[]).map((p) => <tr key={p.run_id} className="border-t border-[#262626]"><td className="py-1 pr-3">{p.run_id}</td><td className="pr-3 tabular">{p.specifications_generated}</td><td className="pr-3 tabular">{p.evidence_span_grounded}</td><td className="pr-3 tabular">{p.usable}</td><td className="pr-3 tabular">{p.required_constraints.covered}/{p.required_constraints.total}</td><td className="tabular">{p.defect_constraints.covered}/{p.defect_constraints.total}</td></tr>)}
            <tr className="border-t border-[#262626]"><td className="py-1 pr-3">p16886-r1</td><td colSpan={5} className="text-slate-400">unavailable: {V.unavailable.reason}</td></tr></tbody></Scroll>
        <p className="text-xs text-slate-400 mt-2">{V.interpretation}</p></Card>

      <h3 className="text-lg font-semibold pt-2">Infrastructure amendments</h3>
      <Card title="What changed between the first attempt and the later runs"><ol className="space-y-2 text-sm">{(P.campaign.amendments as Obj[]).map((x) => <li key={x.id}><b>{x.title}.</b> <span className="text-slate-300">{x.detail}</span></li>)}</ol></Card>

      <h3 className="text-lg font-semibold pt-2">Resource consumption</h3>
      <Card title="Provider-reported usage (not verified billing)">
        <Scroll><thead className="text-left text-slate-400"><tr><th className="py-1 pr-3">Run</th><th className="pr-3">HTTP attempts</th><th className="pr-3">Logical gens</th><th className="pr-3">Input tok</th><th className="pr-3">Output tok</th><th className="pr-3">Credits</th><th className="pr-3">Unknown calls</th><th>Live s</th></tr></thead>
          <tbody>{(R.per_run as Obj[]).map((r) => <tr key={r.run_id} className="border-t border-[#262626]"><td className="py-1 pr-3">{r.run_id}</td><td className="pr-3 tabular">{r.http_attempts}</td><td className="pr-3 tabular">{r.logical_generation}</td><td className="pr-3 tabular">{r.input_tokens_committed.toLocaleString()}</td><td className="pr-3 tabular">{r.output_tokens_committed.toLocaleString()}</td><td className="pr-3 tabular">{r.credits_reported.toLocaleString()}</td><td className="pr-3 tabular">{r.credits_unknown_calls}</td><td className="tabular">{r.live_inference_duration_s}</td></tr>)}
            <tr className="border-t border-[#262626] font-semibold"><td className="py-1 pr-3">Total</td><td className="pr-3 tabular">{ra.http_attempts}</td><td className="pr-3 tabular">{ra.logical_generations}</td><td className="pr-3 tabular">{ra.input_tokens_committed.toLocaleString()}</td><td className="pr-3 tabular">{ra.output_tokens_committed.toLocaleString()}</td><td className="pr-3 tabular">{ra.credits_reported.toLocaleString()}</td><td className="pr-3 tabular">{ra.credits_unknown_calls}</td><td className="tabular">{R.live_inference_duration_s_total}</td></tr></tbody></Scroll>
        <p className="text-xs text-slate-400 mt-2">Grading duration (separate, no model requests): {R.grading_duration_s["sympy__sympy-16886"]} s + {R.grading_duration_s["sympy__sympy-24562"]} s = {R.grading_duration_s.total} s.</p>
        <ul className="list-disc ml-5 mt-2 text-xs text-slate-400 space-y-1">{(R.notes as string[]).map((n) => <li key={n}>{n}</li>)}</ul></Card>
    </div>
  );
}
