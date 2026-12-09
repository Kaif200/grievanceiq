"""Phase 1: inspect the files and write a data-quality report.

    python -m ml.quality --data data/synthetic/complaints_synthetic.csv --rules data/rules/response_time_rules_SYNTHETIC.csv
For the official data, point --data / --rules at the challenge files (kept OUT of git).
Prints the real column names first so COLUMN_ALIASES in ml/config.py can be extended if needed.
"""
import argparse
import json

import numpy as np
import pandas as pd

from . import config as C
from .data_io import load_complaints, clean, load_rules, attach_rules, add_breach_label, split_temporal, COMPLETED


def build_report(path, rules_path):
    raw, info = load_complaints(path)
    rep = {"source": str(path), "column_mapping": info}
    if info["missing"]:
        rep["WARNING"] = f"canonical columns not found in file: {info['missing']} (hidden-test files legitimately lack labels)"
    rep["dtypes"] = {c: str(t) for c, t in raw.dtypes.items()}
    rep["missing_values"] = {c: int(v) for c, v in raw.isna().sum().items() if v}
    df, q = clean(raw)
    rep["cleaning"] = q
    rules = load_rules(rules_path)
    rep["rules"] = {"rows": len(rules), "types": int(rules.complaint_type.nunique()),
                    "safety_source": rules.attrs.get("safety_source"),
                    "safety_subtypes": rules.loc[rules.is_safety_critical == 1, "complaint_sub_type"].tolist()}
    if "complaint_sub_type" in df:
        df = attach_rules(df, rules)
        rep["subtypes_missing_from_rules"] = sorted(df.loc[df.rule_hours.isna(), "complaint_sub_type"].dropna().unique().tolist())
        df = add_breach_label(df)
        vc = df["complaint_type"].value_counts()
        rep["type_distribution"] = vc.to_dict()
        rep["rare_subtypes(<0.5%)"] = df["complaint_sub_type"].value_counts(normalize=True).loc[lambda s: s < .005].round(5).to_dict()
        rep["imbalance_ratio_type(max/min)"] = float(vc.max() / vc.min())
        rep["status_distribution"] = df["status"].value_counts().to_dict()
        rep["breach_rate_known"] = float(df["breach"].mean())
        rep["breach_label_unknown_share"] = float(df["breach"].isna().mean())
        d = df.loc[df.duration_valid, "duration_h"]
        rep["duration_hours_quantiles"] = d.quantile([.05, .25, .5, .75, .95, .99]).round(2).to_dict()
        rep["label_consistency"] = {
            "subtypes_with_multiple_types": int((df.groupby("complaint_sub_type")["complaint_type"].nunique() > 1).sum())}
    tr, va, te = split_temporal(df)
    rep["split_sizes"] = {"train(Apr-Nov)": len(tr), "validation(Dec-Jan)": len(va), "test(Feb-Mar)": len(te)}
    rep["leakage_notes"] = [
        "Features use ONLY intake fields known at submission. Label-derived history (section type shares, section delay) "
        "is computed from earlier training months only (expanding window).",
        "Rolling volume features use strictly earlier complaints' intake records (no labels, no future rows).",
        "completed_at / status / resolving_office / type / sub-type never enter any feature.",
        "Pending complaints are right-censored: excluded from duration regression and from breach labels unless the "
        "allowed time had already elapsed.",
        "Rows submitted shortly before the cutoff have truncated durations; held-out duration metrics on them are optimistic.",
    ]
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(C.SYN_DIR / "complaints_synthetic.csv"))
    ap.add_argument("--rules", default=str(C.RULES_DIR / "response_time_rules_SYNTHETIC.csv"))
    ap.add_argument("--out", default=str(C.REPORT_DIR / "data_quality.json"))
    a = ap.parse_args()
    rep = build_report(a.data, a.rules)
    C.REPORT_DIR.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(rep, f, indent=2, default=str)
    print(json.dumps({k: rep[k] for k in ("column_mapping", "cleaning", "split_sizes")}, indent=2, default=str))
    print("full report ->", a.out)


if __name__ == "__main__":
    main()
