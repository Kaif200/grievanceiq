"""Add sub-type and balanced-accuracy detail to report.json (validation, even days). No retraining.
Run:  python -X utf8 -m ml.subtype_report
"""
import json

import numpy as np
import pandas as pd
from sklearn.metrics import balanced_accuracy_score, precision_recall_fscore_support

from .official_baseline import load
from .official_pipeline import DATA, OUT

PROC = OUT.parent.parent / "data" / "processed"


def main():
    sv = pd.read_parquet(PROC / "val_scored.parquet")
    day = pd.to_datetime(sv.ts).dt.day.to_numpy()
    B = sv[day % 2 == 0]
    df = load(DATA)
    tr = df[df.split == "train"]
    va = df[df.split == "val"].set_index("complaint_id")
    key = lambda d: d["source"] + "|" + d["segment_rural_urban"] + "|" + d["category"]
    mode = tr.groupby(key(tr))["complaint_sub_type"].agg(lambda s: s.value_counts().index[0])
    glob = tr["complaint_sub_type"].value_counts().index[0]
    kb = key(va.loc[B.complaint_id])
    base = kb.map(mode).fillna(glob).to_numpy()
    true = B.true_sub.to_numpy()
    labels = sorted(set(true) | set(B.pred_sub))
    p, r, f, s = precision_recall_fscore_support(true, B.pred_sub.to_numpy(), labels=labels, zero_division=0)
    per = [{"sub_type": l, "support": int(n), "precision": float(a), "recall": float(b), "f1": float(c)} for l, n, a, b, c in zip(labels, s, p, r, f)]
    per.sort(key=lambda d: -d["support"])
    rep = json.load(open(OUT / "report.json"))
    sub = rep["subtype"]
    sub.update(
        balanced_accuracy_even=float(balanced_accuracy_score(true, B.pred_sub.to_numpy())),
        baseline_accuracy_even=float((base == true).mean()),
        baseline_macro_f1_even=float(precision_recall_fscore_support(true, base, average="macro", zero_division=0)[2]),
        per_subtype=per,
        note="Sub-types nest under types (several sub-types per type for Supply Issues, Meter Management and Billing). Baseline = most common sub-type per channel x area x category.")
    rep["type"]["balanced_accuracy_even"] = float(balanced_accuracy_score(B.true_type.to_numpy(), B.pred_type.to_numpy()))
    rep["type"]["average_of_type_and_subtype_balanced_accuracy_even"] = float((rep["type"]["balanced_accuracy_even"] + sub["balanced_accuracy_even"]) / 2)
    json.dump(rep, open(OUT / "report.json", "w"), indent=1)
    print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in sub.items() if k not in ("per_subtype", "note")})
    print("type balanced acc", round(rep["type"]["balanced_accuracy_even"], 4))
    for d in per:
        print("%-45s n=%6d  P %.2f R %.2f" % (d["sub_type"], d["support"], d["precision"], d["recall"]))


if __name__ == "__main__":
    main()
