"""Build everything the GrievanceIQ app needs from the OFFICIAL data (local only, aggregates in reports).

  python -m ml.app_build

Outputs (all gitignored): models/official/{eval,final}_bundle.joblib, models/official/report.json,
data/processed/{val,test}_scored.parquet, data/processed/clusters_{val,test}.json
"""
import json
import time
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.stats import poisson
from sklearn.cluster import DBSCAN
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import (accuracy_score, brier_score_loss, confusion_matrix, f1_score, precision_recall_fscore_support,
                             recall_score, roc_auc_score)

from .official_baseline import load, macro_tune
from .official_infer import Scorer
from .official_pipeline import (DATA, OUT, Priors, build_features, category_lists, class_weights, duration_hours, fit_type)
from .official_rules import deadline_series

PROC = Path(__file__).resolve().parents[1] / "data/processed"
CLOSED = ["Notification Closed", "Notification Process Complete"]
T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


def fit_clf(X, y, w, Xv=None, yv=None, iters=None, lr=0.08, binary=False):
    p = dict(n_estimators=iters or 3000, learning_rate=lr, num_leaves=63, min_child_samples=30, subsample=0.8,
             subsample_freq=1, colsample_bytree=0.7, reg_lambda=2.0, n_jobs=8, verbose=-1)
    m = lgb.LGBMClassifier(objective="binary" if binary else "multiclass", **p)
    if Xv is not None:
        m.fit(X, y, sample_weight=w, eval_set=[(Xv, yv)], callbacks=[lgb.early_stopping(50, verbose=False)])
    else:
        m.fit(X, y, sample_weight=w)
    return m


