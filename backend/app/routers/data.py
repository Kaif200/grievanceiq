import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .. import config
from ..security import Principal, audit, current_user, require
from ..state import S, jsonable
from ml.official_rules import RULES

router = APIRouter(prefix="/api", tags=["data"])
DEFAULT_ASOF = {"val": "2026-01-20 12:00:00", "test": "2026-03-15 12:00:00"}


def _asof(period: str, asof: str | None) -> pd.Timestamp:
    if asof:
        try:
            return pd.Timestamp(asof)
        except Exception:
            raise HTTPException(422, "asof must be an ISO date-time")
    if period == "live" and len(S.live):
        return S.live.ts.max() + pd.Timedelta(minutes=1)
    return pd.Timestamp(DEFAULT_ASOF.get(period, config.REPLAY_ASOF))


def _period(p: str) -> str:
    if p not in ("val", "test", "live", "all"):
        raise HTTPException(422, "period must be val, test, live or all")
    return p


@router.get("/meta")
def meta(_: Principal = Depends(current_user)):
    h = S.hier
    tree = {}
    for c, d, s, sec in h.itertuples(index=False):
        tree.setdefault(c, {}).setdefault(d, {}).setdefault(s, []).append(sec)
    return {"hierarchy": tree, "sources": S.sources, "categories": S.categories, "segments": S.segments,
            "types": S.classes, "periods": {"val": "Validation replay (Dec 2025 - Jan 2026, outcomes known)",
                                            "test": "Hidden-test intake (Feb - Mar 2026, predictions only)",
                                            "live": "Officer-entered complaints (demo, labelled synthetic)"},
            "default_asof": DEFAULT_ASOF,
            "rules": {k: {"urban_hours": None if np.isnan(v[0]) else v[0], "rural_hours": None if np.isnan(v[1]) else v[1], "source_row": v[2]} for k, v in RULES.items()},
            "notice": "Location names are masked codes from the official data; no coordinates exist, so maps are coded-area views."}


@router.get("/dashboard/summary")
def summary(period: str = "val", asof: str | None = None, _: Principal = Depends(current_user)):
    period = _period(period)
    d = S.frame(period)
    t = _asof(period, asof)
    dd = S.with_dynamic(d, t) if len(d) else d
    br = S.report["breach"]
    out = {"period": period, "asof": str(t), "total_in_period": int(len(d)), "submitted_by_asof": int(len(dd))}
    if len(dd):
        op = dd[dd.is_open]
        out.update({
            "open": int(len(op)), "resolved_or_closed": int(len(dd) - len(op)),
            "open_basis": dd.open_basis.iloc[0],
            "high_risk_open": int(op.risk_dyn.isin(["High", "Critical"]).sum()),
            "safety_critical_open": int(op.safety_flag.sum()), "overdue_open": int(op.overdue.sum()),
        })
    out["predicted_breaches"] = int((d.p_breach >= br["flag_threshold"]).sum()) if len(d) else 0
    out["safety_flagged_total"] = int(d.safety_flag.sum()) if len(d) else 0
    out["automation_rate_high_tier"] = float((d.tier == "High").mean()) if len(d) else 0.0
    out["tier_counts"] = d.tier.value_counts().to_dict() if len(d) else {}
    if period == "val" and "actual_hours" in d:
        cl = d[d.actual_hours.notna() & (d.status.isin(["Notification Closed", "Notification Process Complete"]))]
        out["avg_resolution_h_mean"] = float(cl.actual_hours.mean()); out["avg_resolution_h_median"] = float(cl.actual_hours.median())
    lv = S.live
    out["live"] = {"count": int(len(lv)), "high_risk": int(lv.risk.isin(["High", "Critical"]).sum()) if len(lv) else 0,
                   "safety": int(lv.safety_flag.sum()) if len(lv) else 0,
                   "latest": jsonable(lv.sort_values("ts", ascending=False).head(5)[["complaint_id", "ts", "section_name", "pred_type", "priority", "risk", "p_breach"]]) if len(lv) else []}
    return out


@router.get("/dashboard/trends")
def trends(period: str = "val", _: Principal = Depends(current_user)):
    d = S.frame(_period(period))
    g = d.assign(date=d.ts.dt.strftime("%Y-%m-%d")).groupby(["date", "pred_type"]).size().unstack(fill_value=0)
    out = {"dates": g.index.tolist(), "series": {c: g[c].tolist() for c in g.columns}}
    out["breach_rate_pred"] = d.assign(date=d.ts.dt.strftime("%Y-%m-%d")).groupby("date").p_breach.mean().round(4).tolist()
    return out


