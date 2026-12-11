import { useEffect, useState } from "react";
import { FlaskConical, GitPullRequest, History as HistoryIcon, Presentation, ShieldCheck, Wrench } from "lucide-react";
import Present from "./Present";
import ResearchLab from "./research/ResearchLab";
import Workspace from "./product/Workspace";
import History from "./product/History";
import JobDetail from "./product/JobDetail";
import Safety from "./product/Safety";
import { DEMO } from "./demo";
import { DemoBanner, DemoSafety, DemoUnavailable, RecordedHome } from "./DemoPages";

const NAV_ALL = [["#/workspace", "Repair Workspace", Wrench], ["#/jobs", "Job History", HistoryIcon], ["#/safety", "Safety Center", ShieldCheck], ["#/research", "Research Lab", FlaskConical], ["#/present", "Presentation Mode", Presentation]] as const;
const NAV = DEMO ? ([["#/recorded", "Recorded Demo", Wrench], ...NAV_ALL.filter((n) => n[0] === "#/safety" || n[0] === "#/research" || n[0] === "#/present"), ["#/workspace", "Repair Workspace", Wrench], ["#/jobs", "Job History", HistoryIcon]] as unknown as typeof NAV_ALL) : NAV_ALL;
const getHash = () => window.location.hash || (DEMO ? "#/recorded" : "#/workspace");

export default function App() {
  const [hash, setHash] = useState(getHash());
  useEffect(() => { const f = () => setHash(getHash()); window.addEventListener("hashchange", f); return () => window.removeEventListener("hashchange", f); }, []);
  const go = (h: string) => { window.location.hash = h; };
  if (hash.startsWith("#/present")) return <Present />;
  const m = hash.match(/^#\/jobs\/(job_[0-9a-f]{16})$/);
  const section = hash.startsWith("#/jobs") ? "#/jobs" : hash.startsWith("#/safety") ? "#/safety" : hash.startsWith("#/research") ? "#/research" : hash.startsWith("#/recorded") ? "#/recorded" : "#/workspace";
  return (
    <div className="min-h-screen lg:flex">
      <aside className="neu-raised m-3 lg:m-4 lg:w-60 lg:shrink-0 lg:sticky lg:top-4 lg:self-start lg:h-[calc(100vh-2rem)] p-4 flex flex-col gap-4 rounded-2xl">
        <div className="flex items-center gap-2"><span className="neu-inset w-9 h-9 flex items-center justify-center text-accent"><GitPullRequest size={18} aria-hidden /></span>
          <div><div className="font-semibold leading-tight">PatchProof</div><div className="text-[11px] text-slate-400 leading-tight">Green tests don't always mean correct code</div></div></div>
        <nav aria-label="Primary" className="flex lg:flex-col gap-2 overflow-x-auto lg:overflow-visible pb-1 lg:pb-0">{NAV.map(([h, label, Icon]) => (
          <a key={h} href={h} aria-current={section === h ? "page" : undefined} className="neu-button flex items-center gap-2 px-3 py-2 text-sm whitespace-nowrap"><Icon size={15} aria-hidden />{label}</a>))}</nav>
        <div className="lg:mt-auto hidden sm:block neu-inset px-3 py-2 text-[11px] text-slate-400">Local single-user tool. Research Lab shows recorded historical results; product jobs are separate.</div>
      </aside>
      <main className="flex-1 min-w-0 max-w-6xl px-4 lg:px-6 py-6">
        {DEMO && <DemoBanner />}
        {section === "#/recorded" && DEMO && <RecordedHome />}
        {section === "#/workspace" && (DEMO ? <DemoUnavailable what="Repair Workspace" /> : <Workspace go={go} />)}
        {section === "#/jobs" && (DEMO ? <DemoUnavailable what="Job History" /> : m ? <JobDetail key={m[1]} id={m[1]} /> : <History go={go} />)}
        {section === "#/safety" && (DEMO ? <DemoSafety /> : <Safety />)}
        {section === "#/research" && <div><h1 className="text-[28px] font-bold leading-tight mb-3">Research Lab</h1><ResearchLab /></div>}
      </main>
    </div>
  );
}
