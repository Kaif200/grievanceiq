import { useState } from "react";
import { useApp } from "../auth";
import { useApi } from "../hooks";
import { qs } from "../api";
import { Banner, Card, ErrorBox, Kpi, Loading, PriBadge, RiskBadge, hrs, num, pct, RISK_COLORS } from "../components/ui";
import { ComplaintPanel } from "./Complaints";

function List({ rows, onPick }: { rows: any[]; onPick: (id: string) => void }) {
  if (!rows.length) return <div className="text-sm text-neutral-500">Nothing in this queue at the simulated clock.</div>;
  return (
    <div className="overflow-auto max-h-[320px]">
      <table className="t">
        <thead><tr><th>ID</th><th>Submitted</th><th>Section</th><th>Type</th><th>p(Emergency)</th><th>Live breach risk</th><th>Time left</th><th>Priority</th></tr></thead>
        <tbody>
          {rows.map(r => (
            <tr key={r.complaint_id} className="row" onClick={() => onPick(r.complaint_id)}>
              <td className="font-medium">{r.complaint_id}</td><td>{r.ts?.slice(0, 16)}</td><td>{r.section_name}</td><td>{r.pred_type}</td><td>{pct(r.p_emergency, 1)}</td>
              <td>{pct(r.p_breach_dyn, 0)} <RiskBadge v={r.risk_dyn} /></td><td>{r.remaining_h != null ? (r.remaining_h < 0 ? <span className="text-red-600 font-medium">overdue {hrs(-r.remaining_h)}</span> : hrs(r.remaining_h)) : "–"}</td><td><PriBadge v={r.priority} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Safety() {
  const { scope } = useApp();
  const d = useApi(`/api/safety?${qs({ period: scope.period, asof: scope.asof })}`);
  const [sel, setSel] = useState<string | null>(null);
  const x = d.data;
  return (
    <>
      <h1 className="text-[28px] leading-tight font-medium">Safety and urgency</h1>
      <ErrorBox e={d.error} />
      {!x ? <Loading /> : (<>
        <Banner tone="red"><b>Safety rule:</b> low model confidence never suppresses a flag. Emergency-like or uncertain cases go to immediate human review. Dispatch decisions are made by people.</Banner>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <Kpi label="Safety-flagged open" value={num(x.counts.safety_open)} tone={RISK_COLORS.Critical} />
          <Kpi label="High-risk deadline breaches" value={num(x.counts.high_risk_open)} tone={RISK_COLORS.High} />
          <Kpi label="Needing immediate review" value={num(x.counts.needs_human_review)} tone={RISK_COLORS.Medium} />
          <Kpi label="Escalation alerts (score ≥ 0.6)" value={num(x.counts.escalation_alerts)} />
        </div>
        <Card title="Safety-critical recall monitoring (validation)">
          <div className="text-sm">Policy: {x.safety_report.policy}. Measured on validation even days: Emergency recall <b>{pct(x.safety_report.recall_even)}</b> at a review load of <b>{pct(x.safety_report.flagged_share_even)}</b> of complaints (argmax alone: {pct(x.safety_report.emergency_recall_argmax_even)}).</div>
          <div className="flex gap-3 flex-wrap mt-2 text-xs">{x.safety_report.recall_vs_review_load.map((r: any) => <div key={r.flag_rate} className="bg-neutral-100 rounded px-2 py-1">review {pct(r.flag_rate, 0)} → recall {pct(r.recall, 0)}</div>)}</div>
          <div className="text-xs text-neutral-500 mt-2">{x.safety_report.caveat}</div>
        </Card>
        <Card title="Safety-critical complaints (open)"><List rows={x.safety} onPick={setSel} /></Card>
        <Card title="High-risk deadline breaches (open, not safety-flagged)"><List rows={x.high_risk} onPick={setSel} /></Card>
        <Card title="Requiring immediate human review"><List rows={x.review} onPick={setSel} /></Card>
        <Card title="Escalation alerts"><List rows={x.escalations} onPick={setSel} /><div className="text-xs text-neutral-500 mt-2">{x.note}</div></Card>
      </>)}
      {sel && <ComplaintPanel id={sel} onClose={() => setSel(null)} />}
    </>
  );
}
