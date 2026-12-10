"""Encrypted file storage (Fernet) with local disk + DB mirror so ephemeral containers keep CVs & evidence.
Swap for S3/Supabase Storage in production if preferred — only `save` / `load` / `delete` need changing
(keep client-side encryption or use SSE-KMS)."""
import os
import uuid
from pathlib import Path

from cryptography.fernet import InvalidToken

from ..config import get_settings
from ..security import _F

_MAGIC = b"UKJPENC1"  # marks encrypted files; files without it are legacy plaintext


def _root() -> Path:
    return Path(get_settings().storage_dir).resolve()


ROOT = _root()


def _path(rel: str) -> Path:
    root = _root()
    p = (root / rel).resolve()
    if not p.is_relative_to(root):
        raise ValueError("invalid path")
    return p


def _backend() -> str:
    return (get_settings().storage_backend or "auto").lower()


def _save_db(rel: str, blob: bytes) -> None:
    try:
        from ..db import SessionLocal
        from ..models import StoredBlob
        with SessionLocal() as db:
            existing = db.get(StoredBlob, rel)
            if existing:
                existing.data = blob
            else:
                db.add(StoredBlob(path=rel, data=blob))
            db.commit()
    except Exception:
        if _backend() == "db":
            raise


def _load_db(rel: str) -> bytes | None:
    try:
        from ..db import SessionLocal
        from ..models import StoredBlob
        with SessionLocal() as db:
            row = db.get(StoredBlob, rel)
            return bytes(row.data) if row else None
    except Exception:
        return None


def _delete_db(rel: str) -> None:
    try:
        from sqlalchemy import delete as sql_delete
        from ..db import SessionLocal
        from ..models import StoredBlob
        with SessionLocal() as db:
            db.execute(sql_delete(StoredBlob).where(StoredBlob.path == rel))
            db.commit()
    except Exception:
        pass


def save(data: bytes, folder: str, ext: str) -> str:
    name = f"{uuid.uuid4().hex}.{ext}"
    rel = f"{folder}/{name}"
    blob = _MAGIC + _F.encrypt(data)
    mode = _backend()
    if mode in ("auto", "disk"):
        d = _root() / folder
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(blob)
    if mode in ("auto", "db"):
        _save_db(rel, blob)
    return rel


def load(rel: str) -> bytes:
    mode = _backend()
    raw: bytes | None = None
    p = _path(rel)
    if mode in ("auto", "disk") and p.exists():
        raw = p.read_bytes()
    if raw is None and mode in ("auto", "db"):
        raw = _load_db(rel)
    if raw is None:
        raise FileNotFoundError(rel)
    if raw.startswith(_MAGIC):
        try:
            return _F.decrypt(raw[len(_MAGIC):])
        except InvalidToken as e:
            raise ValueError("stored file cannot be decrypted with the current ENCRYPTION_KEY") from e
    return raw


def delete(rel: str) -> None:
    p = _path(rel)
    if p.exists():
        os.remove(p)
    if _backend() in ("auto", "db"):
        _delete_db(rel)
