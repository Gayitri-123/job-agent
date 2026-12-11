import re
import time
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import COOKIE_NAME, client_ip, current_user, get_setting, require_roles
from ..models import ROLES, Candidate, User
from ..security import create_reset_token, create_token, decode_reset_token, hash_password, password_version, verify_password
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


_EMAIL_RX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _valid_real_email(email: str) -> str:
    em = (email or "").strip().lower()
    if not _EMAIL_RX.match(em) or len(em) > 255 or em.endswith(("@jobagent.demo", "@erased.invalid")):
        raise HTTPException(400, "Enter a valid email address")
    return em


def _issue_session(response: Response, u: User, out: dict) -> dict:
    s = get_settings()
    tok = create_token(u.id, u.role, u.password_hash)
    response.set_cookie(
        key=COOKIE_NAME, value=tok, httponly=True, samesite="lax",
        secure=(s.environment == "production"),
        max_age=s.access_token_minutes * 60, path="/",
    )
    return {"token": tok, "user": out}


class LoginIn(BaseModel):
    email: str
    password: str


@router.get("/auth/config")
def auth_config(db: Session = Depends(get_db)):
    s = get_settings()
    has_demo = bool(
        s.enable_demo_feed
        and s.environment != "production"
        and db.scalar(select(User.id).where(User.email == "admin@jobagent.demo", User.is_active.is_(True)))
    )
    has_admin = bool(db.scalar(select(User.id).where(User.role == "super_admin", User.is_active.is_(True))))
    can_register = bool(s.allow_registration and get_setting(db, "allow_candidate_signup") is not False)
    return {
        "demo_accounts": has_demo,
        "needs_setup": not has_admin,
        "allow_registration": can_register,
        "agency_name": get_setting(db, "agency_name") or s.bootstrap_agency_name or "AIMU Global",
    }


class SetupIn(BaseModel):
    agency_name: str | None = None
    full_name: str
    email: str
    password: str


@router.post("/auth/setup")
def setup_initial_admin(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(User.role == "super_admin", User.is_active.is_(True))):
        raise HTTPException(403, "Initial admin setup has already been completed")
    name = (body.full_name or "").strip()
    if len(name) < 2 or len(name) > 200:
        raise HTTPException(400, "Enter your full name")
    em = _valid_real_email(body.email)
    if len(body.password or "") < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if db.scalar(select(User.id).where(func.lower(User.email) == em)):
        raise HTTPException(409, "Email already exists")
    from ..models import AppSetting
    u = User(email=em, full_name=name, role="super_admin", password_hash=hash_password(body.password),
             is_active=True, last_login_at=utcnow())
    db.add(u)
    db.flush()
    ag_name = (body.agency_name or "").strip()
    if ag_name:
        row = db.get(AppSetting, "agency_name")
        if row:
            row.value = ag_name[:200]
        else:
            db.add(AppSetting(key="agency_name", value=ag_name[:200]))
    audit(db, u.id, "user.bootstrap_setup", "user", u.id, f"Initial Super Admin setup ({em})", ip=client_ip(request))
    db.commit()
    return _issue_session(response, u, user_out(u))


class RegisterIn(BaseModel):
    full_name: str
    email: str
    password: str
    phone: str | None = None
    location: str | None = None
    employment_type: str = "full_time"
    consent_processing: bool = False
    consent_applications: bool = False


