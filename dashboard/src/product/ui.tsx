import { type ReactNode, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleSlash, Loader2, Info, XCircle, Copy } from "lucide-react";
import { type DiffLine, type Tone, parseDiff } from "./logic";

const TONE: Record<Tone, string> = { success: "text-[var(--success)]", warning: "text-[var(--warning)]", danger: "text-[var(--danger)]", neutral: "text-slate-300", accent: "text-accent" };
const ICON = { success: CheckCircle2, warning: AlertTriangle, danger: XCircle, neutral: CircleSlash, accent: Loader2 } as const;

export const Card = ({ title, children, className = "" }: { title?: string; children: ReactNode; className?: string }) => (
  <section className={`neu-raised p-4 ${className}`} aria-label={title}>{title && <h3 className="text-[11px] uppercase tracking-wider text-slate-400 mb-2">{title}</h3>}{children}</section>
);
export const Inset = ({ children, className = "" }: { children: ReactNode; className?: string }) => <div className={`neu-inset p-3 ${className}`}>{children}</div>;

/** Status chip: icon + text, never colour alone. */
export function Pill({ label, tone }: { label: string; tone: Tone }) {
  const I = ICON[tone];
  return <span className={`badge inline-flex items-center gap-1 ${TONE[tone]}`}><I size={12} aria-hidden className={tone === "accent" ? "animate-spin" : ""} />{label}</span>;
}
export const Mono = ({ children, title }: { children: ReactNode; title?: string }) => <span className="font-mono text-xs text-slate-300 break-all" title={title}>{children}</span>;
export const Kv = ({ k, children }: { k: string; children: ReactNode }) => (<div className="flex flex-col sm:flex-row sm:gap-3 py-1"><dt className="text-xs text-slate-400 sm:w-44 shrink-0">{k}</dt><dd className="text-sm min-w-0 break-words">{children}</dd></div>);
export const NA = ({ text = "Not available" }: { text?: string }) => <span className="text-slate-400 italic">{text}</span>;

export function Banner({ tone, children, live = false }: { tone: Tone; children: ReactNode; live?: boolean }) {
  const I = tone === "danger" ? XCircle : tone === "warning" ? AlertTriangle : Info;
  return <div role={live ? "alert" : "status"} className={`neu-inset px-3 py-2 text-sm flex gap-2 items-start ${TONE[tone]}`}><I size={16} className="mt-0.5 shrink-0" aria-hidden /><div className="text-slate-100">{children}</div></div>;
}

export function CopyHash({ value }: { value: string | null | undefined }) {
  const [done, setDone] = useState(false);
  if (!value) return <NA />;
  return (
    <span className="inline-flex items-start gap-2"><Mono title={value}>{value}</Mono>
      <button className="neu-button p-1 shrink-0" aria-label="Copy hash" onClick={() => { void navigator.clipboard?.writeText(value).then(() => { setDone(true); setTimeout(() => setDone(false), 1200); }); }}>{done ? <CheckCircle2 size={12} /> : <Copy size={12} />}</button></span>
  );
}

/** Diff viewer: every line is rendered as escaped text by React; no HTML injection path. */
export function DiffView({ diff }: { diff: string }) {
  const lines: DiffLine[] = parseDiff(diff.replace(/\n$/, ""));
  const cls = { add: "text-[var(--success)] bg-[#12201a]", del: "text-[var(--danger)] bg-[#241615]", hunk: "text-accent", meta: "text-slate-400", ctx: "text-slate-300" } as const;
  return (
    <div className="neu-inset overflow-x-auto max-h-[480px] overflow-y-auto" role="region" aria-label="Candidate diff" tabIndex={0}>
      <table className="font-mono text-xs w-max min-w-full"><tbody>
        {lines.map((l, i) => (<tr key={i} className={cls[l.kind]}><td className="select-none px-2 text-slate-500 text-right w-8">{i + 1}</td><td className="pr-4 whitespace-pre">{l.text}</td></tr>))}
      </tbody></table>
    </div>
  );
}

export const Loading = ({ what }: { what: string }) => <div role="status" className="text-slate-400 text-sm flex items-center gap-2 py-4"><Loader2 size={14} className="animate-spin" aria-hidden />Loading {what}…</div>;
