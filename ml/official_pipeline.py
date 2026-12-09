"""Official Problem 6 pipeline (local only; prints aggregates; writes outputs to gitignored folders).

  python -m ml.official_pipeline experiment   # train on Apr-Nov, evaluate on Dec-Jan validation
  python -m ml.official_pipeline final        # refit on Apr-Jan, predict hidden Feb-Mar intake -> submission csv

Design (all features causal: only earlier complaints' intake, or labels of EARLIER labelled months):
  * type model: LightGBM multiclass + per-class decision offsets tuned for macro-F1 on validation
  * office: deterministic mapping from type learned from train (verified 1:1)
  * resolution hours: LightGBM (L1 on log1p hours) on completed complaints
"""
import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, recall_score

from .official_baseline import CATS, load, rolling_count, macro_tune

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/official/statement_6"
OUT = ROOT / "models/official"
SUB = ROOT / "submissions"
TEAM = "J69D-1E1N"  # portal Team ID
A_SMOOTH = 20.0


def month_idx(ts):
    return ((ts.dt.year - 2025) * 12 + ts.dt.month - 4).to_numpy()


def since_prev(df, key):
    t = (df["ts"].astype("datetime64[ns]").astype("int64").to_numpy() // 1_000_000_000).astype(float)
    codes = pd.factorize(df[key])[0]
    order = np.lexsort((t, codes))
    ts, cs = t[order], codes[order]
    d = np.full(len(df), 1e6)
    same = cs[1:] == cs[:-1]
    d_sorted = np.where(same, ts[1:] - ts[:-1], 1e6)
    tmp = np.full(len(df), 1e6); tmp[1:] = d_sorted
    d[order] = tmp
    return np.log1p(np.minimum(d, 1e6))


class Priors:
    """Smoothed label-history shares per location, using ONLY months <= lab_max (expanding for labelled rows)."""

    def __init__(self, df, ycode, lab_max, n_cls):
        self.lab_max, self.n_cls = lab_max, n_cls
        self.M = 12
        m = month_idx(df["ts"])
        lab = (m <= lab_max) & (ycode >= 0)
        self.maps, self.cum = {}, {}
        self.cols = {"sec": "section_name", "sdv": "sub_division_name", "div": "division_name"}
        for lvl, col in self.cols.items():
            codes, uniq = pd.factorize(df[col])
            self.maps[lvl] = {n: i for i, n in enumerate(uniq)}
            cnt = np.zeros((self.M, len(uniq), n_cls))
            np.add.at(cnt, (m[lab], codes[lab], ycode[lab]), 1)
            self.cum[lvl] = np.concatenate([np.zeros((1,) + cnt.shape[1:]), np.cumsum(cnt, 0)], 0)

    def transform(self, df):
        m = month_idx(df["ts"])
        kk = np.minimum(m, self.lab_max + 1)
        out = {}
        for window in ("all", "recent"):
            lo = np.zeros_like(kk) if window == "all" else np.maximum(kk - 2, 0)
            c = {}
            for l in self.cum:
                ix = df[self.cols[l]].map(self.maps[l]).fillna(-1).astype(int).to_numpy()
                known = (ix >= 0)[:, None]
                ixc = np.maximum(ix, 0)
                c[l] = np.where(known, self.cum[l][kk, ixc, :] - self.cum[l][lo, ixc, :], 0.0)
            glob = (self.cum["div"][kk].sum(1) - self.cum["div"][lo].sum(1)) + 1
            glob = glob / glob.sum(1, keepdims=True)
            p = glob
            for l in ("div", "sdv", "sec"):
                p = (c[l] + A_SMOOTH * p) / (c[l].sum(1, keepdims=True) + A_SMOOTH)
                if l != "div":
                    for j in range(self.n_cls):
                        out[f"{l}_{window}_p{j}"] = p[:, j]
            out[f"sec_{window}_n"] = np.log1p(c["sec"].sum(1))
        return pd.DataFrame(out, index=df.index)


def category_lists(df):
    return {c: sorted(df[c].dropna().astype(str).unique().tolist()) for c in CATS}


def build_features(df, priors, cats=None):
    X = pd.DataFrame(index=df.index)
    for c in CATS:
        X[c] = pd.Categorical(df[c].astype(str), categories=cats[c]) if cats else df[c].astype("category")
    ts = df["ts"]
    X["hour"] = ts.dt.hour; X["minute"] = ts.dt.minute; X["dow"] = ts.dt.day_of_week
    X["month"] = ts.dt.month; X["dom"] = ts.dt.day
    X["tod"] = ts.dt.hour * 60 + ts.dt.minute
    for key, h, n in (("section_name", .25, "sec_15m"), ("section_name", 1, "sec_1h"), ("section_name", 6, "sec_6h"),
                      ("section_name", 24, "sec_24h"), ("sub_division_name", .5, "sdv_30m"), ("sub_division_name", 1, "sdv_1h"),
                      ("sub_division_name", 3, "sdv_3h"), ("sub_division_name", 24, "sdv_24h"),
                      ("division_name", 1, "div_1h"), ("division_name", 6, "div_6h"), ("division_name", 24, "div_24h"),
                      ("circle_name", 1, "cir_1h")):
        X[n] = rolling_count(df, key, h)
    for key, h, n in (("section_name", 168, "sec_7d"), ("section_name", 720, "sec_30d"), ("section_name", 2160, "sec_90d"),
                      ("sub_division_name", 168, "sdv_7d"), ("sub_division_name", 720, "sdv_30d"),
                      ("division_name", 168, "div_7d"), ("division_name", 720, "div_30d")):
        X[n] = rolling_count(df, key, h)
    X["sec_src_24h"] = rolling_count(df.assign(_k=df["section_name"] + "|" + df["source"]), "_k", 24)
    X["sec_src_7d"] = rolling_count(df.assign(_k=df["section_name"] + "|" + df["source"]), "_k", 168)
    X["sec_src_30d"] = rolling_count(df.assign(_k=df["section_name"] + "|" + df["source"]), "_k", 720)
    X["sec_src_share_30d"] = (X.sec_src_30d + 1) / (X.sec_30d + 2)
    X["sec_trend"] = (X.sec_7d * 4.3 + 1) / (X.sec_30d + 1)
    X["surge_div"] = (X.div_1h * 24 + 1) / (X.div_24h + 1)
    X["surge_sdv"] = (X.sdv_1h * 24 + 1) / (X.sdv_24h + 1)
    for key, n in (("section_name", "gap_sec"), ("sub_division_name", "gap_sdv"), ("division_name", "gap_div")):
        X[n] = since_prev(df, key)
    src_sdv = df["sub_division_name"] + "|" + df["source"]
    tmp = df.assign(_k=src_sdv)
    X["sdv_src_1h"] = rolling_count(tmp, "_k", 1)
    return pd.concat([X, priors.transform(df)], axis=1)


def duration_hours(df):
    done = pd.to_datetime(df["completion_by_date"].dt.strftime("%Y-%m-%d") + " " + df["completion_time"], errors="coerce")
    return (done - df["ts"]).dt.total_seconds() / 3600


def fit_type(X, y, w, X_val=None, y_val=None, n_est=3000, lr=0.05, leaves=63, best_iter=None, seed=0):
    m = lgb.LGBMClassifier(objective="multiclass", n_estimators=best_iter or n_est, learning_rate=lr, num_leaves=leaves,
                           min_child_samples=30, subsample=0.8, subsample_freq=1, colsample_bytree=0.7, reg_lambda=2.0,
                           n_jobs=8, verbose=-1, random_state=seed)
    if X_val is not None:
        m.fit(X, y, sample_weight=w, eval_set=[(X_val, y_val)], callbacks=[lgb.early_stopping(60, verbose=False)])
    else:
        m.fit(X, y, sample_weight=w)
    return m


def class_weights(y, n_cls, power):
    cnt = np.bincount(y, minlength=n_cls).astype(float)
    wc = (len(y) / (n_cls * cnt)) ** power
    return wc[y]


def report(name, yv, pred, classes):
    em = classes.index("Emergency")
    print(f"{name:34s} macro-F1 {f1_score(yv, pred, average='macro'):.4f}  acc {accuracy_score(yv, pred):.4f}  "
          f"Emergency recall {recall_score(yv == em, pred == em):.4f}")


def experiment(power=0.5):
    df = load(DATA)
    classes = sorted(df.loc[df.split == "train", "complaint_type"].unique())
    cid = {c: i for i, c in enumerate(classes)}
    y = df["complaint_type"].map(cid).fillna(-1).astype(int).to_numpy()
    tr, va = (df.split == "train").to_numpy(), (df.split == "val").to_numpy()
    pri = Priors(df, y, lab_max=7, n_cls=len(classes))
    X = build_features(df, pri)
    print("features:", X.shape[1])
    w = class_weights(y[tr], len(classes), power)
    m = fit_type(X[tr], y[tr], w, X[va], y[va])
    P = m.predict_proba(X[va]); yv = y[va]
    print("best iteration", m.best_iteration_)
    report("argmax", yv, P.argmax(1), classes)
    day = df.loc[va, "ts"].dt.day.to_numpy()
    A, B = day % 2 == 1, day % 2 == 0
    b, _ = macro_tune(np.log(P[A] + 1e-9), yv[A], classes)
    report("offsets tuned on A, scored on B", yv[B], (np.log(P[B] + 1e-9) + b).argmax(1), classes)
    report("argmax on B (reference)", yv[B], P[B].argmax(1), classes)
    b_all, s = macro_tune(np.log(P + 1e-9), yv, classes)
    print("offsets (tuned on all val, in-sample F1 %.4f):" % s, dict(zip(classes, np.round(b_all, 2))))
    imp = pd.Series(m.booster_.feature_importance("gain"), X.columns).sort_values(ascending=False)
    print("top features (gain):", {k: int(v) for k, v in imp.head(10).items()})
    # ---- resolution hours ---------------------------------------------------------------
    dur = duration_hours(df)
    ok_tr = tr & (df["complaint_status"].isin(["Notification Closed", "Notification Process Complete"])).to_numpy() & (dur > 0).to_numpy()
    ok_va = va & (df["complaint_status"].isin(["Notification Closed", "Notification Process Complete"])).to_numpy() & (dur > 0).to_numpy()
    print("duration hours (train) quantiles:", dur[ok_tr].quantile([.1, .5, .9, .99]).round(2).to_dict())
    r = lgb.LGBMRegressor(objective="l1", n_estimators=2000, learning_rate=0.05, num_leaves=63, min_child_samples=50,
                          subsample=0.8, subsample_freq=1, colsample_bytree=0.7, n_jobs=8, verbose=-1)
    r.fit(X[ok_tr], np.log1p(dur[ok_tr]), eval_set=[(X[ok_va], np.log1p(dur[ok_va]))], callbacks=[lgb.early_stopping(60, verbose=False)])
    pr = np.expm1(r.predict(X[ok_va]))
    base = np.full(ok_va.sum(), dur[ok_tr].median())
    print("resolution MAE hours: model %.3f | global-median baseline %.3f | best iter %d" % (
        np.abs(pr - dur[ok_va]).mean(), np.abs(base - dur[ok_va]).mean(), r.best_iteration_))
    return dict(best_iter_type=m.best_iteration_, best_iter_reg=r.best_iteration_, offsets=b_all.tolist(), classes=classes)


def final(power=0.5, cfg=None):
    df = load(DATA)
    classes = cfg["classes"]; cid = {c: i for i, c in enumerate(classes)}
    y = df["complaint_type"].map(cid).fillna(-1).astype(int).to_numpy()
    te = (df.split == "test").to_numpy(); lab = ~te
    pri = Priors(df, y, lab_max=9, n_cls=len(classes))
    X = build_features(df, pri)
    w = class_weights(y[lab], len(classes), power)
    # more weight on the post-drop period (volume halves from Nov 2025)
    m = fit_type(X[lab], y[lab], w, best_iter=int(cfg["best_iter_type"] * 1.1))
    P = m.predict_proba(X[te])
    pred_type = np.array(classes)[(np.log(P + 1e-9) + np.array(cfg["offsets"])).argmax(1)]
    office = df[lab].groupby("complaint_type")["office_that_resolved_it"].agg(lambda s: s.value_counts().index[0])
    pred_office = pd.Series(pred_type).map(office).to_numpy()
    dur = duration_hours(df)
    ok = lab & df["complaint_status"].isin(["Notification Closed", "Notification Process Complete"]).to_numpy() & (dur > 0).to_numpy()
    r = lgb.LGBMRegressor(objective="l1", n_estimators=int(cfg["best_iter_reg"] * 1.1), learning_rate=0.05, num_leaves=63,
                          min_child_samples=50, subsample=0.8, subsample_freq=1, colsample_bytree=0.7, n_jobs=8, verbose=-1)
    r.fit(X[ok], np.log1p(dur[ok]))
    hours = np.expm1(r.predict(X[te])).round(2)
    sub = pd.DataFrame({"complaint_id": df.loc[te, "complaint_id"].to_numpy(), "pred_complaint_type": pred_type,
                        "pred_office": pred_office, "pred_resolution_hours": hours})
    SUB.mkdir(exist_ok=True)
    path = SUB / f"{TEAM}_S6_predictions.csv"
    sub.to_csv(path, index=False)
    OUT.mkdir(parents=True, exist_ok=True)
    m.booster_.save_model(str(OUT / "type_model.txt")); r.booster_.save_model(str(OUT / "hours_model.txt"))
    print("wrote", path, len(sub), "rows")
    print("predicted type share:", sub.pred_complaint_type.value_counts(normalize=True).round(4).to_dict())
    print("predicted office share:", sub.pred_office.value_counts(normalize=True).round(4).to_dict())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["experiment", "final"])
    ap.add_argument("--power", type=float, default=0.5)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    cfgp = OUT / "config.json"
    if a.stage == "experiment":
        cfg = experiment(a.power)
        json.dump(cfg, open(cfgp, "w"))
    else:
        final(a.power, json.load(open(cfgp)))
