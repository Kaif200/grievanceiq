"""Scoring + explanation on top of trained boosters (used by app_build.py and the API).

A Scorer wraps one *bundle*: boosters, label-history priors, category lists, calibrators and policy thresholds.
Every number it returns comes from a trained model or from the official rules file mapping in official_rules.py.
"""
from __future__ import annotations

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd

from .official_pipeline import build_features
from .official_rules import deadline_series

RISK_BINS = [0.25, 0.50, 0.75]
RISK_LABELS = ["Low", "Medium", "High", "Critical"]

FEATURE_LABELS = {
    "source": "Complaint channel", "section_name": "Complaint history of this section",
    "sub_division_name": "Complaint history of this sub-division", "division_name": "Complaint history of this division",
    "circle_name": "Circle", "segment_rural_urban": "Rural / urban area", "category": "Consumer tariff category",
    "hour": "Hour of day", "minute": "Minute of the hour", "tod": "Time of day", "dow": "Day of week",
    "month": "Month", "dom": "Day of month",
    "sdv_src_1h": "Same-channel complaints from this sub-division in the last hour",
    "surge_div": "Surge of complaints in the division (last hour vs. 24-hour average)", "surge_sdv": "Surge of complaints in the sub-division (last hour vs. 24-hour average)",
    "sec_src_24h": "Same-channel complaints in this section in the last 24 hours", "sec_src_7d": "Same-channel complaints in this section in the last 7 days",
    "sec_src_30d": "Same-channel complaints in this section in the last 30 days", "sec_src_share_30d": "Share of this section's 30-day complaints that use this channel",
    "sec_trend": "Recent trend in this section (7-day vs. 30-day rate)",
    "gap_sec": "Time since the previous complaint in this section", "gap_sdv": "Time since the previous complaint in this sub-division",
    "gap_div": "Time since the previous complaint in this division", "deadline_log": "Applicable response-time limit",
    "sub": "Complaint sub-type",
}


def _window(w):
    t = {"15m": "15 minutes", "30m": "30 minutes", "1h": "hour", "3h": "3 hours", "6h": "6 hours", "24h": "24 hours",
         "7d": "7 days", "30d": "30 days", "90d": "90 days"}
    return t.get(w, w)


def _fmt_secs(sec):
    if sec >= 1e6 - 1:
        return "no earlier complaint on record"
    if sec < 90:
        return f"{sec:.0f} seconds"
    if sec < 5400:
        return f"{sec / 60:.0f} minutes"
    if sec < 172800:
        return f"{sec / 3600:.1f} hours"
    return f"{sec / 86400:.1f} days"


_DOW = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _fmt_value(f, v):
    """Human-readable value for an explanation line."""
    if not isinstance(v, (int, float, np.number)):
        return str(v)
    v = float(v)
    if f == "tod":
        return f"{int(v) // 60:02d}:{int(v) % 60:02d}"
    if f == "hour":
        return f"{int(v):02d}:00"
    if f == "dow":
        return _DOW[int(v) % 7]
    if f == "month":
        return _MON[int(v) - 1]
    if f.startswith("gap_"):
        return _fmt_secs(float(np.expm1(v)))
    if f == "deadline_log":
        return f"{np.expm1(v):.0f} h"
    if f.startswith("surge_") or f.endswith("share_30d") or f == "sec_trend":
        return f"{v:.2f}x" if f.startswith("surge_") or f == "sec_trend" else f"{v:.0%}"
    if "_p" in f and ("all" in f or "recent" in f):
        return f"{v:.0%}"
    return f"{v:.0f}" if abs(v - round(v)) < 1e-9 else f"{v:.2f}"


def _label(f, classes):
    if f in FEATURE_LABELS:
        return FEATURE_LABELS[f]
    for pre, txt in (("sec_", "section"), ("sdv_", "sub-division"), ("div_", "division"), ("cir_", "circle")):
        if f.startswith(pre):
            if "_p" in f and ("all" in f or "recent" in f):
                k = int(f.rsplit("_p", 1)[1])
                span = "recent months" if "recent" in f else "all past months"
                return f"Share of past '{classes[k]}' complaints in this {txt} ({span})"
            if f.endswith("_n"):
                return f"Amount of past complaint history in this {txt}"
            return f"Number of complaints in this {txt} in the last {_window(f.split('_',1)[1])}"
    return f


