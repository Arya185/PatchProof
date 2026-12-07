import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, eventsUrl, fetchApprovedPatch, sha256Hex } from "./api";
import { Banner, Card, CopyHash, DiffView, Inset, Kv, Loading, Mono, NA, Pill } from "./ui";
import { EXPOSED_EVENTS, UNEXPOSED_EVENTS, ecvInfo, fmtDuration, fmtNum, isActive, isTerminal, lastSeq, mergeEvents, outcomeInfo, stateTone } from "./logic";
import LineageView from "./Lineage";
import type { ApiEvent, EngineInfo, ApprovalStatus, Audit, Candidate, Evidence, JobMeta, JobSummary, Usage, Verification } from "./types";

const BASE_TABS = ["Overview", "Evidence", "Candidate", "Verification", "Audit", "Usage"] as const;
const TABS = [...BASE_TABS, "Lineage"] as const;
type Tab = (typeof TABS)[number];
const msg = (e: unknown) => (e instanceof ApiError ? e.message : "Unexpected error");

/** SSE with sequence tracking, de-duplication, resume (?after=), bounded reconnect and cleanup on unmount. No credentials in the URL. */
function useEvents(jobId: string, active: boolean) {
  const [events, setEvents] = useState<ApiEvent[]>([]);
  const [conn, setConn] = useState<"connecting" | "open" | "closed" | "reconnecting">("connecting");
  const seq = useRef(0);
  useEffect(() => {
    let es: EventSource | null = null, stopped = false, tries = 0, timer: ReturnType<typeof setTimeout> | undefined;
    const open = () => {
      if (stopped) return;
      es = new EventSource(eventsUrl(jobId, seq.current));
      es.onopen = () => { tries = 0; setConn("open"); };
      const onEv = (m: MessageEvent) => { try { const e = JSON.parse(m.data) as ApiEvent; setEvents((cur) => { const nx = mergeEvents(cur, [e]); seq.current = lastSeq(nx); return nx; }); } catch { /* ignore malformed */ } };
      for (const t of [...EXPOSED_EVENTS, "action_rejected", "stage_failed", "cancelling", "job_cancelled", "job_failed", "job_completed", "custom"]) es.addEventListener(t, onEv as EventListener);
      es.addEventListener("end", () => { es?.close(); setConn("closed"); if (!stopped && active) timer = setTimeout(open, 2000); });
      es.onerror = () => { es?.close(); if (stopped || tries >= 5) { setConn("closed"); return; } tries++; setConn("reconnecting"); timer = setTimeout(open, Math.min(1000 * 2 ** tries, 8000)); };
    };
    open();
    return () => { stopped = true; es?.close(); if (timer) clearTimeout(timer); };
  }, [jobId, active]);
  return { events, conn };
}

