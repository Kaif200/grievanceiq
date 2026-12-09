"""Deadline mapping from the OFFICIAL response-time rules reference to the dataset's sub-types.

The reference file lists the utility's standard periods by free-text complaint description
(23 rows, e.g. "Normal Fuse-off: Town/Cities within 6 hours, Rural within 24 hours"). The data labels
complaints by 11 sub-types, so each sub-type has to be matched to a rule row. The matching below is a
PROVISIONAL reading of those rows and MUST be confirmed with the utility; no period is invented:
every number is copied from the reference file.  Emergency has NO row in the file, so it has no deadline
here (it is handled by priority, never by a made-up statutory limit).
"""
import numpy as np

# sub-type -> (urban_hours, rural_hours, rule row used)
RULES = {
    "No Power Supply-Individual": (6, 24, "Normal Fuse-off: Town/Cities 6 h, Rural 24 h"),
    "No Power Supply-Area": (12, 24, "Line Break down: Town/Cities 12 h, Rural 24 h"),
    "Low Voltage": (360, 360, "Improve voltage variation within 15 days"),
    "High Voltage": (360, 360, "Improve voltage variation within 15 days"),
    "Voltage Fluctuation": (360, 360, "Improve voltage variation within 15 days"),
    "Meter Burnt": (360, 360, "Replacement of burnt meters within 15 days of payment"),
    "Meter Faulty": (360, 360, "Complaints about meter: 15 days (closest row)"),
    "Bill Revision": (720, 720, "Resolve bill complaints within 30 days"),
    "Arrears wrong": (720, 720, "Resolve bill complaints within 30 days"),
    "Wrong Reading": (720, 720, "Resolve bill complaints within 30 days"),
    "Fire/Accident/Hospital Electricity Issue": (np.nan, np.nan, "No row in the rules file - priority handling, no deadline"),
}


def deadline_hours(sub_type: str, segment: str) -> float:
    r = RULES.get(sub_type)
    if r is None:
        return np.nan
    return r[0] if str(segment).upper().startswith("URBAN") else r[1]


def deadline_series(subs, segments):
    import pandas as pd
    out = np.full(len(subs), np.nan)
    s = np.asarray(subs, dtype=object); g = np.asarray(segments, dtype=object)
    for sub, (u, r, _) in RULES.items():
        m = s == sub
        out[m & np.char.startswith(np.char.upper(g.astype(str)), "URBAN")] = u
        out[m & ~np.char.startswith(np.char.upper(g.astype(str)), "URBAN")] = r
    return out
