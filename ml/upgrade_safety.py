"""Upgrade the safety flag with a dedicated Emergency-vs-rest model, WITHOUT retraining the other models.

 * eval model: trained on Apr-Nov, early-stopped on odd validation days, judged on even days
 * final model: trained on Apr-Jan, used for the hidden Feb-Mar rows
 * the review-load threshold is set on odd validation days; recall is reported on even days
Then it updates the bundles, the scored files (p_emergency, safety_flag, tier, priority, escalation_score) and report.json.
Run:  python -X utf8 -m ml.upgrade_safety [review_share]
"""
import json
import sys

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from .official_baseline import load
from .official_infer import RISK_LABELS, RISK_BINS
from .official_pipeline import DATA, OUT, build_features

PROC = OUT.parent.parent / "data" / "processed"
PARAMS = dict(num_leaves=7, min_child_samples=80, learning_rate=0.03, n_estimators=2000, colsample_bytree=0.6,
              subsample=0.8, subsample_freq=1, reg_lambda=10.0, n_jobs=8, verbose=-1)


def main(share=0.08):
    be = joblib.load(OUT / "eval_bundle.joblib"); bf = joblib.load(OUT / "final_bundle.joblib")
    df = load(DATA)
    y = (df["complaint_type"] == "Emergency").to_numpy()
    tr = (df.split == "train").to_numpy(); va = (df.split == "val").to_numpy(); te = (df.split == "test").to_numpy()
    lab = tr | va
    odd = (df["ts"].dt.day.to_numpy() % 2) == 1
    A, B = va & odd, va & ~odd

    X7 = build_features(df, be["priors"], be["cats"])
    m_e = lgb.LGBMClassifier(objective="binary", **PARAMS)
    m_e.fit(X7[tr], y[tr], eval_set=[(X7[A], y[A])], eval_metric="average_precision", callbacks=[lgb.early_stopping(100, verbose=False)])
    it = max(int(m_e.best_iteration_ * 1.1), 30)
    p7 = m_e.predict_proba(X7[va])[:, 1]
    pv = pd.Series(p7, index=df.loc[va, "complaint_id"].to_numpy())
    print("eval model iterations", m_e.best_iteration_)

    X9 = build_features(df, bf["priors"], bf["cats"])
    P2 = dict(PARAMS); P2["n_estimators"] = it
    m_f = lgb.LGBMClassifier(objective="binary", **P2).fit(X9[lab], y[lab])
    pt = pd.Series(m_f.predict_proba(X9[te])[:, 1], index=df.loc[te, "complaint_id"].to_numpy())

    sv = pd.read_parquet(PROC / "val_scored.parquet"); st = pd.read_parquet(PROC / "test_scored.parquet")
    old_flag_v, old_flag_t = sv.safety_flag.to_numpy().copy(), st.safety_flag.to_numpy().copy()
    sv["p_emergency"] = pv.loc[sv.complaint_id].to_numpy(); st["p_emergency"] = pt.loc[st.complaint_id].to_numpy()
    dayv = pd.to_datetime(sv.ts).dt.day.to_numpy(); Av, Bv = dayv % 2 == 1, dayv % 2 == 0
    em_true = (sv.true_type == "Emergency").to_numpy()
    thr = float(np.quantile(sv.p_emergency.to_numpy()[Av], 1 - share))
    emerg_pred_v = (sv.pred_type == "Emergency").to_numpy()
    flag_v = (sv.p_emergency.to_numpy() >= thr) | emerg_pred_v
    print(f"threshold {thr:.5f} | even days: recall {flag_v[Bv][em_true[Bv]].mean():.3f} flagged {flag_v[Bv].mean():.3%}  (AUC {roc_auc_score(em_true[Bv], sv.p_emergency[Bv]):.3f} AP {average_precision_score(em_true[Bv], sv.p_emergency[Bv]):.3f})")
    curve = [{"flag_rate": r, "recall": float((sv.p_emergency.to_numpy()[Bv] >= np.quantile(sv.p_emergency.to_numpy()[Bv], 1 - r))[em_true[Bv]].mean())}
             for r in (0.01, 0.02, 0.05, 0.10, 0.20, 0.30)]
    print("curve", [(c["flag_rate"], round(c["recall"], 3)) for c in curve])

    # tier thresholds again (flagged rows are excluded from automation)
    conf = sv.type_conf.to_numpy(); correct = (sv.pred_type == sv.true_type).to_numpy()
    def tier_thr(target):
        for t in np.unique(np.round(np.linspace(0.3, 0.999, 300), 4)):
            sel = Av & (conf >= t) & ~flag_v
            if sel.sum() >= 300 and correct[sel].mean() >= target:
                return float(t)
        return 2.0
    hi_t, med_t = tier_thr(0.95), tier_thr(0.80)
    print("tier thresholds", hi_t, med_t)

    def derive(s, flag, old_flag):
        s["safety_flag"] = flag
        tier = np.where(s.type_conf >= hi_t, "High", np.where(s.type_conf >= med_t, "Medium", "Low")).astype(object)
        tier[flag] = "Safety review"
        s["tier"] = tier
        s["priority"] = np.select([s.safety_flag, s.risk.isin(["Critical", "High"]), s.risk == "Medium"], ["P1", "P2", "P3"], "P4")
        s["escalation_score"] = np.clip(s.escalation_score + 0.25 * (flag.astype(float) - old_flag.astype(float)), 0, 1)
        return s

    flag_t = (st.p_emergency.to_numpy() >= thr) | (st.pred_type == "Emergency").to_numpy()
    sv = derive(sv, flag_v, old_flag_v); st = derive(st, flag_t, old_flag_t)
    print(f"test flagged share {flag_t.mean():.3%} (val even {flag_v[Bv].mean():.3%})")

    sel_auto = Bv & (conf >= hi_t) & ~flag_v; sel_med = Bv & (conf >= med_t) & (conf < hi_t) & ~flag_v
    auto = dict(confidence_high=hi_t, confidence_medium=med_t, auto_available=bool(hi_t < 1.5),
                auto_coverage_even=float(sel_auto.sum() / Bv.sum()),
                auto_accuracy_even=float(correct[sel_auto].mean()) if sel_auto.any() else None,
                auto_incorrect_even=int((~correct[sel_auto]).sum()), auto_count_even=int(sel_auto.sum()),
                medium_coverage_even=float(sel_med.sum() / Bv.sum()),
                medium_accuracy_even=float(correct[sel_med].mean()) if sel_med.any() else None,
                manual_review_even=int((Bv & ~sel_auto & ~sel_med).sum()), safety_review_even=int((Bv & flag_v).sum()))
    print("automation", {k: (round(v, 4) if isinstance(v, float) else v) for k, v in auto.items()})

    # ---- persist ------------------------------------------------------------------------------------------
    for b, m in ((be, m_e), (bf, m_f)):
        b["em_txt"] = m.booster_.model_to_string(); b["safety_thr"] = thr; b["tier_thr"] = (hi_t, med_t)
    joblib.dump(be, OUT / "eval_bundle.joblib"); joblib.dump(bf, OUT / "final_bundle.joblib")
    sv.to_parquet(PROC / "val_scored.parquet", index=False); st.to_parquet(PROC / "test_scored.parquet", index=False)

    rp = OUT / "report.json"; r = json.load(open(rp))
    r["automation"].update(auto)
    r["safety"].update(policy=f"flag if predicted Emergency OR p(Emergency) from a dedicated Emergency model >= threshold set on odd validation days (about {share:.0%} review load before the top-pick union)",
                       threshold=thr, recall_even=float(flag_v[Bv][em_true[Bv]].mean()), flagged_share_even=float(flag_v[Bv].mean()),
                       recall_vs_review_load=curve, model="dedicated LightGBM Emergency-vs-rest model",
                       auc_even=float(roc_auc_score(em_true[Bv], sv.p_emergency[Bv])), ap_even=float(average_precision_score(em_true[Bv], sv.p_emergency[Bv])),
                       emergency_cases_even=int(em_true[Bv].sum()))
    json.dump(r, open(rp, "w"), indent=1)


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 0.08)
