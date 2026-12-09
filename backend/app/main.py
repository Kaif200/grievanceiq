import logging
import sys

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .db import SessionLocal, User, init_db
from .routers import admin, data, predict
from .security import hash_password
from .state import S

sys.path.insert(0, str(config.ROOT))  # makes the `ml` package importable
log = logging.getLogger("giq")

app = FastAPI(title="GrievanceIQ API", version="1.0",
              description="Consumer grievance decision support. Every consequential action stays under authorised human control.")
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_credentials=False,
                   allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'" if request.url.path.startswith("/api") else resp.headers.get("Content-Security-Policy", "")
    return resp


SEED = [("admin", "admin", "Administrator"), ("supervisor", "supervisor", "Division Supervisor"),
        ("officer", "officer", "Complaint Desk Officer"), ("analyst", "analyst", "Read-only Analyst")]


@app.on_event("startup")
def startup():
    init_db()
    if config.DEMO_PASSWORD:
        with SessionLocal() as db:
            for u, role, name in SEED:
                if not db.query(User).filter_by(username=u).first():
                    db.add(User(username=u, password_hash=hash_password(config.DEMO_PASSWORD), role=role, full_name=name))
            db.commit()
    else:
        log.warning("GIQ_DEMO_PASSWORD not set: no demo users were seeded")
    S.load()
    predict.load_live()


@app.get("/api/health")
def health():
    return {"status": "ok", "data_loaded": S.ready}


app.include_router(admin.router)
app.include_router(data.router)
app.include_router(predict.router)
