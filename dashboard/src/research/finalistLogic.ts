// Pure helpers for the Finalist Evidence tab and presentation mode (unit-tested). All numbers come from the curated /data/finalist.json (recorded evidence only).
export type Obj = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
export type Finalist = { schema: string; classifications: string[]; tagline: string; groups: Record<string, Obj>; resources: Obj; replay: Obj; experimental_campaign: string };

export const CLASSIFICATIONS = ["HISTORICAL", "PROSPECTIVE", "CONTROLLED SCRIPTED", "CONTROLLED LIVE MODEL", "STATIC CENSUS", "RETRIEVAL PROXY", "NOT RUN", "NOT ESTIMABLE"] as const;
export type Classification = (typeof CLASSIFICATIONS)[number] | "RECORDED REPLAY" | "UNAUTHORIZED INCIDENT";
export const CLASS_TONE: Record<Classification, string> = {
  HISTORICAL: "text-slate-300", PROSPECTIVE: "text-accent", "CONTROLLED SCRIPTED": "text-slate-300", "CONTROLLED LIVE MODEL": "text-accent", "STATIC CENSUS": "text-slate-300", "RETRIEVAL PROXY": "text-accent",
  "NOT RUN": "text-slate-400", "NOT ESTIMABLE": "text-[var(--warning)]", "RECORDED REPLAY": "text-slate-300", "UNAUTHORIZED INCIDENT": "text-[var(--danger)]",
};

export const pct = (n: number, d: number, digits = 1): string => (d > 0 ? `${((100 * n) / d).toFixed(digits)}%` : "n/a");
export const ratio = (n: number, d: number): string => `${n} / ${d}`;
export const signed = (x: number, digits = 3): string => `${x >= 0 ? "+" : "-"}${Math.abs(x).toFixed(digits)}`;
export const barWidth = (n: number, d: number): number => (d > 0 ? Math.max(0, Math.min(100, (100 * n) / d)) : 0);

/** Authorized experimental credits and the unauthorized incident are kept apart; the total including the incident is derived, never stored as one number. */
export function splitResources(r: Obj): { authorized: number; incident: number; total: number; consistent: boolean } {
  const authorized = (r.authorized as { credits: number }[]).reduce((a, x) => a + x.credits, 0);
  return { authorized, incident: r.unauthorized_incident as number, total: authorized + (r.unauthorized_incident as number), consistent: authorized === r.authorized_total && authorized + r.unauthorized_incident === r.total_including_incident };
}

export const SCENES = [
  { id: "problem", title: "The problem: green tests, wrong repair" }, { id: "solution", title: "The solution: evidence, verification, human approval" }, { id: "workflow", title: "Recorded product workflow" },
  { id: "innovation", title: "Innovation: documentation examples and fail-closed verification" }, { id: "superlinked", title: "Superlinked: BM25 vs embeddings vs full pipeline" }, { id: "realworld", title: "Real-world evaluation and limits" },
  { id: "closing", title: "Practical value and next steps" },
] as const;
export type SceneAction = "next" | "prev" | "first" | "last" | "exit" | null;
export const clampScene = (i: number, n: number = SCENES.length): number => Math.max(0, Math.min(n - 1, Math.trunc(Number.isFinite(i) ? i : 0)));
export const stepScene = (i: number, a: SceneAction, n: number = SCENES.length): number => (a === "next" ? clampScene(i + 1, n) : a === "prev" ? clampScene(i - 1, n) : a === "first" ? 0 : a === "last" ? n - 1 : clampScene(i, n));
export function keyToAction(key: string): SceneAction {
  if (key === "ArrowRight" || key === "PageDown" || key === " " || key === "n") return "next";
  if (key === "ArrowLeft" || key === "PageUp" || key === "p") return "prev";
  if (key === "Home") return "first";
  if (key === "End") return "last";
  if (key === "Escape") return "exit";
  return null;
}
export const parseScene = (hash: string): number | null => { const m = hash.match(/^#\/present(?:\/(\d+))?$/); return m ? clampScene(m[1] ? Number(m[1]) - 1 : 0) : null; };
export const sceneHash = (i: number): string => `#/present/${clampScene(i) + 1}`;
