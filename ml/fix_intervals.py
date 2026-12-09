"""Re-calibrate the 80% resolution-time interval WITHOUT retraining.

The first build took residual quantiles per TRUE type but applied them per PREDICTED type, and fitted them on all validation days.
Here the quantiles are fitted per PREDICTED type on odd validation days with the eval bundle (trained on Apr-Nov only) and checked on even days.
Run:  python -X utf8 -m ml.fix_intervals
"""
import json

import joblib
import numpy as np
import pandas as pd

from .app_build import CLOSED
from .official_baseline import load
from .official_infer import Scorer
from .official_pipeline import DATA, OUT, build_features, duration_hours

PROC = OUT.parent.parent / "data" / "processed"
MIN_N = 400


def fit_q(pred_t, lr, classes, lo_q=0.1, hi_q=0.9):
    g = (float(np.quantile(lr, lo_q)), float(np.quantile(lr, hi_q)))
    out = {}
    for j, c in enumerate(classes):
        m = pred_t == j
        out[c] = (float(np.quantile(lr[m], lo_q)), float(np.quantile(lr[m], hi_q))) if m.sum() >= MIN_N else g
    return out


def main():
    be = joblib.load(OUT / "eval_bundle.joblib")
    bf = joblib.load(OUT / "final_bundle.joblib")
    classes = be["classes"]
    sc = Scorer(be)
    df = load(DATA)
    dur = duration_hours(df).to_numpy()
    closed = df["complaint_status"].isin(CLOSED).to_numpy() & (dur > 0)
    va = (df.split == "val").to_numpy()
    X = build_features(df, be["priors"], be["cats"])
    m = va & closed
    Xm = X[m]
    P = sc.type_m.predict(Xm)
    pt = (np.log(P + 1e-9) + sc.offsets).argmax(1)
    hp = np.expm1(sc.hours_m.predict(Xm)).clip(0.05)
    act = np.maximum(dur[m], 0.05)
    lr = np.log(act / hp)
    odd = (df.loc[m, "ts"].dt.day.to_numpy() % 2) == 1
    q_old = be["resid_q"]
    lo_o = np.array([q_old[classes[t]][0] for t in pt]); hi_o = np.array([q_old[classes[t]][1] for t in pt])
    cov_old = float(((lr >= lo_o) & (lr <= hi_o))[~odd].mean())
    q_new = fit_q(pt[odd], lr[odd], classes)
    lo = np.array([q_new[classes[t]][0] for t in pt]); hi = np.array([q_new[classes[t]][1] for t in pt])
    cov_new = float(((lr >= lo) & (lr <= hi))[~odd].mean())
    # final quantiles use ALL validation days (more data) for the shipped bundles
    q_ship = fit_q(pt, lr, classes)
    print(f"even-day coverage: old {cov_old:.3f} -> new {cov_new:.3f} (target 0.80)")
    print("median width ratio hi/lo (new):", float(np.median(np.exp(hi - lo))))

    be["resid_q"] = q_ship; bf["resid_q"] = q_ship
    joblib.dump(be, OUT / "eval_bundle.joblib"); joblib.dump(bf, OUT / "final_bundle.joblib")

    for tag in ("val", "test"):
        p = PROC / f"{tag}_scored.parquet"
        s = pd.read_parquet(p)
        qa = np.array([q_ship[t] for t in s["pred_type"]])
        s["hours_lo"] = s["hours_pred"].to_numpy() * np.exp(qa[:, 0])
        s["hours_hi"] = s["hours_pred"].to_numpy() * np.exp(qa[:, 1])
        s.to_parquet(p, index=False)

    rp = OUT / "report.json"
    r = json.load(open(rp))
    r["resolution_time"]["interval_80pct_coverage"] = cov_new
    r["resolution_time"]["interval_note"] = ("80% range from log-residual quantiles per PREDICTED type, fitted on odd validation days; "
                                             "coverage measured on even days with the eval bundle.")
    json.dump(r, open(rp, "w"), indent=1)


if __name__ == "__main__":
    main()
