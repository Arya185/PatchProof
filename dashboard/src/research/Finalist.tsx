import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Banner, Card, Kv, Loading, Mono } from "../product/ui";
import { Bars, Cls, Details, LimitList, Metric, Section } from "./FinalistParts";
import { type Obj, pct, signed, splitResources } from "./finalistLogic";
import Replay from "./Replay";
import { useFinalist } from "./useFinalist";

const C = { B0: "#8C8C8C", B1: "#2DD4BF", B2: "#FBBF24" } as const;

function Retrieval({ g }: { g: Obj }) {
  const c = g.conditions as Record<string, Obj>;
  const rows = [["Recall@5", "recall5"], ["Recall@10", "recall10"], ["MRR", "mrr"], ["nDCG@10", "ndcg10"]] as const;
  const chart = rows.map(([label, k]) => ({ metric: label, "B0 BM25": c.B0[k], "B1 SIE embeddings": c.B1[k], "B2 full SIE pipeline": c.B2[k] }));
  const pairs: [string, string][] = [["B1-B0", "SIE embeddings vs BM25"], ["B2-B1", "reranking pipeline vs embeddings"], ["B2-B0", "full SIE pipeline vs BM25"]];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2"><Cls k="RETRIEVAL PROXY" /><span className="badge text-slate-300">{g.queries.main_paired} paired queries · {g.queries.pilot_separate} separate pilot queries · {g.corpus.chunks.toLocaleString()} chunks · {g.corpus.files} files</span></div>
      <Banner tone="warning">{g.label}. All three conditions are shown, including the weaker full-pipeline result. Not claimed: {g.not_claimed.join("; ")}.</Banner>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {(["B0", "B1", "B2"] as const).map((k) => <div key={k} className="neu-raised p-4"><div className="text-[11px] uppercase tracking-wider text-slate-400">{k === "B0" ? "B0 · BM25 lexical" : k === "B1" ? "B1 · SIE embeddings" : "B2 · full SIE pipeline"}</div>
          <div className="text-[28px] font-semibold tabular mt-1">MRR {c[k].mrr.toFixed(3)}</div><div className="text-xs text-slate-300 mt-1 tabular">Recall@5 {c[k].recall5.toFixed(3)} · @10 {c[k].recall10.toFixed(3)} · nDCG@10 {c[k].ndcg10.toFixed(3)}</div>
          <div className="text-xs text-slate-400 mt-1 tabular">median latency {c[k].median_latency_ms.toLocaleString()} ms (cold) · {c[k].mean_context_tokens.toLocaleString()} context tokens · target in top 12: {c[k].target_in_top12}/24</div></div>)}
      </div>
      <figure className="neu-inset p-3" aria-label="Chart: retrieval metrics for B0, B1 and B2 over 24 paired queries">
        <div className="flex flex-wrap items-center gap-2 mb-2"><Cls k="RETRIEVAL PROXY" /><span className="text-xs text-slate-400">Denominator: 24 paired queries (exact-target labels)</span></div>
        <div style={{ width: "100%", height: 260 }}><ResponsiveContainer><BarChart data={chart} margin={{ top: 8, right: 8, left: -8, bottom: 0 }}><CartesianGrid stroke="#292929" vertical={false} /><XAxis dataKey="metric" stroke="#A3A3A3" fontSize={12} /><YAxis domain={[0, 1]} stroke="#A3A3A3" fontSize={12} />
          <Tooltip contentStyle={{ background: "#181818", border: "1px solid #292929", color: "#F5F5F5" }} /><Legend wrapperStyle={{ fontSize: 12 }} />
          <Bar dataKey="B0 BM25" fill={C.B0} isAnimationActive={false} /><Bar dataKey="B1 SIE embeddings" fill={C.B1} isAnimationActive={false} /><Bar dataKey="B2 full SIE pipeline" fill={C.B2} isAnimationActive={false} /></BarChart></ResponsiveContainer></div>
      </figure>
      <Card title="Paired comparison (queries improved / unchanged / worsened; mean change)">
        <div className="overflow-x-auto"><table className="text-xs w-full min-w-[560px]"><thead><tr className="text-left text-slate-400"><th className="py-1">Comparison</th><th>MRR</th><th>Recall@5</th><th>nDCG@10</th></tr></thead>
          <tbody>{pairs.map(([k, name]) => { const p = g.paired_mrr_recall5_ndcg[k] as Record<string, Obj>; const f = (o: Obj) => `${o.improved} / ${o.unchanged} / ${o.worsened} · ${signed(o.mean_difference)}`;
            return <tr key={k} className="border-t border-[#292929]"><td className="py-1.5"><b>{k}</b> <span className="text-slate-400">{name}</span></td><td className="tabular">{f(p.mrr)}</td><td className="tabular">{f(p["recall@5"])}</td><td className="tabular">{f(p["ndcg@10"])}</td></tr>; })}</tbody></table></div>
        <p className="text-xs text-slate-400 mt-2">Point estimates over 24 queries; no significance test.</p></Card>
      <div className="grid md:grid-cols-2 gap-4">
        <Card title="Query categories">{(["A", "B"] as const).map((k) => { const x = g.by_category[k] as Obj; return <div key={k} className="mb-2 text-xs"><b>{k === "A" ? "A · masked summary sentence" : "B · behaviour / contract sentence"}</b> (n={x.n}): <span className="tabular">MRR B0 {x.B0.mrr} · B1 {x.B1.mrr} · B2 {x.B2.mrr}; Recall@5 {x.B0.recall5} · {x.B1.recall5} · {x.B2.recall5}</span></div>; })}</Card>
        <Card title="Candidate pool and ceiling"><p className="text-sm">Target present in the shared candidate pool: <b>{g.candidate_pool.target_in_pool} of {g.candidate_pool.of}</b>. BM25 already ranked the target first in <b>{g.candidate_pool.bm25_rank_one} of 24</b> queries.</p><p className="text-xs text-slate-400 mt-1">{g.candidate_pool.note}</p></Card>
      </div>
      <Card title="Provider usage (pilot + main; provider-reported)"><dl><Kv k="Embedding / rerank requests">{g.resources.embedding_requests} / {g.resources.rerank_requests}</Kv><Kv k="HTTP attempts">{g.resources.http_attempts}</Kv><Kv k="Reported credits">{g.resources.reported_credits.toLocaleString()} (not verified billing)</Kv></dl><p className="text-xs text-slate-400 mt-1">{g.resources.shared_note}</p></Card>
      <LimitList items={g.limitations} />
    </div>
  );
}

