"""First honest experiment on the OFFICIAL Problem 6 data (kept locally, never committed).

Findings it relies on (verified from train): office is a deterministic function of complaint_type
(Billing Matters + Meter Reading -> Billing Group, Meter Management -> Meter Management Group,
everything else -> Section Office), so routing = type prediction + that mapping.

Prints aggregate metrics only. Usage:  python -m ml.official_baseline [--data data/official/statement_6]
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.metrics import f1_score, recall_score, accuracy_score

CATS = ["source", "circle_name", "division_name", "sub_division_name", "section_name", "segment_rural_urban", "category"]


def load(root: Path):
    tr = pd.read_parquet(root / "train/complaints.parquet"); tr["split"] = "train"
    va = pd.read_parquet(root / "val/complaints.parquet"); va["split"] = "val"
    te = pd.read_parquet(root / "test/complaints.parquet"); te["split"] = "test"
    df = pd.concat([tr, va, te], ignore_index=True)
    df["ts"] = pd.to_datetime(df["complaint_date"].dt.strftime("%Y-%m-%d") + " " + df["complaint_time"])
    return df.sort_values("ts", kind="stable").reset_index(drop=True)


def rolling_count(df, key, hours):
    t = (df["ts"].astype("datetime64[ns]").astype("int64").to_numpy() // 1_000_000_000).astype(float)
    codes = pd.factorize(df[key])[0].astype(float)
    comp = codes * 1e11 + t
    order = np.argsort(comp, kind="stable"); cs = comp[order]
    left = np.maximum(np.searchsorted(cs, cs - hours * 3600, "left"), np.searchsorted(cs, codes[order] * 1e11, "left"))
    out = np.empty(len(df)); out[order] = np.maximum(np.arange(len(cs)) - left, 0)
    return out


def features(df):
    X = pd.DataFrame(index=df.index)
    for c in CATS:
        X[c] = df[c].astype("category")
    X["hour"] = df.ts.dt.hour; X["minute"] = df.ts.dt.minute; X["dow"] = df.ts.dt.day_of_week
    X["month"] = df.ts.dt.month; X["dom"] = df.ts.dt.day
    for key, h, n in (("section_name", 1, "sec_1h"), ("section_name", 6, "sec_6h"), ("section_name", 24, "sec_24h"),
                      ("sub_division_name", 3, "sdv_3h"), ("division_name", 1, "div_1h"), ("division_name", 6, "div_6h"),
                      ("division_name", 24, "div_24h")):
        X[n] = rolling_count(df, key, h)
    X["surge_div"] = (X.div_1h * 24 + 1) / (X.div_24h + 1)
    return X


def macro_tune(logp, y, classes, iters=3):
    """Coordinate ascent on per-class log-offsets to maximise macro-F1 (decision rule only)."""
    b = np.zeros(logp.shape[1])
    best = f1_score(y, (logp + b).argmax(1), average="macro")
    for _ in range(iters):
        for k in range(len(b)):
            for d in np.linspace(-2, 4, 25):
                b2 = b.copy(); b2[k] = d
                s = f1_score(y, (logp + b2).argmax(1), average="macro")
                if s > best: best, b = s, b2
    return b, best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/official/statement_6")
    a = ap.parse_args()
    df = load(Path(a.data))
    classes = sorted(df.loc[df.split == "train", "complaint_type"].unique())
    cid = {c: i for i, c in enumerate(classes)}
    y = df["complaint_type"].map(cid)
    X = features(df)
    tr, va = (df.split == "train").to_numpy(), (df.split == "val").to_numpy()

    # official-style baseline: most common type per (source, segment, category)
    key = df["source"] + "|" + df["segment_rural_urban"] + "|" + df["category"]
    mode = df[tr].groupby(key[tr])["complaint_type"].agg(lambda s: s.value_counts().index[0])
    glob = df[tr]["complaint_type"].value_counts().index[0]
    base = key[va].map(mode).fillna(glob)
    print("BASELINE val macro-F1 %.4f  Emergency recall %.4f" % (
        f1_score(df.loc[va, "complaint_type"], base, average="macro"),
        recall_score(df.loc[va, "complaint_type"] == "Emergency", base == "Emergency")))

    cnt = y[tr].value_counts()
    w = (len(y[tr]) / (len(classes) * cnt)) ** 0.5
    m = lgb.LGBMClassifier(objective="multiclass", n_estimators=2000, learning_rate=0.05, num_leaves=63,
                           min_child_samples=30, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                           reg_lambda=2.0, n_jobs=8, verbose=-1)
    m.fit(X[tr], y[tr], sample_weight=y[tr].map(w), eval_set=[(X[va], y[va])],
          callbacks=[lgb.early_stopping(50, verbose=False)])
    P = m.predict_proba(X[va]); yv = y[va].to_numpy()
    print("LightGBM best iteration", m.best_iteration_)
    print("argmax        macro-F1 %.4f  acc %.4f  Emergency recall %.4f" % (
        f1_score(yv, P.argmax(1), average="macro"), accuracy_score(yv, P.argmax(1)),
        recall_score(yv == cid["Emergency"], P.argmax(1) == cid["Emergency"])))
    # tune decision offsets on odd days of val, report on even days (avoid scoring on what was tuned)
    day = df.loc[va, "ts"].dt.day.to_numpy()
    A, B = day % 2 == 1, day % 2 == 0
    b, sA = macro_tune(np.log(P[A] + 1e-9), yv[A], classes)
    pred = (np.log(P[B] + 1e-9) + b).argmax(1)
    print("offset-tuned  macro-F1 on held-out half %.4f (argmax on same half %.4f)  Emergency recall %.4f" % (
        f1_score(yv[B], pred, average="macro"), f1_score(yv[B], P[B].argmax(1), average="macro"),
        recall_score(yv[B] == cid["Emergency"], pred == cid["Emergency"])))
    print("per-class F1 (held-out half):", dict(zip(classes, np.round(f1_score(yv[B], pred, average=None, labels=range(len(classes))), 3))))
    imp = pd.Series(m.feature_importances_, X.columns).sort_values(ascending=False)
    print("top features:", imp.head(8).to_dict())


if __name__ == "__main__":
    main()
