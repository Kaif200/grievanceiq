import { useState } from "react";
import { useApp } from "../auth";
import { useApi } from "../hooks";
import { api } from "../api";
import { Badge, Card, ErrorBox, Loading } from "../components/ui";

export default function Review() {
  const { user } = useApp();
  const [tick, setTick] = useState(0); const [status, setStatus] = useState("pending"); const [err, setErr] = useState<any>(null);
  const fb = useApi(`/api/feedback?status=${status}`, [tick]);
  const audit = useApi(user.role === "admin" ? "/api/audit?limit=100" : null, [tick]);
  const canReview = ["admin", "supervisor"].includes(user.role);
  const decide = async (id: number, decision: string) => {
    try { setErr(null); await api(`/api/feedback/${id}/review`, { body: { decision, note: "" } }); setTick(t => t + 1); } catch (e) { setErr(e); }
  };
  const col: any = { pending: "#b7791f", approved: "#16a34a", rejected: "#dc2626" };
  return (
    <>
      <h1 className="text-[28px] leading-tight font-medium">Review and audit</h1>
      <div className="text-sm text-neutral-500">Officer corrections are stored with the AI's original recommendation. Only supervisor-approved items may be used for retraining, and a supervisor cannot approve their own entry.</div>
      <ErrorBox e={err} />
      <Card title="Officer feedback" right={<select className="inp !w-auto" value={status} onChange={e => setStatus(e.target.value)}><option value="pending">Pending</option><option value="approved">Approved</option><option value="rejected">Rejected</option><option value="">All</option></select>}>
        {!fb.data ? <Loading /> : (
          <div className="overflow-auto max-h-[50vh]"><table className="t">
            <thead><tr><th>#</th><th>Complaint</th><th>Action</th><th>Value</th><th>AI had recommended</th><th>By</th><th>Status</th>{canReview && <th></th>}</tr></thead>
            <tbody>{fb.data.map((f: any) => <tr key={f.id}><td>{f.id}</td><td>{f.complaint_id}</td><td>{f.kind}</td><td>{f.value || "–"}</td>
              <td className="text-xs">{f.model_snapshot?.pred_type} · {f.model_snapshot?.office} · {f.model_snapshot?.priority}</td><td>{f.created_by}</td><td><Badge text={f.status} color={col[f.status]} /></td>
              {canReview && <td>{f.status === "pending" && <span className="flex gap-1"><button className="btn btn-teal !py-1" onClick={() => decide(f.id, "approved")}>Approve</button><button className="btn btn-ghost !py-1" onClick={() => decide(f.id, "rejected")}>Reject</button></span>}</td>}</tr>)}
              {!fb.data.length && <tr><td colSpan={8} className="text-neutral-500">No feedback yet. Open a complaint and use "Officer action".</td></tr>}</tbody>
          </table></div>)}
      </Card>
      {user.role === "admin" && (
        <Card title="Audit log (latest 100)">
          {!audit.data ? <Loading /> : <div className="overflow-auto max-h-[40vh]"><table className="t"><thead><tr><th>Time</th><th>User</th><th>Role</th><th>Action</th><th>Target</th><th>IP</th></tr></thead>
            <tbody>{audit.data.map((a: any, i: number) => <tr key={i}><td>{a.at.slice(0, 19).replace("T", " ")}</td><td>{a.user}</td><td>{a.role}</td><td>{a.action}</td><td>{a.target}</td><td>{a.ip}</td></tr>)}</tbody></table></div>}
        </Card>)}
    </>
  );
}
