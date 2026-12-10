import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import COOKIE_NAME, client_ip, current_user, require_roles
from ..models import ROLES, Candidate, User
from ..security import create_token, hash_password, verify_password
from ..serializers import user_out
from ..services.audit import audit
from ..utils import utcnow

router = APIRouter(tags=["auth & users"])


_FAILS: dict[str, list[float]] = {}
_FAIL_LIMIT, _IP_FAIL_LIMIT, _FAIL_WINDOW = 5, 30, 300.0
_DUMMY_HASH = hash_password("not-a-real-password")


def _throttled(key: str, limit: int = _FAIL_LIMIT) -> bool:
    now = time.monotonic()
    recent = [t for t in _FAILS.get(key, []) if now - t < _FAIL_WINDOW]
    _FAILS[key] = recent
    if not recent:
        _FAILS.pop(key, None)
    return len(recent) >= limit


def _record_fail(key: str) -> None:
    _FAILS.setdefault(key, []).append(time.monotonic())


class LoginIn(BaseModel):
    email: str
    password: str


@router.get("/auth/config")
def auth_config(db: Session = Depends(get_db)):
    s = get_settings()
    has_demo = s.environment != "production" and bool(
        db.scalar(select(User.id).where(User.email == "admin@jobagent.demo", User.is_active.is_(True)))
    )
    return {"demo_accounts": has_demo}


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.lower().strip()
    ip = client_ip(request)
    email_key = f"e:{email}"
    ip_key = None if ip in (None, "", "127.0.0.1", "::1", "testclient") else f"i:{ip}"
    if _throttled(email_key, _FAIL_LIMIT) or (ip_key and _throttled(ip_key, _IP_FAIL_LIMIT)):
        raise HTTPException(429, "Too many failed sign-in attempts. Try again in a few minutes.")
    u = db.scalar(select(User).where(func.lower(User.email) == email))
    # Always run a bcrypt check so response time doesn't reveal whether the account exists.
    pw_ok = verify_password(body.password, u.password_hash if u else _DUMMY_HASH)
    if not u or not pw_ok or not u.is_active:
        _record_fail(email_key)
        if ip_key:
            _record_fail(ip_key)
        audit(db, u.id if u else None, "auth.login_failed", "user", u.id if u else None, body.email[:100], ip=ip)
        db.commit()
        raise HTTPException(401, "Invalid email or password")
    u.last_login_at = utcnow()
    audit(db, u.id, "auth.login", "user", u.id, ip=ip)
    db.commit()
    out = user_out(u)
    if u.role == "candidate":
        c = db.scalar(select(Candidate).where(Candidate.user_id == u.id))
        out["candidate_id"] = c.id if c else None
    s = get_settings()
    tok = create_token(u.id, u.role, u.password_hash)
    response.set_cookie(
        key=COOKIE_NAME, value=tok, httponly=True, samesite="lax",
        secure=(s.environment == "production"),
        max_age=s.access_token_minutes * 60, path="/",
    )
    return {"token": tok, "user": out}


@router.post("/auth/logout")
def logout(response: Response):
    response.delete_cookie(key=COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = user_out(user)
    if user.role == "candidate":
        c = db.scalar(select(Candidate).where(Candidate.user_id == user.id))
        out["candidate_id"] = c.id if c else None
    return out


class UserIn(BaseModel):
    email: str
    full_name: str
    role: str
    password: str
    daily_target: int | None = None


class UserPatch(BaseModel):
    full_name: str | None = None
    role: str | None = None
    is_active: bool | None = None
    daily_target: int | None = None
    password: str | None = None


@router.get("/users")
def list_users(role: str | None = None, user: User = Depends(require_roles("super_admin", "manager")), db: Session = Depends(get_db)):
    q = select(User).order_by(User.role, User.full_name)
    if role:
        q = q.where(User.role == role)
    return [user_out(u) for u in db.scalars(q)]


@router.get("/users/executives")
def list_executives(user: User = Depends(require_roles("super_admin", "manager", "executive")), db: Session = Depends(get_db)):
    return [{"id": u.id, "full_name": u.full_name} for u in db.scalars(select(User).where(User.role == "executive", User.is_active.is_(True)).order_by(User.full_name))]


@router.post("/users")
def create_user(body: UserIn, request: Request, user: User = Depends(require_roles("super_admin", "manager")), db: Session = Depends(get_db)):
    if body.role not in ROLES:
        raise HTTPException(400, "Invalid role")
    if user.role == "manager" and body.role not in ("executive", "candidate"):
        raise HTTPException(403, "Managers can only create executives and candidates")
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if db.scalar(select(User).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "Email already exists")
    u = User(email=body.email.lower(), full_name=body.full_name, role=body.role, password_hash=hash_password(body.password),
             daily_target=body.daily_target)
    db.add(u)
    db.flush()
    audit(db, user.id, "user.created", "user", u.id, f"{u.full_name} ({u.role})", ip=client_ip(request))
    db.commit()
    return user_out(u)


@router.patch("/users/{uid}")
def update_user(uid: int, body: UserPatch, request: Request, user: User = Depends(require_roles("super_admin", "manager")), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "User not found")
    if user.role == "manager" and (u.role not in ("executive", "candidate") or (body.role and body.role not in ("executive", "candidate"))):
        raise HTTPException(403, "Managers can only manage executives and candidates")
    data = body.model_dump(exclude_unset=True)
    if u.id == user.id and (data.get("is_active") is False or ("role" in data and data["role"] != u.role)):
        raise HTTPException(400, "You can't deactivate your own account or change your own role")
    if data.get("password") is not None and len(data["password"]) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if "role" in data and data["role"] not in ROLES:
        raise HTTPException(400, "Invalid role")
    if data.get("password"):
        u.password_hash = hash_password(data.pop("password"))
    for k, v in data.items():
        if k != "password":
            setattr(u, k, v)
    audit(db, user.id, "user.updated", "user", u.id, f"{u.full_name}", {k: v for k, v in data.items() if k != "password"}, ip=client_ip(request))
    db.commit()
    return user_out(u)
