from datetime import datetime

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from scipy.stats import poisson

from ..db import LiveComplaint, SessionLocal
from ..security import Principal, audit, require
from ..state import S, dynamic_risk, jsonable, risk_label

router = APIRouter(prefix="/api", tags=["predict"])


class Intake(BaseModel):
    source: str = Field(max_length=60)
    submitted_at: datetime
    circle: str = Field(max_length=40)
    division: str = Field(max_length=60)
    subdivision: str = Field(max_length=80)
    section: str = Field(max_length=80)
    segment: str = Field(max_length=10)
    category: str = Field(max_length=40)
    submit: bool = False


def _validate(i: Intake):
    if i.source not in S.sources:
        raise HTTPException(422, "Unknown channel")
    if i.category not in S.categories:
        raise HTTPException(422, "Unknown consumer category")
    if i.segment not in S.segments:
        raise HTTPException(422, "Segment must be one of " + ", ".join(S.segments))
    h = S.hier
    if not ((h.circle_name == i.circle) & (h.division_name == i.division) & (h.sub_division_name == i.subdivision) & (h.section_name == i.section)).any():
        raise HTTPException(422, "Circle / division / sub-division / section combination does not exist")


def intervention(risk: str, safety: bool, tier: str) -> str:
    if safety:
        return "Safety review now: a person must triage this immediately; dispatch is a human decision."
    return {"Critical": "Escalate to the section in-charge now and confirm a crew is assigned.",
            "High": "Prioritise in today's queue and check progress at half the allowed time.",
            "Medium": "Monitor; review again when half of the allowed time has passed.",
            "Low": "Routine handling."}[risk]


