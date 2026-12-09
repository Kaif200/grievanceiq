"""API tests. They need the locally built artifacts (python -m ml.app_build) and are skipped otherwise."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["GIQ_DATABASE_URL"] = f"sqlite:///{tempfile.gettempdir()}/giq_test.db"
os.environ["GIQ_DEMO_PASSWORD"] = "Test-pass-123!"
os.environ["GIQ_SECRET_KEY"] = "test-secret"

pytestmark = pytest.mark.skipif(not (ROOT / "data/processed/val_scored.parquet").exists(), reason="build artifacts missing")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from backend.app.main import app
    with TestClient(app) as c:
        yield c


def login(client, user):
    r = client.post("/api/auth/login", json={"username": user, "password": "Test-pass-123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_requires_auth(client):
    assert client.get("/api/dashboard/summary").status_code == 401


def test_bad_login_and_throttle(client):
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "throttle_probe", "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "throttle_probe", "password": "nope"}).status_code == 429


def test_rbac_and_audit(client):
    a = login(client, "analyst")
    assert client.get("/api/dashboard/summary?period=val", headers=a).status_code == 200
    assert client.get("/api/audit", headers=a).status_code == 403
    assert client.post("/api/feedback", headers=a, json={"complaint_id": "x", "kind": "accept"}).status_code == 403
    ad = login(client, "admin")
    assert client.get("/api/audit", headers=ad).status_code == 200


def test_predict_validates_hierarchy(client):
    o = login(client, "officer")
    bad = {"source": "Call Centre", "submitted_at": "2026-02-10T18:30", "circle": "NOPE", "division": "x", "subdivision": "y", "section": "z", "segment": "URBAN", "category": "DOM_OTH"}
    assert client.post("/api/predict", headers=o, json=bad).status_code == 422


def test_predict_end_to_end_and_human_control(client):
    o = login(client, "officer")
    m = client.get("/api/meta", headers=o).json()
    c = next(iter(m["hierarchy"])); d = next(iter(m["hierarchy"][c])); s = next(iter(m["hierarchy"][c][d])); sec = m["hierarchy"][c][d][s][0]
    body = {"source": m["sources"][0], "submitted_at": "2026-02-10T18:30", "circle": c, "division": d, "subdivision": s, "section": sec,
            "segment": m["segments"][0], "category": m["categories"][0], "submit": True}
    r = client.post("/api/predict", headers=o, json=body)
    assert r.status_code == 200, r.text
    j = r.json()
    p = j["prediction"]
    assert p["complaint_type"] in m["types"] and 0 <= p["breach_probability"] <= 1 and p["recommended_office"]
    assert j["requires_human_approval"] and j["saved_as"].startswith("L")
    live = client.get("/api/complaints?period=live&size=5", headers=o).json()
    assert live["total"] >= 1


def test_feedback_four_eyes(client):
    o = login(client, "officer"); sup = login(client, "supervisor")
    cid = client.get("/api/complaints?period=val&size=1", headers=o).json()["rows"][0]["complaint_id"]
    fid = client.post("/api/feedback", headers=o, json={"complaint_id": cid, "kind": "accept"}).json()["id"]
    assert client.post(f"/api/feedback/{fid}/review", headers=o, json={"decision": "approved"}).status_code == 403
    assert client.post(f"/api/feedback/{fid}/review", headers=sup, json={"decision": "approved"}).status_code == 200
    assert any(x["complaint_id"] == cid for x in client.get("/api/feedback/export-approved", headers=sup).json())
