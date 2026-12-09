import { useState } from "react";
import { useApp } from "../auth";
import { useApi } from "../hooks";
import { api, qs } from "../api";
import { Badge, Card, ErrorBox, Loading, PriBadge, RiskBadge, hrs, pct } from "../components/ui";

const FB = [["accept", "Accept AI recommendation"], ["correct_type", "Correct complaint type"], ["override_priority", "Override priority"],
  ["change_office", "Change office"], ["confirm_duplicate", "Confirm duplicate"], ["confirm_cluster", "Confirm outage cluster"], ["record_outcome", "Record actual outcome"]];

export function ComplaintPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const { scope, user } = useApp();
  const d = useApi(`/api/complaints/${id}?${qs({ asof: scope.asof })}`, [id]);
  const meta = useApi("/api/meta");
  const [kind, setKind] = useState("accept"); const [value, setValue] = useState(""); const [note, setNote] = useState(""); const [msg, setMsg] = useState("");
  const send = async () => {
    try { const r = await api("/api/feedback", { body: { complaint_id: id, kind, value, note } }); setMsg(r.message); } catch (e: any) { setMsg(e.message); }
  };
  const c = d.data?.complaint;
  const canAct = user.role !== "analyst";
  return (
    <div className="fixed inset-0 z-30 flex justify-end bg-black/30" onClick={onClose}>
      <div className="w-[560px] max-w-full h-full bg-white overflow-auto p-5 space-y-4" onClick={e => e.stopPropagation()}>
        <div className="flex items-center justify-between"><h2 className="text-lg font-medium">Complaint {id}</h2><button className="btn btn-ghost" onClick={onClose}>Close</button></div>
        <ErrorBox e={d.error} />
        {!c ? <Loading what="intelligence" /> : (<>
          <div className="grid grid-cols-2 gap-2 text-sm">
            <div><span className="text-neutral-500">Channel</span><div className="font-medium">{c.source}</div></div>
            <div><span className="text-neutral-500">Submitted</span><div className="font-medium">{c.ts}</div></div>
            <div><span className="text-neutral-500">Location</span><div className="font-medium">{c.circle_name} / {c.division_name} / {c.sub_division_name} / {c.section_name}</div></div>
            <div><span className="text-neutral-500">Consumer category</span><div className="font-medium">{c.category} · {c.segment_rural_urban}</div></div>
          </div>
          <Card title="AI recommendation">
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div>Type<div className="font-medium">{c.pred_type}</div><div className="text-xs text-neutral-500">confidence {pct(c.type_conf, 0)} · alt {c.alt_type} {pct(c.alt_type_conf, 0)}</div></div>
              <div>Sub-type<div className="font-medium">{c.pred_sub}</div></div>
              <div>Recommended office<div className="font-medium">{c.office}</div></div>
              <div>Expected resolution<div className="font-medium">{hrs(c.hours_pred)}</div><div className="text-xs text-neutral-500">80% interval {hrs(c.hours_lo)} – {hrs(c.hours_hi)}</div></div>
              <div>Deadline<div className="font-medium">{c.deadline_h != null ? hrs(c.deadline_h) : "No rule (priority handling)"}</div></div>
              <div>Breach probability<div className="font-medium">{pct(c.p_breach, 0)} <RiskBadge v={c.risk} /></div></div>
              <div>Priority<div><PriBadge v={c.priority} /> <Badge text={c.tier} color="#475569" /></div></div>
              <div>Safety<div className="font-medium">{c.safety_flag ? "FLAGGED for priority human review" : "Not flagged"}</div></div>
            </div>
            {d.data.dynamic && d.data.dynamic.p_breach_dyn != null && <div className="mt-3 text-sm bg-neutral-50 rounded p-2">At the simulated clock: {d.data.dynamic.elapsed_h.toFixed(1)} h elapsed, {d.data.dynamic.remaining_h.toFixed(1)} h remaining → live breach risk <b>{pct(d.data.dynamic.p_breach_dyn, 0)}</b> <RiskBadge v={d.data.dynamic.risk_dyn} /></div>}
          </Card>
          <Card title="Why? (explanation)">
            <ul className="list-disc pl-5 text-sm space-y-1">{d.data.explanation_text.map((t: string, i: number) => <li key={i}>{t}</li>)}</ul>
            <div className="text-xs font-medium mt-3 mb-1">Strongest model factors (SHAP contributions, type)</div>
            {d.data.explanation.type.map((f: any) => (
              <div key={f.feature} className="flex items-center gap-2 text-xs mb-1"><div className="w-64 truncate" title={f.label}>{f.label}</div>
                <div className="flex-1 h-2 bg-neutral-100 rounded"><div className="h-2 rounded" style={{ width: `${Math.min(100, Math.abs(f.contribution) * 60)}%`, background: f.contribution > 0 ? "#0f766e" : "#94a3b8" }} /></div>
                <div className="w-14 text-right">{f.contribution > 0 ? "+" : ""}{f.contribution.toFixed(2)}</div></div>))}
            <div className="text-xs text-neutral-500 mt-2">{d.data.caveat}</div>
          </Card>
          {(c.dup_prob >= 0.3 || d.data.clusters.length > 0) && (
            <Card title="Duplicate and cluster checks">
              {c.dup_prob >= 0.3 && <div className="text-sm">Possible duplicate of <b>{c.dup_of}</b> (score {pct(c.dup_prob, 0)}). Records are linked for review, never deleted.</div>}
              {d.data.clusters.map((k: any) => <div key={k.cluster_id} className="text-sm mt-1">Part of <b>{k.cluster_id}</b>: {k.complaints} complaints in {k.sub_division}, outage probability {pct(k.outage_probability, 0)} — <i>{k.status}</i></div>)}
            </Card>)}
          {canAct && (
            <Card title="Officer action (audited)">
              <div className="space-y-2">
                <select className="inp" value={kind} onChange={e => setKind(e.target.value)}>{FB.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
                {kind === "correct_type" && <select className="inp" value={value} onChange={e => setValue(e.target.value)}><option value="">choose type…</option>{(meta.data?.types || []).map((t: string) => <option key={t}>{t}</option>)}</select>}
                {kind === "override_priority" && <select className="inp" value={value} onChange={e => setValue(e.target.value)}><option value="">choose…</option>{["P1", "P2", "P3", "P4"].map(t => <option key={t}>{t}</option>)}</select>}
                {["change_office", "record_outcome"].includes(kind) && <input className="inp" placeholder={kind === "change_office" ? "office" : "actual outcome / hours"} value={value} onChange={e => setValue(e.target.value)} />}
                <input className="inp" placeholder="Note (optional)" value={note} onChange={e => setNote(e.target.value)} />
                <button className="btn btn-teal" onClick={send}>Submit for supervisor approval</button>
                {msg && <div className="text-sm text-neutral-600">{msg}</div>}
              </div>
            </Card>)}
          <div className="text-xs text-neutral-500">{d.data.human_control}</div>
        </>)}
      </div>
    </div>
  );
}

