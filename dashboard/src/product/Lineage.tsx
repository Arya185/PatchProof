import { api } from "./api";
import { Banner, Card, CopyHash, Kv, Mono, NA, Pill } from "./ui";
import { ecvInfo } from "./logic";
import { useEffect, useState } from "react";
import type { Lineage, LineageCandidate } from "./types";

const short = (h: string | null | undefined) => (h ? `${h.slice(0, 10)}…` : null);
const num = (n: number | null | undefined) => (n === null || n === undefined ? <NA text="unavailable" /> : <>{n}</>);

function Row({ c }: { c: LineageCandidate }) {
  const e = ecvInfo(c.ecv_decision);
  const m = c.mutation;
  return (
    <li className="neu-inset p-3 space-y-1" aria-label={`Candidate ${c.attempt}`}>
      <div className="flex flex-wrap gap-2 items-center"><b>Candidate {c.attempt}</b> <Mono title={c.candidate_sha256}>{short(c.candidate_sha256)}</Mono>
        <Pill label={c.public_status === "passed" ? "PUBLIC TESTS PASSED" : "PUBLIC TESTS FAILED"} tone={c.public_status === "passed" ? "success" : "warning"} />
        <Pill label={`ECV ${e.label}`} tone={e.tone} /></div>
      <dl>
        <Kv k="Parent">{c.parent_candidate_sha256 ? <Mono title={c.parent_candidate_sha256}>{short(c.parent_candidate_sha256)}</Mono> : <NA text="none (initial candidate)" />}</Kv>
        <Kv k="Grounded revision trigger">{c.revision_trigger ?? <NA text="none" />}</Kv>
        <Kv k="Reason codes">{c.reason_codes.length ? c.reason_codes.map((r) => <Mono key={r}>{r} </Mono>) : <NA />}</Kv>
        <Kv k="Frozen suite digest"><CopyHash value={c.frozen_suite_digest} /> {c.suite_digest_consistent === false && <b className="text-[var(--danger)]">mismatch</b>}</Kv>
        <Kv k="Mutation">{m && m.status === "RAN" ? <span>{num(m.combined_killed)} of {num(m.eligible)} eligible killed; public tests alone killed {num(m.public_killed)}; ECV-only kills {num(m.additional_ecv_only_kills)}; surviving {num(m.surviving)}</span> : <NA text={m?.status ? `not run (${m.status})` : "not run"} />}</Kv>
        <Kv k="Budget consumed">generation requests so far {num(c.budget?.generation_requests)}, tool calls {num(c.budget?.tool_calls)}</Kv>
      </dl>
      <details className="text-xs text-slate-400"><summary className="cursor-pointer">Full candidate hash</summary><CopyHash value={c.candidate_sha256} /></details>
    </li>
  );
}

export default function LineageView({ id }: { id: string }) {
  const [d, setD] = useState<Lineage | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.lineage(id).then(setD).catch(() => setErr("Lineage could not be loaded.")); }, [id]);
  if (err) return <Banner tone="danger" live>{err}</Banner>;
  if (!d) return <p className="text-slate-400" role="status">Loading lineage…</p>;
  if (!d.available) return <Banner tone="warning">Lineage is not available: {d.reason ?? "unknown"}.</Banner>;
  return (
    <div className="space-y-3">
      <Banner tone="warning">{d.label} Public-test status, ECV decision and independent correctness are separate. {d.note}</Banner>
      <Card title="Candidate lineage (same frozen suite for every candidate)">
        <ol className="space-y-2">{(d.candidates ?? []).map((c) => <Row key={c.candidate_sha256} c={c} />)}</ol>
        {(d.candidates ?? []).length === 0 && <NA text="No candidate was verified." />}
        <p className="text-xs text-slate-400 mt-2">Duplicate candidates stopped: {num(d.duplicate_candidates)} · NO_PROGRESS: {d.no_progress ? "yes" : "no"} · verifier generation requests: {num(d.verifier_generation_requests)} (none after freezing)</p>
      </Card>
      <Card title="Retrieval, constraints and specifications">
        <dl>
          <Kv k="Structural expansion">{d.structural_expansion ? <span>added {num(d.structural_expansion.added)} (limit {d.structural_expansion.max_additional}, per seed {d.structural_expansion.per_seed}, depth {d.structural_expansion.max_depth}); unresolved references {num(d.structural_expansion.unresolved)}. No retrieval improvement is claimed.</span> : <NA />}</Kv>
          <Kv k="Required constraints">{d.coverage?.required ? `${d.coverage.required.length}; uncovered ${d.coverage.required_uncovered?.length ?? "unavailable"}` : <NA />}</Kv>
          <Kv k="ECV sandbox executions">{num(d.ecv_sandbox_executions)}</Kv>
          <Kv k="Unavailable counters">{d.unavailable?.length ? d.unavailable.join(", ") : <NA />}</Kv>
        </dl>
        {(d.specifications ?? []).length > 0 && <ul className="text-sm mt-2 space-y-1">{d.specifications!.map((s) => <li key={s.spec_id}><Mono>{s.spec_id}</Mono> · {s.outcome}{s.reason_codes.length ? ` · ${s.reason_codes.join(", ")}` : ""} · baseline {s.baseline_ok === null ? "not executed" : s.baseline_ok ? "ok" : "failed"}</li>)}</ul>}
      </Card>
    </div>
  );
}
