import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, X } from "lucide-react";
import { Banner } from "./product/ui";
import { Cls } from "./research/FinalistParts";
import Replay from "./research/Replay";
import { type Obj, SCENES, keyToAction, parseScene, sceneHash, splitResources, stepScene } from "./research/finalistLogic";
import { useFinalist } from "./research/useFinalist";

const Big = ({ children, sub }: { children: React.ReactNode; sub?: React.ReactNode }) => <div className="neu-raised p-5"><div className="text-[40px] leading-tight font-semibold tabular">{children}</div>{sub && <div className="text-base text-slate-300 mt-2">{sub}</div>}</div>;
const Step = ({ t, s }: { t: string; s: string }) => <li className="neu-inset px-4 py-3 text-center min-w-[150px] flex-1"><div className="text-base font-semibold">{t}</div><div className="text-sm text-slate-400 mt-1">{s}</div></li>;

function Scene({ i, d }: { i: number; d: Obj }) {
  const g = d.groups, a = g.g1.historical_20590.arms, p = g.g1.prospective, g6 = g.g6, c = g6.conditions as Obj, b = g.g5.experiments.E2B, res = splitResources(d.resources);
  switch (SCENES[i].id) {
    case "problem": return (
      <div className="space-y-5"><div className="flex gap-2"><Cls k="HISTORICAL" /></div>
        <Big sub={<>Historical SymPy case 20590: the candidate passed every public test, but an independent harness marked it <b className="text-[var(--danger)]">{a.B1.independent_outcome}</b>. PatchProof's verifier <b>{a.B1.ecv_state}</b>ed it.</>}>{a.B1.public_tests_passed} / {a.B1.public_tests_passed} public tests passed</Big>
        <div className="grid md:grid-cols-2 gap-4"><Big sub={`${p.total_executions} executions on ${p.distinct_cases} real cases; ${p.unique_candidates_graded} unique candidates independently graded: ${p.resolved} resolved, ${p.unresolved} not; one case produced no candidate`}><span className="text-3xl">Prospective campaign</span></Big>
          <Big sub="No prospective attempt reached a frozen suite, so verifier effectiveness is not estimated. Reported as-is."><span className="text-3xl">ECV {p.ecv_evaluations.numerator} / {p.ecv_evaluations.denominator} <Cls k="NOT ESTIMABLE" /></span></Big></div>
      </div>);
    case "solution": return (
      <div className="space-y-5"><p className="text-xl text-slate-200">Repair is not trusted on public tests alone. Every candidate meets independent, frozen evidence-derived checks, and a human decides.</p>
        <ol className="flex flex-wrap gap-3 items-stretch"><Step t="Repository evidence" s="BM25 + Superlinked SIE embeddings and reranking" /><Step t="Constraints" s="behavior claims grounded in cited evidence" /><Step t="Independent verifier" s="frozen tests built before the candidate" /><Step t="Repair candidate" s="agent in a restricted sandbox" />
          <Step t="Checks" s="public tests, frozen suite, mutation" /><Step t="Decision" s="ACCEPT · REJECT · ABSTAIN" /><Step t="Human approval" s="explicit risk acknowledgement" /></ol>
        <Banner tone="neutral">ABSTAIN is a first-class outcome: when the evidence cannot certify a repair the system says so.</Banner></div>);
    case "workflow": return <Replay r={d.replay} />;
    case "innovation": return (
      <div className="space-y-4"><div className="grid md:grid-cols-3 gap-4">
        <Big sub={<>Verifier now supports <b>{g.g2.rules_now}</b> oracle rules (was {g.g2.legacy_rules}). Scripted documentation oracles: <b>{g.g3.scripted_documentation_oracles.v03.usable}/8</b> before, <b>{g.g3.scripted_documentation_oracles.v04.usable}/8</b> now.</>}>Documentation examples</Big>
        <Big sub={<>{g.g3.invalid_input_controls.failed_closed} of {g.g3.invalid_input_controls.of} invalid inputs failed closed; {g.g3.tampering_variants_prevented_acceptance.prevented} of 4 tampering attempts blocked; missing defect coverage gives ABSTAIN.</>}>Fail-closed decisions</Big>
        <Big sub={<>Constructed fixtures, minimal public tests: public tests found <b>{g.g4.public_tests_detected}</b> of {g.g4.mutants.eligible} mutants; with documentation regression tests <b>{g.g4.public_plus_documentation_detected}</b> of {g.g4.mutants.eligible}.</>}>Mutation check</Big></div>
        <div className="flex flex-wrap gap-2"><Cls k="CONTROLLED SCRIPTED" /><Cls k="CONTROLLED LIVE MODEL" /><Cls k="STATIC CENSUS" /></div>
        <p className="text-base text-slate-300">Live model (constructed fixtures, {b.requests} requests): documentation positives {b.documentation_positive.v04.met}/2 with the new verifier vs {b.documentation_positive.v03.met}/2 before; shared-grammar results identical; {b.incorrect_acceptances.count} incorrect acceptances in {b.incorrect_acceptances.of} fixture-conditions. Static census: {g.g2.funnel[4][1]} of {g.g2.funnel[1][1].toLocaleString()} documentation examples ({g.g2.parser_compatible_percent}%) are parser-compatible; this is not verified coverage. Regression tests never certify a repair on their own.</p></div>);
    case "superlinked": return (
      <div className="space-y-4"><div className="flex flex-wrap gap-2 items-center"><Cls k="RETRIEVAL PROXY" /><span className="text-sm text-slate-400">{g6.queries.main_paired} paired queries · {g6.corpus.chunks.toLocaleString()} chunks · exact-target labels · cold cache</span></div>
        <div className="overflow-x-auto"><table className="w-full min-w-[640px] text-lg tabular"><thead><tr className="text-left text-slate-400 text-sm"><th className="py-2">Condition</th><th>Recall@5</th><th>MRR</th><th>nDCG@10</th><th>Median latency</th></tr></thead><tbody>
          {([["B0", "BM25 only"], ["B1", "SIE embeddings"], ["B2", "Full SIE pipeline (rerank)"]] as const).map(([k, n]) => <tr key={k} className="border-t border-[#292929]"><td className="py-2"><b>{k}</b> <span className="text-slate-300 text-base">{n}</span></td><td>{c[k].recall5.toFixed(3)}</td><td>{c[k].mrr.toFixed(3)}</td><td>{c[k].ndcg10.toFixed(3)}</td><td>{c[k].median_latency_ms.toLocaleString()} ms</td></tr>)}</tbody></table></div>
        <Banner tone="warning">SIE embeddings improved on BM25 modestly (Recall@5 {c.B0.recall5.toFixed(3)} → {c.B1.recall5.toFixed(3)}); the full reranking pipeline did <b>not</b> beat BM25 on MRR ({c.B2.mrr.toFixed(3)} vs {c.B0.mrr.toFixed(3)}). BM25 already ranked the target first in {g6.candidate_pool.bm25_rank_one} of 24; this is a small proxy, not repair success.</Banner></div>);
    case "realworld": return (
      <div className="space-y-4"><div className="flex gap-2"><Cls k="PROSPECTIVE" /><Cls k="NOT ESTIMABLE" /></div>
        <div className="grid md:grid-cols-3 gap-4"><Big sub="distinct real cases, independently graded">{p.distinct_cases}</Big><Big sub={`${p.resolved} resolved · ${p.unresolved} unresolved · 1 case without a candidate`}>{p.unique_candidates_graded} candidates</Big><Big sub="verifier effectiveness not estimable">{p.ecv_evaluations.numerator} / {p.ecv_evaluations.denominator} ECV runs</Big></div>
        <ul className="list-disc ml-6 text-base text-slate-300 space-y-1"><li>Descriptive results on three SymPy cases; not a general repair accuracy.</li><li>Documentation examples cover a small share of real documentation ({g.g2.parser_compatible_percent}% static).</li><li>Live-model oracle generation was shown only on constructed fixtures, with the facts supplied.</li>
          <li>An unauthorized test-isolation incident (≈ {res.incident.toLocaleString()} reported credits) is disclosed and excluded; the campaign is closed.</li></ul></div>);
    default: return (
      <div className="space-y-4"><p className="text-xl text-slate-200">A repair assistant that shows its evidence, can say "I cannot certify this", and keeps a human in control.</p>
        <div className="grid md:grid-cols-2 gap-4"><Big sub="Evidence retrieval with Superlinked SIE, independent frozen checks, audit trail, explicit approval, recorded safety validation (37 of 37).">Practical value today</Big>
          <Big sub={<>Retrieval tests with weaker lexical overlap · prospective verifier evaluation with frozen suites · letting the model locate evidence spans itself · richer oracle types.</>}>Next research steps</Big></div>
        <Banner tone="neutral">Measured results, architectural capabilities and proposals are labelled separately throughout. Green tests don't always mean correct code.</Banner></div>);
  }
}

export default function Present() {
  const { data, err } = useFinalist();
  const [i, setI] = useState(() => parseScene(window.location.hash) ?? 0);
  const exit = () => { window.location.hash = "#/research/finalist"; };
  useEffect(() => {
    const onHash = () => { const s = parseScene(window.location.hash); if (s !== null) setI(s); };
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const a = keyToAction(e.key);
      if (!a) return;
      e.preventDefault();
      if (a === "exit") { exit(); return; }
      setI((cur) => { const nx = stepScene(cur, a); window.location.hash = sceneHash(nx); return nx; });
    };
    window.addEventListener("hashchange", onHash); window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("hashchange", onHash); window.removeEventListener("keydown", onKey); };
  }, []);
  const go = (a: "next" | "prev") => { const nx = stepScene(i, a); setI(nx); window.location.hash = sceneHash(nx); };
  return (
    <div className="min-h-screen flex flex-col px-4 lg:px-10 py-5" data-testid="presentation">
      <header className="flex flex-wrap items-center gap-3 justify-between">
        <div><div className="font-semibold text-lg">PatchProof <span className="text-slate-400 font-normal">· mentor presentation</span></div><div className="text-xs text-slate-400">RECORDED EVIDENCE: nothing on these screens runs live. Read-only; no provider, Docker or backend is used.</div></div>
        <button className="neu-button px-3 py-2 text-sm flex items-center gap-2" onClick={exit} aria-label="Exit presentation (Escape)"><X size={15} aria-hidden />Exit</button>
      </header>
      <div className="mt-4" role="progressbar" aria-valuemin={1} aria-valuemax={SCENES.length} aria-valuenow={i + 1} aria-label={`Scene ${i + 1} of ${SCENES.length}`}>
        <div className="flex justify-between text-sm text-slate-300 mb-1"><span>Scene {i + 1} of {SCENES.length}</span><span className="text-slate-400">{SCENES[i].title}</span></div>
        <div className="h-1.5 rounded-full bg-[#0c0c0c]"><div className="h-1.5 rounded-full bg-[var(--accent)]" style={{ width: `${((i + 1) / SCENES.length) * 100}%` }} /></div></div>
      <main className="flex-1 mt-6 min-w-0" aria-live="polite"><h1 className="text-[30px] font-bold leading-tight mb-4">{SCENES[i].title}</h1>
        {err ? <p className="text-rose-300" role="alert">Evidence unavailable: {err}</p> : !data ? <p className="text-slate-400" role="status">Loading recorded evidence…</p> : <Scene i={i} d={data as unknown as Obj} />}</main>
      <footer className="mt-6 flex items-center justify-between gap-3">
        <button className="neu-button px-4 py-2 flex items-center gap-2 disabled:opacity-40" onClick={() => go("prev")} disabled={i === 0} aria-label="Previous scene (left arrow)"><ArrowLeft size={16} aria-hidden />Previous</button>
        <span className="text-xs text-slate-400 hidden sm:block">Keys: ← → · Home · End · Esc</span>
        <button className="neu-button px-4 py-2 flex items-center gap-2 disabled:opacity-40" onClick={() => go("next")} disabled={i === SCENES.length - 1} aria-label="Next scene (right arrow)">Next<ArrowRight size={16} aria-hidden /></button>
      </footer>
    </div>
  );
}
