import { useEffect, useState } from "react";
import type { Finalist } from "./finalistLogic";

export function useFinalist() {
  const [data, setData] = useState<Finalist | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { fetch("/data/finalist.json").then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); }).then(setData).catch((e) => setErr(String(e))); }, []);
  return { data, err };
}
