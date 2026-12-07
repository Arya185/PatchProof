// Pure helpers (unit-tested). No DOM, no network.
import type { ApiEvent } from "./types";

export type Tone = "success" | "warning" | "danger" | "neutral" | "accent";
export type Info = { label: string; tone: Tone; text: string };

export const TERMINAL = ["COMPLETED", "FAILED", "CANCELLED"];
export const isTerminal = (s: string | null | undefined) => !!s && TERMINAL.includes(s);
export const isActive = (s: string | null | undefined) => !!s && !isTerminal(s) && s !== "QUEUED";

export function ecvInfo(d: string | null): Info {
  switch (d) {
    case "ACCEPT": return { label: "ACCEPT", tone: "success", text: "ECV accepted the candidate under its implemented verification policy. This is not proof of universal correctness." };
    case "ABSTAIN": return { label: "ABSTAIN", tone: "warning", text: "Verification incomplete. The candidate is uncertified." };
    case "REJECT": return { label: "REJECT", tone: "danger", text: "Verification rejected the candidate." };
    case "NOT_RUN": return { label: "NOT RUN", tone: "neutral", text: "Candidate verification was not executed." };
    default: return { label: "Not available", tone: "neutral", text: "No verification decision has been recorded for this job." };
  }
}

export function outcomeInfo(o: string | null): Info {
  switch (o) {
    case "NO_CANDIDATE": return { label: "NO CANDIDATE", tone: "neutral", text: "No repair candidate was produced." };
    case "CANDIDATE_UNCERTIFIED": return { label: "CANDIDATE UNCERTIFIED", tone: "warning", text: "A candidate exists but has no ECV certification and no independent correctness result." };
    case "CANDIDATE_UNVERIFIED": return { label: "CANDIDATE UNVERIFIED", tone: "warning", text: "A candidate exists but its public tests did not verify it." };
    case "CANDIDATE_VERIFIED_BY_ECV": return { label: "VERIFIED BY ECV", tone: "success", text: "ECV accepted the candidate; no independent correctness oracle exists for this repository." };
    case "REPAIR_SUCCESS_UNCERTIFIED": return { label: "REPAIR SUCCESS (UNCERTIFIED)", tone: "warning", text: "Independently checked as correct, but ECV did not certify it (recorded fixture outcome)." };
    case "FULL_PIPELINE_SUCCESS": return { label: "FULL PIPELINE SUCCESS", tone: "success", text: "Independently checked as correct and accepted by ECV." };
    case "VERIFICATION_REJECTED": return { label: "VERIFICATION REJECTED", tone: "danger", text: "A candidate exists but ECV rejected it." };
    case "INCORRECT_CANDIDATE": return { label: "INCORRECT CANDIDATE", tone: "danger", text: "The independent correctness check failed." };
    case "PUBLIC_TESTS_FAILED": return { label: "PUBLIC TESTS FAILED", tone: "danger", text: "The candidate did not pass the public tests." };
    case "UNSUPPORTED_ENVIRONMENT": return { label: "UNSUPPORTED ENVIRONMENT", tone: "neutral", text: "The repository environment is not supported." };
    case "PROVIDER_FAILURE": return { label: "PROVIDER FAILURE", tone: "danger", text: "The inference provider failed." };
    case "BUDGET_EXHAUSTED": return { label: "BUDGET EXHAUSTED", tone: "danger", text: "A configured budget was exhausted." };
    case "INFRASTRUCTURE_FAILURE": return { label: "INFRASTRUCTURE FAILURE", tone: "danger", text: "An infrastructure failure stopped the job." };
    default: return { label: "Not available", tone: "neutral", text: "No repair outcome yet." };
  }
}

export function stateTone(s: string): Tone {
  if (s === "COMPLETED") return "neutral";
  if (s === "FAILED") return "danger";
  if (s === "CANCELLED" || s === "CANCELLING") return "warning";
  if (s === "QUEUED") return "neutral";
  return "accent";
}

/** Merge events by sequence number: no duplicates, ascending, ignores malformed items. */
export function mergeEvents(cur: ApiEvent[], incoming: ApiEvent[]): ApiEvent[] {
  const seen = new Set(cur.map((e) => e.seq));
  const out = [...cur];
  for (const e of incoming) if (e && Number.isInteger(e.seq) && !seen.has(e.seq)) { seen.add(e.seq); out.push(e); }
  return out.sort((a, b) => a.seq - b.seq);
}
export const lastSeq = (evs: ApiEvent[]) => evs.reduce((m, e) => Math.max(m, e.seq), 0);

export type DiffLine = { kind: "add" | "del" | "hunk" | "meta" | "ctx"; text: string };
export function parseDiff(diff: string): DiffLine[] {
  return diff.split("\n").map((t) => {
    if (t.startsWith("+++") || t.startsWith("---") || t.startsWith("diff ") || t.startsWith("index ")) return { kind: "meta", text: t };
    if (t.startsWith("@@")) return { kind: "hunk", text: t };
    if (t.startsWith("+")) return { kind: "add", text: t };
    if (t.startsWith("-")) return { kind: "del", text: t };
    return { kind: "ctx", text: t };
  });
}

export type ErrKind = "network" | "timeout" | "session" | "forbidden" | "invalid" | "queue_full" | "unsupported_environment" | "not_found" | "conflict" | "server";
export function classifyStatus(status: number, code: string): ErrKind {
  if (status === 403 && code === "TOKEN_REQUIRED") return "session";
  if (status === 403 || status === 400) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 429 || code === "QUEUE_FULL") return "queue_full";
  if (code === "UNSUPPORTED_ENVIRONMENT" || code === "UNVERIFIED_ENVIRONMENT") return "unsupported_environment";
  if (status === 422) return "invalid";
  return "server";
}
export const ERR_TEXT: Record<ErrKind, string> = {
  network: "The PatchProof API is not reachable. Start it with the documented uvicorn command.", timeout: "The API did not answer in time.", session: "The local session expired. Reload the session and try again (nothing was resubmitted).",
  forbidden: "The API refused this request (Host/Origin not allowed).", invalid: "The API rejected the input as invalid.", queue_full: "The job queue is full. Try again after a job finishes.",
  unsupported_environment: "This repository environment is not supported.", not_found: "Not found.", conflict: "The request conflicts with the current state.", server: "The API reported an error.",
};

export const fmtDuration = (s: number | null | undefined) => (s === null || s === undefined ? "Not available" : s < 60 ? `${s.toFixed(1)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`);
export const fmtNum = (n: number | null | undefined) => (n === null || n === undefined ? "Not available" : n.toLocaleString());
export const shortHash = (h: string | null | undefined) => (h ? `${h.slice(0, 12)}…` : "Not available");

export const EXPOSED_EVENTS = ["job_queued", "repair_started", "repository_validated", "snapshot_prepared", "sandbox_preflight_passed", "indexing_completed", "constraints_extracted", "ecv_preparation_completed", "suite_frozen",
  "reproducer_created", "patch_applied", "candidate_generated", "repair_agent_finished", "public_tests_completed", "verification_completed", "verification_decision", "mutation_completed", "job_completed"];
export const UNEXPOSED_EVENTS = ["indexing_started"]; // the runtime does not expose these; shown as unavailable, never simulated
