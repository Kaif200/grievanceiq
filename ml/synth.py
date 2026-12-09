"""SYNTHETIC data generator for GrievanceIQ demos and pipeline testing.

The official challenge dataset is confidential and is NOT part of this repository. This module
produces a statistically structured stand-in with the *same schema* (masked ids, channel,
timestamp, location hierarchy, rural/urban, tariff, type/sub-type, status, completion time,
resolving office). Every number derived from it is a SYNTHETIC-DATA result and must never be
presented as an official challenge score.

Planted structure (so that models have something real to learn, and so detectors can be
checked against ground truth that real data does not offer):
  * type/sub-type depend on channel, area type, tariff, hour, season, storm days and a persistent
    per-section bias (so *historical* location patterns are informative);
  * resolving office follows type-dependent routing habits (own section, sub-division, division,
    customer-care centre, circle safety cell, neighbouring section);
  * resolution time is log-normal around a fraction of the allowed time, modulated by section
    speed, weekends, nights, monsoon and the resolving level;
  * ~220 outage events (burst of "No power in area" complaints across a sub-division);
  * ~5% of complaints are re-lodged duplicates;
  * deliberate data-quality defects (missing tariff, label whitespace/case noise, exact duplicate
    rows, negative durations) so the data-quality report and cleaning code are exercised.

Usage:  python -m ml.synth --n 150000
"""
from __future__ import annotations

import argparse
import numpy as np
import pandas as pd

from . import config as C
from .taxonomy import TAXONOMY, TYPES, TYPE_BASE, INFRA_TYPES, CHANNELS, TARIFFS, rules_frame

LEVELS = ["SEC", "SDV", "DIV", "CIR", "CCC", "SAF", "NBR"]


def build_hierarchy(rng: np.random.Generator) -> pd.DataFrame:
    div_counts = [3, 3, 2, 3, 3]
    rows, d, s, ss = [], 0, 0, 0
    for c, nd in enumerate(div_counts, 1):
        for _ in range(nd):
            d += 1
            urban_p = rng.beta(2, 3)
            for _ in range(int(rng.integers(2, 5))):
                s += 1
                for _ in range(int(rng.integers(2, 5))):
                    ss += 1
                    urban = rng.random() < urban_p
                    rows.append(dict(
                        circle=f"CIR-{c:02d}", division=f"DIV-{d:02d}", subdivision=f"SDV-{s:03d}",
                        section=f"SEC-{ss:04d}", area_type="Urban" if urban else "Rural",
                        weight=float(rng.lognormal(0, .6) * (1.6 if urban else 1.0)),
                        speed=float(rng.lognormal(0, .25)),
                        office_section=f"OFC-SEC-{ss:04d}", office_subdiv=f"OFC-SDV-{s:03d}",
                        office_div=f"OFC-DIV-{d:02d}", office_circle=f"OFC-CIR-{c:02d}",
                        office_safety=f"OFC-SAF-{c:02d}"))
    return pd.DataFrame(rows)


