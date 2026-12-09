import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApp } from "../auth";
import { useApi } from "../hooks";
import { qs } from "../api";
import { Banner, Card, ErrorBox, Kpi, Loading, hrs, num, pct } from "../components/ui";

export default function Offices() {
  const { scope } = useApp();
  const [level, setLevel] = useState("division");
  const d = useApi(`/api/offices?${qs({ period: scope.period, asof: scope.asof, level })}`);
  const x = d.data; const rows: any[] = x?.offices || [];
  const top = rows.slice(0, 15);
  return (
    <>
      <h1 className="text-[28px] leading-tight font-medium">Office performance and workload</h1>
      <Banner>96% of complaints are resolved at the Section Office, so workload is shown per administrative unit. Recommendations are suggestions for a supervisor; nothing is reassigned automatically.</Banner>
      <select className="inp !w-auto" value={level} onChange={e => setLevel(e.target.value)}><option value="division">By division</option><option value="sub_division">By sub-division</option><option value="section">By section</option></select>
      <ErrorBox e={d.error} />
      {!x ? <Loading /> : (<>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {Object.entries(x.office_split).map(([k, v]: any) => <Kpi key={k} label={`${k} (recommended)`} value={num(v)} />)}
          <Kpi label="Units shown" value={num(rows.length)} />
        </div>
        <Card title="Workload: assigned vs pending vs overdue (top 15 by overdue)">
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={top}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="name" fontSize={10} interval={0} angle={-30} textAnchor="end" height={60} /><YAxis fontSize={11} /><Tooltip /><Legend />
              <Bar dataKey="assigned" fill="#3b6ea8" name="Assigned" /><Bar dataKey="pending" fill="#b7791f" name="Pending" /><Bar dataKey="overdue" fill="#dc2626" name="Overdue" /></BarChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Supervisor recommendations (suggestions only)">
          {x.recommendations.length ? <ul className="list-disc pl-5 text-sm space-y-1">{x.recommendations.map((r: string) => <li key={r}>{r}</li>)}</ul> : <div className="text-sm text-neutral-500">No unit has overdue open complaints at this simulated clock.</div>}
        </Card>
        <Card title="Office-wise table">
          <div className="overflow-auto max-h-[50vh]"><table className="t">
            <thead><tr><th>Unit</th><th>Assigned</th><th>Pending</th><th>High priority</th><th>Overdue</th><th>Predicted median time</th><th>Actual median time</th><th>Deadline compliance</th><th>Predicted workload (h)</th></tr></thead>
            <tbody>{rows.map(r => <tr key={r.name}><td className="font-medium">{r.name}</td><td>{num(r.assigned)}</td><td>{num(r.pending)}</td><td>{num(r.high_priority)}</td><td>{num(r.overdue)}</td><td>{hrs(r.pred_median_h)}</td><td>{hrs(r.median_actual_h)}</td><td>{pct(r.deadline_compliance, 0)}</td><td>{num(r.predicted_workload_h)}</td></tr>)}</tbody>
          </table></div>
          <div className="text-xs text-neutral-500 mt-2">{x.note}</div>
        </Card>
      </>)}
    </>
  );
}
