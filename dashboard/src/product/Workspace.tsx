import { useEffect, useRef, useState } from "react";
import { GitBranch, Send } from "lucide-react";
import { api, ApiError } from "./api";
import { Banner, Card, CopyHash, Inset, Kv, Loading, Mono, NA, Pill } from "./ui";
import type { Capabilities, Health, Repo } from "./types";

const SUPPORTED = "SUPPORTED_NO_THIRD_PARTY_DEPS";
const msg = (e: unknown) => (e instanceof ApiError ? e.message : "Unexpected error");

export default function Workspace({ go }: { go: (h: string) => void }) {
  const [health, setHealth] = useState<Health | null>(null);
  const [cap, setCap] = useState<Capabilities | null>(null);
  const [apiErr, setApiErr] = useState<string | null>(null);
  const [url, setUrl] = useState("");
  const [ref, setRef] = useState("");
  const [repo, setRepo] = useState<Repo | null>(null);
  const [importing, setImporting] = useState(false);
  const [importErr, setImportErr] = useState<string | null>(null);
  const [desc, setDesc] = useState("");
  const [engine, setEngine] = useState<"stable" | "successor">("stable");
  const [submitting, setSubmitting] = useState(false);
  const [jobErr, setJobErr] = useState<string | null>(null);
  const submitted = useRef(false); // prevents accidental duplicate submissions

  useEffect(() => {
    let live = true;
    Promise.all([api.health(), api.capabilities()]).then(([h, c]) => { if (live) { setHealth(h); setCap(c); setApiErr(null); } }).catch((e) => live && setApiErr(msg(e)));
    return () => { live = false; };
  }, []);

  async function importRepo(e: React.FormEvent) {
    e.preventDefault();
    if (importing) return;
    setImporting(true); setImportErr(null); setRepo(null); submitted.current = false;
    try {
      const r = await api.createRepo(url.trim(), ref.trim() || undefined);
      setRepo(r);
      for (let i = 0; i < 120; i++) {
        const cur = await api.repo(r.repo_id);
        setRepo(cur);
        if (cur.status !== "ACQUIRING") break;
        await new Promise((res) => setTimeout(res, 1000));
      }
    } catch (err) { setImportErr(msg(err)); } finally { setImporting(false); }
  }

  const supported = repo?.status === "READY" && repo.environment_status === SUPPORTED;
  const workerOk = health?.worker.available !== false && health?.docker.available !== false;

  async function submitJob(e: React.FormEvent) {
    e.preventDefault();
    if (!repo || !supported || submitting || submitted.current) return;
    submitted.current = true; setSubmitting(true); setJobErr(null);
    try {
      const j = await api.createJob(repo.repo_id, desc.trim(), engine);
      go(`#/jobs/${j.job_id}`);
    } catch (err) { setJobErr(msg(err)); submitted.current = false; } finally { setSubmitting(false); }
  }

  return (
    <div className="space-y-5">
      <header><h1 className="text-[28px] font-bold leading-tight">Repair Workspace</h1>
        <p className="text-slate-400 mt-1">Import a public GitHub Python repository, describe a defect, and PatchProof will attempt a repair and independently check it. Everything runs locally.</p></header>
      {apiErr && <Banner tone="danger" live>{apiErr}</Banner>}
      {health && !workerOk && <Banner tone="warning" live>{health.docker.available === false ? "Docker is not available: repair jobs cannot run." : "The worker is not available."}</Banner>}
      {health && health.worker.active_job && <Banner tone="warning">A job is already running ({health.worker.queued} queued). New jobs wait in the queue.</Banner>}
      <Card title="Stage 1 · Import repository">
        <form onSubmit={importRepo} className="grid gap-3 md:grid-cols-[1fr_220px_auto] items-end">
          <label className="block text-sm"><span className="text-slate-300">Public GitHub repository URL</span>
            <input required value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://github.com/owner/repo" inputMode="url" autoComplete="off" maxLength={200}
              className="neu-inset w-full mt-1 px-3 py-2 bg-transparent text-slate-100 outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]" /></label>
          <label className="block text-sm"><span className="text-slate-300">Branch, tag or commit (optional)</span>
            <input value={ref} onChange={(e) => setRef(e.target.value)} placeholder="main" autoComplete="off" maxLength={200}
              className="neu-inset w-full mt-1 px-3 py-2 bg-transparent text-slate-100 outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]" /></label>
          <button type="submit" disabled={importing || !url.trim()} className="neu-button px-4 py-2 flex items-center gap-2 disabled:opacity-50"><GitBranch size={16} aria-hidden />{importing ? "Importing…" : "Import"}</button>
        </form>
        <p className="text-xs text-slate-400 mt-2">{cap ? `Public GitHub repositories only. ZIP upload and private repositories are not supported. Python ${cap.environment.python} with pytest; repositories that declare third-party dependencies are not supported.` : ""}</p>
        {importErr && <div className="mt-3"><Banner tone="danger" live>{importErr}</Banner></div>}
        {importing && !repo && <Loading what="repository" />}
        {repo && (
          <div className="mt-4" aria-live="polite">
            {repo.status === "ACQUIRING" && <Loading what="repository snapshot (acquiring)" />}
            {repo.status === "FAILED" && <Banner tone="danger" live>Repository import failed: <Mono>{repo.error ?? "ERROR"}</Mono></Banner>}
            {repo.status === "READY" && (
              <Inset><dl>
                <Kv k="Canonical URL"><Mono>{repo.canonical_url}</Mono></Kv>
                <Kv k="Resolved commit"><CopyHash value={repo.resolved_commit} /></Kv>
                <Kv k="Snapshot digest (SHA-256)"><CopyHash value={repo.snapshot_sha256} /></Kv>
                <Kv k="Files">{repo.file_count ?? <NA />}</Kv>
                <Kv k="Environment"><Pill label={supported ? "SUPPORTED" : (repo.environment_status ?? "UNKNOWN").replace(/_/g, " ")} tone={supported ? "success" : "warning"} /></Kv>
                {!supported && <Kv k="Reasons">{(repo.unsupported_reasons ?? []).length ? repo.unsupported_reasons!.join(", ") : <NA />}</Kv>}
              </dl></Inset>)}
          </div>)}
      </Card>
      <Card title="Stage 2 · Describe the defect">
        <form onSubmit={submitJob} className="space-y-3">
          <label className="block text-sm"><span className="text-slate-300">Defect description</span>
            <textarea required minLength={3} maxLength={8000} rows={6} value={desc} onChange={(e) => setDesc(e.target.value)} disabled={!supported}
              placeholder={"What happens:\nWhat you expected:\nHow to reproduce it:"}
              className="neu-inset w-full mt-1 px-3 py-2 bg-transparent text-slate-100 outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] disabled:opacity-50" /></label>
          <p className="text-xs text-slate-400">Describe the unexpected behavior, the expected behavior and any reproduction information. Do not paste secrets. You cannot choose models, commands, tests or file paths: the server fixes them.</p>
          <fieldset className="neu-inset p-3 space-y-2"><legend className="text-xs uppercase tracking-wider text-slate-400 px-1">Repair engine</legend>
            <label className="flex gap-2 items-start text-sm"><input type="radio" name="engine" value="stable" checked={engine === "stable"} onChange={() => setEngine("stable")} className="mt-1" />
              <span><b>Stable</b> <span className="badge text-slate-300">default</span><br /><span className="text-xs text-slate-400">Original evidence-guided repair.</span></span></label>
            <label className="flex gap-2 items-start text-sm"><input type="radio" name="engine" value="successor" checked={engine === "successor"} onChange={() => setEngine("successor")} className="mt-1" />
              <span><b>ECV Successor</b> <span className="badge text-[var(--warning)]">experimental</span><br /><span className="text-xs text-slate-400">Typed behavioral grounding and bounded verification-guided revision; maximum three candidates. Development-only: no live validation has been performed yet.</span></span></label>
          </fieldset>
          {!supported && <p className="text-xs text-slate-400">Import a repository with a supported environment first.</p>}
          {jobErr && <Banner tone="danger" live>{jobErr}</Banner>}
          <button type="submit" disabled={!supported || submitting || desc.trim().length < 3 || !workerOk} className="neu-button px-4 py-2 flex items-center gap-2 disabled:opacity-50"><Send size={16} aria-hidden />{submitting ? "Submitting…" : "Start repair job"}</button>
          <p className="text-xs text-slate-400">Starting a job uses paid SIE inference with fixed token and credit caps. A failed submission is never retried automatically.</p>
        </form>
      </Card>
    </div>
  );
}