class Scorer:
    def __init__(self, bundle: dict):
        self.b = bundle
        self.classes = bundle["classes"]; self.subs = bundle["subs"]
        self.sub_type = np.array(bundle["sub_type"])  # sub idx -> type idx
        self.cats = bundle["cats"]; self.priors = bundle["priors"]
        self.type_m = lgb.Booster(model_str=bundle["type_txt"]); self.sub_m = lgb.Booster(model_str=bundle["sub_txt"])
        self.hours_m = lgb.Booster(model_str=bundle["hours_txt"]); self.breach_m = lgb.Booster(model_str=bundle["breach_txt"])
        self.offsets = np.array(bundle["offsets"]); self.em = self.classes.index("Emergency")
        self.office_map = bundle["office_map"]
        self.em_m = lgb.Booster(model_str=bundle["em_txt"]) if bundle.get("em_txt") else None

    @classmethod
    def load(cls, path):
        return cls(joblib.load(path))

    # ------------------------------------------------------------------------------------------------
    def features(self, df: pd.DataFrame, context: pd.DataFrame | None = None) -> pd.DataFrame:
        d = df.copy(); d["_new"] = True
        if context is not None and len(context):
            c = context.copy(); c["_new"] = False
            d = pd.concat([c, d], ignore_index=True)
        d = d.sort_values("ts", kind="stable").reset_index(drop=True)
        X = build_features(d, self.priors, self.cats)
        new = d["_new"].to_numpy()
        # keep original order of df rows: map by complaint_id
        Xn = X[new].copy(); Xn.index = d.loc[new, "complaint_id"].to_numpy()
        return Xn.loc[df["complaint_id"].to_numpy()].reset_index(drop=True)

    def _breach_all(self, X: pd.DataFrame, segs: np.ndarray) -> np.ndarray:
        B = np.full((len(X), len(self.subs)), np.nan)
        for j, s in enumerate(self.subs):
            dl = deadline_series([s] * len(X), segs)
            if np.isnan(dl).all():
                continue
            X2 = X.copy()
            X2["sub"] = pd.Categorical([s] * len(X), categories=self.subs)
            X2["deadline_log"] = np.log1p(dl)
            B[:, j] = self.breach_m.predict(X2)
        return B

    def score(self, df: pd.DataFrame, context: pd.DataFrame | None = None, X: pd.DataFrame | None = None):
        X = self.features(df, context) if X is None else X
        P = self.type_m.predict(X)
        adj = np.log(P + 1e-9) + self.offsets
        ti = adj.argmax(1)
        n = len(df); r = np.arange(n)
        Ps = self.sub_m.predict(X)
        mask = (self.sub_type[None, :] == ti[:, None])
        cond = np.where(mask, Ps, 0.0)
        si = cond.argmax(1)
        sub_conf = cond[r, si] / np.maximum(cond.sum(1), 1e-9)
        segs = df["segment_rural_urban"].to_numpy()
        hours = np.expm1(self.hours_m.predict(X)).clip(0.05)
        q = self.b["resid_q"]
        lo = np.array([q[self.classes[t]][0] for t in ti]); hi = np.array([q[self.classes[t]][1] for t in ti])
        B = self._breach_all(X, segs)
        W = np.where(np.isnan(B), 0.0, Ps)
        pb_raw = np.where(W.sum(1) > 0, (np.nan_to_num(B) * W).sum(1) / np.maximum(W.sum(1), 1e-9), 0.0)
        pb = self.b["breach_cal"].predict(pb_raw)
        sub_names = np.array(self.subs, dtype=object)[si]
        dl = deadline_series(sub_names, segs)
        ts = pd.to_datetime(df["ts"]).reset_index(drop=True)
        order2 = np.argsort(-P, axis=1)
        out = pd.DataFrame({
            "complaint_id": df["complaint_id"].to_numpy(),
            "pred_type": np.array(self.classes, dtype=object)[ti], "type_conf": P[r, ti],
            "alt_type": np.array(self.classes, dtype=object)[order2[:, 0] if False else order2[:, 1]],
            "alt_type_conf": P[r, order2[:, 1]],
            "pred_sub": sub_names, "sub_conf": sub_conf,
            "office": pd.Series(np.array(self.classes, dtype=object)[ti]).map(self.office_map).to_numpy(),
            "hours_pred": hours, "hours_lo": hours * np.exp(lo), "hours_hi": hours * np.exp(hi),
            "deadline_h": dl, "p_breach": pb, "p_emergency": (self.em_m.predict(X) if self.em_m is not None else P[:, self.em]),
        })
        out["est_completion"] = ts + pd.to_timedelta(out["hours_pred"], "h")
        out["deadline_at"] = ts + pd.to_timedelta(out["deadline_h"], "h")
        out["risk"] = pd.cut(out["p_breach"], [-1] + RISK_BINS + [2], labels=RISK_LABELS).astype(str)
        out.loc[out["deadline_h"].isna(), "risk"] = "Critical"  # emergency-like: no deadline, always top attention
        out["safety_flag"] = (out["p_emergency"] >= self.b["safety_thr"]) | (out["pred_type"] == "Emergency")
        hi_t, med_t = self.b["tier_thr"]
        tier = np.where(out["type_conf"] >= hi_t, "High", np.where(out["type_conf"] >= med_t, "Medium", "Low")).astype(object)
        tier[out["safety_flag"].to_numpy()] = "Safety review"
        out["tier"] = tier
        pr = np.select([out["safety_flag"], out["risk"].isin(["Critical", "High"]), out["risk"] == "Medium"], ["P1", "P2", "P3"], "P4")
        out["priority"] = pr
        for j, c in enumerate(self.classes):
            out[f"p_{j}"] = P[:, j]
        return out, X

    # ------------------------------------------------------------------------------------------------
    def explain(self, x_row: pd.DataFrame, pred_type_idx: int, k: int = 6):
        F = x_row.shape[1]
        contrib = self.type_m.predict(x_row, pred_contrib=True)[0]
        c = contrib[pred_type_idx * (F + 1):(pred_type_idx + 1) * (F + 1) - 1]
        res = self._top(x_row, c, k)
        hc = self.hours_m.predict(x_row, pred_contrib=True)[0][:-1]
        hres = self._top(x_row, hc, k)
        return {"type": res, "hours": hres}

    def _top(self, x_row, c, k):
        cols = list(x_row.columns)
        idx = np.argsort(-np.abs(c))[:k]
        out = []
        for i in idx:
            v = x_row.iloc[0, i]
            out.append({"feature": cols[i], "label": _label(cols[i], self.classes),
                        "value": _fmt_value(cols[i], v),
                        "contribution": round(float(c[i]), 4), "direction": "raises" if c[i] > 0 else "lowers"})
        return out
