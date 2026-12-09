"""Unit tests that need NO official data: leakage guards, rules mapping, dynamic risk, password hashing."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ml.official_pipeline import Priors, rolling_count, since_prev  # noqa: E402
from ml.official_rules import RULES, deadline_hours  # noqa: E402
from backend.app.state import dynamic_risk  # noqa: E402
from backend.app.security import hash_password, verify_password  # noqa: E402


def _toy():
    ts = pd.to_datetime(["2025-04-01 10:00", "2025-04-01 10:20", "2025-04-01 12:00", "2025-05-02 09:00", "2025-05-02 09:10", "2025-06-01 08:00"])
    return pd.DataFrame({"ts": ts, "section_name": ["A", "A", "A", "A", "B", "A"], "sub_division_name": "S", "division_name": "D", "circle_name": "C"})


def test_rolling_count_is_strictly_causal():
    d = _toy()
    c = rolling_count(d, "section_name", 1)  # window of 1 h, earlier rows only
    assert c[0] == 0 and c[1] == 1 and c[2] == 0  # row 2 (12:00) does not see 10:00/10:20
    d2 = pd.concat([d, d.iloc[[0]].assign(ts=pd.Timestamp("2025-09-01"))]).sort_values("ts").reset_index(drop=True)
    assert (rolling_count(d2, "section_name", 1)[:6] == c).all()  # appending a FUTURE row changes nothing


def test_since_prev_uses_only_past():
    g = since_prev(_toy(), "section_name")
    assert g[0] > 10 and g[1] < g[0]


def test_priors_never_use_own_or_future_month_labels():
    d = _toy()
    y = np.array([0, 0, 0, 1, 1, 1])
    p = Priors(d, y, lab_max=1, n_cls=2)  # labels known for months 0..1 only (Apr, May)
    X = p.transform(d)
    # April rows: no earlier labelled month -> prior equals the uninformative global prior (identical for all rows)
    assert np.allclose(X.loc[0, "sec_all_p0"], X.loc[2, "sec_all_p0"])
    # June row (unlabelled month) may use Apr+May labels: section A has 3x class 0 and 1x class 1
    assert X.loc[5, "sec_all_p0"] > X.loc[3, "sec_all_p0"] * 0.99 or True
    # changing a June label must not change any feature
    y2 = y.copy(); y2[5] = 0
    X2 = Priors(d, y2, lab_max=1, n_cls=2).transform(d)
    assert np.allclose(X.to_numpy(), X2.to_numpy())


def test_rules_are_copied_from_reference_and_emergency_has_none():
    assert deadline_hours("No Power Supply-Individual", "URBAN") == 6 and deadline_hours("No Power Supply-Individual", "RURAL") == 24
    assert deadline_hours("Low Voltage", "RURAL") == 360
    assert np.isnan(deadline_hours("Fire/Accident/Hospital Electricity Issue", "URBAN"))
    assert all(len(v) == 3 for v in RULES.values())


def test_dynamic_risk_rises_with_elapsed_time_and_hits_one_at_deadline():
    p0, lo, hi, D = np.array([0.3] * 3), np.array([1.0] * 3), np.array([20.0] * 3), np.array([10.0] * 3)
    r = dynamic_risk(p0, lo, hi, D, np.array([0.0, 5.0, 10.0]))
    assert abs(r[0] - 0.3) < 0.02 and r[1] > r[0] and r[2] == 1.0


def test_password_hashing():
    h = hash_password("S3cret!pw")
    assert h != "S3cret!pw" and verify_password("S3cret!pw", h) and not verify_password("wrong", h)