@router.get("/dashboard/categories")
def categories(period: str = "val", _: Principal = Depends(current_user)):
    d = S.frame(_period(period))
    res = {"predicted": d.pred_type.value_counts().to_dict()}
    if "true_type" in d and d.true_type.notna().any():
        res["actual"] = d.true_type.value_counts().to_dict()
    res["subtypes_predicted"] = d.pred_sub.value_counts().to_dict()
    res["by_source"] = d.source.value_counts().to_dict()
    return res


@router.get("/dashboard/heatmap")
def heatmap(period: str = "val", _: Principal = Depends(current_user)):
    d = S.frame(_period(period)).copy()
    d["dow"] = d.ts.dt.day_of_week
    p = d.pivot_table(index="division_name", columns="dow", values="p_breach", aggfunc="mean")
    res = {"rows": p.index.tolist(), "cols": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
           "predicted": np.round(p.reindex(columns=range(7)).to_numpy(), 4).tolist()}
    if "breach_true" in d and (d.breach_true >= 0).any():
        k = d[d.breach_true >= 0].pivot_table(index="division_name", columns="dow", values="breach_true", aggfunc="mean")
        res["actual"] = np.round(k.reindex(index=p.index, columns=range(7)).to_numpy(), 4).tolist()
    return res


@router.get("/dashboard/efficiency")
def efficiency(period: str = "val", _: Principal = Depends(current_user)):
    d = S.frame(_period(period))
    g = d.groupby("pred_type").agg(n=("complaint_id", "size"), pred_median_h=("hours_pred", "median"), p_breach=("p_breach", "mean"))
    if "actual_hours" in d and d.actual_hours.notna().any():
        a = d[d.actual_hours.notna()].groupby("true_type").agg(actual_median_h=("actual_hours", "median"))
        g = g.join(a)
        k = d[d.breach_true >= 0].groupby("true_type").agg(deadline_compliance=("breach_true", lambda s: 1 - s.mean()))
        g = g.join(k)
    return jsonable(g.round(3).reset_index())


COLS = ["complaint_id", "ts", "source", "circle_name", "division_name", "sub_division_name", "section_name", "segment_rural_urban",
        "category", "pred_type", "type_conf", "pred_sub", "office", "hours_pred", "deadline_h", "p_breach", "risk", "priority", "tier",
        "safety_flag", "p_emergency", "dup_prob", "cluster_id", "escalation_score", "period"]


@router.get("/complaints")
def complaints(period: str = "val", asof: str | None = None, q: str = "", type: str = "", priority: str = "", tier: str = "",
               risk: str = "", safety: bool | None = None, open_only: bool = False, sort: str = "p_breach", order: str = "desc",
               page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=200), _: Principal = Depends(current_user)):
    period = _period(period)
    d = S.frame(period)
    t = _asof(period, asof)
    d = S.with_dynamic(d, t)
    if open_only:
        d = d[d.is_open]
    if q:
        ql = q.strip().lower()[:40]
        d = d[d.complaint_id.str.lower().str.startswith(ql) | d.section_name.str.lower().str.contains(ql, regex=False) |
              d.sub_division_name.str.lower().str.contains(ql, regex=False) | d.division_name.str.lower().str.contains(ql, regex=False)]
    for col, v in (("pred_type", type), ("priority", priority), ("tier", tier), ("risk_dyn", risk)):
        if v:
            d = d[d[col] == v]
    if safety is not None:
        d = d[d.safety_flag == safety]
    if sort not in d.columns:
        sort = "p_breach"
    d = d.sort_values(sort, ascending=(order == "asc"), na_position="last")
    total = len(d)
    cols = COLS + ["elapsed_h", "remaining_h", "p_breach_dyn", "risk_dyn", "is_open", "overdue"]
    rows = d.iloc[(page - 1) * size: page * size][[c for c in cols if c in d.columns]]
    return {"total": int(total), "page": page, "size": size, "asof": str(t), "rows": jsonable(rows)}


def _context(row: pd.Series, hours=48):
    pool = S.frame("all")
    m = (pool.ts < row.ts) & (pool.ts >= row.ts - pd.Timedelta(hours=hours)) & (pool.circle_name == row.circle_name)
    return pool[m][S.intake_cols]


