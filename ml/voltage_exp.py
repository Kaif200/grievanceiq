"""Experiment: dedicated voltage sub-type classifier (Low / Fluctuation / High) for Supply Issues, with causal section-level sub-type history."""
import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score, recall_score

from .official_baseline import load, macro_tune
from .official_pipeline import DATA, OUT, Priors, build_features, class_weights

VOLT = ["High Voltage", "Low Voltage", "Voltage Fluctuation"]


def main():
    be = joblib.load(OUT / "eval_bundle.joblib")
    df = load(DATA)
    X = build_features(df, be["priors"], be["cats"])
    code = df["complaint_sub_type"].map({v: i for i, v in enumerate(VOLT)}).fillna(-1).astype(int).to_numpy()
    sp = Priors(df, code, 7, 3).transform(df)
    sp.columns = ["v_" + c for c in sp.columns]
    X2 = pd.concat([X.reset_index(drop=True), sp.reset_index(drop=True)], axis=1)
    sup = (code >= 0)
    tr = (df.split == "train").to_numpy(); va = (df.split == "val").to_numpy()
    odd = (df["ts"].dt.day.to_numpy() % 2) == 1
    A, B = va & odd & sup, va & ~odd & sup
    T = tr & sup
    print("rows train", int(T.sum()), "valA", int(A.sum()), "valB", int(B.sum()), "| High in B:", int((code[B] == 0).sum()))

    # current general sub-type model restricted to the 3 voltage sub-types
    subs = be["subs"]; idx = [subs.index(v) for v in VOLT]
    Ps = lgb_booster = lgb.Booster(model_str=be["sub_txt"]).predict(X[B])[:, idx]
    cur = Ps.argmax(1)
    yB = code[B]
    rep = lambda name, pred: print("%-28s acc %.3f bal-acc %.3f macroF1 %.3f recalls %s" % (
        name, accuracy_score(yB, pred), balanced_accuracy_score(yB, pred), f1_score(yB, pred, average="macro"),
        np.round(recall_score(yB, pred, average=None, labels=[0, 1, 2]), 2)))
    rep("current (restricted)", cur)
    maj = np.full(len(yB), 1); rep("always Low Voltage", maj)

    for name, XX in (("dedicated, base feats", X), ("dedicated + section history", X2)):
        w = class_weights(code[T], 3, .5)
        m = lgb.LGBMClassifier(objective="multiclass", n_estimators=1500, learning_rate=0.03, num_leaves=15, min_child_samples=60,
                               subsample=0.8, subsample_freq=1, colsample_bytree=0.6, reg_lambda=5.0, n_jobs=8, verbose=-1)
        m.fit(XX[T], code[T], sample_weight=w, eval_set=[(XX[A], code[A])], callbacks=[lgb.early_stopping(80, verbose=False)])
        P = m.predict_proba(XX[B])
        rep(f"{name} (it {m.best_iteration_}) argmax", P.argmax(1))
        # offsets tuned on A for macro-F1
        PA = m.predict_proba(XX[A])
        off = np.zeros(3)
        best = f1_score(code[A], (np.log(PA + 1e-9) + off).argmax(1), average="macro")
        for _ in range(3):
            for k in range(3):
                for d in np.linspace(-2, 3, 21):
                    o = off.copy(); o[k] = d
                    f = f1_score(code[A], (np.log(PA + 1e-9) + o).argmax(1), average="macro")
                    if f > best: best, off = f, o
        rep(f"{name} + offsets {np.round(off, 2)}", (np.log(P + 1e-9) + off).argmax(1))
        if "history" in name:
            imp = sorted(zip(XX.columns, m.booster_.feature_importance("gain")), key=lambda t: -t[1])[:8]
            print("  top:", [(a, int(b)) for a, b in imp])


if __name__ == "__main__":
    main()
