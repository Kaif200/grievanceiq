import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_env():
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if line.strip() and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()

SECRET_KEY = os.environ.get("GIQ_SECRET_KEY") or os.urandom(32).hex()  # random per start if unset (sessions reset on restart)
DATABASE_URL = os.environ.get("GIQ_DATABASE_URL", f"sqlite:///{ROOT / 'grievanceiq.db'}")
CORS_ORIGINS = [o for o in os.environ.get("GIQ_CORS_ORIGINS", "http://localhost:5173").split(",") if o]
DEMO_PASSWORD = os.environ.get("GIQ_DEMO_PASSWORD")  # seeded users are created only if this is set
PROCESSED = Path(os.environ.get("GIQ_PROCESSED_DIR", ROOT / "data/processed"))
MODEL_DIR = Path(os.environ.get("GIQ_MODEL_DIR", ROOT / "models/official"))
DATA_DIR = Path(os.environ.get("GIQ_DATA_DIR", ROOT / "data/official/statement_6"))
TOKEN_HOURS = 8
REPLAY_ASOF = os.environ.get("GIQ_REPLAY_ASOF", "2026-01-20 12:00:00")
