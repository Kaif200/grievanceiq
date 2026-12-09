import time
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import config
from .db import AuditLog, SessionLocal, User, UserSession

bearer = HTTPBearer(auto_error=False)
ROLES = ("admin", "supervisor", "officer", "analyst")


def hash_password(p: str) -> str:
    return bcrypt.hashpw(p.encode()[:72], bcrypt.gensalt(12)).decode()


def verify_password(p: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(p.encode()[:72], h.encode())
    except ValueError:
        return False


def make_token(user: User) -> tuple[str, datetime]:
    exp = datetime.now(timezone.utc) + timedelta(hours=config.TOKEN_HOURS)
    jti = uuid.uuid4().hex
    with SessionLocal() as db:
        db.add(UserSession(jti=jti, user_id=user.id, expires_at=exp))
        db.commit()
    return jwt.encode({"sub": user.username, "role": user.role, "jti": jti, "exp": exp}, config.SECRET_KEY, "HS256"), exp


class Principal:
    def __init__(self, username, role, jti):
        self.username, self.role, self.jti = username, role, jti


def current_user(cred: HTTPAuthorizationCredentials = Depends(bearer)) -> Principal:
    if cred is None:
        raise HTTPException(401, "Not authenticated")
    try:
        d = jwt.decode(cred.credentials, config.SECRET_KEY, ["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token")
    with SessionLocal() as db:
        s = db.get(UserSession, d["jti"])
        u = db.query(User).filter_by(username=d["sub"]).first()
        if not s or s.revoked or not u or not u.active:
            raise HTTPException(401, "Session ended")
    return Principal(d["sub"], u.role, d["jti"])


def require(*roles):
    def dep(p: Principal = Depends(current_user)) -> Principal:
        if p.role not in roles:
            raise HTTPException(403, f"Role '{p.role}' is not allowed to do this")
        return p
    return dep


def audit(p: Principal | str, action: str, request: Request | None = None, target: str = "", detail: dict | None = None):
    name, role = (p.username, p.role) if isinstance(p, Principal) else (p, "")
    with SessionLocal() as db:
        db.add(AuditLog(username=name, role=role, action=action, target=target[:128], detail=detail or {},
                        ip=(request.client.host if request and request.client else "")))
        db.commit()


# simple in-memory login throttle: 5 failures / 15 min per (username, ip)
_fails: dict = defaultdict(list)


def throttle_check(key: str):
    now = time.time()
    _fails[key] = [t for t in _fails[key] if now - t < 900]
    if len(_fails[key]) >= 5:
        raise HTTPException(429, "Too many failed logins; try again in 15 minutes")


def throttle_fail(key: str):
    _fails[key].append(time.time())


def throttle_clear(key: str):
    _fails.pop(key, None)
