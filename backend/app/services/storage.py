"""Local file storage with encryption at rest (Fernet, same key as field-level encryption).
Swap for S3/Supabase Storage in production — only `save` / `load` / `delete` need re-implementing
(keep client-side encryption or use SSE-KMS)."""
import os
import uuid
from pathlib import Path

from cryptography.fernet import InvalidToken

from ..config import get_settings
from ..security import _F

ROOT = Path(get_settings().storage_dir).resolve()
_MAGIC = b"UKJPENC1"  # marks encrypted files; files without it are legacy plaintext


def _path(rel: str) -> Path:
    p = (ROOT / rel).resolve()
    if not p.is_relative_to(ROOT):
        raise ValueError("invalid path")
    return p


def save(data: bytes, folder: str, ext: str) -> str:
    d = ROOT / folder
    d.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    (d / name).write_bytes(_MAGIC + _F.encrypt(data))
    return f"{folder}/{name}"


def load(rel: str) -> bytes:
    raw = _path(rel).read_bytes()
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