def main():
    df = load(DATA)
    n = len(df)
    classes = sorted(df.loc[df.split == "train", "complaint_type"].unique())
    subs = sorted(df.loc[df.split == "train", "complaint_sub_type"].unique())
    cid = {c: i for i, c in enumerate(classes)}; sid = {s: i for i, s in enumerate(subs)}
    y = df["complaint_type"].map(cid).fillna(-1).astype(int).to_numpy()
    ys = df["complaint_sub_type"].map(sid).fillna(-1).astype(int).to_numpy()
    sub_type = [cid[df.loc[df.complaint_sub_type == s, "complaint_type"].iloc[0]] for s in subs]
    office_map = df[df.split == "train"].groupby("complaint_type")["office_that_resolved_it"].agg(lambda s: s.value_counts().index[0]).to_dict()
    tr, va, te = [(df.split == s).to_numpy() for s in ("train", "val", "test")]
    lab = tr | va
    dur = duration_hours(df).to_numpy()
    closed = df["complaint_status"].isin(CLOSED).to_numpy() & (dur > 0)
    dl_true = deadline_series(df["complaint_sub_type"].fillna("?").to_numpy(), df["segment_rural_urban"].to_numpy())
    breach_ok = closed & ~np.isnan(dl_true)
    breach_y = (dur > dl_true).astype(int)
    cats = category_lists(df)
    cfg = json.load(open(OUT / "config.json"))
    offsets = np.array(cfg["offsets"])
    log("loaded", n)

    # ============================ EVAL bundle (trained on Apr-Nov, judged on Dec-Jan) ===============
    pri7 = Priors(df, y, 7, len(classes))
    X7 = build_features(df, pri7, cats)
    log("features eval", X7.shape)
    w = class_weights(y[tr], len(classes), .5)
    type_e = fit_type(X7[tr], y[tr], w, best_iter=cfg["best_iter_type"])
    log("type model")
    ws = class_weights(ys[tr], len(subs), .5)
    sub_e = fit_clf(X7[tr], ys[tr], ws, X7[va], ys[va])
    log("sub model", sub_e.best_iteration_)
    hr_mask = tr & closed; hv_mask = va & closed
    hours_e = lgb.LGBMRegressor(objective="l1", n_estimators=cfg["best_iter_reg"], learning_rate=0.05, num_leaves=63,
                                min_child_samples=50, subsample=0.8, subsample_freq=1, colsample_bytree=0.7, n_jobs=8, verbose=-1)
    hours_e.fit(X7[hr_mask], np.log1p(dur[hr_mask]))
    log("hours model")

    def breach_frame(X, mask):
        Xb = X[mask].copy()
        Xb["sub"] = pd.Categorical(df.loc[mask, "complaint_sub_type"].to_numpy(), categories=subs)
        Xb["deadline_log"] = np.log1p(dl_true[mask])
        return Xb
    bt, bv = tr & breach_ok, va & breach_ok
    breach_e = fit_clf(breach_frame(X7, bt), breach_y[bt], None, breach_frame(X7, bv), breach_y[bv], binary=True)
    log("breach model", breach_e.best_iteration_, "base rate train %.3f" % breach_y[bt].mean())

    # residual quantiles (log ratio actual / predicted hours) per PREDICTED type (the way they are applied), fitted on odd val days
    pv = np.expm1(hours_e.predict(X7[hv_mask])).clip(0.05)
    lr_ = np.log(np.maximum(dur[hv_mask], 0.05) / pv)
    pt_ = (np.log(type_e.predict_proba(X7[hv_mask]) + 1e-9) + offsets).argmax(1)
    odd_ = (df.loc[hv_mask, "ts"].dt.day.to_numpy() % 2) == 1
    g_ = (float(np.quantile(lr_[odd_], .1)), float(np.quantile(lr_[odd_], .9)))
    resid_q = {c: (float(np.quantile(lr_[odd_ & (pt_ == j)], .1)), float(np.quantile(lr_[odd_ & (pt_ == j)], .9))) if (odd_ & (pt_ == j)).sum() >= 400 else g_
               for j, c in enumerate(classes)}

    class Id:  # placeholder calibrator until fitted
        def predict(self, x): return np.asarray(x)

    bundle_e = dict(classes=classes, subs=subs, sub_type=sub_type, cats=cats, priors=pri7, offsets=offsets.tolist(), lab_max=7,
                    type_txt=type_e.booster_.model_to_string(), sub_txt=sub_e.booster_.model_to_string(),
                    hours_txt=hours_e.booster_.model_to_string(), breach_txt=breach_e.booster_.model_to_string(),
                    office_map=office_map, resid_q=resid_q, breach_cal=Id(), safety_thr=1.0, tier_thr=(2, 2))
    sc = Scorer(bundle_e)
    meta_cols = ["complaint_id", "ts", "source", "circle_name", "division_name", "sub_division_name", "section_name", "segment_rural_urban", "category"]
    dv = df[va].reset_index(drop=True)
    sv, _ = sc.score(dv, X=X7[va].reset_index(drop=True))
    log("scored val")

    # ---- calibration & policy thresholds, fitted on odd days, evaluated on even days ----------------------
    day = dv["ts"].dt.day.to_numpy(); A, B = day % 2 == 1, day % 2 == 0
    yv_t = y[va]; yv_s = ys[va]
    bl = breach_ok[va]; byv = breach_y[va]
    cal_all = IsotonicRegression(out_of_bounds="clip").fit(sv.p_breach[bl], byv[bl])
    cal_A = IsotonicRegression(out_of_bounds="clip").fit(sv.p_breach[bl & A], byv[bl & A])
    pbB = cal_A.predict(sv.p_breach[bl & B])
    em_i = classes.index("Emergency")
    p_em = sv.p_emergency.to_numpy()
    safety_thr = float(np.quantile(p_em[A], 0.95))
    pred_idx = sv[[f"p_{j}" for j in range(len(classes))]].to_numpy()
    pred_off = (np.log(pred_idx + 1e-9) + offsets).argmax(1)
    correct = pred_off == yv_t
    conf = sv.type_conf.to_numpy()
    emerg_pred = pred_off == em_i
    flagA = (p_em >= safety_thr) | emerg_pred
    def tier_thr(target):
        best = None
        for t in np.unique(np.round(np.linspace(0.3, 0.999, 300), 4)):
            sel = A & (conf >= t) & ~flagA
            if sel.sum() >= 300 and correct[sel].mean() >= target:
                best = t; break
        return float(best) if best is not None else 2.0
    hi_t, med_t = tier_thr(0.95), tier_thr(0.80)
    log("thresholds", safety_thr, hi_t, med_t)

    # ---- metrics (validation) ----------------------------------------------------------------------------
    sel_auto = B & (conf >= hi_t) & ~(flagA)
    sel_med = B & (conf >= med_t) & (conf < hi_t) & ~flagA
    cm = confusion_matrix(yv_t, pred_off, labels=range(len(classes)))
    prf = precision_recall_fscore_support(yv_t, pred_off, labels=range(len(classes)), zero_division=0)
    # baseline
    key = df["source"] + "|" + df["segment_rural_urban"] + "|" + df["category"]
    mode = df[tr].groupby(key[tr])["complaint_type"].agg(lambda s: s.value_counts().index[0])
    base = key[va].map(mode).fillna(df[tr]["complaint_type"].value_counts().index[0]).map(cid).to_numpy()
    off_true = df.loc[va, "office_that_resolved_it"].to_numpy()
    mae = np.abs(sv.hours_pred.to_numpy()[closed[va]] - dur[va][closed[va]])
    dcl = dur[va][closed[va]]
    inside = (dcl >= sv.hours_lo.to_numpy()[closed[va]]) & (dcl <= sv.hours_hi.to_numpy()[closed[va]])
    # breach flag threshold for recall >= 0.8 on A
    pbA = cal_A.predict(sv.p_breach[bl & A]); yA = byv[bl & A]
    thr_breach = 0.5
    for t in np.linspace(0.02, 0.98, 97)[::-1]:
        if (yA[pbA >= t].sum() / max(yA.sum(), 1)) >= 0.8:
            thr_breach = float(t); break
    flagB = pbB >= thr_breach; yB = byv[bl & B]
    pred_sub_idx = sv.pred_sub.map(sid).to_numpy()
    cat_curve = []
    for r_ in (0.01, 0.02, 0.05, 0.10, 0.20, 0.30):
        t = np.quantile(p_em[B], 1 - r_)
        f = p_em[B] >= t
        cat_curve.append({"flag_rate": r_, "recall": float(f[yv_t[B] == em_i].mean())})
    imp = pd.Series(type_e.booster_.feature_importance("gain"), X7.columns).sort_values(ascending=False)
    report = {
        "scope": "VALIDATION Dec 2025-Jan 2026 (models trained on Apr-Nov 2025). Offsets/thresholds fitted on odd days; "
                 "headline numbers are on even days. NOT hidden-test scores.",
        "rows": {"train": int(tr.sum()), "val": int(va.sum()), "test": int(te.sum())},
        "classes": classes,
        "type": {"macro_f1_even": float(f1_score(yv_t[B], pred_off[B], average="macro")),
                 "weighted_f1_even": float(f1_score(yv_t[B], pred_off[B], average="weighted")),
                 "accuracy_even": float(accuracy_score(yv_t[B], pred_off[B])),
                 "macro_f1_full_offsets_in_sample": float(f1_score(yv_t, pred_off, average="macro")),
                 "argmax_macro_f1_even": float(f1_score(yv_t[B], pred_idx[B].argmax(1), average="macro")),
                 "per_class": [{"class": c, "precision": float(prf[0][i]), "recall": float(prf[1][i]), "f1": float(prf[2][i]),
                                "support": int(prf[3][i])} for i, c in enumerate(classes)],
                 "confusion_matrix": cm.tolist()},
        "baseline_most_common_per_channel_area_category": {
            "macro_f1_even": float(f1_score(yv_t[B], base[B], average="macro")),
            "accuracy_even": float(accuracy_score(yv_t[B], base[B])),
            "emergency_recall": float(recall_score(yv_t[B] == em_i, base[B] == em_i))},
        "office": {"accuracy_even": float(accuracy_score(off_true[B], sv.office.to_numpy()[B])),
                   "macro_f1_even": float(f1_score(off_true[B], sv.office.to_numpy()[B], average="macro")),
                   "note": "office is a deterministic function of complaint type in the training data, so routing = type + mapping"},
        "subtype": {"accuracy_even": float(accuracy_score(yv_s[B], pred_sub_idx[B])),
                    "macro_f1_even": float(f1_score(yv_s[B], pred_sub_idx[B], average="macro"))},
        "safety": {"definition": "complaint type 'Emergency' (sub-type Fire/Accident/Hospital Electricity Issue)",
                   "policy": "flag if predicted Emergency OR p(Emergency) >= threshold set at the 95th percentile of validation odd days (5% review load)",
                   "threshold": safety_thr,
                   "recall_even": float(((p_em[B] >= safety_thr) | emerg_pred[B])[yv_t[B] == em_i].mean()),
                   "flagged_share_even": float(((p_em[B] >= safety_thr) | emerg_pred[B]).mean()),
                   "emergency_recall_argmax_even": float(recall_score(yv_t[B] == em_i, pred_off[B] == em_i)),
                   "recall_vs_review_load": cat_curve,
                   "caveat": "Intake fields only; Emergency is ~0.2% of complaints and weakly predictable. Low confidence never suppresses a flag."},
        "resolution_time": {"mae_hours": float(mae.mean()), "median_abs_error_hours": float(np.median(mae)),
                            "rmse_hours": float(np.sqrt((mae ** 2).mean())),
                            "baseline_global_median_mae": float(np.abs(np.median(dur[tr & closed]) - dcl).mean()),
                            "interval_80pct_coverage": float(inside.mean()),
                            "by_type_mae": {c: float(mae[np.array(classes, dtype=object)[yv_t[closed[va]]] == c].mean()) for c in classes if (np.array(classes, dtype=object)[yv_t[closed[va]]] == c).sum()},
                            "note": "Durations are heavy-tailed (median ~25 h, p90 ~700 h); MAE is dominated by the tail. Pending/cancelled rows excluded (censored)."},
        "breach": {"deadlines": "from official rules file via provisional sub-type mapping (ml/official_rules.py); Emergency has none",
                   "base_rate_val": float(byv[bl].mean()), "labelled_rows_val": int(bl.sum()),
                   "auc_even": float(roc_auc_score(yB, pbB)), "brier_even": float(brier_score_loss(yB, pbB)),
                   "flag_threshold": thr_breach, "recall_even": float(flagB[yB == 1].mean()),
                   "false_flag_rate_even": float(flagB[yB == 0].mean()), "precision_even": float(yB[flagB].mean()) if flagB.any() else 0.0,
                   "flagged_share_even": float(flagB.mean())},
        "automation": {"target_accuracy": 0.95, "confidence_high": hi_t, "confidence_medium": med_t,
                       "auto_available": bool(hi_t < 1.5),
                       "auto_coverage_even": float(sel_auto.sum() / B.sum()),
                       "auto_accuracy_even": float(correct[sel_auto].mean()) if sel_auto.any() else None,
                       "auto_incorrect_even": int((~correct[sel_auto]).sum()), "auto_count_even": int(sel_auto.sum()),
                       "medium_coverage_even": float(sel_med.sum() / B.sum()),
                       "medium_accuracy_even": float(correct[sel_med].mean()) if sel_med.any() else None,
                       "manual_review_even": int((B & ~sel_auto & ~sel_med).sum()),
                       "safety_review_even": int((B & flagA).sum()),
                       "rule": "High: P(type) >= confidence_high and not safety-flagged. Threshold chosen on odd days as the lowest value whose accuracy >= 95%."},
        "feature_importance_gain": {k: float(v) for k, v in imp.head(15).items()},
    }
    log("val metrics: macro-F1 even %.4f baseline %.4f" % (report["type"]["macro_f1_even"], report["baseline_most_common_per_channel_area_category"]["macro_f1_even"]))

    bundle_e.update(breach_cal=cal_all, safety_thr=safety_thr, tier_thr=(hi_t, med_t))
    sc = Scorer(bundle_e)
    sv, _ = sc.score(dv, X=X7[va].reset_index(drop=True))   # re-score with calibrated probabilities
    joblib.dump(bundle_e, OUT / "eval_bundle.joblib")

    # ============================ FINAL bundle (trained on Apr-Jan, applied to hidden Feb-Mar) =============
    pri9 = Priors(df, y, 9, len(classes))
    X9 = build_features(df, pri9, cats)
    w9 = class_weights(y[lab], len(classes), .5)
    ws9 = class_weights(ys[lab], len(subs), .5)
    sub_f = fit_clf(X9[lab], ys[lab], ws9, iters=int(sub_e.best_iteration_ * 1.1))
    bl_mask = lab & breach_ok
    breach_f = fit_clf(breach_frame(X9, bl_mask), breach_y[bl_mask], None, iters=int(breach_e.best_iteration_ * 1.1), binary=True)
    bundle_f = dict(bundle_e)
    bundle_f.update(priors=pri9, lab_max=9, type_txt=open(OUT / "type_model.txt").read(), sub_txt=sub_f.booster_.model_to_string(),
                    hours_txt=open(OUT / "hours_model.txt").read(), breach_txt=breach_f.booster_.model_to_string())
    joblib.dump(bundle_f, OUT / "final_bundle.joblib")
    scf = Scorer(bundle_f)
    dt = df[te].reset_index(drop=True)
    st, _ = scf.score(dt, X=X9[te].reset_index(drop=True))
    log("scored test")

    # ============================ outage clusters, duplicates, escalation =================================
    area_i = classes.index("No Power Supply-Area")
    def add_cluster_dup(d, s, tag):
        s = s.copy()
        s["p_area"] = s[f"p_{area_i}"]
        s["ts"] = d["ts"].to_numpy()
        cand = (s["p_area"] >= 0.35).to_numpy()
        sdv_names = sorted(d["sub_division_name"].unique())
        sdv_ix = {k: i for i, k in enumerate(sdv_names)}
        sec_ix = {k: i for i, k in enumerate(sorted(d["section_name"].unique()))}
        gx = d["sub_division_name"].map(sdv_ix).to_numpy() % 12 * 10.0
        gy = d["sub_division_name"].map(sdv_ix).to_numpy() // 12 * 10.0
        ang = d["section_name"].map(sec_ix).to_numpy() * 2.399
        t = (d["ts"].astype("datetime64[ns]").astype("int64").to_numpy() / 3.6e12) / 2.5
        coords = np.c_[t, gx + 0.3 * np.cos(ang), gy + 0.3 * np.sin(ang)]
        lab_ = np.full(len(d), -1)
        if cand.sum() > 10:
            lab_[cand] = DBSCAN(eps=1.0, min_samples=5).fit_predict(coords[cand])
        s["cluster_id"] = lab_
        hours_total = (d["ts"].max() - d["ts"].min()).total_seconds() / 3600
        rate = d.assign(c=cand).groupby("sub_division_name")["c"].sum() / hours_total
        cl = []
        for k in sorted(set(lab_) - {-1}):
            m = lab_ == k
            g = d[m]; span = max((g.ts.max() - g.ts.min()).total_seconds() / 3600, 1.0)
            sec_counts = g.section_name.value_counts()
            lam = float(rate[g.sub_division_name.iloc[0]]) * span
            cl.append({"cluster_id": f"{tag}-{k}", "sub_division": g.sub_division_name.iloc[0], "division": g.division_name.iloc[0],
                       "circle": g.circle_name.iloc[0], "start": str(g.ts.min()), "end": str(g.ts.max()), "complaints": int(m.sum()),
                       "sections_affected": int(sec_counts.size), "top_section_share": float(sec_counts.iloc[0] / m.sum()),
                       "intensity_per_hour": float(m.sum() / span), "expected_true_area_complaints": float(s.loc[m, "p_area"].sum()),
                       "outage_probability": float(1 - poisson.cdf(m.sum() - 1, max(lam, 1e-3))),
                       "status": "Suspected outage (unverified)", "complaint_ids": g.complaint_id.tolist()[:200]})
        # duplicates: same section, earlier complaint within 6 h, same predicted type
        s["dup_prob"] = 0.0; s["dup_of"] = ""
        o = np.lexsort((d["ts"].to_numpy(), d["section_name"].to_numpy()))
        sec = d["section_name"].to_numpy()[o]; tsv = d["ts"].astype("datetime64[ns]").astype("int64").to_numpy()[o] / 3.6e12
        ptype = s["pred_type"].to_numpy()[o]; psub = s["pred_sub"].to_numpy()[o]; cf = s["type_conf"].to_numpy()[o]; ids = d["complaint_id"].to_numpy()[o]
        best = np.zeros(len(d)); bof = np.full(len(d), "", dtype=object)
        for k in range(1, 6):
            same = sec[k:] == sec[:-k]
            dh = tsv[k:] - tsv[:-k]
            sc_ = same * (ptype[k:] == ptype[:-k]) * np.sqrt(cf[k:] * cf[:-k]) * np.exp(-dh / 2.0) * (0.6 + 0.4 * (psub[k:] == psub[:-k])) * (dh <= 6)
            upd = sc_ > best[k:]
            best[k:] = np.where(upd, sc_, best[k:]); bof[k:] = np.where(upd, ids[:-k], bof[k:])
        s.loc[o, "dup_prob"] = best; s.loc[o, "dup_of"] = bof
        # heuristic escalation: no escalation labels exist in the data -> transparent score, not a trained model
        s["escalation_score"] = np.clip(0.55 * s.p_breach + 0.25 * s.safety_flag.astype(float) + 0.10 * (lab_ >= 0) + 0.10 * (s.dup_prob > 0.5), 0, 1)
        return s, cl
    sv, cl_v = add_cluster_dup(dv, sv, "V")
    st, cl_t = add_cluster_dup(dt, st, "T")
    # proxy checks on validation (truth is available there only)
    in_cl = sv.cluster_id.to_numpy() >= 0
    true_area = (yv_t == area_i)
    report["clusters"] = {"method": "DBSCAN on (time/2.5h, coded sub-division grid position); candidates: p(Area outage) >= 0.35",
                          "val_clusters": len(cl_v), "test_clusters": len(cl_t),
                          "val_clustered_complaints": int(in_cl.sum()),
                          "val_share_truly_area_outage_inside_clusters": float(true_area[in_cl].mean()) if in_cl.any() else None,
                          "val_share_truly_area_outage_outside": float(true_area[~in_cl].mean()),
                          "caveat": "No outage ground truth exists. Clusters are SUSPECTED, never verified; officer confirmation is required."}
    dp = sv.dup_prob.to_numpy() >= 0.5
    idx_of = pd.Series(np.arange(len(dv)), index=dv.complaint_id)
    j = idx_of.reindex(sv.dup_of.to_numpy()).to_numpy()
    okd = dp & ~np.isnan(j)
    same_true_rate = float((yv_s[okd] == yv_s[j[okd].astype(int)]).mean()) if okd.any() else None
    report["duplicates"] = {"method": "same section, earlier complaint within 6 h, same predicted type; score decays with time gap",
                            "val_flagged_share": float(dp.mean()), "val_flagged_pairs_with_same_true_subtype": same_true_rate,
                            "caveat": "No duplicate ground truth in the data; records are never merged or deleted, only linked for review."}
    report["bundle_note"] = "Test scoring uses the model refit on Apr-Jan; its true performance is unknown until the organisers score it."

    # ---- save -------------------------------------------------------------------------------------------
    PROC.mkdir(parents=True, exist_ok=True)
    keep_true = pd.DataFrame({"true_type": np.array(classes, dtype=object)[yv_t], "true_sub": dv["complaint_sub_type"].to_numpy(),
                              "true_office": off_true, "status": dv["complaint_status"].to_numpy(), "actual_hours": dur[va],
                              "true_deadline_h": dl_true[va], "breach_true": np.where(breach_ok[va], breach_y[va], -1)})
    outv = pd.concat([dv[meta_cols].reset_index(drop=True), sv.drop(columns=["complaint_id", "ts"], errors="ignore").reset_index(drop=True), keep_true], axis=1)
    outt = pd.concat([dt[meta_cols].reset_index(drop=True), st.drop(columns=["complaint_id", "ts"], errors="ignore").reset_index(drop=True)], axis=1)
    outv.to_parquet(PROC / "val_scored.parquet"); outt.to_parquet(PROC / "test_scored.parquet")
    json.dump(cl_v, open(PROC / "clusters_val.json", "w")); json.dump(cl_t, open(PROC / "clusters_test.json", "w"))
    json.dump(report, open(OUT / "report.json", "w"), indent=1)
    log("DONE")
    print(json.dumps({k: report[k] for k in ("type", "safety", "automation", "breach", "resolution_time")}, indent=1, default=str)[:6000])


if __name__ == "__main__":
    main()
