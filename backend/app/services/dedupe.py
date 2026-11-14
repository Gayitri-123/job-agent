"""Duplicate application detection: candidate + (employer & job reference) or candidate + normalised job URL."""
import re
from urllib.parse import parse_qsl, urlencode, urlparse

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import Application

TRACKING = re.compile(r"^(utm_|gclid|fbclid|ref|source|src|trk|mc_)", re.I)


def norm_url(url: str | None) -> str | None:
    if not url:
        return None
    u = urlparse(url.strip())
    q = urlencode(sorted((k, v) for k, v in parse_qsl(u.query) if not TRACKING.match(k)))
    host = u.netloc.lower().removeprefix("www.")
    return f"{host}{u.path.rstrip('/')}" + (f"?{q}" if q else "")


def norm_ref(company: str | None, job_reference: str | None, title: str | None = None) -> str | None:
    c = re.sub(r"\b(ltd|limited|plc|llp|uk|group)\b|[^a-z0-9]", "", (company or "").lower())
    if not c:
        return None
    if job_reference:
        return f"{c}|ref:{re.sub(r'[^a-z0-9]', '', job_reference.lower())}"
    t = re.sub(r"[^a-z0-9]", "", (title or "").lower())
    return f"{c}|title:{t}" if t else None


def find_duplicate(db: Session, candidate_id: int, company: str | None, job_reference: str | None,
                   url: str | None, title: str | None = None, exclude_id: int | None = None) -> Application | None:
    nu, nr = norm_url(url), norm_ref(company, job_reference, title)
    conds = []
    if nu:
        conds.append(Application.dedupe_url == nu)
    if nr:
        conds.append(Application.dedupe_ref == nr)
    if not conds:
        return None
    q = select(Application).where(Application.candidate_id == candidate_id, or_(*conds))
    if exclude_id:
        q = q.where(Application.id != exclude_id)
    return db.scalars(q.order_by(Application.id)).first()