@router.post("/predict")
def predict(i: Intake, request: Request, p: Principal = Depends(require("admin", "supervisor", "officer"))):
    _validate(i)
    sc = S.get_scorer()
    ts = pd.Timestamp(i.submitted_at)
    new_id = f"N{abs(hash((i.section, str(ts), p.username))) % 10**7:07d}"
    row = pd.DataFrame([{"complaint_id": new_id, "ts": ts, "source": i.source, "circle_name": i.circle, "division_name": i.division,
                         "sub_division_name": i.subdivision, "section_name": i.section, "segment_rural_urban": i.segment, "category": i.category}])
    pool = S.frame("all")
    near = pool[(pool.ts < ts) & (pool.ts >= ts - pd.Timedelta(hours=48)) & (pool.circle_name == i.circle)]
    out, X = sc.score(row, near[S.intake_cols])
    o = out.iloc[0]
    area_i = S.classes.index("No Power Supply-Area")
    expl = sc.explain(X, S.classes.index(o.pred_type))
    # duplicate check: same section, earlier, within 6 h
    prior = pool[(pool.section_name == i.section) & (pool.ts < ts) & (pool.ts >= ts - pd.Timedelta(hours=6))]
    dup = {"probability": 0.0, "likely_duplicate_of": None}
    if len(prior):
        dh = (ts - prior.ts).dt.total_seconds().to_numpy() / 3600
        sc_ = (prior.pred_type == o.pred_type).to_numpy() * np.sqrt(prior.type_conf.to_numpy() * o.type_conf) * np.exp(-dh / 2) * (0.6 + 0.4 * (prior.pred_sub == o.pred_sub).to_numpy())
        j = int(np.argmax(sc_))
        dup = {"probability": float(sc_[j]), "likely_duplicate_of": prior.complaint_id.iloc[j] if sc_[j] >= 0.3 else None,
               "note": "Linked for review only; the original record and ID are never deleted or merged automatically."}
    # emerging outage cluster check: area-outage-like complaints in the same sub-division in the last 2.5 h
    recent = pool[(pool.sub_division_name == i.subdivision) & (pool.ts < ts) & (pool.ts >= ts - pd.Timedelta(hours=2.5)) & (pool.get("p_area", pd.Series(0, index=pool.index)) >= 0.35)]
    n_prior = len(recent)
    sdv_hist = pool[pool.sub_division_name == i.subdivision]
    hrs = max((pool.ts.max() - pool.ts.min()).total_seconds() / 3600, 1)
    rate = float((sdv_hist.get("p_area", pd.Series(0, index=sdv_hist.index)) >= 0.35).sum()) / hrs
    is_cand = float(o[f"p_{area_i}"]) >= 0.35
    n_tot = n_prior + (1 if is_cand else 0)
    cluster = {"similar_recent_complaints": int(n_prior), "this_complaint_is_candidate": bool(is_cand),
               "outage_probability": float(1 - poisson.cdf(n_tot - 1, max(rate * 2.5, 1e-3))) if n_tot >= 1 else 0.0,
               "status": "Possible emerging outage (suspected, unverified)" if (is_cand and n_prior >= 4) else "No emerging cluster detected",
               "note": "A suspected cluster is never a verified outage; an officer must confirm it."}
    dl = float(o.deadline_h) if not np.isnan(o.deadline_h) else None
    dyn = []
    if dl:
        for f in (0, .25, .5, .75, 1.0):
            e = np.array([dl * f])
            pd_ = float(dynamic_risk(np.array([o.p_breach]), np.array([o.hours_lo]), np.array([o.hours_hi]), np.array([dl]), e)[0])
            dyn.append({"elapsed_h": round(dl * f, 2), "remaining_h": round(dl * (1 - f), 2), "p_breach": pd_, "risk": str(risk_label([pd_])[0])})
    needs = []
    if o.safety_flag: needs.append("Safety flag: priority human review regardless of confidence")
    if o.tier != "High": needs.append(f"Confidence tier '{o.tier}': officer confirmation required")
    if o.risk in ("High", "Critical"): needs.append("High breach risk: supervisor visibility")
    if dup["probability"] >= 0.5: needs.append("Possible duplicate: officer to confirm")
    if cluster["status"].startswith("Possible"): needs.append("Possible outage cluster: officer to confirm")
    res = {
        "synthetic_demo_notice": "Officer-entered intake. Predictions come from models trained on the official data; this entry is not official data.",
        "intake": {"channel": i.source, "submitted_at": str(ts), "circle": i.circle, "division": i.division, "sub_division": i.subdivision,
                   "section": i.section, "segment": i.segment, "category": i.category},
        "prediction": {"complaint_type": o.pred_type, "type_confidence": float(o.type_conf), "alternative_type": o.alt_type, "alternative_confidence": float(o.alt_type_conf),
                       "sub_type": o.pred_sub, "sub_type_confidence": float(o.sub_conf),
                       "type_probabilities": {S.classes[j]: float(o[f"p_{j}"]) for j in range(len(S.classes))},
                       "recommended_office": o.office, "office_confidence": float(o.type_conf),
                       "office_reason": f"Historically every '{o.pred_type}' complaint was resolved by the {o.office}.",
                       "resolution_hours": float(o.hours_pred), "resolution_interval_80pct": [float(o.hours_lo), float(o.hours_hi)],
                       "expected_completion": str(o.est_completion),
                       "deadline_hours": dl, "deadline_at": None if dl is None else str(o.deadline_at),
                       "deadline_source": "Official response-time rules (provisional sub-type mapping)" if dl else "No rule for this type: priority handling",
                       "breach_probability": float(o.p_breach), "risk": o.risk, "priority": o.priority, "tier": o.tier,
                       "safety_flag": bool(o.safety_flag), "p_emergency": float(o.p_emergency),
                       "intervention": intervention(o.risk, bool(o.safety_flag), o.tier)},
        "dynamic_risk": dyn, "duplicate_check": dup, "outage_cluster_check": cluster,
        "explanation": expl, "requires_human_approval": needs or ["High-confidence recommendation: eligible for automatic recommendation; no action is taken automatically"],
        "caveat": "Reasons are associations learned from historical data, not proven causes.",
    }
    if i.submit:
        with SessionLocal() as db:
            n = db.query(LiveComplaint).count() + 1
            cid = f"L{n:06d}"
            full = o.to_dict(); full.update(complaint_id=cid, ts=ts, source=i.source, circle_name=i.circle, division_name=i.division,
                                            sub_division_name=i.subdivision, section_name=i.section, segment_rural_urban=i.segment, category=i.category,
                                            period="live", p_area=float(o[f"p_{area_i}"]), cluster_id=-1, dup_prob=dup["probability"],
                                            dup_of=dup["likely_duplicate_of"] or "",
                                            escalation_score=float(np.clip(0.55 * o.p_breach + 0.25 * float(o.safety_flag) + 0.1 * (cluster["status"].startswith("Possible")) + 0.1 * (dup["probability"] > .5), 0, 1)))
            rec = {k: (v.isoformat() if isinstance(v, pd.Timestamp) else (None if (isinstance(v, float) and np.isnan(v)) else (v.item() if hasattr(v, "item") else v))) for k, v in full.items()}
            db.add(LiveComplaint(id=cid, submitted_at=ts.to_pydatetime(), intake=res["intake"], prediction=rec, created_by=p.username))
            db.commit()
        add_live(rec)
        res["saved_as"] = cid
        audit(p, "submit_complaint", request, cid, {"type": o.pred_type, "risk": o.risk})
    else:
        audit(p, "predict", request, new_id, {"type": o.pred_type})
    return res


def add_live(rec: dict):
    r = dict(rec)
    for k in ("ts", "est_completion", "deadline_at"):
        if r.get(k) is not None:
            r[k] = pd.Timestamp(r[k])
    new = pd.DataFrame([r])
    with S.lock:
        S.live = pd.concat([S.live, new], ignore_index=True) if len(S.live) else new


def load_live():
    with SessionLocal() as db:
        for lc in db.query(LiveComplaint).order_by(LiveComplaint.created_at).all():
            add_live(lc.prediction)
