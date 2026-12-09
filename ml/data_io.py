"""Loading, schema mapping, cleaning and rule attachment for complaint data."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C

COMPLETED = "Completed"
PENDING = "Pending"
CLOSED_OTHER = "Closed-Other"


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9/]+", "_", str(s).strip().lower()).strip("_")


def map_columns(df: pd.DataFrame, aliases: dict) -> tuple[pd.DataFrame, dict]:
    """Rename official headers to canonical names. Returns (df, mapping, missing)."""
    lookup = {_norm(c): c for c in df.columns}
    rename, missing = {}, []
    for canon, alts in aliases.items():
        hit = next((lookup[_norm(a)] for a in alts if _norm(a) in lookup), None)
        if hit is None:
            missing.append(canon)
        else:
            rename[hit] = canon
    return df.rename(columns=rename), {"mapped": rename, "missing": missing}


def load_complaints(path: str | Path) -> tuple[pd.DataFrame, dict]:
    p = Path(path)
    raw = pd.read_parquet(p) if p.suffix == ".parquet" else pd.read_csv(p, low_memory=False)
    df, info = map_columns(raw, C.COLUMN_ALIASES)
    info["raw_rows"] = len(raw)
    info["raw_columns"] = list(raw.columns)
    return df, info


def _norm_status(s: pd.Series) -> pd.Series:
    low = s.astype(str).str.lower()
    out = pd.Series(CLOSED_OTHER, index=s.index)
    out[low.str.contains("pend|open|progress|assign|new|register", regex=True)] = PENDING
    out[low.str.contains("complet|resolv|done|dispos|closed$", regex=True) & ~low.str.contains("not|invalid|reject|withdr")] = COMPLETED
    out[s.isna()] = np.nan
    return out


def clean(df: pd.DataFrame, cutoff: str = C.OBS_CUTOFF) -> tuple[pd.DataFrame, dict]:
    """Deterministic cleaning. Never drops information silently: every action is counted."""
    q: dict = {"rows_in": len(df)}
    df = df.copy()
    for c in C.CAT_COLS + ["complaint_type", "complaint_sub_type", "resolving_office"]:
        if c in df:
            df[c] = df[c].astype("string").str.strip()
    if "channel" in df:
        ch = df["channel"].str.lower()
        canon = df.groupby(ch)["channel"].agg(lambda x: x.value_counts().index[0] if len(x) else None)
        df["channel"] = ch.map(canon)
    for c in ("area_type", "tariff"):
        if c in df:
            df[c] = df[c].fillna("Unknown")
    df["submitted_at"] = pd.to_datetime(df["submitted_at"], errors="coerce")
    if "completed_at" in df:
        df["completed_at"] = pd.to_datetime(df["completed_at"], errors="coerce")
    q["unparseable_submit_time"] = int(df["submitted_at"].isna().sum())
    df = df[df["submitted_at"].notna()]
    n0 = len(df)
    df = df.drop_duplicates()
    q["exact_duplicate_rows_removed"] = n0 - len(df)
    n0 = len(df)
    df = df.drop_duplicates("complaint_id", keep="first")
    q["duplicate_ids_removed"] = n0 - len(df)
    if "status" in df:
        df["status"] = _norm_status(df["status"])
    if {"completed_at", "status"} <= set(df.columns):
        dur = (df["completed_at"] - df["submitted_at"]).dt.total_seconds() / 3600
        df["duration_h"] = dur
        neg = (dur < 0)
        q["negative_durations_set_missing"] = int(neg.sum())
        df.loc[neg, ["completed_at", "duration_h"]] = [pd.NaT, np.nan]
        # completed rows with no valid timestamp can't be used as duration observations
        df["duration_valid"] = (df["status"] == COMPLETED) & df["duration_h"].notna()
        q["completed_without_valid_duration"] = int(((df["status"] == COMPLETED) & ~df["duration_valid"]).sum())
        df["censored"] = df["status"] == PENDING
        q["pending_right_censored"] = int(df["censored"].sum())
    df["obs_cutoff"] = pd.Timestamp(cutoff)
    q["rows_out"] = len(df)
    return df.reset_index(drop=True), q


def load_rules(path: str | Path) -> pd.DataFrame:
    p = Path(path)
    r = pd.read_csv(p)
    r, info = map_columns(r, C.RULE_ALIASES)
    need = ["complaint_type", "complaint_sub_type", "allowed_hours"]
    miss = [c for c in need if c not in r]
    if miss:
        raise ValueError(f"rules file {p} is missing {miss}; extend RULE_ALIASES in ml/config.py. Columns: {list(r.columns)}")
    for c in ("complaint_type", "complaint_sub_type"):
        r[c] = r[c].astype("string").str.strip()
    r["allowed_hours"] = pd.to_numeric(r["allowed_hours"], errors="coerce")
    if "is_safety_critical" not in r:
        r["is_safety_critical"] = _provisional_safety(r)
        r.attrs["safety_source"] = "PROVISIONAL keyword match - must be confirmed against approved utility rules"
    else:
        r["is_safety_critical"] = r["is_safety_critical"].fillna(0).astype(int)
        r.attrs["safety_source"] = "rules file column"
    return r.dropna(subset=["allowed_hours"]).drop_duplicates(["complaint_type", "complaint_sub_type"]).reset_index(drop=True)


SAFETY_KEYWORDS = ["live wire", "fallen", "broken wire", "snapped", "spark", "shock", "electrocut", "earthing",
                   "fire", "hazard", "dangerous", "leaning pole", "damaged pole", "pole fall", "accident"]


def _provisional_safety(r: pd.DataFrame) -> pd.Series:
    txt = (r["complaint_type"].fillna("") + " " + r["complaint_sub_type"].fillna("")).str.lower()
    return txt.apply(lambda t: int(any(k in t for k in SAFETY_KEYWORDS)))


def attach_rules(df: pd.DataFrame, rules: pd.DataFrame) -> pd.DataFrame:
    m = rules.set_index(["complaint_type", "complaint_sub_type"])
    key = pd.MultiIndex.from_frame(df[["complaint_type", "complaint_sub_type"]])
    df = df.copy()
    df["rule_hours"] = m["allowed_hours"].reindex(key).to_numpy()
    df["is_safety"] = m["is_safety_critical"].reindex(key).fillna(0).to_numpy().astype(int)
    return df


def add_breach_label(df: pd.DataFrame, cutoff: str = C.OBS_CUTOFF) -> pd.DataFrame:
    """breach = 1/0 when known, NaN when unknown.

    Completed: duration > allowed. Pending: breach=1 only if the allowed time has already elapsed at the
    observation cutoff (a *known* breach); otherwise unknown (right-censored) -> NaN, never 0.
    """
    df = df.copy()
    b = pd.Series(np.nan, index=df.index)
    ok = df["duration_valid"] & df["rule_hours"].notna()
    b[ok] = (df.loc[ok, "duration_h"] > df.loc[ok, "rule_hours"]).astype(float)
    elapsed = (pd.Timestamp(cutoff) - df["submitted_at"]).dt.total_seconds() / 3600
    pend = df["censored"] & df["rule_hours"].notna() & (elapsed > df["rule_hours"])
    b[pend] = 1.0
    df["breach"] = b
    return df


def split_temporal(df: pd.DataFrame):
    t = df["submitted_at"]
    tr = df[(t >= C.TRAIN_START) & (t < C.VAL_START)]
    va = df[(t >= C.VAL_START) & (t < C.TEST_START)]
    te = df[(t >= C.TEST_START) & (t < C.DATA_END)]
    return tr.reset_index(drop=True), va.reset_index(drop=True), te.reset_index(drop=True)