function Review({ job }: { job: JobSummary }) {
  const [st, setSt] = useState<ApprovalStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [review, setReview] = useState(false);
  const [risk, setRisk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dl, setDl] = useState<string | null>(null);
  const id = job.job_id;
  const reload = useCallback(() => api.approval(id).then((s) => { setSt(s); setErr(null); }).catch((e) => setErr(msg(e))), [id]);
  useEffect(() => { void reload(); }, [reload, job.execution_state]);
  const el = st?.eligibility, ap = st?.approval;
  const uncertified = st?.risk_acknowledgement_required === true;
  const canSubmit = !!el?.eligible && ap?.status !== "ACTIVE" && review && (!uncertified || risk) && !busy;

  async function act(fn: () => Promise<unknown>) {
    if (busy) return;
    setBusy(true); setErr(null); setDl(null);
    try { await fn(); } catch (e) { setErr(msg(e)); } finally { setBusy(false); await reload(); }
  }
  const approve = () => act(() => api.approve(id, { candidate_sha256: el!.facts.candidate_sha256!, snapshot_sha256: el!.facts.snapshot_sha256!, review_acknowledged: review, risk_acknowledged: risk }));
  const revoke = () => act(async () => { await api.revoke(id); setReview(false); setRisk(false); });
  const download = () => act(async () => {
    const r = await fetchApprovedPatch(id);
    const h = await sha256Hex(r.bytes);
    if (h !== el?.facts.candidate_sha256) throw new ApiError("conflict", 409, "HASH_MISMATCH", "downloaded bytes do not match the approved candidate hash; file not saved");
    const url = URL.createObjectURL(new Blob([r.bytes], { type: "text/x-diff" }));
    const a = document.createElement("a"); a.href = url; a.download = r.filename; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    setDl(`Patch received from the backend; SHA-256 ${h.slice(0, 16)}… matches the approved candidate. The browser decides where it is saved.`);
  });

  if (!st && !err) return <Card title="Candidate review"><Loading what="approval status" /></Card>;
  const eligibilityLabel = el ? (el.eligible ? (uncertified ? "ELIGIBLE (UNCERTIFIED, ACKNOWLEDGEMENT REQUIRED)" : "ELIGIBLE") : "NOT ELIGIBLE") : "Not available";
  return (
    <Card title="Candidate review and approval">
      {err && <Banner tone="danger" live>{err}</Banner>}
      {el && <dl>
        <Kv k="ECV decision">{el.facts.ecv_decision ? <Pill label={ecvInfo(el.facts.ecv_decision).label} tone={ecvInfo(el.facts.ecv_decision).tone} /> : <NA text="Not run" />}</Kv>
        <Kv k="Public tests">{el.facts.public_tests_passed === null ? <NA /> : <Pill label={el.facts.public_tests_passed ? "PASSED" : "NOT PASSED"} tone={el.facts.public_tests_passed ? "success" : "danger"} />}</Kv>
        <Kv k="Audit chain">{el.facts.audit_chain_valid === null ? <NA /> : el.facts.audit_chain_valid ? "Valid" : "Invalid or missing"}</Kv>
        <Kv k="Candidate SHA-256"><CopyHash value={el.facts.candidate_sha256} /></Kv>
        <Kv k="Snapshot digest"><CopyHash value={el.facts.snapshot_sha256} /></Kv>
        <Kv k="Approval eligibility"><Pill label={eligibilityLabel} tone={el.eligible ? (uncertified ? "warning" : "success") : "neutral"} /></Kv>
        <Kv k="Approval status">{ap?.status ?? "NONE"}{ap?.expires_at && ap.status === "ACTIVE" ? ` · expires ${new Date(ap.expires_at).toLocaleTimeString()}` : ""}</Kv></dl>}
      {el && !el.eligible && <div className="mt-2"><Banner tone="warning"><b>Export is blocked.</b> Reasons: {el.reasons.map((r) => r.replace(/_/g, " ").toLowerCase()).join("; ") || "unknown"}. There is no override.</Banner></div>}
      {el?.eligible && ap?.status !== "ACTIVE" && (
        <fieldset className="mt-3 space-y-2" disabled={busy}><legend className="text-xs text-slate-400">Human review (required)</legend>
          {uncertified && <Banner tone="warning" live>This candidate is <b>uncertified</b>: ECV did not verify it. Public tests passing does not establish correctness.</Banner>}
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={review} onChange={(e) => setReview(e.target.checked)} className="mt-1" />I reviewed the diff and the candidate hash above, and I approve exporting exactly this patch.</label>
          {uncertified && <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={risk} onChange={(e) => setRisk(e.target.checked)} className="mt-1" />I understand this candidate is uncertified (ECV ABSTAIN) and accept the risk.</label>}
          <button onClick={approve} disabled={!canSubmit} className="neu-button px-3 py-2 text-sm disabled:opacity-50">{busy ? "Working…" : "Approve export of this patch"}</button></fieldset>)}
      <div className="flex flex-wrap gap-2 mt-3">
        <button onClick={download} disabled={!st?.export_available || busy} className="neu-button px-3 py-2 text-sm disabled:opacity-50">Download approved patch</button>
        {ap?.status === "ACTIVE" && <button onClick={revoke} disabled={busy} className="neu-button px-3 py-2 text-sm">Revoke approval</button>}</div>
      {ap?.status === "REVOKED" && <p className="text-xs text-slate-400 mt-2" role="status">Approval was revoked; export is blocked.</p>}
      {ap?.status === "EXPIRED" && <p className="text-xs text-slate-400 mt-2" role="status">Approval expired; review and approve again to export.</p>}
      {dl && <p className="text-xs text-[var(--success)] mt-2" role="status">{dl}</p>}
      <p className="text-xs text-slate-400 mt-2">{job.approval.reason}. Approval only authorises this application to export the exact frozen patch bytes. It never applies the patch, commits, pushes or changes the ECV decision, and it does not restrict local file access.</p>
    </Card>
  );
}

