import { useState } from "react";
import { useApp } from "../auth";
import { useApi } from "../hooks";
import { qs } from "../api";
import { Banner, Card, ErrorBox, Loading, num, pct } from "../components/ui";

const METRICS: Record<string, [string, string]> = {
  complaints: ["Complaint density", "complaints"], mean_p_breach: ["High-delay areas (mean breach prob.)", "mean_p_breach"],
  open: ["Pending concentration", "open"], area_outage_complaints: ["Area-outage hotspots", "area_outage_complaints"], safety: ["Safety flags", "safety"],
};

export default function Geo() {
  const { scope } = useApp();
  const [level, setLevel] = useState("sub_division"); const [metric, setMetric] = useState("complaints"); const [sel, setSel] = useState<any>(null);
  const d = useApi(`/api/geo?${qs({ period: scope.period, asof: scope.asof, level })}`);
  const areas: any[] = d.data?.areas || [];
  const key = METRICS[metric][1];
  const max = Math.max(1e-9, ...areas.map(a => a[key] || 0));
  // coded-area view: tiles grouped by parent (circle / division / sub-division), colour = metric intensity
  const groups: Record<string, any[]> = {};
  areas.forEach(a => (groups[a.parent || "all"] ||= []).push(a));
  const mixTotal = sel ? Object.values(sel.mix).reduce((s: number, v: any) => s + v, 0) as number : 0;
  return (
    <>
      <h1 className="text-[28px] leading-tight font-medium">Geographic intelligence</h1>
      <Banner>Coded-area view. The official data contains masked location codes only, so no coordinates are invented: tiles are grouped by their parent administrative unit.</Banner>
      <ErrorBox e={d.error} />
      <div className="flex flex-wrap gap-3 items-center">
        <select className="inp !w-auto" value={level} onChange={e => setLevel(e.target.value)}><option value="division">Divisions</option><option value="sub_division">Sub-divisions</option><option value="section">Sections</option></select>
        <select className="inp !w-auto" value={metric} onChange={e => setMetric(e.target.value)}>{Object.entries(METRICS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>
        <div className="text-xs text-neutral-500 flex items-center gap-1">low <span className="inline-block w-24 h-3 rounded" style={{ background: "linear-gradient(90deg,#e0f2f1,#dc2626)" }} /> high</div>
      </div>
      {!d.data ? <Loading /> : (
        <div className="grid lg:grid-cols-3 gap-4">
          <Card title={`${METRICS[metric][0]} by ${level.replace("_", "-")}`} className="lg:col-span-2">
            <div className="space-y-4 max-h-[70vh] overflow-auto">
              {Object.entries(groups).map(([p, items]) => (
                <div key={p}><div className="text-xs font-medium text-neutral-500 mb-1">{p}</div>
                  <div className="flex flex-wrap gap-1">
                    {items.map(a => { const v = (a[key] || 0) / max; return (
                      <div key={a.name} onClick={() => setSel(a)} title={`${a.name}: ${metric === "mean_p_breach" ? pct(a[key]) : num(a[key])}`}
                        className="rounded cursor-pointer text-[10px] flex items-end p-1 border border-white hover:ring-2 ring-navy-900"
                        style={{ width: level === "section" ? 54 : 84, height: level === "section" ? 38 : 56, background: `rgb(${224 - 4 * v * 0},${242 - 204 * v},${241 - 203 * v})`, color: v > 0.55 ? "#fff" : "#171717" }}>
                        {a.name.replace(/^(DIV|SDV|SEC)[-_ ]?/i, "")}</div>); })}
                  </div></div>))}
            </div>
          </Card>
          <div className="space-y-4">
            <Card title="Selected area">
              {!sel ? <div className="text-sm text-neutral-500">Click a tile.</div> : (<div className="text-sm space-y-1">
                <div className="font-medium">{sel.name}</div><div>Complaints: {num(sel.complaints)} · open {num(sel.open)}</div>
                <div>Mean breach probability: {pct(sel.mean_p_breach)}</div><div>Overdue open: {num(sel.overdue)} · safety flags {num(sel.safety)}</div><div>Area-outage-like complaints: {num(sel.area_outage_complaints)}</div>
                <div className="font-medium mt-2">Category distribution</div>
                {Object.entries(sel.mix).map(([k, v]: any) => <div key={k} className="flex items-center gap-2 text-xs"><div className="w-44 truncate">{k}</div><div className="flex-1 bg-neutral-100 h-2 rounded"><div className="h-2 rounded bg-teal-500" style={{ width: `${(v / (mixTotal || 1)) * 100}%` }} /></div><div className="w-10 text-right">{v}</div></div>)}
              </div>)}
            </Card>
            <Card title="Suspected outage clusters">
              <div className="max-h-64 overflow-auto text-xs space-y-1">{d.data.clusters.slice(0, 15).map((c: any) => <div key={c.cluster_id} className="border-b pb-1"><b>{c.cluster_id}</b> {c.sub_division} · {c.complaints} complaints · {pct(c.outage_probability, 0)} <span className="text-neutral-400">(unverified)</span></div>)}</div>
            </Card>
          </div>
        </div>
      )}
    </>
  );
}