def explain_row(row: pd.Series):
    sc = S.get_scorer()
    one = pd.DataFrame([row[S.intake_cols].to_dict()])
    X = sc.features(one, _context(row))
    ti = S.classes.index(row.pred_type)
    return sc.explain(X, ti)


@router.get("/complaints/{cid}")
def complaint_detail(cid: str, request: Request, asof: str | None = None, p: Principal = Depends(current_user)):
    pool = S.frame("all")
    r = pool[pool.complaint_id == cid]
    if r.empty:
        raise HTTPException(404, "Complaint not found")
    row = r.iloc[0]
    t = _asof(row.period, asof)
    dyn = S.with_dynamic(r, t) if row.ts <= t else None
    reasons = explain_row(row)
    texts = []
    for f in reasons["type"][:3]:
        texts.append(f"{f['label']} ({f['value']}) {f['direction']} the likelihood of '{row.pred_type}'.")
    for f in reasons["hours"][:2]:
        texts.append(f"{f['label']} ({f['value']}) {'lengthens' if f['contribution'] > 0 else 'shortens'} the estimated resolution time.")
    if dyn is not None and len(dyn) and not np.isnan(dyn.iloc[0].remaining_h):
        x = dyn.iloc[0]
        texts.append(f"Deadline is {x.deadline_h:.0f} h; {x.elapsed_h:.1f} h have elapsed at {t:%d %b %H:%M}, so breach risk is now {x.p_breach_dyn:.0%}.")
    if row.get("dup_prob", 0) and row.dup_prob >= 0.5:
        texts.append(f"Looks like a repeat of {row.dup_of} (same section, same predicted type, close in time).")
    clusters = [c for k in ("val", "test") for c in S.clusters[k] if cid in c["complaint_ids"]]
    audit(p, "view_complaint", request, cid)
    cols = [c for c in row.index if not c.startswith("p_") or c in ("p_breach", "p_emergency")]
    detail = jsonable(pd.DataFrame([row[cols]]))[0]
    probs = {S.classes[j]: float(row[f"p_{j}"]) for j in range(len(S.classes))}
    return {"complaint": detail, "type_probabilities": probs, "dynamic": jsonable(dyn.iloc[:1])[0] if dyn is not None and len(dyn) else None,
            "explanation": reasons, "explanation_text": texts, "clusters": [{k: v for k, v in c.items() if k != "complaint_ids"} for c in clusters],
            "caveat": "Reasons describe associations the model learned from historical data; they are not proven causes.",
            "human_control": "All recommendations require officer confirmation; nothing is reassigned or closed automatically."}


@router.get("/safety")
def safety(period: str = "val", asof: str | None = None, _: Principal = Depends(current_user)):
    period = _period(period)
    t = _asof(period, asof)
    d = S.with_dynamic(S.frame(period), t)
    sf = d[d.safety_flag & d.is_open].sort_values("p_emergency", ascending=False).head(100)
    hb = d[d.is_open & d.risk_dyn.isin(["High", "Critical"]) & ~d.safety_flag].sort_values("p_breach_dyn", ascending=False).head(100)
    review = d[d.is_open & ((d.tier == "Safety review") | ((d.tier == "Low") & d.risk_dyn.isin(["High", "Critical"])))].head(100)
    esc = d[d.is_open].sort_values("escalation_score", ascending=False).head(50)
    cols = ["complaint_id", "ts", "section_name", "division_name", "pred_type", "type_conf", "p_emergency", "p_breach_dyn", "risk_dyn", "remaining_h", "priority", "tier", "escalation_score"]
    sm = S.report["safety"]
    return {"asof": str(t), "safety_report": sm, "counts": {"safety_open": int((d.safety_flag & d.is_open).sum()), "high_risk_open": int((d.is_open & d.risk_dyn.isin(['High', 'Critical'])).sum()),
                                                          "needs_human_review": int(len(review)), "escalation_alerts": int((d.is_open & (d.escalation_score >= 0.6)).sum())},
            "safety": jsonable(sf[cols]), "high_risk": jsonable(hb[cols]), "review": jsonable(review[cols]), "escalations": jsonable(esc[cols]),
            "note": "Escalation score is a transparent heuristic (the data has no escalation labels). Low model confidence never suppresses a safety flag."}


