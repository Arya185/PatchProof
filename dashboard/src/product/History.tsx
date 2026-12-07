import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api, ApiError } from "./api";
import { Banner, Card, Loading, Mono, NA, Pill } from "./ui";
import { ecvInfo, fmtDuration, outcomeInfo, stateTone } from "./logic";
import type { JobMeta, JobSummary } from "./types";

const PAGE = 10;
const FILTERS = ["ALL", "ACTIVE", "QUEUED", "COMPLETED", "FAILED", "CANCELLED"] as const;

export default function History({ go }: { go: (h: string) => void }) {
  const [offset, setOffset] = useState(0);
  const [rows, setRows] = useState<JobSummary[] | null>(null);
  const [meta, setMeta] = useState<Record<string, JobMeta | null>>({});
  const [total, setTotal] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("ALL");

  const load = useCallback(() => {
    setErr(null);
    api.jobs(offset, PAGE).then((l) => {
      setRows(l.jobs); setTotal(l.total);
      l.jobs.forEach((j) => api.meta(j.job_id).then((m) => setMeta((p) => ({ ...p, [j.job_id]: m }))).catch(() => setMeta((p) => ({ ...p, [j.job_id]: null }))));
    }).catch((e) => setErr(e instanceof ApiError ? e.message : "Unexpected error"));
  }, [offset]);
  useEffect(load, [load]);

  const shown = (rows ?? []).filter((j) => filter === "ALL" || (filter === "ACTIVE" ? !["QUEUED", "COMPLETED", "FAILED", "CANCELLED"].includes(j.execution_state) : j.execution_state === filter));
  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3"><div><h1 className="text-[28px] font-bold leading-tight">Job History</h1>
        <p className="text-slate-400 mt-1">Jobs stored by the local API. Recorded jobs are saved historical live runs, not new executions.</p></div>
        <button onClick={load} className="neu-button px-3 py-2 flex items-center gap-2 text-sm"><RefreshCw size={14} aria-hidden />Refresh</button></header>
      <div role="group" aria-label="Filter jobs on this page" className="flex flex-wrap gap-2">{FILTERS.map((f) => <button key={f} aria-pressed={filter === f} onClick={() => setFilter(f)} className="neu-button px-3 py-1.5 text-xs">{f}</button>)}</div>
      {err && <Banner tone="danger" live>{err}</Banner>}
      {!rows && !err && <Loading what="jobs" />}
      {rows && (
        <Card><div className="overflow-x-auto"><table className="w-full text-sm min-w-[860px]">
          <caption className="sr-only">PatchProof jobs</caption>
          <thead className="text-left text-slate-400 text-xs"><tr>{["Job", "Repository / defect", "Execution state", "Repair outcome", "ECV decision", "Created", "Duration", "Kind"].map((h) => <th key={h} scope="col" className="px-2 py-2 font-medium">{h}</th>)}</tr></thead>
          <tbody>{shown.map((j) => { const m = meta[j.job_id]; const o = outcomeInfo(j.repair_outcome), e = ecvInfo(j.ecv_decision); return (
            <tr key={j.job_id} className="border-t border-[#262626] align-top">
              <td className="px-2 py-2"><a href={`#/jobs/${j.job_id}`} className="text-accent underline focus-visible:outline focus-visible:outline-2"><Mono>{j.job_id}</Mono></a></td>
              <td className="px-2 py-2 max-w-[280px]">{m === undefined ? <span className="text-slate-500">…</span> : m ? <><div className="font-mono text-xs text-slate-300">{m.repository ?? "Not available"}</div><div className="text-slate-300 text-xs mt-0.5">{m.description_summary ?? "Not available"}</div></> : <NA />}</td>
              <td className="px-2 py-2"><Pill label={j.execution_state} tone={stateTone(j.execution_state)} /></td>
              <td className="px-2 py-2">{j.repair_outcome ? <Pill label={o.label} tone={o.tone} /> : <NA text="Not available yet" />}</td>
              <td className="px-2 py-2">{j.ecv_decision ? <Pill label={e.label} tone={e.tone} /> : <NA text={j.execution_state === "COMPLETED" ? "Not run" : "Not available yet"} />}</td>
              <td className="px-2 py-2 text-xs">{j.created_at ? new Date(j.created_at).toLocaleString() : <NA />}</td>
              <td className="px-2 py-2 text-xs">{m === undefined ? "…" : fmtDuration(m?.duration_s)}</td>
              <td className="px-2 py-2"><span className="badge text-slate-300">{j.recorded ? "RECORDED" : "NEW"}</span></td></tr>); })}</tbody></table></div>
          {shown.length === 0 && <p className="text-sm text-slate-400 py-4">No jobs match this filter on this page.</p>}
          <div className="flex items-center justify-between mt-3 text-sm"><span className="text-slate-400">{total} job{total === 1 ? "" : "s"} · showing {total ? offset + 1 : 0}–{Math.min(offset + PAGE, total)}</span>
            <span className="flex gap-2"><button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className="neu-button px-3 py-1.5 disabled:opacity-50">Previous</button>
              <button disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)} className="neu-button px-3 py-1.5 disabled:opacity-50">Next</button></span></div>
        </Card>)}
    </div>
  );
}