def _gumbel_choice(logits: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    return np.argmax(logits + rng.gumbel(size=logits.shape), axis=1)


def _season(month: np.ndarray) -> np.ndarray:
    # 0 summer (Mar-May) 1 monsoon (Jun-Sep) 2 post-monsoon (Oct-Nov) 3 winter (Dec-Feb)
    s = np.full(month.shape, 3)
    s[(month >= 3) & (month <= 5)] = 0
    s[(month >= 6) & (month <= 9)] = 1
    s[(month >= 10) & (month <= 11)] = 2
    return s


def _effect_tables():
    T = len(TYPES)
    ti = {t: i for i, t in enumerate(TYPES)}
    chan = np.zeros((len(CHANNELS), T))
    ci = {c: i for i, c in enumerate(CHANNELS)}
    for (ch, t), v in {("Web Portal", "Billing"): .7, ("Mobile App", "Billing"): .7, ("Office Walk-in", "Billing"): -.3,
                       ("Office Walk-in", "New Connection / Load"): 1.0, ("Web Portal", "New Connection / Load"): .4,
                       ("Toll-free 1912", "Supply Interruption"): .3, ("WhatsApp", "Supply Interruption"): .2,
                       ("Toll-free 1912", "Safety Hazard"): .5, ("Email", "General Enquiry"): 1.0,
                       ("WhatsApp", "General Enquiry"): .4, ("Email", "Service & Conduct"): .8,
                       ("Office Walk-in", "Metering"): .5, ("Mobile App", "Street Light"): .4}.items():
        chan[ci[ch], ti[t]] = v
    area = np.zeros((2, T))  # 0 Rural 1 Urban
    for (a, t), v in {(0, "Supply Interruption"): .3, (0, "Voltage Problem"): .5, (0, "Distribution Equipment"): .4,
                      (0, "Billing"): -.2, (0, "Safety Hazard"): .2, (1, "Billing"): .2, (1, "Metering"): .3,
                      (1, "Street Light"): .3, (1, "General Enquiry"): .2}.items():
        area[a, ti[t]] = v
    tar = np.zeros((len(TARIFFS), T))
    tj = {t: i for i, t in enumerate(TARIFFS)}
    for (a, t), v in {("Agriculture", "Voltage Problem"): .8, ("Agriculture", "Distribution Equipment"): .6,
                      ("Agriculture", "Billing"): -.3, ("Commercial", "Billing"): .3, ("Commercial", "Metering"): .4,
                      ("Industrial (LT)", "Voltage Problem"): .7, ("Industrial (LT)", "Supply Interruption"): .2,
                      ("HT Industrial", "Voltage Problem"): .6, ("HT Industrial", "Supply Interruption"): .3,
                      ("Public Utility", "Street Light"): 1.6, ("Domestic", "New Connection / Load"): .2}.items():
        tar[tj[a], ti[t]] = v
    hour = np.zeros((24, T))
    for h in range(24):
        if 17 <= h <= 23: hour[h, ti["Supply Interruption"]] += .4
        if h <= 5: hour[h, ti["Supply Interruption"]] += .3; hour[h, ti["Safety Hazard"]] += .3
        if h in (5, 6, 7, 18, 19, 20): hour[h, ti["Street Light"]] += .6
        if 10 <= h <= 16:
            for t in ("Billing", "New Connection / Load", "Metering", "Service & Conduct"):
                hour[h, ti[t]] += .4
    season = np.zeros((4, T))
    for (s, t), v in {(0, "Distribution Equipment"): .5, (0, "Voltage Problem"): .4, (0, "Supply Interruption"): .3,
                      (1, "Supply Interruption"): .5, (1, "Safety Hazard"): .9, (1, "Distribution Equipment"): .2,
                      (3, "Billing"): .1}.items():
        season[s, ti[t]] = v
    storm = np.zeros(T)
    for t, v in {"Supply Interruption": .8, "Safety Hazard": .9, "Distribution Equipment": .5}.items():
        storm[ti[t]] = v
    return chan, area, tar, hour, season, storm


def _sample_subtypes(types_idx, sec_idx, tariff_idx, season, area_idx, rng, sec_sub_bias, signal):
    n = len(types_idx)
    sub_global = {}
    k = 0
    for t in TYPES:
        for s in TAXONOMY[t]:
            sub_global[s[0]] = k
            k += 1
    out = np.empty(n, dtype=object)
    for ti, t in enumerate(TYPES):
        m = np.where(types_idx == ti)[0]
        if not len(m):
            continue
        subs = TAXONOMY[t]
        L = np.tile(np.log([s[3] for s in subs]), (len(m), 1))
        L += sec_sub_bias[sec_idx[m]][:, [sub_global[s[0]] for s in subs]]
        names = [s[0] for s in subs]

        def add(cond, name, v):
            if name in names:
                L[cond, names.index(name)] += v * signal
        add(season[m] == 0, "Transformer overload", .8)
        add(season[m] == 1, "Fallen / broken live wire", .6)
        add((season[m] == 1) | (season[m] == 0), "No power in area", .3)
        add(tariff_idx[m] == 1, "Wrong tariff applied", .5)
        add(tariff_idx[m] == 1, "Load enhancement", .6)
        add(tariff_idx[m] == 0, "Name / ownership change", .3)
        add(area_idx[m] == 0, "Meter stopped / not working", .3)
        add(area_idx[m] == 0, "No power - single consumer", -.2)
        add(tariff_idx[m] == 4, "Low voltage", .4)
        out[m] = np.array(names, dtype=object)[_gumbel_choice(L, rng)]
    return out


def generate(n: int = 150_000, seed: int = 7, signal: float = 1.4, n_events: int = 220, dup_rate: float = .05):
    rng = np.random.default_rng(seed)
    H = build_hierarchy(rng)
    ns, T = len(H), len(TYPES)
    chan_e, area_e, tar_e, hour_e, season_e, storm_e = _effect_tables()
    ti = {t: i for i, t in enumerate(TYPES)}

    start = pd.Timestamp(C.TRAIN_START)
    days = 365
    dts = pd.date_range(start, periods=days)
    mon = dts.month.to_numpy()
    sea = _season(mon)
    dw = 1 + .3 * (sea == 1) + .15 * (sea == 0) - .15 * (dts.day_of_week.to_numpy() >= 5)
    dw = dw * rng.lognormal(0, .12, days)
    storm_days = np.zeros(days, bool)
    mons = np.where(sea == 1)[0]
    storm_days[rng.choice(mons, 12, replace=False)] = True
    storm_days[rng.choice(np.where(sea == 0)[0], 4, replace=False)] = True
    dw = dw * np.where(storm_days, 1.8, 1.0)

    sec_idx = rng.choice(ns, n, p=H.weight / H.weight.sum())
    day = rng.choice(days, n, p=dw / dw.sum())
    hp = np.array([.5, .3, .2, .2, .3, .6, 1.3, 2.2, 3.0, 3.6, 3.8, 3.8, 3.3, 3.2, 3.4, 3.3, 3.2, 3.0, 3.0, 3.2, 2.9, 2.3, 1.6, .9])
    hour = rng.choice(24, n, p=hp / hp.sum())
    ts = (start + pd.to_timedelta(day, "D") + pd.to_timedelta(hour, "h") +
          pd.to_timedelta(rng.integers(0, 3600, n), "s")).to_numpy()
    area_idx = (H.area_type.to_numpy()[sec_idx] == "Urban").astype(int)

    pu = np.array([.30, .20, .25, .12, .05, .08]); pr = np.array([.45, .05, .10, .10, .28, .02])
    ch_idx = _gumbel_choice(np.log(np.where(area_idx[:, None] == 1, pu, pr)), rng)
    pt_u = np.array([.70, .15, .03, .02, .02, .08]); pt_r = np.array([.72, .06, .02, .01, .17, .02])
    tar_idx = _gumbel_choice(np.log(np.where(area_idx[:, None] == 1, pt_u, pt_r)), rng)

    sec_type_bias = rng.normal(0, .45, (ns, T))
    n_sub = sum(len(v) for v in TAXONOMY.values())
    sec_sub_bias = rng.normal(0, .30, (ns, n_sub))
    dom = pd.DatetimeIndex(ts).day.to_numpy()
    L = np.log(np.array([TYPE_BASE[t] for t in TYPES]))[None, :].repeat(n, 0)
    eff = chan_e[ch_idx] + area_e[area_idx] + tar_e[tar_idx] + hour_e[hour] + season_e[sea[day]] + storm_e[None, :] * storm_days[day][:, None]
    eff[:, ti["Billing"]] += .3 * ((dom >= 5) & (dom <= 20))
    L += signal * eff + sec_type_bias[sec_idx]
    type_idx = _gumbel_choice(L, rng)
    sub = _sample_subtypes(type_idx, sec_idx, tar_idx, sea[day], area_idx, rng, sec_sub_bias, signal)

    base = dict(sec=sec_idx, ts=ts, ch=ch_idx, tar=tar_idx, type=np.array(TYPES, dtype=object)[type_idx], sub=sub,
                event=np.full(n, -1), dup_of=np.full(n, -1), ev_end=np.full(n, np.datetime64("NaT"), "datetime64[ns]"))

    # ---- outage events ------------------------------------------------------------------
    sub_groups = H.groupby("subdivision").indices
    sub_names = list(sub_groups)
    ev_rows = []
    for e in range(n_events):
        sd = sub_names[int(rng.integers(len(sub_names)))]
        secs = sub_groups[sd]
        k = int(rng.integers(max(1, len(secs) // 2), len(secs) + 1))
        aff = rng.choice(secs, k, replace=False)
        d0 = int(rng.choice(days, p=dw / dw.sum()))
        t0 = start + pd.Timedelta(days=d0, hours=float(rng.uniform(0, 23)))
        dur = float(rng.uniform(1.5, 6))
        m = int(rng.integers(8, 40))
        offs = np.minimum(rng.exponential(.8, m), dur)
        for o in offs:
            s_ = int(rng.choice(aff))
            ev_rows.append((s_, t0 + pd.Timedelta(hours=float(o)), e, t0 + pd.Timedelta(hours=dur)))
    ne = len(ev_rows)
    ev_sec = np.array([r[0] for r in ev_rows]); ev_ts = pd.DatetimeIndex([r[1] for r in ev_rows]).to_numpy("datetime64[ns]")
    ev_id = np.array([r[2] for r in ev_rows]); ev_end = pd.DatetimeIndex([r[3] for r in ev_rows]).to_numpy("datetime64[ns]")
    ev_area = (H.area_type.to_numpy()[ev_sec] == "Urban").astype(int)
    ev_ch = _gumbel_choice(np.log(np.where(ev_area[:, None] == 1, pu, pr)), rng)
    ev_tar = _gumbel_choice(np.log(np.where(ev_area[:, None] == 1, pt_u, pt_r)), rng)
    ev = dict(sec=ev_sec, ts=ev_ts, ch=ev_ch, tar=ev_tar, type=np.full(ne, "Supply Interruption", dtype=object),
              sub=np.full(ne, "No power in area", dtype=object), event=ev_id, dup_of=np.full(ne, -1), ev_end=ev_end)
    A = {k: np.concatenate([base[k], ev[k]]) for k in base}
    n1 = len(A["sec"])

    # ---- duplicates (re-lodged complaints) ----------------------------------------------
    orig = rng.choice(np.where(A["event"] == -1)[0], int(n * dup_rate), replace=False)
    dts_off = pd.to_timedelta(rng.uniform(.3, 30, len(orig)), "h").to_numpy()
    d_area = (H.area_type.to_numpy()[A["sec"][orig]] == "Urban").astype(int)
    D = dict(sec=A["sec"][orig], ts=A["ts"][orig] + dts_off, ch=_gumbel_choice(np.log(np.where(
        d_area[:, None] == 1, pu, pr)), rng), tar=A["tar"][orig],
        type=A["type"][orig], sub=A["sub"][orig], event=np.full(len(orig), -1), dup_of=orig,
        ev_end=np.full(len(orig), np.datetime64("NaT"), "datetime64[ns]"))
    A = {k: np.concatenate([A[k], D[k]]) for k in A}
    N = len(A["sec"])

    # ---- durations ----------------------------------------------------------------------
    rule_h, ratio, safety = {}, {}, {}
    for t, subs in TAXONOMY.items():
        for s in subs:
            rule_h[s[0]], safety[s[0]], ratio[s[0]] = s[1], s[2], s[4]
    sub_arr = A["sub"]
    H_allowed = np.array([rule_h[s] for s in sub_arr], float)
    med = H_allowed * np.array([ratio[s] for s in sub_arr]) * .7
    tsx = pd.DatetimeIndex(A["ts"])
    hr, dow, mo = tsx.hour.to_numpy(), tsx.day_of_week.to_numpy(), tsx.month.to_numpy()
    med = med * H.speed.to_numpy()[A["sec"]] * np.where(dow >= 5, 1.2, 1.0) * np.where((hr < 6) | (hr >= 20), 1.15, 1.0)
    infra = np.isin(A["type"], list(INFRA_TYPES))
    med = med * np.where(infra & (_season(mo) == 1), 1.25, 1.0)
    med = med * np.array([{4: 1.2, 2: .85, 3: .85}.get(t, 1.0) for t in A["tar"]])
    med = med * np.where(A["ch"] == 4, .9, 1.0)

    # ---- resolving office ---------------------------------------------------------------
    lv = {"Supply Interruption": [.85, .10, 0, 0, 0, 0, .05], "Voltage Problem": [.25, .70, .05, 0, 0, 0, 0],
          "Billing": [0, .80, 0, 0, .20, 0, 0], "Metering": [.20, .75, .05, 0, 0, 0, 0],
          "Distribution Equipment": [.10, .35, .55, 0, 0, 0, 0], "Safety Hazard": [.70, 0, 0, 0, 0, .30, 0],
          "New Connection / Load": [0, .90, .10, 0, 0, 0, 0], "Street Light": [.90, .10, 0, 0, 0, 0, 0],
          "Service & Conduct": [0, .40, 0, 0, .60, 0, 0], "General Enquiry": [0, .20, 0, 0, .80, 0, 0]}
    P = np.array([lv[t] for t in A["type"]], float)
    remote = np.isin(A["ch"], [1, 2, 3, 5]) & np.isin(A["type"], ["Billing", "Service & Conduct", "General Enquiry", "Metering"])
    shift = np.where(remote, np.minimum(.25, P[:, 1]), 0)
    P[:, 1] -= shift; P[:, 4] += shift
    lvl = _gumbel_choice(np.log(P + 1e-12), rng)
    med = med * np.where(lvl == 2, 1.3, np.where(lvl == 3, 1.4, 1.0))
    dur_h = np.maximum(med * np.exp(rng.normal(0, .6, N)), .2)
    # event complaints are resolved when the outage is restored
    is_ev = A["event"] >= 0
    dur_h[is_ev] = np.maximum((A["ev_end"][is_ev] - A["ts"][is_ev]) / np.timedelta64(1, "h") + rng.exponential(.4, is_ev.sum()), .2)
    # duplicates resolve together with the original complaint
    isd = A["dup_of"] >= 0
    o = A["dup_of"][isd]
    orig_done = A["ts"][o] + (dur_h[o] * 3600e9).astype("timedelta64[ns]")
    dur_h[isd] = np.maximum((orig_done - A["ts"][isd]) / np.timedelta64(1, "h") + rng.exponential(.3, isd.sum()), .2)
    done = A["ts"] + (dur_h * 3600e9).astype("timedelta64[ns]")

    sec_rows = H.iloc[A["sec"]].reset_index(drop=True)
    office = np.empty(N, dtype=object)
    own, sdv, dvo, cir = (sec_rows.office_section.to_numpy(), sec_rows.office_subdiv.to_numpy(),
                          sec_rows.office_div.to_numpy(), sec_rows.office_circle.to_numpy())
    saf = sec_rows.office_safety.to_numpy()
    nbr = own.copy()
    starts = H.groupby("subdivision").indices
    for sd, secs in starts.items():
        m = np.where(sec_rows.subdivision.to_numpy() == sd)[0]
        if len(secs) > 1 and len(m):
            local = np.searchsorted(secs, A["sec"][m])
            nbr[m] = H.office_section.to_numpy()[secs[(local + 1 + rng.integers(0, len(secs) - 1, len(m))) % len(secs)]]
    for code, arr in enumerate([own, sdv, dvo, cir, np.full(N, "OFC-CCC-01", object), saf, nbr]):
        office[lvl == code] = arr[lvl == code]

    # ---- status ----------------------------------------------------------------------------
    cutoff = pd.Timestamp(C.OBS_CUTOFF).to_datetime64()
    stuck = rng.random(N) < .008
    status = np.where((done > cutoff) | stuck, "Pending", "Completed").astype(object)
    r = rng.random(N)
    status[(status == "Completed") & (r < .015)] = "Closed - Not Valid"
    status[(status == "Completed") & (r >= .015) & (r < .025)] = "Withdrawn"
    completed_at = np.where(status == "Pending", np.datetime64("NaT"), done)
    office_out = office.copy()

    ids = set()
    raw = rng.integers(10 ** 11, 9 * 10 ** 11, N * 2)
    uniq = pd.unique(raw)[:N]
    cid = np.array([f"C{int(x):012d}" for x in uniq], dtype=object)
    order = np.argsort(A["ts"], kind="stable")

    df = pd.DataFrame({
        "complaint_id": cid, "channel": np.array(CHANNELS, dtype=object)[A["ch"]], "submitted_at": A["ts"],
        "circle": sec_rows.circle.to_numpy(), "division": sec_rows.division.to_numpy(),
        "subdivision": sec_rows.subdivision.to_numpy(), "section": sec_rows.section.to_numpy(),
        "area_type": sec_rows.area_type.to_numpy(), "tariff": np.array(TARIFFS, dtype=object)[A["tar"]],
        "complaint_type": A["type"], "complaint_sub_type": A["sub"], "status": status,
        "completed_at": completed_at, "resolving_office": office_out})
    gt = pd.DataFrame({"complaint_id": cid, "synthetic_outage_event": A["event"],
                       "synthetic_dup_of": np.where(A["dup_of"] >= 0, cid[np.maximum(A["dup_of"], 0)], ""),
                       "synthetic_is_safety": [safety[s] for s in sub_arr]})
    df = df.iloc[order].reset_index(drop=True)
    gt = gt.iloc[order].reset_index(drop=True)

    # ---- deliberate data-quality defects ------------------------------------------------------
    m = rng.random(len(df)) < .015; df.loc[m, "tariff"] = None
    m = rng.random(len(df)) < .008; df.loc[m, "channel"] = df.loc[m, "channel"].str.upper() + " "
    neg = rng.choice(len(df), 60, replace=False)
    comp = df.loc[neg, "completed_at"].notna()
    df.loc[neg[comp.to_numpy()], "completed_at"] = df.loc[neg[comp.to_numpy()], "submitted_at"] - pd.Timedelta(hours=1)
    dup_rows = df.sample(40, random_state=seed)
    df = pd.concat([df, dup_rows], ignore_index=True).sort_values("submitted_at", kind="stable").reset_index(drop=True)
    return df, gt, H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=150_000)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    df, gt, H = generate(a.n, a.seed)
    C.SYN_DIR.mkdir(parents=True, exist_ok=True)
    C.RULES_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(C.SYN_DIR / "complaints_synthetic.csv", index=False)
    gt.to_csv(C.SYN_DIR / "synthetic_ground_truth.csv", index=False)
    H.to_csv(C.SYN_DIR / "hierarchy_synthetic.csv", index=False)
    df.head(5000).to_csv(C.SYN_DIR / "sample_complaints_synthetic.csv", index=False)
    rules_frame().to_csv(C.RULES_DIR / "response_time_rules_SYNTHETIC.csv", index=False)
    print(f"wrote {len(df):,} SYNTHETIC rows -> {C.SYN_DIR}")
    print(df.status.value_counts().to_string())


if __name__ == "__main__":
    main()