@router.get("/geo")
def geo(period: str = "val", level: str = "division", asof: str | None = None, _: Principal = Depends(current_user)):
    period = _period(period)
    col = {"circle": "circle_name", "division": "division_name", "sub_division": "sub_division_name", "section": "section_name"}.get(level)
    if not col:
        raise HTTPException(422, "level must be circle, division, sub_division or section")
    t = _asof(period, asof)
    d = S.with_dynamic(S.frame(period), t)
    g = d.groupby(col).agg(complaints=("complaint_id", "size"), open=("is_open", "sum"), mean_p_breach=("p_breach", "mean"),
                           safety=("safety_flag", "sum"), overdue=("overdue", "sum"), mean_pred_hours=("hours_pred", "median"))
    area = d[d.pred_type == "No Power Supply-Area"].groupby(col).size().rename("area_outage_complaints")
    g = g.join(area).fillna(0)
    mix = d.groupby([col, "pred_type"]).size().unstack(fill_value=0)
    g["parent"] = d.groupby(col)[{"circle_name": "circle_name", "division_name": "circle_name", "sub_division_name": "division_name", "section_name": "sub_division_name"}[col]].first()
    rec = []
    for k, r in g.reset_index().iterrows():
        rec.append({**{kk: (None if pd.isna(v) else (float(v) if isinstance(v, (np.floating, float)) else (int(v) if isinstance(v, (np.integer, int)) else v))) for kk, v in r.items()},
                    "name": r[col], "mix": {c: int(mix.loc[r[col], c]) for c in mix.columns}})
    cl = S.clusters.get(period, [])
    return {"level": level, "asof": str(t), "areas": rec, "clusters": [{k: v for k, v in c.items() if k != "complaint_ids"} for c in cl],
            "note": "Masked codes only - no coordinates exist, so this is a coded-area view, not a map of real locations."}


@router.get("/offices")
def offices(period: str = "val", asof: str | None = None, level: str = "section", _: Principal = Depends(current_user)):
    period = _period(period)
    t = _asof(period, asof)
    d = S.with_dynamic(S.frame(period), t)
    col = {"section": "section_name", "division": "division_name", "sub_division": "sub_division_name"}.get(level, "section_name")
    g = d.groupby(col).agg(assigned=("complaint_id", "size"), pending=("is_open", "sum"), high_priority=("priority", lambda s: int(s.isin(["P1", "P2"]).sum())),
                           overdue=("overdue", "sum"), predicted_workload_h=("hours_pred", "sum"), mean_p_breach=("p_breach", "mean"))
    if period == "val" and "actual_hours" in d:
        cl = d[d.actual_hours.notna()]
        g = g.join(cl.groupby(col).actual_hours.median().rename("median_actual_h"))
        g = g.join(d[d.breach_true >= 0].groupby(col).breach_true.agg(lambda s: 1 - s.mean()).rename("deadline_compliance"))
    g["pred_median_h"] = d.groupby(col).hours_pred.median()
    cat = d.groupby([col, "pred_type"]).size().unstack(fill_value=0)
    g = g.reset_index()
    g["category_mix"] = [{c: int(cat.loc[n, c]) for c in cat.columns} for n in g[col]]
    g = g.sort_values("overdue", ascending=False)
    recs = []
    top = g.head(5)
    for r in top.itertuples():
        if r.overdue > 0:
            recs.append(f"{getattr(r, col)}: {int(r.overdue)} open complaints already past their deadline and {int(r.pending)} open overall. Supervisor may consider extra field support (suggestion only; nothing is reassigned automatically).")
    split = d.groupby("office").size().to_dict()
    return {"level": level, "asof": str(t), "offices": jsonable(g.rename(columns={col: "name"}).head(300)), "recommendations": recs, "office_split": split,
            "note": "96% of complaints resolve at the Section Office, so workload is shown per section / sub-division / division. Recommendations need supervisor authorisation."}


@router.get("/clusters")
def clusters(period: str = "val", _: Principal = Depends(current_user)):
    cl = [{k: v for k, v in c.items() if k != "complaint_ids"} for c in S.clusters.get(_period(period) if period != "live" else "test", [])]
    return {"clusters": sorted(cl, key=lambda c: -c["complaints"])[:200], "method": S.report["clusters"]["method"], "caveat": S.report["clusters"]["caveat"]}


@router.get("/models/report")
def model_report(_: Principal = Depends(current_user)):
    return S.report