@router.post("/auth/parse-cv")
async def parse_cv_public(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Sign-up helper: reads a CV with the free built-in parser (no AI spend, nothing stored) to pre-fill the form."""
    s = get_settings()
    if not (s.allow_registration and get_setting(db, "allow_candidate_signup") is not False):
        raise HTTPException(403, "Online registration is currently disabled by the agency")
    ip = client_ip(request)
    key = None if ip in (None, "", "127.0.0.1", "::1", "testclient") else f"cv:{ip}"
    if key and _throttled(key, 20):
        raise HTTPException(429, "Too many uploads. Try again later.")
    if key:
        _record_fail(key)
    from ..services.parser import MAX_BYTES, extract_text, kind_for
    from ..services import local_engine
    kind = kind_for(file.filename, file.content_type)
    if not kind:
        raise HTTPException(400, "Only PDF, DOCX or TXT files are supported")
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(400, "File exceeds 10 MB")
    try:
        text = extract_text(data, kind)
    except Exception:
        raise HTTPException(400, "Could not read this file")
    if not (text or "").strip():
        raise HTTPException(400, "No readable text found in this file")
    p = local_engine.parse_resume_text(text)
    return {k: p.get(k) for k in ("full_name", "email", "phone", "location", "employment_type")}


@router.post("/auth/register")
def register_candidate(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    if not (s.allow_registration and get_setting(db, "allow_candidate_signup") is not False):
        raise HTTPException(403, "Online registration is currently disabled by the agency")
    ip = client_ip(request)
    reg_ip_key = None if ip in (None, "", "127.0.0.1", "::1", "testclient") else f"reg:{ip}"
    if reg_ip_key and _throttled(reg_ip_key, 10):
        raise HTTPException(429, "Too many registration attempts from this address. Try again later.")
    name = (body.full_name or "").strip()
    if len(name) < 2 or len(name) > 200:
        raise HTTPException(400, "Enter your full name")
    em = _valid_real_email(body.email)
    if len(body.password or "") < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if body.employment_type not in ("full_time", "part_time", "either"):
        raise HTTPException(400, "Invalid employment type")
    if not body.consent_processing:
        raise HTTPException(400, "Please confirm consent to data processing to create an account")
    if db.scalar(select(User.id).where(func.lower(User.email) == em)) or \
            db.scalar(select(Candidate.id).where(func.lower(Candidate.email) == em)):
        raise HTTPException(409, "An account with this email already exists. Please sign in or contact your recruiter.")
    if reg_ip_key:
        _record_fail(reg_ip_key)
    u = User(email=em, full_name=name, role="candidate", password_hash=hash_password(body.password),
             is_active=True, last_login_at=utcnow())
    db.add(u)
    db.flush()
    c = Candidate(
        full_name=name, email=em,
        phone=(body.phone or "").strip()[:100] or None,
        location=(body.location or "").strip()[:200] or None,
        employment_type=body.employment_type,
        status="active", user_id=u.id,
        consent_processing=True,
        consent_applications=bool(body.consent_applications),
        consent_recorded_at=utcnow(),
        candidate_can_view_documents=True,
    )
    db.add(c)
    db.flush()
    audit(db, u.id, "candidate.self_registered", "candidate", c.id, f"{name} ({body.employment_type})", ip=ip)
    db.commit()
    out = user_out(u) | {"candidate_id": c.id}
    return _issue_session(response, u, out)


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
    return _issue_session(response, u, out)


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


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


@router.post("/auth/change-password")
def change_password(body: ChangePasswordIn, request: Request, response: Response,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    if len(body.new_password or "") < 8:
        raise HTTPException(400, "New password must be at least 8 characters")
    user.password_hash = hash_password(body.new_password)
    audit(db, user.id, "auth.password_changed", "user", user.id, user.email, ip=client_ip(request))
    db.commit()
    out = user_out(user)
    if user.role == "candidate":
        c = db.scalar(select(Candidate).where(Candidate.user_id == user.id))
        out["candidate_id"] = c.id if c else None
    return _issue_session(response, user, out)


class ForgotPasswordIn(BaseModel):
    email: str


@router.post("/auth/forgot-password")
def forgot_password(body: ForgotPasswordIn, request: Request, db: Session = Depends(get_db)):
    from ..services import mailer
    em = (body.email or "").strip().lower()
    u = db.scalar(select(User).where(func.lower(User.email) == em, User.is_active.is_(True)))
    if u:
        tok = create_reset_token(u.id, u.password_hash)
        agency = get_setting(db, "agency_name") or "AIMU Global"
        mailer.send(
            db,
            kind="password_reset",
            to=u.email,
            subject=f"{agency} — Password reset code",
            body=(
                f"Hello {u.full_name},\n\n"
                f"Use the reset token below on the sign-in page within 30 minutes to set a new password:\n\n"
                f"{tok}\n\n"
                f"If you did not request this, you can ignore this email.\n"
            ),
            recipient_user_id=u.id,
        )
        audit(db, u.id, "auth.password_reset_requested", "user", u.id, u.email, ip=client_ip(request))
        db.commit()
    return {"ok": True, "message": "If an active account exists for that email, a reset token has been sent."}


class ResetPasswordIn(BaseModel):
    token: str
    new_password: str


@router.post("/auth/reset-password")
def reset_password(body: ResetPasswordIn, request: Request, db: Session = Depends(get_db)):
    if len(body.new_password or "") < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    try:
        data = decode_reset_token(body.token.strip())
    except Exception:
        raise HTTPException(400, "Invalid or expired reset token")
    u = db.get(User, int(data["sub"]))
    if not u or not u.is_active or data.get("pv") != password_version(u.password_hash):
        raise HTTPException(400, "Invalid or already used reset token")
    u.password_hash = hash_password(body.new_password)
    audit(db, u.id, "auth.password_reset", "user", u.id, u.email, ip=client_ip(request))
    db.commit()
    return {"ok": True}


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
def list_users(role: str | None = None, user: User = Depends(require_roles("super_admin", "manager", "executive")), db: Session = Depends(get_db)):
    q = select(User).order_by(User.role, User.full_name)
    if user.role == "executive":
        my_uids = select(Candidate.user_id).where(Candidate.assigned_executive_id == user.id, Candidate.user_id.is_not(None))
        q = q.where(or_(User.role != "candidate", User.id.in_(my_uids)))
    if role:
        q = q.where(User.role == role)
    return [user_out(u) for u in db.scalars(q)]


@router.get("/users/executives")
def list_executives(user: User = Depends(require_roles("super_admin", "manager", "executive")), db: Session = Depends(get_db)):
    return [{"id": u.id, "full_name": u.full_name} for u in db.scalars(select(User).where(User.role == "executive", User.is_active.is_(True)).order_by(User.full_name))]


@router.post("/users")
def create_user(body: UserIn, request: Request, user: User = Depends(require_roles("super_admin", "manager", "executive")), db: Session = Depends(get_db)):
    if body.role not in ROLES:
        raise HTTPException(400, "Invalid role")
    if user.role in ("manager", "executive") and body.role not in ("executive", "candidate"):
        raise HTTPException(403, "You can only create executive and candidate accounts")
    full_name = (body.full_name or "").strip()
    if len(full_name) < 2 or len(full_name) > 200:
        raise HTTPException(400, "Enter a full name")
    em = _valid_real_email(body.email)
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if db.scalar(select(User).where(func.lower(User.email) == em)):
        raise HTTPException(409, "Email already exists")
    existing_cand = db.scalar(select(Candidate).where(func.lower(Candidate.email) == em)) if body.role == "candidate" else None
    if existing_cand:
        if existing_cand.user_id:
            raise HTTPException(409, "Candidate already has a portal login")
        if user.role == "executive" and existing_cand.assigned_executive_id not in (None, user.id):
            raise HTTPException(409, "A candidate with this email is assigned to another executive")
    u = User(email=em, full_name=full_name, role=body.role, password_hash=hash_password(body.password),
             daily_target=body.daily_target if body.role == "executive" else None, is_active=True)
    db.add(u)
    db.flush()
    if body.role == "candidate":
        if existing_cand:
            existing_cand.user_id = u.id
            if user.role == "executive" and existing_cand.assigned_executive_id is None:
                existing_cand.assigned_executive_id = user.id
        else:
            db.add(Candidate(
                full_name=full_name,
                email=em,
                status="active",
                assigned_executive_id=user.id if user.role == "executive" else None,
                user_id=u.id,
                consent_processing=True,
                consent_applications=False,
                consent_recorded_at=utcnow(),
                candidate_can_view_documents=True,
            ))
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
