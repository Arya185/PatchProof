import { useEffect, useState } from "react";
import { api, ApiError } from "./api";
import { Banner, Card, Loading, NA, Pill } from "./ui";
import type { Audit, Capabilities, Health } from "./types";

type Row = [string, "Implemented" | "Planned" | "Unknown" | "Not supported", string];

/** Approval rows are derived from the capabilities endpoint; an older API that lacks the fields is shown as Unknown, never assumed active. */
function approvalRows(cap: Capabilities): Row[] {
  const a = cap.approval_export;
  if (cap.api_version === undefined || a.explicit_human_approval_required === undefined) return [["Human approval and export", "Unknown", "This API version does not describe approval capabilities; availability is not assumed."]];
  const on = (v: boolean | undefined) => (v ? "Implemented" : "Planned") as Row[1];
  return [
    ["Human approval", on(a.available && a.explicit_human_approval_required), `Export needs explicit human approval; never eligible: ${(a.never_eligible ?? []).join(", ")}. Whether one job is approvable is decided per job.`],
    ["Explicit risk acknowledgement", on(a.risk_acknowledgement_for_abstain), "An uncertified candidate (ECV ABSTAIN) needs a second explicit acknowledgement. Approval never changes the ECV decision."],
    ["Candidate and snapshot hash binding", on((a.hash_bound ?? []).length > 0), `Approval binds: ${(a.hash_bound ?? []).join(", ")}.`],
    ["Approval expiry and revocation", on(a.revocation && (a.approval_expiry_minutes ?? 0) > 0), `Approvals expire after ${a.approval_expiry_minutes ?? "?"} minutes and can be revoked.`],
    ["Authenticated patch export", on(a.export_requires_session_token_header), "The exact approved bytes are exported only with the local session token header and a re-verified SHA-256. This is a local capability token, not multi-user authentication."],
    ["No automatic application", on(a.patch_application === false && a.automatic_commit_or_push === false), "PatchProof never applies a patch, commits, pushes or opens a pull request."],
  ];
}

export default function Safety() {
  const [cap, setCap] = useState<Capabilities | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [audit, setAudit] = useState<{ id: string; a: Audit } | null | undefined>(undefined);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.capabilities().then(setCap).catch((e) => setErr(e instanceof ApiError ? e.message : "Unexpected error"));
    api.health().then(setHealth).catch(() => setHealth(null));
    api.jobs(0, 10).then(async (l) => { const j = l.jobs.find((x) => !x.recorded) ?? l.jobs[0]; if (!j) return setAudit(null); setAudit({ id: j.job_id, a: await api.audit(j.job_id) }); }).catch(() => setAudit(null));
  }, []);
  const rows: Row[] = cap ? [
    ["Repository source restrictions", "Implemented", `Public github.com HTTPS repositories only; private=${cap.repositories.private}, ZIP=${cap.repositories.zip_upload}. URLs and refs are validated and the remote is rebuilt server-side.`],
    ["Immutable snapshots", "Implemented", "Each job works on a read-only, SHA-256-recorded snapshot excluding Git metadata; symlinks and special files are rejected."],
    ["Docker isolation", "Implemented", `Repository tests run in a sandbox container (Python ${cap.environment.python}, ${cap.environment.test_profile}): read-only root, non-root user, capabilities dropped, memory and process limits.`],
    ["Network restrictions", "Implemented", "The sandbox has no network. Repository acquisition runs separately and never executes repository code."],
    ["Credential boundary", "Implemented", "Provider credentials are read only by the trusted worker process; sandbox containers and the browser never receive them."],
    ["Protected files", "Implemented", "Candidate edits cannot touch tests, build and configuration files, CI settings or the verification suite."],
    ["Single-job execution", "Implemented", `At most ${cap.jobs.max_active} active job and ${cap.jobs.max_queued} queued; process-safe lock.`],
    ["Audit-chain verification", "Implemented", "Per-job hash-chained audit logs are verified by the API. Tamper-evident only: not independently anchored and not tamper-proof; the approval state file is unsigned."],
    ...approvalRows(cap),
    ["Prompt-injection resistance", "Implemented", "Repository text is labelled untrusted and actions are typed and policy-checked. This reduces risk; prompt injection is not solved."],
    ["Multi-user hosted deployment", "Not supported", `Not supported (multi_tenant=${String(cap.multi_tenant)}). This is a single-user local tool bound to 127.0.0.1.`],
  ] : [];
  return (
    <div className="space-y-4">
      <header><h1 className="text-[28px] font-bold leading-tight">Safety Center</h1>
        <p className="text-slate-400 mt-1">Product safety controls for repair jobs run by this local PatchProof instance. Historical research safety results are under Research Lab → Safety Center.</p></header>
      {err && <Banner tone="danger" live>{err}</Banner>}
      {!cap && !err && <Loading what="capabilities" />}
      {health && <Banner tone={health.product_protocol.integrity === "OK" ? "warning" : "danger"}>Product protocol {health.product_protocol.version}: integrity {health.product_protocol.integrity}. Docker {health.docker.available ? "available" : "unavailable"}.</Banner>}
      {cap && <Card title="Controls"><div className="overflow-x-auto"><table className="w-full text-sm min-w-[640px]"><caption className="sr-only">Safety controls</caption>
        <thead className="text-left text-slate-400 text-xs"><tr><th scope="col" className="py-1 pr-2">Control</th><th scope="col" className="pr-2">Status</th><th scope="col">Detail</th></tr></thead>
        <tbody>{rows.map(([n, s, d]) => <tr key={n} className="border-t border-[#262626] align-top"><td className="py-2 pr-2">{n}</td><td className="pr-2"><Pill label={s} tone={s === "Implemented" ? "success" : "neutral"} /></td><td className="text-slate-300">{d}</td></tr>)}</tbody></table></div></Card>}
      <Card title="Latest job audit">{audit === undefined ? <Loading what="audit" /> : audit === null ? <NA text="No job audit available yet" /> :
        <p className="text-sm">Job <span className="font-mono">{audit.id}</span>: runtime audit chain {audit.a.product ? <Pill label={audit.a.product.chain_valid ? "VALID" : "BROKEN"} tone={audit.a.product.chain_valid ? "success" : "danger"} /> : <NA />}{audit.a.product ? ` (${audit.a.product.events_total} events)` : ""}.</p>}</Card>
      <Banner tone="warning">Not a hosted service: do not expose this API to a network. It has no accounts or multi-tenant isolation.</Banner>
    </div>
  );
}
