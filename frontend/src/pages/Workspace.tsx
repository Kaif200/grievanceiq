import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApp } from "../auth";
import { useApi } from "../hooks";
import { api } from "../api";
import { Badge, Banner, Card, ErrorBox, Loading, PriBadge, RiskBadge, hrs, pct } from "../components/ui";

export default function Workspace() {
  const { user } = useApp();
  const meta = useApi("/api/meta");
  const m = meta.data;
  const [f, setF] = useState<any>({ source: "", submitted_at: "2026-02-10T18:30", circle: "", division: "", subdivision: "", section: "", segment: "", category: "" });
  const [res, setRes] = useState<any>(null); const [err, setErr] = useState<any>(null); const [busy, setBusy] = useState(false);
  if (!m) return <Loading what="form options" />;
  const tree = m.hierarchy;
  const divs = f.circle ? Object.keys(tree[f.circle] || {}) : [];
  const sdvs = f.circle && f.division ? Object.keys(tree[f.circle][f.division] || {}) : [];
  const secs = f.circle && f.division && f.subdivision ? tree[f.circle][f.division][f.subdivision] || [] : [];
  const ok = Object.values(f).every(v => v);
  const canSubmit = user.role !== "analyst";
  const run = async (submit: boolean) => {
    setBusy(true); setErr(null);
    try { setRes(await api("/api/predict", { body: { ...f, submit } })); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const set = (k: string, v: string, reset: string[] = []) => setF((p: any) => ({ ...p, [k]: v, ...Object.fromEntries(reset.map(r => [r, ""])) }));
  const P = res?.prediction;
  const probs = P ? Object.entries(P.type_probabilities).map(([name, v]: any) => ({ name: name.replace("No Power Supply-", "NPS-"), v })).sort((a: any, b: any) => b.v - a.v) : [];
  return (
    <>
      <h1 className="text-[28px] leading-tight font-medium">AI prediction workspace</h1>
      <div className="text-sm text-neutral-500">Enter intake details only. Everything else is predicted by the trained models. Nothing is dispatched or reassigned automatically.</div>
      <div className="grid lg:grid-cols-3 gap-4">
        <Card title="Complaint intake">
          <div className="space-y-3 text-sm">
            <label className="block">Channel<select className="inp" value={f.source} onChange={e => set("source", e.target.value)}><option value="">select…</option>{m.sources.map((s: string) => <option key={s}>{s}</option>)}</select></label>
            <label className="block">Submission date and time<input type="datetime-local" className="inp" value={f.submitted_at} onChange={e => set("submitted_at", e.target.value)} /></label>
            <label className="block">Circle<select className="inp" value={f.circle} onChange={e => set("circle", e.target.value, ["division", "subdivision", "section"])}><option value="">select…</option>{Object.keys(tree).map(s => <option key={s}>{s}</option>)}</select></label>
            <label className="block">Division<select className="inp" value={f.division} onChange={e => set("division", e.target.value, ["subdivision", "section"])}><option value="">select…</option>{divs.map(s => <option key={s}>{s}</option>)}</select></label>
            <label className="block">Sub-division<select className="inp" value={f.subdivision} onChange={e => set("subdivision", e.target.value, ["section"])}><option value="">select…</option>{sdvs.map(s => <option key={s}>{s}</option>)}</select></label>
            <label className="block">Section<select className="inp" value={f.section} onChange={e => set("section", e.target.value)}><option value="">select…</option>{secs.map((s: string) => <option key={s}>{s}</option>)}</select></label>
            <label className="block">Rural / urban<select className="inp" value={f.segment} onChange={e => set("segment", e.target.value)}><option value="">select…</option>{m.segments.map((s: string) => <option key={s}>{s}</option>)}</select></label>
            <label className="block">Tariff / consumer category<select className="inp" value={f.category} onChange={e => set("category", e.target.value)}><option value="">select…</option>{m.categories.map((s: string) => <option key={s}>{s}</option>)}</select></label>
            <div className="flex gap-2 pt-1">
              <button className="btn" disabled={!ok || busy || !canSubmit} onClick={() => run(false)}>{busy ? "Predicting…" : "Predict"}</button>
              <button className="btn btn-teal" disabled={!ok || busy || !canSubmit} onClick={() => run(true)}>Predict &amp; log to dashboard</button>
            </div>
            {!canSubmit && <div className="text-xs text-neutral-500">Your role is read-only.</div>}
            <ErrorBox e={err} />
          </div>
        </Card>
        <div className="lg:col-span-2 space-y-4">
          {!res ? <Card><div className="text-sm text-neutral-500">Fill the form and press Predict. For a quick demo: pick any circle, a "Call Centre" channel and an evening time.</div></Card> : (<>
            {res.saved_as && <Banner tone="teal">Logged as <b>{res.saved_as}</b> (officer-entered demo record, separate from the official data). The Command Centre now includes it under "Officer-entered".</Banner>}
            <Card title="Recommendation">
              <div className="grid sm:grid-cols-3 gap-4 text-sm">
                <div>Complaint type<div className="font-medium text-base">{P.complaint_type}</div><div className="text-xs text-neutral-500">confidence {pct(P.type_confidence, 0)} · next: {P.alternative_type} {pct(P.alternative_confidence, 0)}</div></div>
                <div>Sub-type<div className="font-medium text-base">{P.sub_type}</div><div className="text-xs text-neutral-500">given type: {pct(P.sub_type_confidence, 0)}</div></div>
                <div>Recommended office<div className="font-medium text-base">{P.recommended_office}</div><div className="text-xs text-neutral-500">{P.office_reason}</div></div>
                <div>Resolution estimate<div className="font-medium text-base">{hrs(P.resolution_hours)}</div><div className="text-xs text-neutral-500">80% interval {hrs(P.resolution_interval_80pct[0])} – {hrs(P.resolution_interval_80pct[1])}<br />expected by {P.expected_completion?.slice(0, 16)}</div></div>
                <div>Deadline<div className="font-medium text-base">{P.deadline_hours != null ? hrs(P.deadline_hours) : "No rule"}</div><div className="text-xs text-neutral-500">{P.deadline_at ? `due ${P.deadline_at.slice(0, 16)} · ` : ""}{P.deadline_source}</div></div>
                <div>Breach probability<div className="font-medium text-base">{pct(P.breach_probability, 0)} <RiskBadge v={P.risk} /></div></div>
                <div>Priority<div><PriBadge v={P.priority} /> <Badge text={`Tier: ${P.tier}`} color="#475569" /></div></div>
                <div className="sm:col-span-2">Recommended intervention<div className="font-medium">{P.intervention}</div></div>
              </div>
              {P.safety_flag && <div className="mt-3"><Banner tone="red"><b>Safety flag:</b> p(Emergency) {pct(P.p_emergency, 1)}. Send for immediate human review regardless of model confidence.</Banner></div>}
            </Card>
            <div className="grid md:grid-cols-2 gap-4">
              <Card title="Type probabilities">
                <ResponsiveContainer width="100%" height={200}><BarChart data={probs} layout="vertical" margin={{ left: 40 }}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis type="number" domain={[0, 1]} fontSize={11} /><YAxis type="category" dataKey="name" fontSize={11} width={120} /><Tooltip formatter={(v: any) => pct(v)} /><Bar dataKey="v" fill="#0f766e" /></BarChart></ResponsiveContainer>
              </Card>
              <Card title="Dynamic risk as the deadline approaches">
                {res.dynamic_risk.length ? <ResponsiveContainer width="100%" height={200}><LineChart data={res.dynamic_risk}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="elapsed_h" fontSize={11} unit="h" /><YAxis domain={[0, 1]} fontSize={11} /><Tooltip formatter={(v: any) => pct(v)} /><Line dataKey="p_breach" stroke="#dc2626" strokeWidth={2} /></LineChart></ResponsiveContainer> : <div className="text-sm text-neutral-500">No deadline for this type.</div>}
                <div className="text-xs text-neutral-500">Risk if the complaint is still unresolved after the elapsed hours shown.</div>
              </Card>
            </div>
            <div className="grid md:grid-cols-2 gap-4">
              <Card title="Duplicate check">
                <div className="text-sm">Duplicate probability <b>{pct(res.duplicate_check.probability, 0)}</b>{res.duplicate_check.likely_duplicate_of && <> — possible repeat of <b>{res.duplicate_check.likely_duplicate_of}</b></>}</div>
                <div className="text-xs text-neutral-500 mt-1">{res.duplicate_check.note || "No similar complaint from this section in the previous 6 hours."}</div>
              </Card>
              <Card title="Outage cluster check">
                <div className="text-sm"><b>{res.outage_cluster_check.status}</b></div>
                <div className="text-xs text-neutral-500 mt-1">{res.outage_cluster_check.similar_recent_complaints} similar complaints in this sub-division in the last 2.5 h · outage probability {pct(res.outage_cluster_check.outage_probability, 0)}. {res.outage_cluster_check.note}</div>
              </Card>
            </div>
            <Card title="Explanation">
              <div className="grid md:grid-cols-2 gap-4 text-sm">
                <div><div className="font-medium mb-1">Why this complaint type</div>{res.explanation.type.map((x: any) => <div key={x.feature} className="mb-1">• {x.label} <span className="text-neutral-500">({String(x.value)})</span> {x.direction} the predicted type</div>)}</div>
                <div><div className="font-medium mb-1">Why this resolution time</div>{res.explanation.hours.map((x: any) => <div key={x.feature} className="mb-1">• {x.label} <span className="text-neutral-500">({String(x.value)})</span> {x.contribution > 0 ? "lengthens" : "shortens"} the estimate</div>)}</div>
              </div>
              <div className="text-xs text-neutral-500 mt-2">{res.caveat}</div>
            </Card>
            <Card title="Human approval">
              <ul className="list-disc pl-5 text-sm">{res.requires_human_approval.map((t: string) => <li key={t}>{t}</li>)}</ul>
            </Card>
          </>)}
        </div>
      </div>
    </>
  );
}
