from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..db import AuditLog, Feedback, SessionLocal, User, UserSession
from ..security import (Principal, audit, current_user, hash_password, make_token, require, throttle_check, throttle_clear, throttle_fail,
                        verify_password)
from ..state import S

router = APIRouter(prefix="/api", tags=["auth-feedback-impact"])


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


@router.post("/auth/login")
def login(b: Login, request: Request):
    key = f"{b.username.lower()}|{request.client.host if request.client else ''}"
    throttle_check(key)
    with SessionLocal() as db:
        u = db.query(User).filter_by(username=b.username).first()
    if not u or not u.active or not verify_password(b.password, u.password_hash):
        throttle_fail(key)
        audit(b.username, "login_failed", request)
        raise HTTPException(401, "Invalid credentials")
    throttle_clear(key)
    tok, exp = make_token(u)
    audit(u.username, "login", request)
    return {"token": tok, "expires_at": exp.isoformat(), "user": {"username": u.username, "role": u.role, "full_name": u.full_name}}


@router.post("/auth/logout")
def logout(request: Request, p: Principal = Depends(current_user)):
    with SessionLocal() as db:
        s = db.get(UserSession, p.jti)
        if s:
            s.revoked = True; db.commit()
    audit(p, "logout", request)
    return {"ok": True}


@router.get("/auth/me")
def me(p: Principal = Depends(current_user)):
    return {"username": p.username, "role": p.role}


# ---------------- human-in-the-loop feedback ----------------------------------------------------------------
Kind = Literal["accept", "correct_type", "change_office", "override_priority", "confirm_duplicate", "confirm_cluster", "record_outcome"]


class FeedbackIn(BaseModel):
    complaint_id: str = Field(max_length=32)
    kind: Kind
    value: str = Field("", max_length=120)
    note: str = Field("", max_length=500)


@router.post("/feedback")
def add_feedback(f: FeedbackIn, request: Request, p: Principal = Depends(require("admin", "supervisor", "officer"))):
    pool = S.frame("all")
    r = pool[pool.complaint_id == f.complaint_id]
    if r.empty:
        raise HTTPException(404, "Unknown complaint")
    row = r.iloc[0]
    if f.kind == "correct_type" and f.value not in S.classes:
        raise HTTPException(422, "value must be a complaint type")
    if f.kind == "override_priority" and f.value not in ("P1", "P2", "P3", "P4"):
        raise HTTPException(422, "value must be P1-P4")
    snap = {"pred_type": row.pred_type, "office": row.office, "priority": row.priority, "risk": row.risk, "p_breach": float(row.p_breach)}
    with SessionLocal() as db:
        fb = Feedback(complaint_id=f.complaint_id, kind=f.kind, payload={"value": f.value}, note=f.note, created_by=p.username, model_snapshot=snap)
        db.add(fb); db.commit(); fid = fb.id
    audit(p, "feedback_create", request, f.complaint_id, {"kind": f.kind, "value": f.value})
    return {"id": fid, "status": "pending", "message": "Recorded. It is used for retraining only after a supervisor approves it."}


@router.get("/feedback")
def list_feedback(status: str = "", p: Principal = Depends(current_user)):
    with SessionLocal() as db:
        q = db.query(Feedback).order_by(Feedback.id.desc())
        if p.role == "officer":
            q = q.filter_by(created_by=p.username)
        if status:
            q = q.filter_by(status=status)
        rows = q.limit(300).all()
    return [{"id": r.id, "complaint_id": r.complaint_id, "kind": r.kind, "value": r.payload.get("value"), "note": r.note, "created_by": r.created_by,
             "created_at": r.created_at.isoformat(), "status": r.status, "reviewed_by": r.reviewed_by, "model_snapshot": r.model_snapshot} for r in rows]