export default function Complaints() {
  const { scope } = useApp();
  const [q, setQ] = useState(""); const [type, setType] = useState(""); const [priority, setPriority] = useState(""); const [tier, setTier] = useState("");
  const [openOnly, setOpenOnly] = useState(false); const [page, setPage] = useState(1); const [sort, setSort] = useState("p_breach"); const [sel, setSel] = useState<string | null>(null);
  const meta = useApi("/api/meta");
  const path = `/api/complaints?${qs({ period: scope.period, asof: scope.asof, q, type, priority, tier, open_only: openOnly || "", page, size: 25, sort })}`;
  const r = useApi(path);
  const th = (key: string, label: string) => <th className="cursor-pointer" onClick={() => { setSort(key); setPage(1); }}>{label}{sort === key ? " ▾" : ""}</th>;
  return (
    <>
      <h1 className="text-[28px] leading-tight font-medium">Complaint intelligence</h1>
      <Card>
        <div className="grid grid-cols-2 lg:grid-cols-6 gap-3 mb-3">
          <input className="inp col-span-2" placeholder="Search ID, section, sub-division, division…" value={q} onChange={e => { setQ(e.target.value); setPage(1); }} />
          <select className="inp" value={type} onChange={e => { setType(e.target.value); setPage(1); }}><option value="">All types</option>{(meta.data?.types || []).map((t: string) => <option key={t}>{t}</option>)}</select>
          <select className="inp" value={priority} onChange={e => { setPriority(e.target.value); setPage(1); }}><option value="">All priorities</option>{["P1", "P2", "P3", "P4"].map(t => <option key={t}>{t}</option>)}</select>
          <select className="inp" value={tier} onChange={e => { setTier(e.target.value); setPage(1); }}><option value="">All tiers</option>{["High", "Medium", "Low", "Safety review"].map(t => <option key={t}>{t}</option>)}</select>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={openOnly} onChange={e => { setOpenOnly(e.target.checked); setPage(1); }} />Open at clock only</label>
        </div>
        <ErrorBox e={r.error} />
        <div className="overflow-auto max-h-[62vh]">
          <table className="t">
            <thead><tr>{th("complaint_id", "Complaint ID")}{th("source", "Channel")}{th("ts", "Submitted")}<th>Location</th>{th("category", "Consumer cat.")}{th("pred_type", "Predicted type")}{th("pred_sub", "Sub-type")}<th>Office</th>{th("hours_pred", "Expected time")}{th("p_breach", "Breach prob.")}{th("priority", "Priority")}</tr></thead>
            <tbody>
              {(r.data?.rows || []).map((x: any) => (
                <tr key={x.complaint_id} className="row" onClick={() => setSel(x.complaint_id)}>
                  <td className="font-medium">{x.complaint_id}</td><td>{x.source}</td><td>{x.ts?.slice(0, 16)}</td><td>{x.division_name} · {x.section_name}</td><td>{x.category}</td>
                  <td>{x.pred_type} <span className="text-neutral-400">{pct(x.type_conf, 0)}</span></td><td>{x.pred_sub}</td><td>{x.office}</td><td>{hrs(x.hours_pred)}</td>
                  <td>{pct(x.p_breach_dyn ?? x.p_breach, 0)} <RiskBadge v={x.risk_dyn || x.risk} /></td><td><PriBadge v={x.priority} /> {x.safety_flag && <Badge text="SAFETY" color="#dc2626" />}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {r.loading && <Loading />}
        </div>
        <div className="flex items-center justify-between mt-3 text-sm">
          <div>{r.data ? `${r.data.total.toLocaleString()} complaints` : ""}</div>
          <div className="flex gap-2 items-center"><button className="btn btn-ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Prev</button><span>Page {page}</span><button className="btn btn-ghost" onClick={() => setPage(page + 1)}>Next</button></div>
        </div>
      </Card>
      {sel && <ComplaintPanel id={sel} onClose={() => setSel(null)} />}
    </>
  );
}
