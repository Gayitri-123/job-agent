from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import client_ip, current_user, require_roles
from ..models import ROLES, Candidate, User
from ..security import create_token, hash_password, verify_password
from ..serializers import user_out
from ..services.audit import audit
from ..utils import utcnow

router = APIRouter(tags=["auth & users"])


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/auth/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(func.lower(User.email) == body.email.lower().strip()))
    if not u or not verify_password(body.password, u.password_hash) or not u.is_active:
        audit(db, u.id if u else None, "auth.login_failed", "user", u.id if u else None, body.email[:100], ip=client_ip(request))
        db.commit()
        raise HTTPException(401, "Invalid email or password")
    u.last_login_at = utcnow()
    audit(db, u.id, "auth.login", "user", u.id, ip=client_ip(request))
    db.commit()
    out = user_out(u)
    if u.role == "candidate":
        c = db.scalar(select(Candidate).where(Candidate.user_id == u.id))
        out["candidate_id"] = c.id if c else None
    return {"token": create_token(u.id, u.role), "user": out}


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
        raise HTTPException(403, "Managers can only create executives")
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
    if user.role == "manager" and (u.role not in ("executive",) or (body.role and body.role != "executive")):
        raise HTTPException(403, "Managers can only manage executives")
    data = body.model_dump(exclude_unset=True)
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
