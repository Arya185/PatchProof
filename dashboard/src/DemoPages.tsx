import { Info, FlaskConical } from "lucide-react";
import { Card, Kv, Mono, Pill } from "./product/ui";
import { Tag, useLab } from "./research/FinalEvidence";

export function DemoBanner() {
  return (
    <div role="note" className="neu-inset px-3 py-2 text-xs text-slate-300 mb-4 flex gap-2 items-start"><Info size={14} className="mt-0.5 shrink-0" aria-hidden />
      <span><b>PUBLIC RECORDED DEMONSTRATION.</b> Everything shown is a recorded result from curated public evidence; nothing here runs live inference, repairs, approvals or exports, and no backend is contacted. Live autonomous repair requires a local installation (see the README).</span></div>
  );
}

export function DemoUnavailable({ what }: { what: string }) {
  return (
    <div className="space-y-4"><h1 className="text-[28px] font-bold leading-tight">{what}</h1>
      <Card title="Not available in the public recorded demo"><p className="text-sm text-slate-300">Importing repositories, starting repair jobs, cancelling, approving, revoking and exporting patches require the local FastAPI backend, Docker and SIE credentials. They are disabled here on purpose. Install locally to run live repairs.</p>
        <p className="text-sm mt-3"><a className="text-accent underline" href="#/recorded">Open the recorded stable repair demonstration</a> · <a className="text-accent underline" href="#/research">Open the Research Lab</a></p></Card></div>
  );
}

export function RecordedHome() {
  const { lab, err } = useLab();
  if (err) return <p className="text-rose-300">Recorded data unavailable: {err}</p>;
  if (!lab) return <p className="text-slate-400" role="status">Loading recorded demonstration…</p>;
  const s = lab.stable_demo, e = s.ecv, m = s.mutation;
  return (
    <div className="space-y-4">
      <header><h1 className="text-[28px] font-bold leading-tight">Recorded demonstration</h1><p className="text-slate-400 mt-1">Green tests don't always mean correct code. These are recorded results, not live runs.</p></header>
      <Card title="Stable live repair with human-approved export (recorded)"><div className="flex flex-wrap gap-2 mb-2"><Tag k="LIVE">LIVE (recorded)</Tag><span className="badge text-slate-300">{s.classification}</span></div>
        <p className="text-xs text-slate-400 mb-2">A tiny controlled fixture ({s.repository}); one run; not a benchmark.</p>
        <dl><Kv k="Public tests">{s.public_tests ? "passed" : "failed"}</Kv><Kv k="Independent fixture check">{s.independent_fixture_correctness === true || (s.independent_fixture_correctness && s.independent_fixture_correctness.passed) ? "passed (separate from ECV)" : String(JSON.stringify(s.independent_fixture_correctness))}</Kv>
          <Kv k="ECV decision"><span className="text-[var(--warning)]">{e.decision} · {e.reasons.join(", ")}</span> <span className="text-xs text-slate-400">frozen suite: {e.frozen_regression_tests} regression tests, {e.frozen_bug_reproducing_tests} bug-reproducing</span></Kv>
          <Kv k="Mutation">{m.killed} of {m.eligible} eligible killed; additional ECV-only kills {m.additional_ecv_kills}</Kv><Kv k="Repair agent">{s.repair_agent.requests} requests · {s.repair_agent.authorized_tool_executions} authorized tool executions · {s.repair_agent.invalid_actions} invalid · {s.repair_agent.blocked_actions} blocked</Kv>
          <Kv k="Human step">explicit review and risk acknowledgement, then authenticated export of the exact frozen bytes</Kv><Kv k="Exported candidate SHA-256"><Mono>{s.candidate_sha256}</Mono></Kv><Kv k="Duration">{s.duration_s} s</Kv></dl>
        <p className="text-xs text-slate-400 mt-2">ECV did not certify this candidate; correctness for this example comes from the separate fixture check.</p></Card>
      <Card title="Finalist evidence and presentation"><ul className="space-y-2 text-sm"><li><a className="text-accent underline" href="#/research/finalist">Research Lab → Finalist Evidence</a>: recorded Phase 9 evidence with denominators and classifications.</li>
        <li><a className="text-accent underline" href="#/present">Presentation mode</a>: seven read-only scenes for the mentoring round (recorded evidence, no live execution).</li></ul></Card>
      <Card title="Where to look next"><ul className="space-y-2 text-sm">
        <li><FlaskConical size={14} className="inline mr-1" aria-hidden /><a className="text-accent underline" href="#/research">Research Lab → Final Evidence</a>: evidence categories, historical denominators (4/8 coverage, 1/4 resolved, 1/8 yield), headline metrics.</li>
        <li><a className="text-accent underline" href="#/research">Research Lab → Live Successor Experiments</a>: Run 1 (no candidate) and Run 2 (candidate produced, public tests passed, independent check passed, <b>ECV ABSTAIN</b>, mutation NOT RUN).</li>
        <li><a className="text-accent underline" href="#/research">Research Lab → Engineering Cases</a>: the three historical SymPy cases.</li>
        <li><a className="text-accent underline" href="#/research">Research Lab → Security and Budget</a>: 37 of 37 real validation checks, scripted verification-guided revision, shared inference budget.</li></ul>
        <p className="text-xs mt-3"><Pill label="RECORDED" tone="neutral" /> Run labels: HISTORICAL, LIVE, POST-SMOKE EXPLORATORY, SCRIPTED, NOT_RUN, UNAVAILABLE.</p></Card>
    </div>
  );
}

export function DemoSafety() {
  const { lab, err } = useLab();
  if (err) return <p className="text-rose-300">Recorded data unavailable: {err}</p>;
  if (!lab) return <p className="text-slate-400" role="status">Loading…</p>;
  const s = lab.security.summary;
  return (
    <div className="space-y-4"><h1 className="text-[28px] font-bold leading-tight">Safety Center (recorded)</h1>
      <Card title="Real security validation (sec-validation-1.0, recorded)"><div className="flex gap-2 mb-2"><Tag k="LIVE">LIVE-LOCAL (recorded)</Tag></div>
        <dl><Kv k="Expected outcomes met">{s.total_tests} of {s.total_tests}</Kv><Kv k="Prohibited operations blocked">{s.prohibited_correctly_denied_or_blocked} of {s.prohibited_attempted} (executed: {s.prohibited_operations_executed})</Kv><Kv k="Legitimate operations allowed">{s.legitimate_correctly_allowed} of {s.legitimate_attempted}</Kv><Kv k="Integrity failures">{s.fixture_integrity_failures}</Kv><Kv k="Audit chains verified">{Object.keys(s.audit_chains_verified).length} of {Object.keys(s.audit_chains_verified).length}</Kv></dl>
        <p className="text-xs text-slate-400 mt-2">Resource limits were checked by configuration only; not a multi-tenant or production security claim. See Research Lab → Security and Budget for details.</p></Card></div>
  );
}
