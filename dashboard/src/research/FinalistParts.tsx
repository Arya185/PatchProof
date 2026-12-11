import type { ReactNode } from "react";
import { Card } from "../product/ui";
import { CLASS_TONE, type Classification, barWidth, ratio } from "./finalistLogic";

export const Cls = ({ k }: { k: Classification }) => <span className={`badge ${CLASS_TONE[k]}`} title={`Evidence classification: ${k}`}>{k}</span>;

export function Metric({ title, value, sub, tone }: { title: string; value: ReactNode; sub?: ReactNode; tone?: string }) {
  return <div className="neu-raised p-4"><div className="text-[11px] uppercase tracking-wider text-slate-400">{title}</div><div className={`text-[28px] leading-tight font-semibold mt-1 tabular ${tone ?? ""}`}>{value}</div>{sub && <div className="text-xs text-slate-400 mt-1">{sub}</div>}</div>;
}

export type BarRow = { label: string; n: number; of: number; note?: string; tone?: "accent" | "success" | "warning" | "danger" | "neutral" };
const BAR: Record<string, string> = { accent: "bg-[var(--accent)]", success: "bg-[var(--success)]", warning: "bg-[var(--warning)]", danger: "bg-[var(--danger)]", neutral: "bg-[#8C8C8C]" };

/** Horizontal bars where every row shows its numerator and denominator (never a bare percentage). */
export function Bars({ rows, cls, denominator }: { rows: BarRow[]; cls: Classification; denominator: string }) {
  return (
    <figure className="neu-inset p-3" aria-label={`Chart: ${denominator}`}>
      <div className="flex flex-wrap items-center gap-2 mb-2"><Cls k={cls} /><span className="text-xs text-slate-400">Denominator: {denominator}</span></div>
      <ul className="space-y-2">{rows.map((r) => (
        <li key={r.label}><div className="flex justify-between gap-3 text-xs"><span className="text-slate-200">{r.label}</span><span className="tabular text-slate-300">{ratio(r.n, r.of)}</span></div>
          <div className="h-2 rounded-full bg-[#0c0c0c] mt-1" role="img" aria-label={`${r.label}: ${r.n} of ${r.of}`}><div className={`h-2 rounded-full ${BAR[r.tone ?? "accent"]}`} style={{ width: `${barWidth(r.n, r.of)}%` }} /></div>
          {r.note && <div className="text-[11px] text-slate-400 mt-1">{r.note}</div>}</li>))}</ul>
    </figure>
  );
}

export const Details = ({ title, children }: { title: string; children: ReactNode }) => (
  <details className="neu-inset px-3 py-2 text-sm"><summary className="cursor-pointer text-slate-200 select-none">{title}</summary><div className="mt-2 text-slate-300 space-y-2">{children}</div></details>
);

export const Section = ({ n, title, lead, children }: { n: number; title: string; lead?: string; children: ReactNode }) => (
  <section className="mt-10" aria-labelledby={`fin-s${n}`}><h2 id={`fin-s${n}`} className="text-lg font-semibold">{n}. {title}</h2>{lead && <p className="text-sm text-slate-400 mt-1 mb-3">{lead}</p>}<div className="space-y-4 mt-3">{children}</div></section>
);

export const LimitList = ({ items, title = "Limitations" }: { items: string[]; title?: string }) => (
  <Card title={title}><ul className="list-disc ml-5 text-xs text-slate-300 space-y-1">{items.map((x) => <li key={x}>{x}</li>)}</ul></Card>
);