class Review(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str = Field("", max_length=300)


@router.post("/feedback/{fid}/review")
def review(fid: int, b: Review, request: Request, p: Principal = Depends(require("admin", "supervisor"))):
    with SessionLocal() as db:
        fb = db.get(Feedback, fid)
        if not fb:
            raise HTTPException(404, "Not found")
        if fb.status != "pending":
            raise HTTPException(409, "Already reviewed")
        if fb.created_by == p.username:
            raise HTTPException(403, "Four-eyes rule: you cannot review your own feedback")
        fb.status, fb.reviewed_by, fb.reviewed_at, fb.review_note = b.decision, p.username, datetime.now(timezone.utc), b.note
        db.commit()
    audit(p, "feedback_review", request, str(fid), {"decision": b.decision})
    return {"ok": True}


@router.get("/feedback/export-approved")
def export_approved(request: Request, p: Principal = Depends(require("admin", "supervisor"))):
    """Only approved feedback may enter retraining data."""
    with SessionLocal() as db:
        rows = db.query(Feedback).filter_by(status="approved").all()
    audit(p, "feedback_export", request, "", {"n": len(rows)})
    return [{"complaint_id": r.complaint_id, "kind": r.kind, "value": r.payload.get("value"), "model_snapshot": r.model_snapshot} for r in rows]


@router.get("/audit")
def audit_log(limit: int = 200, p: Principal = Depends(require("admin"))):
    with SessionLocal() as db:
        rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000)).all()
    return [{"at": r.at.isoformat(), "user": r.username, "role": r.role, "action": r.action, "target": r.target, "detail": r.detail, "ip": r.ip} for r in rows]


# ---------------- impact and business case -------------------------------------------------------------------
@router.get("/impact")
def impact(_: Principal = Depends(current_user)):
    r = S.report
    a, b, s, off = r["automation"], r["breach"], r["safety"], r["office"]
    base = r["baseline_most_common_per_channel_area_category"]
    return {
        "scope": "All figures are MEASURED on the validation months (even days) unless marked as an assumption.",
        "measured": [
            {"metric": "Complaints handled with an automatic recommendation (High tier)", "value": a["auto_coverage_even"], "unit": "share",
             "detail": f"accuracy {a['auto_accuracy_even']}" if a["auto_accuracy_even"] is not None else "No confidence threshold reached 95% accuracy on validation"},
            {"metric": "Type macro-F1 (model vs simple baseline)", "value": r["type"]["macro_f1_even"], "baseline": base["macro_f1_even"], "unit": "F1"},
            {"metric": "Office macro-F1 (model vs always Section Office)", "value": off["macro_f1_even"], "unit": "F1"},
            {"metric": "Deadline breaches flagged in advance", "value": b["recall_even"], "unit": "recall", "detail": f"false-flag rate {b['false_flag_rate_even']:.1%}"},
            {"metric": "Safety-critical (Emergency) complaints flagged", "value": s["recall_even"], "unit": "recall", "detail": f"review load {s['flagged_share_even']:.1%} of complaints"},
            {"metric": "Resolution-time MAE (hours)", "value": r["resolution_time"]["mae_hours"], "baseline": r["resolution_time"]["baseline_global_median_mae"], "unit": "hours"},
        ],
        "not_measurable_offline": ["Reduction in average resolution time", "Reduction in duplicate tickets", "Officer time actually saved",
                                   "Reduction in escalations - need a pilot; the data has no before/after or escalation records"],
    }


class CostIn(BaseModel):
    complaints_per_year: float = Field(500000, ge=1)
    minutes_manual_triage: float = Field(3, ge=0)
    officer_cost_per_hour: float = Field(250, ge=0)
    automation_share: float = Field(0.2, ge=0, le=1)
    server_cost_per_year: float = Field(300000, ge=0)
    support_cost_per_year: float = Field(600000, ge=0)
    license_fee_per_year: float = Field(1500000, ge=0)
    setup_cost: float = Field(1200000, ge=0)
    penalty_saved_per_year: float = Field(0, ge=0)
    years: int = Field(3, ge=1, le=10)


@router.post("/impact/cost")
def cost(c: CostIn, _: Principal = Depends(current_user)):
    saved_hours = c.complaints_per_year * c.automation_share * c.minutes_manual_triage / 60
    saving = saved_hours * c.officer_cost_per_hour + c.penalty_saved_per_year
    run = c.server_cost_per_year + c.support_cost_per_year
    cost_year = run + c.license_fee_per_year
    flows = [-c.setup_cost] + [saving - cost_year] * c.years
    cum, payback = 0.0, None
    for k, f in enumerate(flows):
        prev = cum; cum += f
        if payback is None and k > 0 and cum >= 0:
            payback = (k - 1) + (-prev / f if f else 0)
    total_cost = c.setup_cost + cost_year * c.years
    return {"assumptions_are_user_editable": True, "officer_hours_saved_per_year": saved_hours, "annual_saving": saving,
            "annual_running_cost": cost_year, "cost_per_1000_complaints": cost_year / c.complaints_per_year * 1000,
            "net_cash_flows": flows, "roi_percent": (saving * c.years - total_cost) / total_cost * 100, "payback_years": payback,
            "note": "Illustrative arithmetic on YOUR assumptions; none of these inputs are measured results."}
