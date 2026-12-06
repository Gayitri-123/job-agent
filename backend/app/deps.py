from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .db import get_db
from .models import AppSetting, Candidate, DEFAULT_SETTINGS, User
from .security import decode_token, password_version

bearer = HTTPBearer(auto_error=False)

STAFF = ("super_admin", "manager", "executive")
MANAGERS = ("super_admin", "manager")


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = decode_token(creds.credentials)
        int(payload["sub"])
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive")
    if payload.get("pv") != password_version(user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired, please sign in again")
    return user


def require_roles(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
        return user
    return dep


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def get_candidate_for(db: Session, user: User, candidate_id: int) -> Candidate:
    """Fetch a candidate enforcing row-level access by role."""
    c = db.get(Candidate, candidate_id)
    if not c:
        raise HTTPException(404, "Candidate not found")
    if user.role in MANAGERS:
        return c
    if user.role == "executive" and c.assigned_executive_id == user.id:
        return c
    if user.role == "candidate" and c.user_id == user.id:
        return c
    raise HTTPException(403, "You do not have access to this candidate")


def get_setting(db: Session, key: str):
    row = db.get(AppSetting, key)
    return row.value if row else DEFAULT_SETTINGS.get(key)
