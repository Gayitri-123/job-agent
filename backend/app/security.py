import base64
import hashlib
import logging
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.types import String, TypeDecorator

from .config import get_settings

settings = get_settings()
log = logging.getLogger("jobagent.security")
UNREADABLE = "[unreadable]"


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def password_version(password_hash: str) -> str:
    """Fingerprint of the current password hash; changing the password invalidates old tokens."""
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


def create_token(user_id: int, role: str, password_hash: str = "") -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_minutes)
    return jwt.encode({"sub": str(user_id), "role": role, "pv": password_version(password_hash), "exp": exp},
                      settings.secret_key, algorithm="HS256")


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=["HS256"])


def create_reset_token(user_id: int, password_hash: str) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=30)
    return jwt.encode({"sub": str(user_id), "purpose": "pw_reset", "pv": password_version(password_hash), "exp": exp},
                      settings.secret_key, algorithm="HS256")


def decode_reset_token(token: str) -> dict:
    data = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    if data.get("purpose") != "pw_reset":
        raise jwt.InvalidTokenError("Invalid reset token")
    return data


def _fernet() -> Fernet:
    key = settings.encryption_key
    if key:
        try:
            return Fernet(key)
        except ValueError:
            key = base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()).decode()
            return Fernet(key)
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode()).digest()).decode()
    return Fernet(key)


_F = _fernet()


class EncryptedString(TypeDecorator):
    """Transparently encrypts a string column at rest (Fernet / AES-128-CBC + HMAC)."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or value == "":
            return value
        if value == UNREADABLE:  # never overwrite real ciphertext with the placeholder
            raise ValueError("Refusing to save an unreadable placeholder; fix the encryption key first")
        return _F.encrypt(value.encode()).decode()

    def process_result_value(self, value, dialect):
        if value is None or value == "":
            return value
        try:
            return _F.decrypt(value.encode()).decode()
        except InvalidToken:
            log.error("Could not decrypt a stored value: SECRET_KEY/ENCRYPTION_KEY changed since it was written")
            return UNREADABLE