export default function Finalist() {
  const { data, err } = useFinalist();
  if (err) return <p className="text-rose-300" role="alert">Finalist evidence unavailable: {err}</p>;
  if (!data) return <Loading what="finalist evidence" />;
  const g = data.groups, g1 = g.g1, g2 = g.g2, g3 = g.g3, g4 = g.g4, g5 = g.g5, g7 = g.g7, e = g5.experiments, b = e.E2B;
  const arms = g1.historical_20590.arms as Record<string, Obj>;
  const res = splitResources(data.resources);
  return (
    <div id="finalist-evidence" className="space-y-2">
      <Banner tone="warning"><b>Recorded evidence only.</b> {data.experimental_campaign}. Every figure carries its experimental classification and denominator; classes are never pooled into one success rate.</Banner>
      <div className="flex flex-wrap gap-2 text-xs"><span className="text-slate-400 self-center">Classifications:</span>{data.classifications.map((c) => <Cls key={c} k={c as never} />)}</div>

      <Section n={1} title="Why passing tests are insufficient" lead="Public tests can pass while the repair is wrong; the evidence below keeps historical and prospective results apart.">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <Metric title="Historical case 20590" value={`${arms.B1.public_tests_passed} / ${arms.B1.public_tests_passed}`} sub={<>public tests passed, yet independently <b className="text-[var(--danger)]">{arms.B1.independent_outcome}</b>; ECV: {arms.B1.ecv_state}</>} />
          <Metric title="Prospective cases" value={g1.prospective.distinct_cases} sub={`${g1.prospective.total_executions} executions · ${g1.prospective.unique_candidates_graded} unique candidates graded`} />
          <Metric title="Independently graded" value={`${g1.prospective.resolved} resolved · ${g1.prospective.unresolved} not`} sub="one case produced no candidate (descriptive, not an accuracy rate)" />
          <Metric title="Prospective ECV evaluations" value={`${g1.prospective.ecv_evaluations.numerator} / ${g1.prospective.ecv_evaluations.denominator}`} sub="ECV effectiveness: NOT ESTIMABLE" tone="text-[var(--warning)]" />
        </div>
        <div className="grid md:grid-cols-2 gap-4">
          <Card title="Historical 20590: both arms"><div className="mb-2"><Cls k="HISTORICAL" /></div><ul className="text-sm space-y-1">{Object.entries(arms).map(([k, a]) => <li key={k}><b>{k}</b>: {a.public_tests_passed} public tests passed · independent <b>{a.independent_outcome}</b> · ECV <b>{a.ecv_state}</b> ({a.ecv_reason_codes.join(", ")})</li>)}</ul>
            <p className="text-xs text-slate-400 mt-2">{g1.historical_20590.headline} One case, one run per arm: no retrieval-superiority claim.</p></Card>
          <Card title="Prospective campaign"><div className="mb-2 flex gap-2"><Cls k="PROSPECTIVE" /><Cls k="NOT ESTIMABLE" /></div><p className="text-sm">{g1.prospective.reason}.</p><p className="text-xs text-slate-400 mt-2">{g1.prospective.note}</p></Card>
        </div>
        <Details title="Historical comparison limitations">{<ul className="list-disc ml-5 text-xs">{g1.historical_campaign.limitations.map((l: string) => <li key={l}>{l}</li>)}</ul>}<p className="text-xs">Historical campaign (separate denominator): {g1.historical_campaign.cases} cases · {g1.historical_campaign.repair_attempts} repair attempts · {g1.historical_campaign.candidates_generated} candidates · {g1.historical_campaign.resolved} resolved. False-acceptance rate: {g1.historical_campaign.false_acceptance}.</p></Details>
      </Section>

      <Section n={2} title="Evidence-guided verification improvements" lead="What the new verifier version can express, how it fails closed, and what it adds on constructed fixtures.">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <Metric title="Oracle rules" value={`${g2.legacy_rules} → ${g2.rules_now}`} sub="legacy rules → with documentation examples" />
          <Metric title="Mandatory scenarios" value={`${g3.mandatory_scenarios.matched} / ${g3.mandatory_scenarios.of}`} sub="matched predeclared expectations" />
          <Metric title="Invalid-input controls" value={`${g3.invalid_input_controls.failed_closed} / ${g3.invalid_input_controls.of}`} sub="failed closed" />
          <Metric title="Tamper variants" value={`${g3.tampering_variants_prevented_acceptance.prevented} / ${g3.tampering_variants_prevented_acceptance.of}`} sub="acceptance prevented" />
        </div>
        <div className="grid md:grid-cols-2 gap-4">
          <div className="space-y-2"><Bars cls="STATIC CENSUS" denominator={`${g2.funnel[1][1].toLocaleString()} complete documentation examples in one SymPy snapshot`} rows={g2.funnel.slice(1).map((f: [string, number], i: number) => ({ label: f[0], n: f[1], of: g2.funnel[1][1], tone: i === 3 ? "warning" : "neutral" }))} />
            <p className="text-xs text-slate-400">Static grammar compatibility ({g2.parser_compatible_percent}%), <b>not</b> verified oracle coverage; nothing was executed. {g2.funnel[0][1]} non-test modules scanned; legacy prose-pattern matches under the final census method: {g2.legacy_prose_matches.lines}. {g2.superseded}.</p></div>
          <div className="space-y-2"><Bars cls="CONTROLLED SCRIPTED" denominator="8 scripted documentation examples (no model)" rows={[{ label: "Usable oracles, verifier 0.3", n: g3.scripted_documentation_oracles.v03.usable, of: 8, tone: "neutral" }, { label: "Usable oracles, verifier 0.4", n: g3.scripted_documentation_oracles.v04.usable, of: 8 }]} />
            <p className="text-xs text-slate-400">{g3.regression_alone}</p></div>
        </div>
        <div className="grid md:grid-cols-2 gap-4">
          <Bars cls="CONTROLLED SCRIPTED" denominator={g4.denominator} rows={[{ label: "Public tests alone", n: g4.public_tests_detected, of: g4.mutants.eligible, tone: "neutral" }, { label: "Public + documentation regression tests", n: g4.public_plus_documentation_detected, of: g4.mutants.eligible }]} />
          <Card title="Constructed mutation experiment"><p className="text-sm">{g4.mutants.constructed} constructed mutants, {g4.mutants.predeclared_exclusions} predeclared exclusions, {g4.mutants.eligible} eligible. {g4.additional_detected} additional mutants detected; {g4.survivors} survived both.</p><p className="text-xs text-slate-400 mt-2">{g4.label}. The difference is not a general real-world improvement.</p></Card>
        </div>
        <Details title="Methodology: deterministic validation">Scripted specifications (not model output) run through the frozen verifier and the real restricted Docker sandbox on newly constructed benign fixtures; expected behaviors were declared before execution and the result digest was identical across two runs ({String(g3.deterministic)}). Missing defect coverage produced ABSTAIN ({g3.missing_defect_coverage.reason.join(", ")}).</Details>
      </Section>

      <Section n={3} title="Controlled and live-model experiments" lead="Three separate experiments; each keeps its own denominator and limitations.">
        <div className="grid md:grid-cols-3 gap-3">
          <Card title="Original E2 (compromised input)"><div className="mb-2"><Cls k="CONTROLLED LIVE MODEL" /></div><p className="text-sm"><b>{e.E2.specifications}</b> generated specifications; <b>{e.E2.failed_module_validation}</b> failed module validation; <b>{e.E2.usable_oracles}</b> usable oracles.</p><p className="text-xs text-slate-400 mt-1">{e.E2.note} {e.E2.requests} requests.</p></Card>
          <Card title="E2-R (post-hoc amendment)"><div className="mb-2"><Cls k="CONTROLLED LIVE MODEL" /></div><p className="text-sm"><b>{e.E2R.requests}</b> requests; <b>{e.E2R.usable_oracles}</b> usable oracles.</p><p className="text-xs text-slate-400 mt-1">{e.E2R.note}</p></Card>
          <Card title="Corrected Phase 9.2B"><div className="mb-2"><Cls k="CONTROLLED LIVE MODEL" /></div><p className="text-sm"><b>{b.fixtures}</b> fixtures · <b>{b.fixture_conditions}</b> fixture-conditions · <b>{b.requests}</b> of {b.authorized_requests} authorized requests.</p><p className="text-xs text-slate-400 mt-1">{b.specifications} specifications; all passed module and exact-span validation.</p></Card>
        </div>
        <div className="grid md:grid-cols-2 gap-4">
          <Bars cls="CONTROLLED LIVE MODEL" denominator="2 positive fixtures per group, per verifier version (Phase 9.2B)" rows={[
            { label: "Shared grammar · verifier 0.3", n: b.shared_grammar_positive.v03.met, of: 2, tone: "neutral" }, { label: "Shared grammar · verifier 0.4", n: b.shared_grammar_positive.v04.met, of: 2 },
            { label: "Documentation examples · verifier 0.3", n: b.documentation_positive.v03.met, of: 2, tone: "neutral" }, { label: "Documentation examples · verifier 0.4", n: b.documentation_positive.v04.met, of: 2 }]} />
          <Bars cls="CONTROLLED LIVE MODEL" denominator="2 negative-control fixtures per verifier version (correct outcome = no usable oracle)" rows={[{ label: "Negative controls · verifier 0.3", n: b.negative_controls.v03.correct, of: 2, tone: "success" }, { label: "Negative controls · verifier 0.4", n: b.negative_controls.v04.correct, of: 2, tone: "success" },
            { label: "Incorrect acceptances (all fixture-conditions)", n: b.incorrect_acceptances.count, of: b.incorrect_acceptances.of, tone: "danger" }]} />
        </div>
        <Card title="Usable oracles in Phase 9.2B"><p className="text-sm">Verifier 0.3: <b>{b.usable_oracles.v03}</b> · verifier 0.4: <b>{b.usable_oracles.v04}</b>. Correction recovered <b>{b.positive_correction_recovery}</b> invalid positive specifications.</p></Card>
        <LimitList items={g5.limitations} title="Limitations of the live-model experiments" />
        <Details title="Methodology: corrected experiment">Same model and settings for both conditions; a corrected input contract (module path, symbol, applicability, evidence offsets) carried in the constraint fields; protocol frozen after a 58-check offline readiness gate and before the single paid run; no manual repair and no span repair.</Details>
      </Section>

      <Section n={4} title="Superlinked contribution" lead="Production BM25 against SIE embeddings and the full SIE pipeline on a retrieval proxy.">
        <Retrieval g={g.g6} />
      </Section>

      <Section n={5} title="Safety, limitations and research integrity">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <Metric title="Security validation" value={`${g7.security_validation.expected_outcomes_met} / ${g7.security_validation.of}`} sub={`prohibited blocked ${g7.security_validation.prohibited_blocked} / ${g7.security_validation.prohibited_attempted}; executed ${g7.security_validation.prohibited_executed}`} />
          <Metric title="Authorized experimental credits" value={res.authorized.toLocaleString()} sub="Phase 9.2 + 9.2B + 9.3, provider-reported" />
          <Metric title="Unauthorized incident" value={`≈ ${res.incident.toLocaleString()}`} sub="reported credits; excluded from every result" tone="text-[var(--danger)]" />
          <Metric title="Total including incident" value={`≈ ${res.total.toLocaleString()}`} sub="reported credits, not verified charges" />
        </div>
        <div className="grid md:grid-cols-2 gap-4">
          <Card title="Provider-reported credits by phase"><ul className="text-sm space-y-1">{data.resources.authorized.map((a: Obj) => <li key={a.phase} className="flex justify-between gap-3"><span>{a.phase} (authorized)</span><span className="tabular">{a.credits.toLocaleString()}</span></li>)}
            <li className="flex justify-between gap-3 border-t border-[#292929] pt-1"><b>Authorized experimental total</b><b className="tabular">{res.authorized.toLocaleString()}</b></li><li className="flex justify-between gap-3 text-[var(--danger)]"><span><Cls k="UNAUTHORIZED INCIDENT" /> not authorized</span><span className="tabular">≈ {res.incident.toLocaleString()}</span></li>
            <li className="flex justify-between gap-3 border-t border-[#292929] pt-1"><b>Total including incident</b><b className="tabular">≈ {res.total.toLocaleString()}</b></li></ul>
            <p className="text-xs text-slate-400 mt-2">{data.resources.label}. {data.experimental_campaign}.</p></Card>
          <Card title="Unauthorized experiment incident"><p className="text-sm">{g7.incident.label}: {g7.incident.requests} requests, ≈ {g7.incident.reported_credits.toLocaleString()} reported credits. A test run in a process that held provider credentials reached a paid experiment entry point. Its outputs are excluded from all metrics.</p>
            <p className="text-xs text-slate-400 mt-2">This was an experiment/test-isolation failure across separately authorized paths, not a failure of the product runtime budget controller. Validation now runs credential-free with network denied. See {g7.incident.report}.</p></Card>
        </div>
        <Card title="Integrity controls"><ul className="list-disc ml-5 text-sm text-slate-300 space-y-1">{g7.controls.map((c: string) => <li key={c}>{c}</li>)}</ul>
          <p className="text-xs text-slate-400 mt-2">Security source-digest exception {g7.security_source_digest_exception.id}: derivative {g7.security_source_digest_exception.derivative}; source: {g7.security_source_digest_exception.source}. {g7.security_source_digest_exception.distinction}</p></Card>
        <Details title="Recorded product replay (job_5bfd5d5ac54fdca5)"><Replay r={data.replay} compact /></Details>
        <Mono>finalist-evidence-1 · built from allowlisted, digest-pinned artifacts</Mono>
        <p className="text-xs text-slate-400">Share of documentation examples parser-compatible: {pct(g2.funnel[4][1], g2.funnel[1][1], 2)} (static).</p>
      </Section>
    </div>
  );
}
