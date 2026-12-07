// Typed client for the local PatchProof API. The session token lives in memory only (never localStorage, never in URLs).
import { DEMO } from "../demo";
import { classifyStatus, ERR_TEXT, type ErrKind } from "./logic";
import type { ApprovalStatus, Audit, Candidate, Capabilities, EngineInfo, Evidence, Health, JobList, JobMeta, JobSummary, Lineage, Repo, Usage, Verification } from "./types";

export const API_BASE: string = (import.meta.env.VITE_API_BASE as string | undefined) ?? ""; // same-origin through the Vite dev proxy by default
let token: string | null = null;

export class ApiError extends Error {
  kind: ErrKind; status: number; code: string;
  constructor(kind: ErrKind, status: number, code: string, detail = "") {
    super(`${ERR_TEXT[kind]}${detail ? ` (${detail})` : ""}`);
    this.kind = kind; this.status = status; this.code = code;
  }
}

async function raw(path: string, init: RequestInit, timeoutMs = 15000): Promise<Response> {
  if (DEMO) throw new ApiError("network", 0, "DEMO_MODE_NO_BACKEND"); // public recorded demo: no backend request is ever made
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    return await fetch(API_BASE + path, { ...init, signal: ctl.signal, credentials: "omit" });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw new ApiError("timeout", 0, "TIMEOUT");
    throw new ApiError("network", 0, "NETWORK");
  } finally {
    clearTimeout(timer);
  }
}

async function parse<T>(r: Response): Promise<T> {
  if (r.ok) return (await r.json()) as T;
  let code = "", detail = "";
  try { const j = await r.json(); code = j.error ?? ""; detail = j.detail ?? ""; if (!code && typeof j.detail === "string") code = ""; } catch { /* non-JSON error */ }
  if (r.status === 403 && code === "TOKEN_REQUIRED") token = null; // expired/invalid session: drop it, never auto-resubmit
  throw new ApiError(classifyStatus(r.status, code), r.status, code, detail);
}

export async function ensureSession(force = false): Promise<void> {
  if (DEMO) return;
  if (token && !force) return;
  const j = await parse<{ token: string }>(await raw("/api/session", { method: "GET" }));
  token = j.token;
}
export const hasSession = () => token !== null;

export const get = async <T>(path: string): Promise<T> => parse<T>(await raw(path, { method: "GET", headers: { Accept: "application/json" } }));

async function post<T>(path: string, body?: unknown): Promise<T> {
  await ensureSession();
  const r = await raw(path, { method: "POST", headers: { "Content-Type": "application/json", "X-PatchProof-Token": token ?? "" }, body: body === undefined ? undefined : JSON.stringify(body) });
  return parse<T>(r); // a failed POST is surfaced to the user; it is never retried automatically
}

export const api = {
  health: () => get<Health>("/api/health"),
  capabilities: () => get<Capabilities>("/api/capabilities"),
  createRepo: (url: string, ref?: string) => post<Repo>("/api/repos", ref ? { url, ref } : { url }),
  repo: (id: string) => get<Repo>(`/api/repos/${id}`),
  createJob: (repo_id: string, description: string, engine: "stable" | "successor" = "stable") => post<JobSummary>("/api/jobs", engine === "stable" ? { repo_id, description } : { repo_id, description, engine }),
  engine: (id: string) => get<EngineInfo>(`/api/jobs/${id}/engine`),
  lineage: (id: string) => get<Lineage>(`/api/jobs/${id}/lineage`),
  jobs: (offset: number, limit: number) => get<JobList>(`/api/jobs?offset=${offset}&limit=${limit}`),
  job: (id: string) => get<JobSummary>(`/api/jobs/${id}`),
  meta: (id: string) => get<JobMeta>(`/api/jobs/${id}/meta`),
  evidence: (id: string) => get<Evidence>(`/api/jobs/${id}/evidence`),
  candidate: (id: string) => get<Candidate>(`/api/jobs/${id}/candidate`),
  verification: (id: string) => get<Verification>(`/api/jobs/${id}/verification`),
  audit: (id: string) => get<Audit>(`/api/jobs/${id}/audit`),
  usage: (id: string) => get<Usage>(`/api/jobs/${id}/usage`),
  approval: (id: string) => get<ApprovalStatus>(`/api/jobs/${id}/approval`),
  approve: (id: string, b: { candidate_sha256: string; snapshot_sha256: string; review_acknowledged: boolean; risk_acknowledged: boolean }) => post<ApprovalStatus>(`/api/jobs/${id}/approve`, b),
  revoke: (id: string) => post<ApprovalStatus>(`/api/jobs/${id}/approval/revoke`),
  cancel: (id: string) => post<{ job_id: string; state: string }>(`/api/jobs/${id}/cancel`),
};
export const eventsUrl = (id: string, after: number) => `${API_BASE}/api/jobs/${id}/events?after=${after}&max_seconds=60`;

/** Fetch the approved patch through the authenticated export endpoint (token in a header only). Returns the exact bytes. */
export async function fetchApprovedPatch(id: string): Promise<{ bytes: ArrayBuffer; sha256Header: string | null; filename: string }> {
  await ensureSession();
  const r = await raw(`/api/jobs/${id}/patch`, { method: "GET", headers: { "X-PatchProof-Token": token ?? "" } }, 30000);
  if (!r.ok) { let code = ""; try { code = (await r.json()).error ?? ""; } catch { /* non-JSON */ } if (r.status === 403 && code === "TOKEN_REQUIRED") token = null; throw new ApiError(classifyStatus(r.status, code), r.status, code, code); }
  const cd = r.headers.get("content-disposition") ?? ""; const m = cd.match(/filename="([^"]+)"/);
  return { bytes: await r.arrayBuffer(), sha256Header: r.headers.get("x-patchproof-candidate-sha256"), filename: m ? m[1] : `patchproof-${id}.patch` };
}
export async function sha256Hex(b: ArrayBuffer): Promise<string> { const h = await crypto.subtle.digest("SHA-256", b); return [...new Uint8Array(h)].map((x) => x.toString(16).padStart(2, "0")).join(""); }
