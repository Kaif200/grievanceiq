"""In-memory application state: scored complaint tables, model report, scorer. Loaded once at start-up."""
import json
import threading

import numpy as np
import pandas as pd
from scipy.stats import norm

from . import config

RISK_BINS = [0.25, 0.50, 0.75]
RISK_LABELS = ["Low", "Medium", "High", "Critical"]


def jsonable(df: pd.DataFrame) -> list[dict]:
    d = df.copy()
    for c in d.columns:
        if str(d[c].dtype).startswith("datetime"):
            d[c] = d[c].dt.strftime("%Y-%m-%d %H:%M:%S")
    d = d.astype(object).where(pd.notna(d), None)
    return d.to_dict("records")


def risk_label(p):
    return pd.cut(pd.Series(p), [-1] + RISK_BINS + [2], labels=RISK_LABELS).astype(str).to_numpy()


def dynamic_risk(p0, lo, hi, deadline, elapsed):
    """P(breach | still unresolved after `elapsed` h). Log-normal duration whose scale is anchored so that the
    calibrated model probability p0 is reproduced at elapsed=0; sigma comes from the 10-90% interval."""
    p0 = np.clip(np.nan_to_num(p0, nan=0.0), 0.01, 0.99)
    sigma = np.maximum((np.log(np.maximum(hi, 1e-3)) - np.log(np.maximum(lo, 1e-3))) / (2 * 1.2816), 0.3)
    D = np.maximum(deadline, 1e-3)
    mu = np.log(D) - sigma * norm.ppf(1 - p0)
    e = np.maximum(elapsed, 1e-3)
    S = lambda x: 1 - norm.cdf((np.log(np.maximum(x, 1e-3)) - mu) / sigma)
    p = np.where(elapsed >= D, 1.0, np.clip(S(D) / np.maximum(S(e), 1e-9), 0, 1))
    return p


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.ready = False

    def load(self):
        P = config.PROCESSED
        val = pd.read_parquet(P / "val_scored.parquet"); val["period"] = "val"
        test = pd.read_parquet(P / "test_scored.parquet"); test["period"] = "test"
        df = pd.concat([val, test], ignore_index=True)
        df["ts"] = pd.to_datetime(df["ts"])
        self.df = df
        self.live = df.iloc[0:0].copy()
        self.report = json.load(open(config.MODEL_DIR / "report.json"))
        self.clusters = {"val": json.load(open(P / "clusters_val.json")), "test": json.load(open(P / "clusters_test.json"))}
        self.classes = self.report["classes"]
        self.scorer = None
        # hierarchy and value lists come from the official files' (masked) location names only
        tr = pd.read_parquet(config.DATA_DIR / "train/complaints.parquet",
                             columns=["source", "circle_name", "division_name", "sub_division_name", "section_name", "segment_rural_urban", "category"])
        allv = pd.concat([tr, df.rename(columns={})[tr.columns]], ignore_index=True).drop_duplicates()
        self.hier = allv[["circle_name", "division_name", "sub_division_name", "section_name"]].drop_duplicates().sort_values(
            ["circle_name", "division_name", "sub_division_name", "section_name"]).reset_index(drop=True)
        self.sources = sorted(tr["source"].unique()); self.categories = sorted(tr["category"].unique())
        self.segments = sorted(tr["segment_rural_urban"].unique())
        self.intake_cols = ["complaint_id", "ts", "source", "circle_name", "division_name", "sub_division_name", "section_name", "segment_rural_urban", "category"]
        self.ready = True

    def get_scorer(self):
        if self.scorer is None:
            from ml.official_infer import Scorer
            self.scorer = Scorer.load(config.MODEL_DIR / "final_bundle.joblib")
        return self.scorer

    def frame(self, period: str) -> pd.DataFrame:
        if period == "live":
            return self.live
        if period == "all":
            return pd.concat([self.df, self.live], ignore_index=True)
        return self.df[self.df.period == period]

    def with_dynamic(self, d: pd.DataFrame, asof: pd.Timestamp) -> pd.DataFrame:
        d = d[d.ts <= asof].copy()
        if d.empty:
            return d
        if "actual_hours" in d and d["actual_hours"].notna().any():
            done = d.ts + pd.to_timedelta(d["actual_hours"], "h")
            d["is_open"] = (done > asof) | d["actual_hours"].isna() & False
            d["open_basis"] = "actual"
        else:
            d["is_open"] = pd.to_datetime(d["est_completion"]) > asof
            d["open_basis"] = "predicted"
        d["elapsed_h"] = (asof - d.ts).dt.total_seconds() / 3600
        dl = d["deadline_h"].to_numpy(dtype=float)
        d["remaining_h"] = dl - d["elapsed_h"]
        pdyn = dynamic_risk(d["p_breach"].to_numpy(float), d["hours_lo"].to_numpy(float), d["hours_hi"].to_numpy(float), dl, d["elapsed_h"].to_numpy(float))
        pdyn = np.where(np.isnan(dl), np.nan, pdyn)
        d["p_breach_dyn"] = pdyn
        rl = risk_label(np.nan_to_num(pdyn))
        rl[np.isnan(dl)] = "Critical"
        d["risk_dyn"] = rl
        d["overdue"] = d["is_open"] & (d["elapsed_h"] > d["deadline_h"])
        return d


S = State()
