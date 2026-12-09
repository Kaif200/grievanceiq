import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import { useApi } from "../hooks";
import { Banner, Card, ErrorBox, Loading, num, pct } from "../components/ui";

const FIELDS: [string, string][] = [
  ["complaints_per_year", "Complaints per year"], ["minutes_manual_triage", "Minutes of manual triage per complaint"],
  ["officer_cost_per_hour", "Officer cost per hour (₹)"], ["automation_share", "Share of complaints automated (0–1)"],
  ["server_cost_per_year", "Server / hosting per year (₹)"], ["support_cost_per_year", "Support & maintenance per year (₹)"],
  ["license_fee_per_year", "Licence / managed-service fee per year (₹)"], ["setup_cost", "One-time pilot setup cost (₹)"],
  ["penalty_saved_per_year", "Penalties avoided per year (₹, optional)"], ["years", "Years to evaluate"],
];

export default function Impact() {
  const imp = useApi("/api/impact");
  const [a, setA] = useState<any>({ complaints_per_year: 500000, minutes_manual_triage: 3, officer_cost_per_hour: 250, automation_share: 0.2, server_cost_per_year: 300000, support_cost_per_year: 600000, license_fee_per_year: 1500000, setup_cost: 1200000, penalty_saved_per_year: 0, years: 3 });
  const [r, setR] = useState<any>(null); const [err, setErr] = useState<any>(null);
  const calc = async () => { try { setErr(null); setR(await api("/api/impact/cost", { body: Object.fromEntries(Object.entries(a).map(([k, v]) => [k, Number(v)])) })); } catch (e) { setErr(e); } };
  const cf = r ? r.net_cash_flows.map((v: number, i: number) => ({ year: i === 0 ? "Setup" : `Year ${i}`, v })) : [];
  return (
    <>
      <h1 className="text-[28px] leading-tight font-medium">Impact and business case</h1>
      <ErrorBox e={imp.error} />
      {!imp.data ? <Loading /> : (<>
        <Card title="Measured impact (validation months)">
          <div className="text-xs text-neutral-500 mb-2">{imp.data.scope}</div>
          <table className="t"><thead><tr><th>Metric</th><th>Measured</th><th>Reference</th><th>Detail</th></tr></thead><tbody>
            {imp.data.measured.map((m: any) => <tr key={m.metric}><td className="whitespace-normal">{m.metric}</td><td className="font-medium">{m.unit === "hours" ? `${m.value.toFixed(1)} h` : m.unit === "F1" ? m.value.toFixed(3) : pct(m.value)}</td><td>{m.baseline != null ? (m.unit === "hours" ? `${m.baseline.toFixed(1)} h` : m.baseline.toFixed(3)) : "–"}</td><td className="whitespace-normal">{m.detail || ""}</td></tr>)}
          </tbody></table>
        </Card>
        <Banner>Not measurable from historical data (a pilot is needed): {imp.data.not_measurable_offline.join("; ")}.</Banner>
      </>)}
      <div className="grid lg:grid-cols-3 gap-4">
        <Card title="Operational cost calculator (editable assumptions)">
          <div className="space-y-2 text-sm">
            {FIELDS.map(([k, l]) => <label key={k} className="block">{l}<input className="inp" type="number" value={a[k]} onChange={e => setA({ ...a, [k]: e.target.value })} /></label>)}
            <button className="btn btn-teal" onClick={calc}>Calculate</button>
            <ErrorBox e={err} />
            <div className="text-xs text-neutral-500">All inputs are placeholders you must replace with your own figures. Nothing here is a measured saving.</div>
          </div>
        </Card>
        <div className="lg:col-span-2 space-y-4">
          {!r ? <Card><div className="text-sm text-neutral-500">Edit the assumptions and press Calculate.</div></Card> : (<>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              {[["Cost per 1,000 complaints", `₹ ${num(r.cost_per_1000_complaints)}`], ["Officer hours saved / yr", num(r.officer_hours_saved_per_year)], ["Annual saving", `₹ ${num(r.annual_saving)}`], ["Annual running cost", `₹ ${num(r.annual_running_cost)}`],
                ["ROI over period", `${r.roi_percent.toFixed(0)}%`], ["Payback", r.payback_years == null ? "not within period" : `${r.payback_years.toFixed(1)} years`]].map(([l, v]) => <div key={l} className="card p-4"><div className="text-xs uppercase text-neutral-500">{l}</div><div className="text-[28px] leading-tight font-medium mt-1">{v}</div></div>)}
            </div>
            <Card title="Net cash flow (₹)"><ResponsiveContainer width="100%" height={220}><BarChart data={cf}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="year" fontSize={11} /><YAxis fontSize={11} /><Tooltip formatter={(v: any) => `₹ ${num(v)}`} /><Bar dataKey="v" fill="#0f766e" /></BarChart></ResponsiveContainer><div className="text-xs text-neutral-500">{r.note}</div></Card>
          </>)}
          <Card title="Go-to-market outline">
            <ul className="list-disc pl-5 text-sm space-y-1">
              <li><b>Customer:</b> the DISCOM (complaint-handling and consumer-affairs teams).</li>
              <li><b>Pilot:</b> one division, running inside the utility's own servers on masked data, linked to the complaint software through the REST API.</li>
              <li><b>Expansion:</b> more divisions, then circles, retraining monthly on supervisor-approved feedback only.</li>
              <li><b>Model:</b> annual licence or managed service per division, plus hosting and maintenance (inputs on the left).</li>
              <li><b>Figures:</b> ROI and payback depend entirely on your assumptions; replace them with the utility's own costs before quoting.</li>
            </ul>
          </Card>
        </div>
      </div>
    </>
  );
}
