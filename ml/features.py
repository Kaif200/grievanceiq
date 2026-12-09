"""Leakage-safe feature engineering.

Three feature families:
  1. Calendar/intake  - hour, weekday, month, season, channel, location hierarchy, area type, tariff.
  2. Rolling volume   - counts of *earlier* complaints (intake only, no labels) in the same section /
                        sub-division / division over several windows. Strictly causal.
  3. Historical priors- label-derived location history (type shares, delay rates, mean log-duration),
                        smoothed up the hierarchy. For TRAINING rows these use only earlier months
                        (expanding window); validation/test rows use the whole training period.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from . import config as C

SEASONS = {0: "summer", 1: "monsoon", 2: "post-monsoon", 3: "winter"}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def season_code(month: np.ndarray) -> np.ndarray:
    s = np.full(month.shape, 3)
    s[(month >= 3) & (month <= 5)] = 0
    s[(month >= 6) & (month <= 9)] = 1
    s[(month >= 10) & (month <= 11)] = 2
    return s


def rolling_count(df: pd.DataFrame, key: str, hours: float) -> np.ndarray:
    """# of strictly earlier rows with the same key in the preceding `hours` (vectorised)."""
    t = (df["submitted_at"].astype("datetime64[ns]").astype("int64").to_numpy() // 1_000_000_000).astype(np.float64)
    codes = pd.factorize(df[key])[0].astype(np.float64)
    BIG = 1e11
    comp = codes * BIG + t
    order = np.argsort(comp, kind="stable")
    cs = comp[order]
    left = np.searchsorted(cs, cs - hours * 3600, side="left")
    start = np.searchsorted(cs, codes[order] * BIG, side="left")
    left = np.maximum(left, start)
    # earlier-or-equal rows excluding self; ties share timestamps, so use position within sorted order
    cnt = np.arange(len(cs)) - left
    out = np.empty(len(df))
    out[order] = np.maximum(cnt, 0)
    return out


def time_features(df: pd.DataFrame) -> pd.DataFrame:
    ts = pd.DatetimeIndex(df["submitted_at"])
    hour = ts.hour.to_numpy()
    f = pd.DataFrame(index=df.index)
    f["hour"] = hour
    f["dow"] = ts.day_of_week.to_numpy()
    f["month"] = ts.month.to_numpy()
    f["dom"] = ts.day.to_numpy()
    f["is_weekend"] = (f["dow"] >= 5).astype(int)
    f["season"] = season_code(f["month"].to_numpy())
    f["hour_sin"] = np.sin(2 * np.pi * hour / 24)
    f["hour_cos"] = np.cos(2 * np.pi * hour / 24)
    f["is_night"] = ((hour < 6) | (hour >= 20)).astype(int)
    return f


def volume_features(df: pd.DataFrame) -> pd.DataFrame:
    f = pd.DataFrame(index=df.index)
    f["vol_sec_24h"] = rolling_count(df, "section", 24)
    f["vol_sec_7d"] = rolling_count(df, "section", 168)
    f["vol_sec_3h"] = rolling_count(df, "section", 3)
    f["vol_sdv_6h"] = rolling_count(df, "subdivision", 6)
    f["vol_sdv_24h"] = rolling_count(df, "subdivision", 24)
    f["vol_div_3h"] = rolling_count(df, "division", 3)
    f["vol_div_24h"] = rolling_count(df, "division", 24)
    f["vol_div_7d"] = rolling_count(df, "division", 168)
    f["surge_sdv"] = (f["vol_sdv_6h"] * 4 + 1) / (f["vol_sdv_24h"] + 1)
    f["surge_div"] = (f["vol_div_3h"] * 8 + 1) / (f["vol_div_24h"] + 1)
    return f


class FeatureBuilder:
    """Fit on the TRAINING period; transform any period."""

    ALPHA_TYPE = 20.0
    ALPHA_STAT = 30.0

    def fit(self, train: pd.DataFrame, types: list[str]):
        self.types = list(types)
        self.cats = {c: sorted(train[c].dropna().astype(str).unique().tolist()) for c in C.CAT_COLS}
        self.sec_cats = self.cats["section"]
        self.div_cats = self.cats["division"]
        sec_idx = {s: i for i, s in enumerate(self.sec_cats)}
        div_idx = {d: i for i, d in enumerate(self.div_cats)}
        self.sec_idx, self.div_idx = sec_idx, div_idx
        m = (train["submitted_at"].dt.year.to_numpy() - 2025) * 12 + train["submitted_at"].dt.month.to_numpy() - 4
        self.n_months = int(m.max()) + 1
        M, S, D, T = self.n_months, len(sec_idx), len(div_idx), len(types)
        si = train["section"].astype(str).map(sec_idx).to_numpy()
        di = train["division"].astype(str).map(div_idx).to_numpy()
        ti = train["complaint_type"].astype(str).map({t: i for i, t in enumerate(types)}).to_numpy()
        ok = ~(pd.isna(si) | pd.isna(di) | pd.isna(ti))
        si, di, ti, mm = si[ok].astype(int), di[ok].astype(int), ti[ok].astype(int), m[ok]
        cs = np.zeros((M, S, T)); np.add.at(cs, (mm, si, ti), 1)
        cd = np.zeros((M, D, T)); np.add.at(cd, (mm, di, ti), 1)
        # duration / breach stats use completed rows with a known duration
        d = train.loc[train["duration_valid"]] if "duration_valid" in train else train.iloc[0:0]
        dm = ((d["submitted_at"].dt.year.to_numpy() - 2025) * 12 + d["submitted_at"].dt.month.to_numpy() - 4)
        dsi = d["section"].astype(str).map(sec_idx).to_numpy(); ddi = d["division"].astype(str).map(div_idx).to_numpy()
        dok = ~(pd.isna(dsi) | pd.isna(ddi))
        dsi, ddi, dm = dsi[dok].astype(int), ddi[dok].astype(int), dm[dok]
        ld = np.log1p(d["duration_h"].to_numpy()[dok])
        br = (d["duration_h"].to_numpy()[dok] > d["rule_hours"].to_numpy()[dok]).astype(float)
        stats = {}
        for name, idx, size in (("sec", dsi, S), ("div", ddi, D)):
            arr = np.zeros((M, size, 3))  # n, sum logdur, sum breach
            np.add.at(arr[:, :, 0], (dm, idx), 1)
            np.add.at(arr[:, :, 1], (dm, idx), ld)
            np.add.at(arr[:, :, 2], (dm, idx), br)
            stats[name] = arr
        pad = lambda a: np.concatenate([np.zeros((1,) + a.shape[1:]), np.cumsum(a, 0)], 0)
        self.cum_sec_type, self.cum_div_type = pad(cs), pad(cd)
        self.cum_sec_stat, self.cum_div_stat = pad(stats["sec"]), pad(stats["div"])
        sec2div = np.full(S, -1)
        for s, dv in train[["section", "division"]].drop_duplicates().astype(str).itertuples(index=False):
            sec2div[sec_idx[s]] = div_idx[dv]
        self.sec2div = sec2div
        return self

    # -- priors -------------------------------------------------------------------------------
    def _priors(self, df: pd.DataFrame, is_train: bool) -> pd.DataFrame:
        n = len(df)
        T = len(self.types)
        si = df["section"].astype(str).map(self.sec_idx).fillna(-1).astype(int).to_numpy()
        di = df["division"].astype(str).map(self.div_idx).fillna(-1).astype(int).to_numpy()
        if is_train:
            m = (df["submitted_at"].dt.year.to_numpy() - 2025) * 12 + df["submitted_at"].dt.month.to_numpy() - 4
            k = np.clip(m, 0, self.n_months)
        else:
            k = np.full(n, self.n_months)
        gl_t = self.cum_div_type[self.n_months].sum(0)
        gl_p = (gl_t + 1) / (gl_t.sum() + T)
        cd = np.where((di >= 0)[:, None], self.cum_div_type[k, np.maximum(di, 0), :], 0.0)
        div_p = (cd + self.ALPHA_TYPE * gl_p) / (cd.sum(1, keepdims=True) + self.ALPHA_TYPE)
        cs = np.where((si >= 0)[:, None], self.cum_sec_type[k, np.maximum(si, 0), :], 0.0)
        sec_p = (cs + self.ALPHA_TYPE * div_p) / (cs.sum(1, keepdims=True) + self.ALPHA_TYPE)
        out = {}
        for j, t in enumerate(self.types):
            out[f"sec_p_{slug(t)}"] = sec_p[:, j]
            out[f"div_p_{slug(t)}"] = div_p[:, j]
        out["sec_hist_n"] = np.log1p(cs.sum(1))
        # duration/breach statistics
        g = self.cum_div_stat[self.n_months].sum(0)
        g_ld, g_br = g[1] / max(g[0], 1), g[2] / max(g[0], 1)
        ds = np.where((di >= 0)[:, None], self.cum_div_stat[k, np.maximum(di, 0), :], 0.0)
        ss = np.where((si >= 0)[:, None], self.cum_sec_stat[k, np.maximum(si, 0), :], 0.0)
        a = self.ALPHA_STAT
        div_ld = (ds[:, 1] + a * g_ld) / (ds[:, 0] + a); div_br = (ds[:, 2] + a * g_br) / (ds[:, 0] + a)
        out["div_logdur"] = div_ld; out["div_breach_rate"] = div_br
        out["sec_logdur"] = (ss[:, 1] + a * div_ld) / (ss[:, 0] + a)
        out["sec_breach_rate"] = (ss[:, 2] + a * div_br) / (ss[:, 0] + a)
        return pd.DataFrame(out, index=df.index)

    def transform(self, df: pd.DataFrame, is_train: bool = False) -> pd.DataFrame:
        X = pd.concat([self._cats(df), time_features(df), volume_features(df), self._priors(df, is_train)], axis=1)
        return X

    def _cats(self, df):
        out = pd.DataFrame(index=df.index)
        for c in C.CAT_COLS:
            out[c] = pd.Categorical(df[c].astype(str), categories=self.cats[c])
        return out

    def add_label_cats(self, X: pd.DataFrame, types, subs, rule_hours, all_types, all_subs) -> pd.DataFrame:
        X = X.copy()
        X["pred_type"] = pd.Categorical(pd.Series(np.asarray(types), index=X.index).astype(str), categories=all_types)
        X["pred_sub"] = pd.Categorical(pd.Series(np.asarray(subs), index=X.index).astype(str), categories=all_subs)
        X["rule_hours_log"] = np.log1p(np.asarray(rule_hours, dtype=float))
        return X
