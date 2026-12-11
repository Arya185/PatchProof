import { useEffect, useState } from "react";
import { LayoutDashboard, Briefcase, Search, Microscope, Lock, BarChart3, Trophy } from "lucide-react";
import Finalist from "./Finalist";
import { FinalOverview, LiveExperiments, SecurityBudget, Tag, useLab } from "./FinalEvidence";
import Prospective from "./Prospective";
import { CartesianGrid, BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from "recharts";
import { ShieldCheck, FlaskConical, GitCommit, AlertTriangle, CircleSlash, CheckCircle2, XCircle, MinusCircle } from "lucide-react";

type Cand = { run_id: string; case_id: string; arm: string; candidate_sha256: string; patch_bytes: number; policy: string; retrieval: string; public_verification: string; ecv_status: string; experiment: string; official: string };
type Run = { run_id: string; case_id: string; arm: string; phase: string; result: string };
type Data = {
  integrity: Record<string, boolean | string>; manifest_sha256: string; recovered_outcomes_sha256: string;
  metrics: Record<string, number | string>; candidates: Cand[]; repair_runs: Run[];
  ecv_prepare: Record<string, any>; ecv_verification_status: Record<string, { state: string; reason: string; policy?: string; public_tests_passed?: number }>;
  usage: any; labels: string[]; limitations: string[];
  cases: CaseData[]; evidence: Evidence; verification_lab: Lab; safety: Safety; analytics: Analytics;
};
type Lab = { pipeline_18199: Record<string, string | number>; historical_20590: { suite_id: string; suite_sha256: string; policy: string; official: Record<string, string>; b1_original_repair_loop: string; arms: Record<string, { candidate_sha256: string; ecv_state: string; reason_codes: string[]; public_tests_passed: number; integrity_ok: boolean; mutation_note: string }> }; synthetic_mutation: { label: string; recorded_artifact: Record<string, string | number> } };
type Safety = { label: string; events: { name: string; code: string; allowed: boolean }[]; audit_events_recorded: number; audit_chain_linked: boolean; audit_chain_verified: boolean; audit_verifier: string; controls: string[] };
type Analytics = { phases: { name: string; repair_runs: number; candidates: number; resolved: number; yield_pct: number | null }[]; ecv_decisions: Record<string, number | string>; notes: string[] };
type CaseData = { instance_id: string; repo: string; base_commit: string; version: string; problem_statement: string; indexed_chunks: number; note: string; runs: Run[]; candidates: Cand[] };
type Evidence = { pipeline_sources: Record<string, { indexed_chunks: number; source_run: string }>; source: string; decision: string; reason: string; pipeline: Record<string, number | string>; models: Record<string, string>;
  constraints: { constraint_id: string; behavioral_statement: string; confidence_category: string; conflict_status: string; executable_status: string; corroboration: number; evidence_ids: string[]; provenance_groups: string[]; applicable_symbols: string[] }[] };

const pill: Record<string, string> = {
  RESOLVED: "text-[var(--success)]", UNRESOLVED: "text-[var(--danger)]", ABSTAIN: "text-[var(--warning)]", REJECT: "text-[var(--danger)]",
  NOT_RUN: "text-[var(--neutral)]", NO_CANDIDATE: "text-[var(--neutral)]", CANDIDATE: "text-accent",
};
const label: Record<string, string> = { NOT_RUN: "NOT RUN", NO_CANDIDATE: "NO CANDIDATE" };
const Pill = ({ k }: { k: string }) => <span className={`badge ${pill[k] ?? pill.NOT_RUN}`}>{label[k] ?? k}</span>;
const phaseName: Record<string, string> = { phase3_pilot: "Original Phase 3 pilot", phase4_original: "Original Phase 4 benchmark", post_pilot_exploratory: "Post-pilot exploratory refinement" };
const f = (n: number | string) => (typeof n === "number" ? (Number.isInteger(n) ? n : n.toFixed(1)) : n);

function Stat({ title, value, sub }: { title: string; value: string | number; sub?: string }) {
  return <div className="neu-raised p-4"><div className="text-[11px] uppercase tracking-wider text-slate-400">{title}</div>
    <div className="text-[32px] leading-tight font-semibold mt-1 tabular">{value}</div>{sub && <div className="text-xs text-slate-500 mt-1">{sub}</div>}</div>;
}
const Section = ({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) =>
  <section className="mt-10"><h2 className="flex items-center gap-2 text-lg font-semibold mb-3">{icon}{title}</h2>{children}</section>;


const TABS = [["Finalist Evidence", Trophy], ["Final Evidence", LayoutDashboard], ["Prospective Evaluation", FlaskConical], ["Overview", LayoutDashboard], ["Live Successor Experiments", Microscope], ["Security and Budget", Lock], ["Engineering Cases", Briefcase], ["Evidence Explorer", Search], ["Verification Lab", Microscope], ["Safety Center", ShieldCheck], ["Benchmark Analytics", BarChart3]] as const;

export default function ResearchLab() {
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState("");
  const { lab, err: labErr } = useLab();
  const [tab, setTab] = useState<string>(() => { if (window.location.hash === "#/research/finalist") return "Finalist Evidence"; try { return localStorage.getItem("pp_research_tab") || "Final Evidence"; } catch { return "Overview"; } });
  const go = (t: string) => { setTab(t); try { localStorage.setItem("pp_research_tab", t); } catch { /* ignore */ } };
  useEffect(() => { fetch("/data/dashboard.json").then(r => r.json()).then(setD).catch(e => setErr(String(e))); }, []);
  if (err) return <div className="p-8 text-rose-300">Failed to load dashboard data: {err}</div>;
  if (!d) return <div className="p-8 text-slate-400" role="status">Loading research data…</div>;
  const m = d.metrics;
  const integrityOk = ["recovered_outcomes_sha256", "final_manifest_sha256", "candidate_hashes_match_outcomes"].every(k => d.integrity[k] === true);
  const fun = d.ecv_prepare["sympy__sympy-18199"];
  const funnel = Object.entries(fun.funnel).map(([k, v]) => ({ stage: k.replace(/_/g, " "), n: v as number }));
  const runsByCase = d.repair_runs.reduce<Record<string, Run[]>>((a, r) => ((a[r.case_id] ||= []).push(r), a), {});
  const yieldData = [{ name: "Candidate generated", v: m.generation_coverage_pct as number }, { name: "Resolved (of runs)", v: m.conservative_yield_pct as number }, { name: "Resolved (of graded)", v: m.resolution_pct as number }];
  if (tab === "Finalist Evidence") return (
    <div>
      <nav aria-label="Research pages" className="flex flex-wrap gap-2 mb-5">{TABS.map(([t, Icon]) => (
        <button key={t} onClick={() => go(t)} aria-current={tab === t ? "page" : undefined} className="neu-button flex items-center gap-2 px-3 py-2 text-sm whitespace-nowrap"><Icon size={15} />{t}</button>))}</nav>
      <header><h2 className="text-[26px] font-bold leading-tight">Finalist Evidence</h2><p className="text-slate-400 mt-1">Recorded evidence for the mentoring round: problem, verification improvements, controlled experiments, Superlinked contribution, safety and limitations. <a className="text-accent underline" href="#/present">Open presentation mode</a></p></header>
      <div className="mt-6"><Finalist /></div>
    </div>
  );
  return (
    <div>
      <nav aria-label="Research pages" className="flex flex-wrap gap-2 mb-5">{TABS.map(([t, Icon]) => (
        <button key={t} onClick={() => go(t)} aria-current={tab === t ? "page" : undefined} className="neu-button flex items-center gap-2 px-3 py-2 text-sm whitespace-nowrap"><Icon size={15} />{t}</button>))}</nav>
      <div className="neu-inset px-3 py-2 text-xs text-slate-300 mb-4 flex items-center gap-2">{integrityOk ? <CheckCircle2 size={14} className="text-[var(--success)]" /> : <XCircle size={14} className="text-[var(--danger)]" />}
        <span>{tab === "Prospective Evaluation" ? <><b>Prospective evaluation results (recorded, curated static data).</b> Kept separate from the historical benchmark, scripted experiments and product jobs; never pooled into one success rate.</> : <><b>Historical research results (recorded).</b> {integrityOk ? "Data digests verified at build time." : "Digest check failed."} Product jobs are separate and are never counted here.</>}</span></div>
      <main className="min-w-0">
      <header>
        <h2 className="text-[26px] font-bold leading-tight">{tab}</h2>
        <p className="text-slate-400 mt-1">{tab === "Prospective Evaluation" ? "Evidence-Guided Adversarial Verification: prospective evaluation, independent grading and oracle diagnostics." : "Evidence-Guided Adversarial Verification: historical benchmark and synthetic experiments."}</p>
        <div className="mt-3 flex flex-wrap gap-2">{(tab === "Prospective Evaluation" ? ["Original prospective attempts", "Exploratory rerun (separate)", "Independent grading", "ECV metrics NOT ESTIMABLE"] : d.labels).map((l: string) => <span key={l} className="badge text-slate-300">{l}</span>)}</div>
      </header>
      {tab === "Final Evidence" && <div className="mt-8">{lab ? <FinalOverview lab={lab} /> : <p className="text-slate-400" role="status">{labErr ? `Final evidence unavailable: ${labErr}` : "Loading final evidence…"}</p>}</div>}
      {tab === "Prospective Evaluation" && <div className="mt-8">{lab ? <Prospective lab={lab} /> : <p className="text-slate-400" role="status">{labErr ? `Prospective evidence unavailable: ${labErr}` : "Loading prospective evidence…"}</p>}</div>}
      {tab === "Live Successor Experiments" && <div className="mt-8">{lab ? <LiveExperiments lab={lab} /> : <p className="text-slate-400" role="status">Loading…</p>}</div>}
      {tab === "Security and Budget" && <div className="mt-8">{lab ? <SecurityBudget lab={lab} /> : <p className="text-slate-400" role="status">Loading…</p>}</div>}
      {tab === "Overview" && <>
      <Featured d={d} />
      <Section icon={<GitCommit size={18} />} title="Headline metrics (descriptive)">
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Stat title="Automated tests" value={`${m.tests_passed} passed`} sub={`${m.tests_failed} failed · ${m.tests_skipped} paid opt-in test skipped (final full-suite run)`} />
          <Stat title="Security tests" value={m.security_tests} sub="last reported" />
          <Stat title="Coverage" value={`${m.coverage_pct}%`} sub="last measured" />
          <Stat title="Historical cases" value={m.historical_cases} />
          <Stat title="Graded candidates" value={m.graded_candidates} sub={`${f(m.grading_coverage_pct)}% grading coverage`} />
          <Stat title="Resolved / Unresolved" value={`${m.resolved} / ${m.unresolved}`} sub={`${f(m.resolution_pct)}% resolution among graded`} />
          <Stat title="Candidate generation" value={`${f(m.generation_coverage_pct)}%`} sub={`${m.repair_runs} historical repair runs`} />
          <Stat title="Conservative repair yield" value={`${f(m.conservative_yield_pct)}%`} sub="resolved / repair runs" />
        </div>
        <p className="text-xs text-slate-500 mt-2">{m.note} Historical ECV false-acceptance rate: {m.ecv_false_acceptance} (no candidate was ECV-accepted).</p>
        <div className="h-48 mt-4 neu-raised p-3">
          <ResponsiveContainer><BarChart data={yieldData} layout="vertical" margin={{ left: 30 }}><CartesianGrid stroke="#242424" horizontal={false} />
            <XAxis type="number" domain={[0, 100]} stroke="#8C8C8C" unit="%" /><YAxis type="category" dataKey="name" width={150} stroke="#A3A3A3" />
            <Tooltip formatter={(v: number) => `${v}%`} contentStyle={{ background: "#181818", border: "none", borderRadius: 10, boxShadow: "4px 4px 9px #050505, -3px -3px 7px #292929", color: "#F5F5F5" }} />
            <Bar isAnimationActive={false} dataKey="v" radius={4}>{yieldData.map((_, i) => <Cell key={i} fill={["#2DD4BF", "#4ADE80", "#737373"][i]} />)}</Bar></BarChart></ResponsiveContainer>
        </div>
      </Section>

      <Section icon={<FlaskConical size={18} />} title="Graded candidates">
        <div className="neu-raised overflow-x-auto">
          <table className="w-full text-sm"><thead className="text-slate-400 text-left"><tr>
            {["Case", "Arm", "Experiment", "Public verification", "ECV", "Official outcome", "SHA256"].map(h => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr></thead>
            <tbody>{d.candidates.map(c => { const v = d.ecv_verification_status[c.run_id]; return (
              <tr key={c.run_id} className="border-t border-[#262626]">
                <td className="px-3 py-2">{c.case_id.replace("sympy__", "")}</td>
                <td className="px-3 py-2">{c.arm} {c.retrieval}</td>
                <td className="px-3 py-2 text-slate-300">{phaseName[c.experiment]}<div className="text-xs text-slate-500">{c.policy}</div></td>
                <td className="px-3 py-2 text-slate-300">{c.public_verification}{v?.public_tests_passed ? ` · ${v.public_tests_passed} public tests passed` : ""}</td>
                <td className="px-3 py-2"><Pill k={v.state} /><div className="text-xs text-slate-500 mt-1">{v.reason}</div></td>
                <td className="px-3 py-2"><Pill k={c.official} /></td>
                <td className="px-3 py-2 font-mono text-xs text-slate-400" title={c.candidate_sha256}>{c.candidate_sha256.slice(0, 12)}…</td></tr>); })}</tbody></table>
        </div>
        <p className="text-xs text-slate-500 mt-2">ECV NOT RUN means no frozen counterexample suite existed, so the candidate was never verified. It is not a rejection. Pilot rows use policy v1.0 and are not pooled with v1.1.</p>
      </Section>

      </>}
      {tab === "Engineering Cases" && <div className="mt-8"><CasesPage d={d} /></div>}
      {tab === "Evidence Explorer" && <div className="mt-8"><EvidencePage d={d} /></div>}
      {tab === "Verification Lab" && <><div className="mt-8"><LabPage d={d} /></div>
      <Section icon={<AlertTriangle size={18} />} title="ECV preparation, 18199 (post-pilot exploratory)">
        <div className="neu-raised p-4">
          <div className="flex items-center gap-3 mb-2"><Pill k="ABSTAIN" /><span className="text-sm text-slate-300">{fun.outcome} · {fun.protocol} · suite {fun.suite_frozen ? "frozen" : "not frozen"} · {fun.uncovered_required} required constraints uncovered</span></div>
          <div className="h-44"><ResponsiveContainer><BarChart data={funnel}><CartesianGrid stroke="#242424" vertical={false} /><XAxis dataKey="stage" stroke="#A3A3A3" tick={{ fontSize: 11 }} /><YAxis stroke="#8C8C8C" allowDecimals={false} />
            <Tooltip contentStyle={{ background: "#181818", border: "none", borderRadius: 10, boxShadow: "4px 4px 9px #050505, -3px -3px 7px #292929", color: "#F5F5F5" }} /><Bar isAnimationActive={false} dataKey="n" fill="#2DD4BF" radius={4} /></BarChart></ResponsiveContainer></div>
          <div className="text-xs text-slate-400 mt-2">{Object.entries(fun.reason_counts as Record<string, number>).map(([k, v]) => <span key={k} className="inline-block mr-3 font-mono break-all">{k}: {v}</span>)}</div>
        </div>
      </Section>

      </>}
      {tab === "Safety Center" && <><div className="mt-8 neu-inset px-3 py-2 text-xs text-slate-300"><Tag k="HISTORICAL" /> This tab shows the earlier counting-stub safety demonstration. The real security validation (37/37) is under <b>Security and Budget</b>.</div><div className="mt-4"><SafetyExtra d={d} /></div>
      <Section icon={<ShieldCheck size={18} />} title="Integrity and provenance">
        <div className="neu-raised p-4 text-sm space-y-2">
          <div className="flex items-center gap-2">{integrityOk ? <CheckCircle2 className="text-emerald-400" size={16} /> : <XCircle className="text-rose-400" size={16} />}Dashboard data digests verified at build time (outcome record, final manifest, candidate hashes)</div>
          <div className="flex items-center gap-2"><CheckCircle2 className="text-emerald-400" size={16} />{String(d.integrity.frozen_originals)}</div>
          <div className="flex items-center gap-2"><MinusCircle className="text-slate-400" size={16} />Regrading performed: {String(d.integrity.regrading_performed)}</div>
          <div className="font-mono text-xs text-slate-400 break-all">manifest {d.manifest_sha256}<br />outcomes {d.recovered_outcomes_sha256}</div>
          <div className="text-slate-400">Provider usage (Phase 4.2): {d.usage.phase42_total_credits} credits ≈ ${d.usage.usd_estimate_unverified} (rate unverified; ceiling ${d.usage.usd_ceiling}).</div>
        </div>
        <ul className="list-disc ml-5 mt-3 text-sm text-slate-400 space-y-1">{d.limitations.map(l => <li key={l}>{l}</li>)}</ul>
      </Section>
      </>}
      {tab === "Benchmark Analytics" && <><div className="mt-8"><AnalyticsPage d={d} /></div>
      <Section icon={<CircleSlash size={18} />} title="Repair runs by case">
        <div className="grid md:grid-cols-3 gap-3">{Object.entries(runsByCase).map(([cs, rs]) => (
          <div key={cs} className="neu-raised p-4"><div className="font-medium mb-2">{cs.replace("sympy__", "")}</div>
            {rs.map(r => <div key={r.run_id} className="flex items-center justify-between text-sm py-1"><span className="text-slate-400">{r.arm} · {phaseName[r.phase] ?? r.phase}</span><Pill k={r.result} /></div>)}
            {cs.includes("18199") && <p className="text-xs text-slate-500 mt-2">No candidate was produced, so nothing was submitted for grading.</p>}</div>))}</div>
      </Section>

      </>}
      </main>
    </div>
  );
}

function CasesPage({ d }: { d: Data }) {
  const [sel, setSel] = useState(d.cases[0].instance_id);
  const c = d.cases.find(x => x.instance_id === sel)!;
  const graded = c.candidates.length > 0;
  const ecvPrep = c.instance_id.includes("18199") ? d.ecv_prepare["sympy__sympy-18199"] : c.instance_id.includes("12419") ? d.ecv_prepare["sympy__sympy-12419_original"] : null;
  return (
    <div>
      <div className="flex gap-2 mb-4">{d.cases.map(x => <button key={x.instance_id} onClick={() => setSel(x.instance_id)}
        aria-pressed={sel === x.instance_id} className="neu-button px-4 py-2 text-sm font-medium">{x.instance_id.replace("sympy__sympy-", "")}</button>)}</div>
      <div className="neu-raised p-4">
        <div className="text-sm text-slate-400">{c.repo} · version {c.version} · base commit <span className="font-mono">{c.base_commit.slice(0, 12)}</span> · {c.indexed_chunks.toLocaleString()} indexed chunks</div>
        <p className="mt-2 text-slate-200 text-sm">{c.note}</p>
        <h3 className="mt-4 text-xs uppercase tracking-wide text-slate-400">Public issue description</h3>
        <pre className="mt-1 whitespace-pre-wrap text-xs text-slate-300 neu-inset p-3 max-h-64 overflow-auto">{c.problem_statement.replace(/\r/g, "")}</pre>
      </div>
      <h3 className="mt-6 mb-2 font-semibold">Repair runs</h3>
      <div className="neu-raised overflow-x-auto"><table className="w-full text-sm"><thead className="text-slate-400 text-left"><tr>
        {["Run", "Condition", "Experimental phase", "Candidate generation"].map(h => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr></thead>
        <tbody>{c.runs.map(r => <tr key={r.run_id} className="border-t border-[#262626]"><td className="px-3 py-2 font-mono text-xs">{r.run_id}</td>
          <td className="px-3 py-2">{r.arm} {r.arm === "B0" ? "lexical" : "SIE"}</td><td className="px-3 py-2 text-slate-300">{phaseName[r.phase] ?? r.phase}</td><td className="px-3 py-2"><Pill k={r.result} /></td></tr>)}</tbody></table></div>
      {graded ? <>
        <h3 className="mt-6 mb-2 font-semibold">Candidates, verification and official outcome</h3>
        <div className="grid md:grid-cols-2 gap-3">{c.candidates.map(x => { const v = d.ecv_verification_status[x.run_id]; return (
          <div key={x.run_id} className="neu-raised p-4 text-sm space-y-1">
            <div className="flex justify-between"><span className="font-medium">{x.arm} {x.retrieval}</span><Pill k={x.official} /></div>
            <div className="text-slate-400">Public verification: {x.public_verification}{v?.public_tests_passed ? ` (${v.public_tests_passed} public tests passed)` : ""}</div>
            <div className="text-slate-400 flex items-center gap-2">ECV: <Pill k={v.state} /> <span className="text-xs">{v.reason}</span></div>
            <div className="text-xs text-slate-500">{x.policy} · {x.patch_bytes} bytes</div>
            <div className="font-mono text-xs text-slate-400 break-all" title={x.candidate_sha256}>{x.candidate_sha256}</div></div>); })}</div>
      </> : <p className="mt-6 text-sm text-slate-400"><Pill k="NO_CANDIDATE" /> No candidate was generated, so nothing was submitted to official grading. This is not an unresolved patch.</p>}
      {ecvPrep && <p className="mt-4 text-sm text-slate-400 flex items-center gap-2"><Pill k="ABSTAIN" />ECV preparation: {ecvPrep.outcome ?? "ABSTAIN NO_VALID_COUNTEREXAMPLE"}; suite {ecvPrep.suite_frozen ? "frozen" : "not frozen"}. {c.instance_id.includes("12419") ? "Candidate verification is NOT RUN." : "ECV verification NOT RUN."}</p>}
      <p className="mt-6 text-xs text-slate-500">Terms: NO_CANDIDATE = repair produced no patch. UNRESOLVED = patch graded, held-out tests not satisfied. ABSTAIN = verifier declined to decide. NOT RUN = step never executed (not a failure).</p>
    </div>
  );
}

function EvidencePage({ d }: { d: Data }) {
  const e = d.evidence, p = e.pipeline;
  const steps = [["Indexed chunks", p.indexed_chunks], ["Retrieval candidates", p.candidate_pool], ["After semantic retrieval", p.after_semantic], ["Retrieved source chunks", p.retrieved_chunks], ["Evidence items", p.evidence_items], ["Behavioral constraints", p.constraints]] as [string, number][];
    return (
    <div>
      <div className="neu-inset text-[var(--warning)] text-xs px-3 py-2 mb-4">RECORDED, NOT LIVE. {e.source}. Outcome of that preparation: {e.decision} {e.reason}.</div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {steps.map(([n, v]) => <Stat key={n} title={n} value={v.toLocaleString()} />)}
        <Stat title="Unique source files" value={p.unique_source_files} />
        <Stat title="Retrieval latency" value={`${p.retrieval_latency_s} s`} />
        <Stat title="Reranking latency" value={`${p.rerank_latency_s} s`} />
        <Stat title="Cache hits / misses" value={`${p.cache_hits} / ${p.cache_misses}`} />
      </div>
      <h3 className="mt-6 mb-2 font-semibold">Retrieval stages (recorded counts)</h3>
      <div className="flex flex-wrap items-stretch gap-2">{[["Indexed chunks", p.indexed_chunks], ["Lexical candidates", p.candidate_pool], ["Semantic candidates", p.after_semantic], ["Reranked source chunks", p.retrieved_chunks]].map(([n, v], i, a) => (
        <div key={String(n)} className="flex items-center gap-2"><div className="neu-raised-sm px-4 py-3 text-center min-w-[130px] text-accent"><div className="text-2xl font-semibold">{Number(v).toLocaleString()}</div><div className="text-xs text-slate-400">{n}</div></div>{i < a.length - 1 && <span className="text-slate-500">→</span>}</div>))}</div>
      <h3 className="mt-5 mb-2 font-semibold">Evidence and extraction (separate stage)</h3>
      <div className="flex flex-wrap items-center gap-2">
        <div className="neu-raised-sm px-4 py-3 text-center min-w-[130px]"><div className="text-2xl font-semibold">{p.evidence_items}</div><div className="text-xs text-slate-400">Evidence items (incl. issue)</div></div><span className="text-slate-500">→</span>
        <div className="neu-raised-sm px-4 py-3 text-center min-w-[130px]"><div className="text-2xl font-semibold">{p.constraints}</div><div className="text-xs text-slate-400">Behavioral constraints</div></div></div>
      <p className="text-xs text-slate-500 mt-2">Counts are recorded stage sizes, not retrieval precision or recall. Index sizes differ per run: {Object.entries(e.pipeline_sources).map(([c, v]) => `${c.replace("sympy__sympy-", "")}: ${v.indexed_chunks.toLocaleString()} (from ${v.source_run})`).join("; ")}. Displayed pipeline is the 12419 exploratory run.</p>
      <div className="mt-4 neu-raised p-4 text-sm text-slate-300">
        Retrieval uses <b>lexical prefiltering</b> followed by <b>semantic retrieval</b> and <b>reranking</b> ({e.models.embedding} embeddings, {e.models.rerank} reranker); it is not an exhaustive vector search. No claim is made about retrieval precision or recall.</div>
      <h3 className="mt-6 mb-2 font-semibold">Extracted behavioral constraints ({e.constraints.length})</h3>
      <div className="space-y-3">{e.constraints.map(c => (
        <div key={c.constraint_id} className="neu-raised p-4 text-sm">
          <div className="flex flex-wrap gap-2 items-center mb-1"><span className="font-mono text-xs text-slate-400">{c.constraint_id}</span>
            <span className="badge text-accent">{c.confidence_category}</span>
            <span className="text-xs text-slate-500">conflict: {c.conflict_status} · {c.executable_status} · corroboration {c.corroboration}</span></div>
          <p className="text-slate-200">{c.behavioral_statement}</p>
          <div className="mt-2 text-xs text-slate-500 break-all">Evidence: {c.evidence_ids.join(", ")}<br />Provenance groups: {c.provenance_groups.join(", ")}</div></div>))}</div>
    </div>
  );
}

const Box = ({ children, cls = "" }: { children: React.ReactNode; cls?: string }) => <div className={`neu-raised p-4 text-sm ${cls}`}>{children}</div>;
const Mono = ({ t }: { t: string }) => <span className="font-mono text-xs text-slate-400 break-all" title={t}>{t}</span>;

function LabPage({ d }: { d: Data }) {
  const L = d.verification_lab, p = L.pipeline_18199, h = L.historical_20590, sm = L.synthetic_mutation;
  const stages: [string, string | number, boolean][] = [["Evidence", p.evidence_items, true], ["Constraints", p.constraints, true], ["Counterexamples", `${p.usable}/${p.counterexamples_generated} usable`, false], ["Frozen suite", String(p.frozen_suite), false], ["Candidate tests", String(p.candidate_tests), false], ["Mutation analysis", String(p.mutation), false], ["Decision", String(p.decision), false]];
  return (
    <div>
      <h2 className="font-semibold mb-2">18199 verification pipeline (post-pilot exploratory)</h2>
      <div className="flex flex-wrap items-center gap-2">{stages.map(([n, v, ok], i) => (<div key={n} className="flex items-center gap-2">
        <div className={`text-center min-w-[110px] px-3 py-2 ${String(v).startsWith("NOT") || !ok ? "neu-inset text-slate-400" : "neu-raised-sm"} ${!ok && !String(v).startsWith("NOT") ? "text-[var(--warning)]" : ""}`}><div className="text-sm font-semibold">{String(v)}</div><div className="text-xs text-slate-400">{n}</div></div>{i < stages.length - 1 && <span className="text-slate-500">→</span>}</div>))}</div>
      <p className="text-xs text-slate-500 mt-2">Verification stopped at preparation: no usable counterexample, so later stages were never executed (NOT RUN, not failed).</p>
      <h2 className="font-semibold mt-8 mb-2">Historical 20590 comparison (policy v1.0 pilot)</h2>
      <div className="grid md:grid-cols-2 gap-3">{Object.entries(h.arms).map(([arm, a]) => { const rid = arm === "B0" ? "phase3-20590-b0-001" : "phase3-20590-b1-001"; return (
        <Box key={arm} cls="space-y-1"><div className="flex justify-between"><span className="font-medium">{arm} {arm === "B0" ? "lexical" : "SIE"}</span><Pill k={h.official[rid]} /></div>
          <div className="text-slate-400">{a.public_tests_passed} public tests passed</div>
          <div className="text-slate-400 flex items-center gap-2">ECV: <Pill k={a.ecv_state} /><span className="text-xs">{a.reason_codes.join(", ")}</span></div>
          {arm === "B1" && <div className="text-xs text-slate-500">Original repair loop: {h.b1_original_repair_loop}</div>}
          <div className="text-xs text-slate-500">Mutation: {a.mutation_note}</div><div>candidate <Mono t={a.candidate_sha256} /></div></Box>); })}</div>
      <p className="text-xs text-slate-500 mt-2">Frozen suite {h.suite_id} SHA256: <Mono t={h.suite_sha256} />. Both candidates were verified against the same suite. One case, one run per arm: ECV's REJECT is consistent with the official outcome on B1, but the original loop had already left B1 unverified, so no unique prevention of false acceptance is claimed. Source: recorded Phase 3 verification artifacts.</p>

      <h2 className="font-semibold mt-8 mb-2">Synthetic mutation experiment</h2>
      <div className="neu-inset text-[var(--warning)] text-xs px-3 py-2 mb-3">{sm.label}</div>
      <Box><div className="font-medium mb-1">Recorded synthetic artifact (scenario {sm.recorded_artifact.scenario})</div>
        {sm.recorded_artifact.eligible} eligible mutants · {sm.recorded_artifact.killed} killed · {sm.recorded_artifact.killed_by_ecv_only} killed exclusively by ECV tests.
        <div className="text-xs text-slate-500 mt-2">{sm.recorded_artifact.note} Scripted verifier on a synthetic fixture; not historical effectiveness.</div></Box>
    </div>
  );
}

function SafetyExtra({ d }: { d: Data }) {
  const s = d.safety;
  return (
    <div>
      <h2 className="font-semibold mb-1">Recorded security demonstration</h2>
      <p className="text-xs text-slate-500 mb-2">{s.label}. Recorded outcomes only; nothing executes from this page.</p>
      <div className="grid md:grid-cols-2 gap-2">{s.events.map(e => <Box key={e.code} cls="flex items-center justify-between">
        <span className="flex items-center gap-2">{e.allowed ? <CheckCircle2 size={16} className="text-emerald-400" /> : <XCircle size={16} className="text-rose-400" />}{e.name}</span><span className="font-mono text-xs text-slate-400">{e.code}</span></Box>)}</div>
      <p className="text-xs text-slate-500 mt-2">{s.audit_events_recorded} recorded audit events; hash links present: {String(s.audit_chain_linked)}. Chain re-check by the existing {s.audit_verifier}: {s.audit_chain_verified ? "consistent" : "FAILED"}. This detects edits to the log; it is not a signed or independently anchored proof, so cryptographic integrity is not independently verified.</p>
      <h2 className="font-semibold mt-6 mb-2">Controls</h2>
      <ul className="list-disc ml-5 text-sm text-slate-300 space-y-1">{s.controls.map(c => <li key={c}>{c}</li>)}</ul>
    </div>
  );
}

function AnalyticsPage({ d }: { d: Data }) {
  const a = d.analytics, m = d.metrics, e = a.ecv_decisions;
  return (
    <div>
      <h2 className="font-semibold mb-2">Results by experiment (never pooled for inference)</h2>
      <div className="grid md:grid-cols-3 gap-3">{a.phases.map(p => <Box key={p.name}><div className="font-medium mb-1">{p.name}</div>{p.repair_runs} repair runs · {p.candidates} candidates · {p.resolved} resolved<div className="text-2xl font-semibold mt-1">{p.yield_pct === null ? "N/A" : `${f(p.yield_pct)}%`}</div><div className="text-xs text-slate-500">conservative repair yield</div></Box>)}</div>
      <h2 className="font-semibold mt-6 mb-2">Cross-phase descriptive totals</h2>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat title="Repair runs" value={m.repair_runs} /><Stat title="Candidates" value={m.graded_candidates} sub="4 valid official grades" /><Stat title="Resolved / unresolved" value={`${m.resolved} / ${m.unresolved}`} />
        <Stat title="Generation coverage" value={`${f(m.generation_coverage_pct)}%`} /><Stat title="Resolution among graded" value={`${f(m.resolution_pct)}%`} /><Stat title="Conservative yield" value={`${f(m.conservative_yield_pct)}%`} /></div>
      <h2 className="font-semibold mt-6 mb-2">Historical ECV decisions</h2>
      <Box>Accepted: <b>{e.accepted}</b> · Rejected: <b>{e.rejected}</b> (officially unresolved) · Abstained: <b>{e.abstained}</b> (officially resolved) · False-acceptance rate: <b>{e.false_acceptance_rate}</b>
        <div className="text-xs text-slate-500 mt-1">{e.note}</div></Box>
      <h2 className="font-semibold mt-6 mb-2">Provenance notes</h2>
      <ul className="list-disc ml-5 text-sm text-slate-300 space-y-1">{a.notes.map(n => <li key={n}>{n}</li>)}<li>{m.note}</li></ul>
    </div>
  );
}

function Featured({ d }: { d: Data }) {
  const h = d.verification_lab.historical_20590;
  return (
    <section className="neu-raised p-5 mt-6" aria-label="Featured historical verification">
      <div className="text-[11px] uppercase tracking-wider text-accent">Featured historical verification: sympy-20590 (policy v1.0 pilot)</div>
      <div className="grid md:grid-cols-2 gap-4 mt-3">{Object.entries(h.arms).map(([arm, a]) => { const rid = arm === "B0" ? "phase3-20590-b0-001" : "phase3-20590-b1-001"; return (
        <div key={arm} className="neu-inset p-4 text-sm space-y-2">
          <div className="font-medium">{arm} {arm === "B0" ? "lexical" : "SIE"} · <span className="tabular">{a.public_tests_passed}</span> public tests passed</div>
          <div className="flex items-center gap-2">ECV <Pill k={a.ecv_state} /> <span className="font-mono text-xs text-slate-400">{a.reason_codes.join(", ")}</span></div>
          <div className="flex items-center gap-2">Official <Pill k={h.official[rid]} /></div>
        </div>); })}</div>
      <p className="text-xs text-slate-400 mt-3">Passing public tests did not separate the two candidates. One case, one run per arm: no claim that ECV uniquely prevented a false acceptance.</p>
    </section>
  );
}
