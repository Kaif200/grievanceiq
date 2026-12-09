"""Experiment: does a dedicated Emergency-vs-rest model beat the multiclass p(Emergency)? Tuned on odd val days, judged on even days."""
import joblib
import lightgbm as lgb
import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from .official_baseline import load
from .official_pipeline import DATA, OUT, build_features


def recall_at(score, y, share):
    k = max(int(len(y) * share), 1)
    idx = np.argsort(-score)[:k]
    return float(y[idx].sum() / max(y.sum(), 1))


def main():
    be = joblib.load(OUT / "eval_bundle.joblib")
    classes = be["classes"]; em = classes.index("Emergency")
    df = load(DATA)
    X = build_features(df, be["priors"], be["cats"])
    y = (df["complaint_type"] == "Emergency").to_numpy()
    tr = (df.split == "train").to_numpy(); va = (df.split == "val").to_numpy()
    odd = (df["ts"].dt.day.to_numpy() % 2) == 1
    A, B = va & odd, va & ~odd
    print("train emergencies", int(y[tr].sum()), "val", int(y[va].sum()), "even-day", int(y[B].sum()))

    # baseline: multiclass p(Emergency)
    import lightgbm as lgb2
    mc = lgb2.Booster(model_str=be["type_txt"])
    p_mc = mc.predict(X[B])[:, em]
    print("multiclass: AUC %.3f AP %.4f | recall@2%% %.3f @5%% %.3f @10%% %.3f" % (
        roc_auc_score(y[B], p_mc), average_precision_score(y[B], p_mc), recall_at(p_mc, y[B], .02), recall_at(p_mc, y[B], .05), recall_at(p_mc, y[B], .10)))

    for name, params in {
        "bin-default": dict(num_leaves=15, min_child_samples=40, learning_rate=0.03, n_estimators=2000, colsample_bytree=0.7, subsample=0.8, subsample_freq=1, reg_lambda=5.0),
        "bin-small": dict(num_leaves=7, min_child_samples=80, learning_rate=0.03, n_estimators=2000, colsample_bytree=0.6, subsample=0.8, subsample_freq=1, reg_lambda=10.0),
        "bin-pos10": dict(num_leaves=15, min_child_samples=40, learning_rate=0.03, n_estimators=2000, colsample_bytree=0.7, subsample=0.8, subsample_freq=1, reg_lambda=5.0, scale_pos_weight=10),
    }.items():
        m = lgb.LGBMClassifier(objective="binary", n_jobs=8, verbose=-1, **params)
        m.fit(X[tr], y[tr], eval_set=[(X[A], y[A])], eval_metric="average_precision", callbacks=[lgb.early_stopping(100, verbose=False)])
        p = m.predict_proba(X[B])[:, 1]
        print("%-12s iter %4d | AUC %.3f AP %.4f | recall@2%% %.3f @5%% %.3f @10%% %.3f" % (
            name, m.best_iteration_, roc_auc_score(y[B], p), average_precision_score(y[B], p), recall_at(p, y[B], .02), recall_at(p, y[B], .05), recall_at(p, y[B], .10)))
        if name == "bin-default":
            imp = sorted(zip(X.columns, m.booster_.feature_importance("gain")), key=lambda t: -t[1])[:8]
            print("  top features:", [(a, int(b)) for a, b in imp])
            # simple blend with multiclass
            pb = 0.5 * (p / p.max()) + 0.5 * (p_mc / p_mc.max())
            print("  blend recall@5%% %.3f @10%% %.3f" % (recall_at(pb, y[B], .05), recall_at(pb, y[B], .10)))


if __name__ == "__main__":
    main()