function Panel<T>({ load, what, children }: { load: () => Promise<T>; what: string; children: (d: T) => ReactNode }) {
  const [d, setD] = useState<T | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { let live = true; load().then((x) => live && setD(x)).catch((e) => live && setErr(msg(e))); return () => { live = false; }; }, [load]);
  if (err) return <Banner tone="danger" live>{err}</Banner>;
  if (!d) return <Loading what={what} />;
  return <>{children(d)}</>;
}

export default function JobDetail({ id }: { id: string }) {
  const [job, setJob] = useState<JobSummary | null>(null);
  const [meta, setMeta] = useState<JobMeta | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("Overview");
  const [engineInfo, setEngineInfo] = useState<EngineInfo | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [cancelBusy, setCancelBusy] = useState(false);
  const [cancelMsg, setCancelMsg] = useState<string | null>(null);
  const active = !!job && !isTerminal(job.execution_state);
  const { events, conn } = useEvents(id, active);

  const refresh = useCallback(() => api.job(id).then(setJob).catch((e) => setErr(msg(e))), [id]);
  useEffect(() => { refresh(); api.meta(id).then(setMeta).catch(() => setMeta(null)); api.engine(id).then(setEngineInfo).catch(() => setEngineInfo(null)); }, [id, refresh]);
  useEffect(() => { if (!active) return; const t = setInterval(refresh, 2000); return () => clearInterval(t); }, [active, refresh]);

  async function cancel() {
    if (cancelBusy) return;
    setCancelBusy(true); setCancelMsg(null);
    try { const r = await api.cancel(id); setCancelMsg(r.state === "CANCELLED" ? "Backend confirmed: CANCELLED." : `Backend state: ${r.state} (not yet confirmed cancelled).`); await refresh(); }
    catch (e) { setCancelMsg(msg(e)); } finally { setCancelBusy(false); setConfirming(false); }
  }

  if (err && !job) return <div className="space-y-3"><a href="#/jobs" className="text-accent underline">← Job History</a><Banner tone="danger" live>{err}</Banner></div>;
  if (!job) return <Loading what="job" />;
  const o = outcomeInfo(job.repair_outcome), e = ecvInfo(job.ecv_decision);
  const seen = new Set(events.map((x) => x.type));
  const canCancel = !job.recorded && !isTerminal(job.execution_state) && job.execution_state !== "CANCELLING";

  return (
    <div className="space-y-4">
      <a href="#/jobs" className="text-accent underline text-sm">← Job History</a>
      <header className="flex flex-wrap items-center gap-3"><h1 className="text-[24px] font-bold leading-tight"><Mono>{job.job_id}</Mono></h1>
        <span className="badge text-slate-300">{job.recorded ? "RECORDED LIVE RUN (saved)" : "NEW JOB"}</span></header>
      {job.recorded && <Banner tone="warning">This is a saved record of an earlier live run on a controlled fixture. It is not being re-executed and is not part of the historical benchmark statistics.</Banner>}
      <div className="grid gap-3 md:grid-cols-3">
        <Card title="Execution state"><Pill label={job.execution_state} tone={stateTone(job.execution_state)} /><p className="text-xs text-slate-400 mt-2">Where the job is in its lifecycle. COMPLETED does not mean a successful repair.</p></Card>
        <Card title="Repair outcome">{job.repair_outcome ? <Pill label={o.label} tone={o.tone} /> : <NA />}<p className="text-xs text-slate-400 mt-2">{o.text}</p></Card>
        <Card title="ECV verification decision">{job.ecv_decision ? <Pill label={e.label} tone={e.tone} /> : <NA text={job.execution_state === "COMPLETED" ? "Not run" : "Not available yet"} />}<p className="text-xs text-slate-400 mt-2">{e.text}{job.ecv_reasons ? ` Reason: ${job.ecv_reasons.join(", ")}.` : ""}</p></Card>
      </div>
      {canCancel && (
        <Card title="Cancel job">
          {!confirming ? <button onClick={() => setConfirming(true)} className="neu-button px-3 py-2 text-sm">Cancel job…</button> : (
            <div className="space-y-2"><Banner tone="warning">Cancelling stops this job's worker and sandbox containers. A provider request that was already sent cannot be recalled and may still be billed.</Banner>
              <div className="flex gap-2"><button disabled={cancelBusy} onClick={cancel} className="neu-button px-3 py-2 text-sm text-[var(--danger)] disabled:opacity-50">{cancelBusy ? "Cancelling…" : "Confirm cancel"}</button>
                <button disabled={cancelBusy} onClick={() => setConfirming(false)} className="neu-button px-3 py-2 text-sm">Keep running</button></div></div>)}
        </Card>)}
      {job.execution_state === "CANCELLING" && <Banner tone="warning" live>CANCELLING: waiting for the backend to confirm the worker has stopped. This is not yet CANCELLED.</Banner>}
      {cancelMsg && <Banner tone="warning" live>{cancelMsg}</Banner>}
      <div role="tablist" aria-label="Job details" className="flex flex-wrap gap-2">{TABS.filter((t) => t !== "Lineage" || engineInfo?.selector === "successor").map((t) => <button key={t} role="tab" aria-selected={tab === t} aria-pressed={tab === t} onClick={() => setTab(t)} className="neu-button px-3 py-2 text-sm">{t}</button>)}</div>

      {tab === "Overview" && (<div className="grid gap-3 lg:grid-cols-2">
        <Card title="Repository and defect"><dl>
          <Kv k="Repository">{meta?.repository ? <Mono>{meta.repository}</Mono> : <NA />}</Kv><Kv k="Resolved commit"><CopyHash value={meta?.resolved_commit} /></Kv>
          <Kv k="Snapshot digest"><CopyHash value={job.snapshot_sha256} /></Kv><Kv k="Created">{job.created_at ? new Date(job.created_at).toLocaleString() : <NA />}</Kv>
          <Kv k="Duration">{fmtDuration(meta?.duration_s)}</Kv><Kv k="Source">{job.source}</Kv>
          <Kv k="Engine">{engineInfo ? <span>{engineInfo.selector} · <Mono>{engineInfo.protocol}</Mono>{engineInfo.selector === "successor" ? " · experimental, no live validation" : ""}</span> : <span>stable (no engine record: original interpretation)</span>}</Kv>
          <Kv k="Implementation digest"><CopyHash value={engineInfo?.implementation_digest} /></Kv>
          <Kv k="Defect description"><span className="whitespace-pre-wrap">{meta?.description ?? <NA />}</span></Kv></dl>
          {job.independent_correctness && <Inset className="mt-3 text-sm"><b>Independent correctness: {job.independent_correctness.passed ? "passed" : "failed"}.</b> <span className="text-slate-400">{job.independent_correctness.scope}.</span></Inset>}
          {job.failure && <div className="mt-2"><Banner tone="danger">Failure: <Mono>{job.failure}</Mono></Banner></div>}</Card>
        <Card title={job.recorded ? "Recorded timeline (replayed from the saved report)" : "Live timeline"}>
          <p className="text-xs text-slate-400 mb-2" role="status">Connection: {conn}. {job.recorded ? "Replayed stages, not live progress." : "Only confirmed events are shown; no percentage is estimated."}</p>
          <ol className="space-y-1 text-sm max-h-72 overflow-y-auto">{events.length === 0 ? <li className="text-slate-400">No events recorded yet.</li> : events.map((x) => (
            <li key={x.seq} className="flex gap-2"><span className="text-slate-500 font-mono text-xs w-6 text-right">{x.seq}</span><Mono>{x.type}</Mono>{x.at && <span className="text-slate-500 text-xs">{new Date(x.at).toLocaleTimeString()}</span>}</li>))}</ol>
          <details className="mt-3 text-xs text-slate-400"><summary className="cursor-pointer">Stage coverage</summary>
            <ul className="mt-1 space-y-0.5">{EXPOSED_EVENTS.map((t) => <li key={t}><Mono>{t}</Mono>: {seen.has(t) ? "seen" : isActive(job.execution_state) || job.execution_state === "QUEUED" ? "not yet" : "not recorded"}</li>)}
              {UNEXPOSED_EVENTS.map((t) => <li key={t}><Mono>{t}</Mono>: unavailable (the runtime does not expose it)</li>)}</ul></details></Card>
        <UsageCard id={id} />
        <Review job={job} /></div>)}

      {tab === "Evidence" && <Panel<Evidence> load={() => api.evidence(id)} what="evidence">{(ev) => (
        <div className="space-y-3">
          <Banner tone="warning">Retrieval measurements are not available for product jobs ({ev.retrieval.measurements}). Historical research measurements are on the Research Lab page and are not shown here.</Banner>
          <Card title={`Agent evidence items (${ev.retrieval.agent_evidence_items ?? "not available"})`}>{ev.agent_evidence ? <div className="overflow-x-auto"><table className="w-full text-sm min-w-[560px]"><thead className="text-left text-slate-400 text-xs"><tr><th className="py-1 pr-2">Evidence ID</th><th className="pr-2">Path</th><th className="pr-2">Lines</th><th>Provenance group</th></tr></thead>
            <tbody>{ev.agent_evidence.map((i) => <tr key={i.evidence_id} className="border-t border-[#262626]"><td className="py-1 pr-2"><Mono>{i.evidence_id}</Mono></td><td className="pr-2"><Mono>{i.path ?? "n/a"}</Mono></td><td className="pr-2">{i.lines.join("–")}</td><td><Mono>{i.provenance_group ?? "n/a"}</Mono></td></tr>)}</tbody></table></div> : <NA />}</Card>
          <Card title="Extracted constraints and required preconditions">{ev.constraints ? <ul className="space-y-2 text-sm">{ev.constraints.map((c) => <li key={c.constraint_id}><Mono>{c.constraint_id}</Mono>{c.behavioral_statement && <div>{c.behavioral_statement}</div>}<div className="text-slate-400 text-xs">Required preconditions: {(c.required_preconditions ?? []).join("; ") || "none listed"}</div></li>)}</ul> : <NA />}</Card>
          <Card title="Precondition coverage and ECV preparation">{ev.precondition_coverage ? <ul className="text-sm space-y-1">{ev.precondition_coverage.map((c) => <li key={c.test_id}><Mono>{c.test_id}</Mono>: coverage <b>{c.coverage}</b>, semantic <b>{c.semantic}</b>{c.semantic_reasons.length ? ` (${c.semantic_reasons.join(", ")})` : ""}</li>)}</ul> : <NA text="Not available for this job" />}
            <p className="text-xs text-slate-400 mt-2">Preparation: {ev.ecv_preparation ? `${ev.ecv_preparation.status}${ev.ecv_preparation.reason ? ` (${ev.ecv_preparation.reason})` : ""}` : "Not available"}</p></Card></div>)}</Panel>}

      {tab === "Candidate" && <Panel<Candidate> load={() => api.candidate(id)} what="candidate">{(c) => (
        <div className="space-y-3">{!c.exists ? <Banner tone="warning">No candidate exists for this job.</Banner> : <>
          <Card title="Candidate"><dl><Kv k="SHA-256"><CopyHash value={c.candidate_sha256} /></Kv><Kv k="Digest verified by the API">{c.digest_verified ? "Yes" : "No"}</Kv><Kv k="Modified files">{c.paths.length ? c.paths.map((p) => <Mono key={p}>{p} </Mono>) : <NA />}</Kv>
            <Kv k="Reproducer">{c.reproducer ?? <NA />}</Kv>
            <Kv k="Public tests">{c.public_tests ? <Pill label={c.public_tests.publicly_verified ? "PUBLIC TESTS PASSED" : "NOT VERIFIED"} tone={c.public_tests.publicly_verified ? "success" : "warning"} /> : <NA />} <span className="text-xs text-slate-400">Passing public tests is not certification.</span></Kv></dl></Card>
          {c.diff !== null && <Card title="Unified diff (escaped text)">{c.diff_truncated && <Banner tone="warning">The diff was truncated by the API size limit.</Banner>}<DiffView diff={c.diff} /></Card>}</>}
          <Review job={job} /></div>)}</Panel>}

      {tab === "Verification" && <Panel<Verification> load={() => api.verification(id)} what="verification">{(v) => (
        <div className="space-y-3">
          <Card title="ECV preparation and decision"><dl>
            <Kv k="Preparation">{v.ecv_preparation ? `${v.ecv_preparation.status}${v.ecv_preparation.reason ? ` (${v.ecv_preparation.reason})` : ""}` : <NA />}</Kv>
            <Kv k="Frozen suite digest"><CopyHash value={v.frozen_suite?.digest} /></Kv>
            <Kv k="Decision">{v.decision ? <Pill label={ecvInfo(v.decision).label} tone={ecvInfo(v.decision).tone} /> : <NA text="Not run" />}</Kv>
            <Kv k="Reason codes">{v.reason_codes?.length ? v.reason_codes.map((r) => <Mono key={r}>{r} </Mono>) : <NA />}</Kv>
            <Kv k="Bug-reproducing test in suite">{v.has_bug_reproducing_test === null ? <NA /> : v.has_bug_reproducing_test ? "Yes" : <b className="text-[var(--warning)]">No: the suite could not test the reported defect</b>}</Kv></dl></Card>
          <Card title="Frozen suite tests">{v.frozen_suite ? <ul className="text-sm space-y-1">{v.frozen_suite.tests.map((t) => <li key={t.test_id}><Mono>{t.test_id}</Mono> · {t.kind.replace(/_/g, " ")} · {t.strength ?? "n/a"}</li>)}</ul> : <NA text="No suite was frozen" />}</Card>
          <Card title="Required constraints">{v.required_constraints ? <ul className="text-sm space-y-1">{v.required_constraints.map((c) => <li key={c.constraint_id}><Mono>{c.constraint_id}</Mono>: {c.required_preconditions.join("; ") || "no preconditions"}</li>)}</ul> : <NA />}</Card>
          <Card title="Public tests and mutation analysis"><dl>
            <Kv k="Public tests">{v.public_tests ? String(v.public_tests.public_test_status ?? "n/a") : <NA />}</Kv>
            <Kv k="Mutation analysis">{v.mutation ? `${v.mutation.killed ?? "n/a"} of ${v.mutation.eligible ?? "n/a"} eligible mutants killed; surviving ${fmtNum(v.mutation.survived)}; killed by public tests ${fmtNum(v.mutation.killed_by_public)}; additional ECV kills ${fmtNum(v.mutation.additional_ecv_kills)}` : <NA text={v.mutation_status === "NOT_RUN" ? "Not run" : "Not available"} />}</Kv></dl></Card>
          <Card title="Independent correctness">{v.independent_correctness ? <p className="text-sm"><b>{v.independent_correctness.passed ? "Passed" : "Failed"}</b>: {v.independent_correctness.scope}.</p> : <NA text="Not available" />}
            <p className="text-xs text-slate-400 mt-2">Independent correctness checks exist only for the controlled fixture. Arbitrary user repositories do not have an independent oracle.</p></Card></div>)}</Panel>}

      {tab === "Audit" && <Panel<Audit> load={() => api.audit(id)} what="audit log">{(a) => (
        <div className="space-y-3">{(["product", "api"] as const).map((k) => { const s = a[k]; return (
          <Card key={k} title={`${k === "product" ? "Runtime" : "API"} audit log`}>{!s ? <NA text="No audit log for this job" /> : <>
            <p className="text-sm mb-2">Chain integrity: <Pill label={s.chain_valid ? "VALID" : "BROKEN"} tone={s.chain_valid ? "success" : "danger"} /> <span className="text-xs text-slate-400">{s.chain_note}; {s.events_total} events (tamper-evident, not tamper-proof)</span></p>
            <div className="overflow-x-auto max-h-80 overflow-y-auto"><table className="w-full text-xs min-w-[640px]"><thead className="text-left text-slate-400"><tr><th className="pr-2">Component</th><th className="pr-2">Action</th><th className="pr-2">Decision</th><th className="pr-2">Outcome</th><th>Reason code</th></tr></thead>
              <tbody>{s.events.map((x, i) => <tr key={i} className="border-t border-[#262626]"><td className="pr-2">{x.component}</td><td className="pr-2">{x.action}</td><td className="pr-2">{x.decision}</td><td className="pr-2">{x.outcome}</td><td><Mono>{x.reason_code}</Mono></td></tr>)}</tbody></table></div></>}</Card>); })}</div>)}</Panel>}

      {tab === "Usage" && <UsageCard id={id} />}
      {tab === "Lineage" && engineInfo?.selector === "successor" && <LineageView id={id} />}
    </div>
  );
}

function UsageCard({ id }: { id: string }) {
  return (
    <Panel<Usage> load={() => api.usage(id)} what="usage">{(u) => (
    <Card title="Usage"><dl><Kv k="API requests">{fmtNum(u.requests)}</Kv><Kv k="Input tokens">{fmtNum(u.input_tokens)}</Kv><Kv k="Output tokens">{fmtNum(u.output_tokens)}</Kv><Kv k="Credits (provider-reported)">{fmtNum(u.credits)}</Kv><Kv k="Duration">{fmtDuration(u.duration_s)}</Kv></dl>
      <p className="text-xs text-slate-400 mt-2">{u.credit_note}. No dollar amount is shown because the credit-to-dollar rate is unverified.</p></Card>)}</Panel>
  );
}
