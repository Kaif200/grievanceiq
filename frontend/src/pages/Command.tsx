import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApp } from "../auth";
import { useApi } from "../hooks";
import { qs } from "../api";
import { Banner, Card, CHART, ErrorBox, Kpi, Loading, hrs, num, pct, RISK_COLORS } from "../components/ui";

export default function Command() {
  const { scope } = useApp();
  const q = qs({ period: scope.period, asof: scope.asof });
  const s = useApi(`/api/dashboard/summary?${q}`, []);
  const tr = useApi(`/api/dashboard/trends?period=${scope.period}`);
  const cat = useApi(`/api/dashboard/categories?period=${scope.period}`);
  const hm = useApi(`/api/dashboard/heatmap?period=${scope.period}`);
  const ef = useApi(`/api/dashboard/efficiency?period=${scope.period}`);
  const cl = useApi(`/api/clusters?period=${scope.period}`);
  const d = s.data;
  const types = tr.data ? Object.keys(tr.data.series) : [];
  const trend = tr.data ? tr.data.dates.map((x: string, i: number) => ({ date: x.slice(5), ...Object.fromEntries(types.map(t => [t, tr.data.series[t][i]])) })) : [];
  const pie = cat.data ? Object.entries(cat.data.predicted).map(([name, value]) => ({ name, value })) : [];
  const heat = hm.data;
  const maxv = heat ? Math.max(...heat.predicted.flat().filter((x: any) => x != null)) : 1;
  const intro = scope.period === "val" ? "Replay of the validation months: outcomes are known, the clock is simulated."
    : scope.period === "test" ? "Hidden-test intake: predictions only, outcomes unknown." : "Officer-entered complaints.";
  return (
    <>
      <div>
        <h1 className="text-[28px] leading-tight font-medium">Command centre</h1>
        <div className="text-sm text-neutral-500">{intro}</div>
      </div>
      <ErrorBox e={s.error} />
      {scope.period === "test" && <Banner>These complaints have no outcomes. Open and overdue use the model-predicted completion time. No accuracy is claimed here.</Banner>}
      {!d ? <Loading what="summary" /> : (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <Kpi label="Complaints in scope" value={num(d.total_in_period)} sub={`${num(d.submitted_by_asof)} submitted by the clock`} />
          <Kpi label="Open at clock" value={num(d.open)} sub={`${d.open_basis === "actual" ? "actual" : "predicted"} · ${num(d.resolved_or_closed)} closed`} />
          <Kpi label="High-risk open" value={num(d.high_risk_open)} tone={RISK_COLORS.High} sub="dynamic breach risk High or Critical" />
          <Kpi label="Safety-critical flagged" value={num(d.safety_critical_open)} tone={RISK_COLORS.Critical} sub={`${num(d.safety_flagged_total)} flagged in total`} />
          <Kpi label="Predicted deadline breaches" value={num(d.predicted_breaches)} sub="above the recall-tuned threshold" />
          <Kpi label="Overdue open" value={num(d.overdue_open)} tone={RISK_COLORS.High} sub="open past the official deadline" />
          <Kpi label="Resolution time (median)" value={d.avg_resolution_h_median != null ? hrs(d.avg_resolution_h_median) : "–"} sub={d.avg_resolution_h_mean != null ? `mean ${hrs(d.avg_resolution_h_mean)} (heavy tail)` : "needs outcomes"} />
          <Kpi label="AI automation rate" value={pct(d.automation_rate_high_tier)} sub="High-confidence tier share (see Model Lab)" />
        </div>
      )}
      <div className="grid lg:grid-cols-3 gap-4">
        <Card title="Complaint trends (predicted type per day)" className="lg:col-span-2">
          <ResponsiveContainer width="100%" height={260}>
            <AreaChart data={trend}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="date" fontSize={11} /><YAxis fontSize={11} /><Tooltip /><Legend />
              {types.map((t, i) => <Area key={t} type="monotone" dataKey={t} stackId="1" stroke={CHART[i % 8]} fill={CHART[i % 8]} fillOpacity={0.6} />)}
            </AreaChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Category distribution (predicted)">
          <ResponsiveContainer width="100%" height={260}>
            <PieChart>
              <Pie data={pie} dataKey="value" nameKey="name" outerRadius={90} innerRadius={45}>{pie.map((_, i) => <Cell key={i} fill={CHART[i % 8]} />)}</Pie>
              <Tooltip /><Legend wrapperStyle={{ fontSize: 11 }} />
            </PieChart>
          </ResponsiveContainer>
        </Card>
      </div>
      <div className="grid lg:grid-cols-2 gap-4">
        <Card title="Deadline-breach heatmap (mean predicted probability, division × weekday, %)">
          {!heat ? <Loading /> : (
            <div className="overflow-auto">
              <table className="text-xs">
                <thead><tr><th></th>{heat.cols.map((c: string) => <th key={c} className="px-2 py-1 font-medium">{c}</th>)}</tr></thead>
                <tbody>
                  {heat.rows.map((r: string, i: number) => (
                    <tr key={r}>
                      <td className="pr-2 py-0.5 text-neutral-600 whitespace-nowrap">{r}</td>
                      {heat.predicted[i].map((v: number, j: number) => (
                        <td key={j} className="w-12 h-6 text-center" title={`${r} ${heat.cols[j]}: ${pct(v)}`}
                          style={{ background: v == null ? "#f4f4f5" : `rgba(220,38,38,${0.08 + 0.85 * v / maxv})`, color: v / maxv > 0.6 ? "#fff" : "#171717" }}>
                          {v == null ? "" : (v * 100).toFixed(0)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <Card title="Resolution efficiency by complaint type (median hours)">
          {!ef.data ? <Loading /> : (
            <ResponsiveContainer width="100%" height={280}>
              <BarChart data={ef.data} layout="vertical" margin={{ left: 80 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis type="number" fontSize={11} /><YAxis type="category" dataKey="pred_type" fontSize={11} width={150} /><Tooltip /><Legend />
                <Bar dataKey="pred_median_h" name="Predicted median h" fill="#0f766e" />
                {ef.data.some((r: any) => r.actual_median_h != null) && <Bar dataKey="actual_median_h" name="Actual median h" fill="#3b6ea8" />}
              </BarChart>
            </ResponsiveContainer>
          )}
        </Card>
      </div>
      <Card title="Suspected local outage clusters (largest first)">
        {!cl.data ? <Loading /> : (<>
          <table className="t">
            <thead><tr><th>Cluster</th><th>Sub-division</th><th>Division</th><th>Start</th><th>Complaints</th><th>Sections</th><th>Intensity /h</th><th>Outage probability</th><th>Status</th></tr></thead>
            <tbody>
              {cl.data.clusters.slice(0, 8).map((c: any) => (
                <tr key={c.cluster_id}><td>{c.cluster_id}</td><td>{c.sub_division}</td><td>{c.division}</td><td>{c.start.slice(0, 16)}</td><td>{c.complaints}</td>
                  <td>{c.sections_affected}</td><td>{c.intensity_per_hour.toFixed(1)}</td><td>{pct(c.outage_probability, 0)}</td><td>{c.status}</td></tr>
              ))}
            </tbody>
          </table>
          <div className="text-xs text-neutral-500 mt-2">{cl.data.caveat}</div>
        </>)}
      </Card>
      {d?.live?.count > 0 && (
        <Card title={`Officer-entered complaints (${d.live.count})`}>
          <table className="t">
            <thead><tr><th>ID</th><th>Time</th><th>Section</th><th>Type</th><th>Priority</th><th>Risk</th><th>P(breach)</th></tr></thead>
            <tbody>
              {d.live.latest.map((r: any) => (
                <tr key={r.complaint_id}><td>{r.complaint_id}</td><td>{r.ts}</td><td>{r.section_name}</td><td>{r.pred_type}</td><td>{r.priority}</td><td>{r.risk}</td><td>{pct(r.p_breach, 0)}</td></tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </>
  );
}
