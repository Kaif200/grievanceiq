import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApi } from "../hooks";
import { Banner, Card, ErrorBox, Kpi, Loading, hrs, num, pct } from "../components/ui";

export default function ModelLab() {
  const d = useApi("/api/models/report");
  const r = d.data;
  if (d.error) return <ErrorBox e={d.error} />;
  if (!r) return <Loading what="model report" />;
  const t = r.type, b = r.baseline_most_common_per_channel_area_category, cm: number[][] = t.confusion_matrix;
  const rowMax = cm.map(row => Math.max(1, row.reduce((a, c) => a + c, 0)));
  const imp = Object.entries(r.feature_importance_gain).map(([name, v]: any) => ({ name, v }));
  return (
    <>
      <h1 className="text-[28px] leading-tight font-medium">Model performance lab</h1>
      <Banner tone="red"><b>Validation results only.</b> {r.scope} The official hidden-test answers are held by the organisers; no hidden-test score is claimed anywhere in this application. {r.bundle_note}</Banner>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Kpi label="Type macro-F1 (validation)" value={t.macro_f1_even.toFixed(3)} sub={`baseline ${b.macro_f1_even.toFixed(3)} · accuracy ${pct(t.accuracy_even)}`} />
        <Kpi label="Office macro-F1" value={r.office.macro_f1_even.toFixed(3)} sub={`accuracy ${pct(r.office.accuracy_even)}`} />
        <Kpi label="Resolution-time MAE" value={hrs(r.resolution_time.mae_hours)} sub={`median-guess baseline ${hrs(r.resolution_time.baseline_global_median_mae)}`} />
        <Kpi label="Deadline-breach recall" value={pct(r.breach.recall_even)} sub={`false-flag rate ${pct(r.breach.false_flag_rate_even)} · AUC ${r.breach.auc_even.toFixed(3)}`} />
        <Kpi label="Safety-critical recall" value={pct(r.safety.recall_even)} sub={`review load ${pct(r.safety.flagged_share_even)}`} />
        <Kpi label="Safe automation rate" value={r.automation.auto_available ? pct(r.automation.auto_coverage_even) : "none"} sub={r.automation.auto_available ? `accuracy ${pct(r.automation.auto_accuracy_even)} at confidence ≥ ${r.automation.confidence_high}` : "no threshold reached 95% on validation"} />
        <Kpi label="Sub-type macro-F1" value={r.subtype.macro_f1_even.toFixed(3)} sub={`accuracy ${pct(r.subtype.accuracy_even)}`} />
        <Kpi label="Emergency recall (argmax only)" value={pct(r.safety.emergency_recall_argmax_even)} sub={`baseline ${pct(b.emergency_recall)}`} />
      </div>
      <div className="grid lg:grid-cols-2 gap-4">
        <Card title="Confusion matrix (validation, rows = actual, colour = share of row)">
          <div className="overflow-auto"><table className="text-xs">
            <thead><tr><th></th>{r.classes.map((c: string) => <th key={c} className="px-1 font-medium align-bottom" style={{ writingMode: "vertical-rl" }}>{c}</th>)}</tr></thead>
            <tbody>{cm.map((row, i) => <tr key={i}><td className="pr-2 whitespace-nowrap text-neutral-600">{r.classes[i]}</td>
              {row.map((v, j) => <td key={j} title={`${r.classes[i]} → ${r.classes[j]}: ${v}`} className="w-14 h-8 text-center" style={{ background: `rgba(14,165,164,${(v / rowMax[i]) * 0.9})`, color: v / rowMax[i] > 0.55 ? "#fff" : "#171717" }}>{v}</td>)}</tr>)}</tbody>
          </table></div>
        </Card>
        <Card title="Per-class performance (validation)">
          <table className="t"><thead><tr><th>Class</th><th>Precision</th><th>Recall</th><th>F1</th><th>Support</th></tr></thead>
            <tbody>{t.per_class.map((c: any) => <tr key={c.class}><td className="font-medium">{c.class}</td><td>{pct(c.precision, 0)}</td><td>{pct(c.recall, 0)}</td><td>{c.f1.toFixed(2)}</td><td>{num(c.support)}</td></tr>)}</tbody></table>
          <div className="text-xs text-neutral-500 mt-2">Rare classes (Emergency, Meter Reading) are the hard ones: they are a fraction of a percent of complaints and the data has no text.</div>
        </Card>
      </div>
      <div className="grid lg:grid-cols-2 gap-4">
        <Card title="Feature importance (gain, type model)">
          <ResponsiveContainer width="100%" height={320}><BarChart data={imp} layout="vertical" margin={{ left: 90 }}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis type="number" fontSize={10} /><YAxis type="category" dataKey="name" fontSize={10} width={130} /><Tooltip /><Bar dataKey="v" fill="#3b6ea8" /></BarChart></ResponsiveContainer>
        </Card>
        <Card title="Model comparison and baselines (validation)">
          <table className="t"><thead><tr><th>Method</th><th>Type macro-F1</th><th>Accuracy</th><th>Emergency recall</th></tr></thead><tbody>
            <tr><td>Baseline: most common type per channel × area × category</td><td>{b.macro_f1_even.toFixed(3)}</td><td>{pct(b.accuracy_even)}</td><td>{pct(b.emergency_recall)}</td></tr>
            <tr><td>LightGBM, plain argmax</td><td>{t.argmax_macro_f1_even.toFixed(3)}</td><td>–</td><td>{pct(r.safety.emergency_recall_argmax_even)}</td></tr>
            <tr><td><b>LightGBM + macro-F1-tuned thresholds (used)</b></td><td><b>{t.macro_f1_even.toFixed(3)}</b></td><td>{pct(t.accuracy_even)}</td><td>{pct(r.safety.recall_even)} (with safety policy)</td></tr>
            {(r.comparison || []).map((c: any) => <tr key={c.name}><td>{c.name}</td><td>{c.macro_f1.toFixed(3)}</td><td>{pct(c.accuracy)}</td><td>–</td></tr>)}
          </tbody></table>
          <div className="text-xs text-neutral-500 mt-2">{r.comparison ? "Comparison models were trained on a training subsample." : "Random Forest / CatBoost comparison not run in this build."}</div>
        </Card>
      </div>
      {r.subtype.per_subtype && (
        <Card title="Sub-type quality (validation, even days)">
          <div className="text-sm mb-2">
            Accuracy <b>{pct(r.subtype.accuracy_even)}</b> vs baseline {pct(r.subtype.baseline_accuracy_even)} (most common sub-type per channel × area × category) ·
            macro-F1 <b>{r.subtype.macro_f1_even.toFixed(3)}</b> vs {r.subtype.baseline_macro_f1_even.toFixed(3)} ·
            balanced accuracy (every sub-type counts equally) <b>{pct(r.subtype.balanced_accuracy_even)}</b>.
            Type balanced accuracy {pct(t.balanced_accuracy_even)}; average of type and sub-type balanced accuracy <b>{pct(t.average_of_type_and_subtype_balanced_accuracy_even)}</b>.
          </div>
          <table className="t"><thead><tr><th>Sub-type</th><th>Cases</th><th>Precision</th><th>Recall</th></tr></thead><tbody>
            {r.subtype.per_subtype.map((x: any) => <tr key={x.sub_type}><td>{x.sub_type}</td><td>{x.support.toLocaleString()}</td><td>{pct(x.precision, 0)}</td><td>{pct(x.recall, 0)}</td></tr>)}
          </tbody></table>
          <div className="text-xs text-neutral-500 mt-2">Voltage sub-types (Low Voltage, Voltage Fluctuation, High Voltage) and rare sub-types are hard to tell apart from intake details alone; treat their predictions as suggestions for an officer to confirm.</div>
        </Card>
      )}
      <Card title="Safe automation framework">
        <div className="text-sm space-y-1">
          <div>{r.automation.rule}</div>
          <div>Confidence thresholds — High: <b>{r.automation.confidence_high > 1.5 ? "not reached" : r.automation.confidence_high}</b> · Medium: <b>{r.automation.confidence_medium > 1.5 ? "not reached" : r.automation.confidence_medium}</b></div>
          <div>On validation even days: automatically handled {num(r.automation.auto_count_even)} ({pct(r.automation.auto_coverage_even)}), incorrect among them {num(r.automation.auto_incorrect_even)}; officer-confirm tier {pct(r.automation.medium_coverage_even)} (accuracy {pct(r.automation.medium_accuracy_even)}); manual review {num(r.automation.manual_review_even)}; safety review {num(r.automation.safety_review_even)}.</div>
          <div className="text-xs text-neutral-500">95% accuracy is only claimed where measured above. If no threshold reaches it, no case is shown as automatic.</div>
        </div>
      </Card>
      <div className="grid lg:grid-cols-2 gap-4">
        <Card title="Duplicate and outage-cluster detection">
          <div className="text-sm space-y-1"><div>{r.clusters.method}</div>
            <div>Validation clusters: {r.clusters.val_clusters}; complaints inside clusters that were truly area outages: {pct(r.clusters.val_share_truly_area_outage_inside_clusters)} vs {pct(r.clusters.val_share_truly_area_outage_outside)} outside.</div>
            <div>Duplicates: {r.duplicates.method}. Flagged {pct(r.duplicates.val_flagged_share)}; flagged pairs with the same true sub-type: {pct(r.duplicates.val_flagged_pairs_with_same_true_subtype)}.</div>
            <div className="text-xs text-neutral-500">{r.clusters.caveat} {r.duplicates.caveat}</div></div>
        </Card>
        <Card title="Deadline rules and breach model">
          <div className="text-sm space-y-1"><div>{r.breach.deadlines}</div>
            <div>Base breach rate {pct(r.breach.base_rate_val)} · Brier {r.breach.brier_even.toFixed(3)} · flag threshold {r.breach.flag_threshold.toFixed(2)} → recall {pct(r.breach.recall_even)}, precision {pct(r.breach.precision_even)}.</div>
            <div className="text-xs text-neutral-500">Resolution time: {r.resolution_time.note}</div></div>
        </Card>
      </div>
    </>
  );
}
