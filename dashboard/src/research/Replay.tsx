import { Banner, Card, CopyHash, DiffView, Kv, Mono } from "../product/ui";
import { Cls } from "./FinalistParts";
import type { Obj } from "./finalistLogic";

/** Read-only recorded replay of job_5bfd5d5ac54fdca5 built from the curated finalist evidence. Nothing here runs, approves or exports anything. */
export default function Replay({ r, compact = false }: { r: Obj; compact?: boolean }) {
  const v = r.verification, mu = r.mutation, ap = r.approval;
  return (
    <div className="space-y-4">
      <Banner tone="warning">{r.label}</Banner>
      <div className="flex flex-wrap gap-2"><Cls k="RECORDED REPLAY" /><span className="badge text-slate-300">job {r.job_id}</span><span className="badge text-slate-300">tiny controlled fixture: not a benchmark</span></div>
      <div className="grid md:grid-cols-2 gap-4">
        <Card title="1. Repository import record"><dl><Kv k="Repository">{r.repository}</Kv><Kv k="Resolved commit"><Mono>{r.resolved_commit}</Mono></Kv><Kv k="Snapshot SHA-256"><Mono>{r.snapshot_sha256}</Mono></Kv><Kv k="Files / bytes">{r.import.files} files · {r.import.source_bytes} bytes</Kv>
          <Kv k="Defect description">{r.defect_description}</Kv></dl></Card>
        <Card title="2. Evidence retrieval (SIE embeddings + reranking)"><p className="text-xs text-slate-400 mb-2">{r.retrieval.models.embedding} · {r.retrieval.models.rerank}; recorded evidence, {r.retrieval.items.length} items selected</p>
          <ul className="space-y-1 text-xs">{r.retrieval.items.map((i: Obj) => <li key={i.evidence_id} className="flex flex-wrap gap-x-2"><Mono>{i.path}:{i.lines[0]}-{i.lines[1]}</Mono><span className="text-slate-400">rerank {i.rerank_score ?? "n/a"}</span></li>)}</ul></Card>
      </div>
      <Card title="3. Constraints extracted from the evidence"><ul className="text-sm space-y-1">{r.constraints.map((c: Obj) => <li key={c.constraint_id}><Mono>{c.constraint_id}</Mono> <span className="text-slate-300">requires: {c.required_preconditions.join("; ")}</span></li>)}</ul></Card>
      <Card title="4. Candidate diff (frozen before verification)"><DiffView diff={r.candidate_diff} /><div className="mt-2 text-xs text-slate-400">Candidate SHA-256 <Mono>{r.candidate_sha256}</Mono></div></Card>
      <div className="grid md:grid-cols-2 gap-4">
        <Card title="5. Public tests"><dl><Kv k="Result">{r.public_tests.publicly_verified ? "passed (verified)" : "not verified"}</Kv><Kv k="Termination">{r.public_tests.termination}</Kv><Kv k="Independent fixture check">{r.independent_fixture_check ? "passed (run after the job; never shown to the agent)" : "failed"}</Kv></dl></Card>
        <Card title="6. Verification outcome"><dl><Kv k="Decision"><span className="text-[var(--warning)] font-semibold">{v.decision}</span> · {v.reasons.join(", ")}</Kv><Kv k="Frozen suite">{v.frozen_regression_tests} regression tests · {v.frozen_bug_reproducing_tests} bug-reproducing</Kv><Kv k="Suite digest"><Mono>{v.frozen_suite_sha256}</Mono></Kv></dl>
          <p className="text-xs text-slate-400 mt-2">ABSTAIN is a first-class outcome: the verifier could not certify the candidate, so a human decides.</p></Card>
      </div>
      <div className="grid md:grid-cols-2 gap-4">
        <Card title="7. Mutation evidence"><dl><Kv k="Eligible mutants">{mu.eligible} (attempted {mu.attempted})</Kv><Kv k="Killed">{mu.killed} of {mu.eligible} · by public tests {mu.killed_by_public} · by verifier {mu.killed_by_ecv}</Kv><Kv k="Additional verifier-only kills">{mu.additional_ecv_kills}</Kv><Kv k="Operator set">{mu.operator_set}</Kv></dl></Card>
        <Card title="8. Safety and audit trail"><ul className="text-xs text-slate-300 space-y-1">{r.safety.events.map((e: Obj, i: number) => <li key={i}>{e.event}: network {String(e.network)}, read-only root {String(e.read_only_root)}, Docker socket mounted {String(e.docker_socket)}</li>)}
          <li>Audit hash chain verified: <b>{String(r.safety.audit_chain_verified)}</b> (tamper-evident only)</li><li>States: {r.state_transitions.join(" → ")}</li></ul></Card>
      </div>
      {!compact && <Card title="9. Historical approval and export record"><dl><Kv k="Action">{ap.action} · risk acknowledged: {String(ap.risk_acknowledged)} · approver {ap.approver}</Kv><Kv k="Approved at / expired">{ap.approved_at} / {ap.expires_at}</Kv><Kv k="Status"><b className="text-[var(--warning)]">{ap.status}</b></Kv>
        <Kv k="Approved candidate"><Mono>{ap.candidate_sha256}</Mono></Kv></dl><p className="text-xs text-slate-400 mt-2">Shown as history only. No new approval or export was performed for this presentation.</p></Card>}
      <p className="text-xs text-slate-400">Usage for this job (provider-reported): {r.usage.requests} requests · {r.usage.input_tokens.toLocaleString()} input / {r.usage.output_tokens.toLocaleString()} output tokens · {r.usage.credits} credits · {r.duration_s} s. CopyHash: <CopyHash value={r.candidate_sha256} /></p>
    </div>
  );
}
