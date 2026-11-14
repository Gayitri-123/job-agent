import csv
import io
import re

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import STAFF, get_candidate_for, require_roles
from ..models import BulkBatch, BulkItem, Candidate, Job, User
from ..serializers import bulk_item_out, iso
from ..services import docgen, local_engine
from ..services.audit import audit
from ..services.workflow import candidate_profile

router = APIRouter(prefix="/bulk", tags=["bulk processing"])
MAX_ITEMS = 300


class JobRow(BaseModel):
    title: str
    company: str
    description: str
    location: str | None = None
    salary: str | None = None
    job_reference: str | None = None
    url: str | None = None
    candidate_id: int | None = None
    source: str = "bulk"


@router.post("/parse-text")
def parse_text(body: dict, user: User = Depends(require_roles(*STAFF))):
    """Split pasted text into JDs. Separate jobs with a line of '---'. First lines may contain
    'Title:', 'Company:', 'URL:', 'Ref:' and 'Location:' headers."""
    text = body.get("text") or ""
    chunks = [c.strip() for c in re.split(r"\n\s*-{3,}\s*\n", text) if c.strip()]
    jobs = []
    for ch in chunks[:MAX_ITEMS]:
        meta, desc_lines = {}, []
        for line in ch.splitlines():
            m = re.match(r"^\s*(title|job title|company|employer|url|link|ref|reference|job reference|location|salary)\s*:\s*(.+)$", line, re.I)
            if m and not desc_lines:
                k = m.group(1).lower()
                key = {"job title": "title", "employer": "company", "link": "url", "ref": "job_reference",
                       "reference": "job_reference", "job reference": "job_reference"}.get(k, k)
                meta[key] = m.group(2).strip()
            else:
                desc_lines.append(line)
        desc = "\n".join(desc_lines).strip()
        title = meta.get("title") or next((l.strip() for l in desc_lines if l.strip()), "Untitled role")[:200]
        jobs.append({"title": title, "company": meta.get("company", "Unknown employer"), "description": desc or ch,
                     "url": meta.get("url"), "job_reference": meta.get("job_reference"), "location": meta.get("location"),
                     "salary": meta.get("salary")})
    return jobs


@router.post("/parse-csv")
async def parse_csv(file: UploadFile = File(...), user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    """CSV columns (header row, case-insensitive): title, company, description, url, job_reference,
    location, salary, candidate_email (optional, matched against your candidates)."""
    raw = (await file.read()).decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(raw))
    q = select(Candidate)
    if user.role == "executive":
        q = q.where(Candidate.assigned_executive_id == user.id)
    by_email = {c.email.lower(): c.id for c in db.scalars(q)}
    jobs, errors = [], []
    for i, row in enumerate(reader, start=2):
        r = {(k or "").strip().lower().replace(" ", "_"): (v or "").strip() for k, v in row.items()}
        if not r.get("description") and not r.get("url"):
            errors.append(f"Row {i}: needs a description or url")
            continue
        jobs.append({"title": r.get("title") or r.get("job_title") or "Untitled role", "company": r.get("company") or r.get("employer") or "Unknown employer",
                     "description": r.get("description") or f"See {r.get('url')}", "url": r.get("url") or r.get("job_link") or None,
                     "job_reference": r.get("job_reference") or r.get("reference") or None, "location": r.get("location") or None,
                     "salary": r.get("salary") or None,
                     "candidate_id": by_email.get((r.get("candidate_email") or "").lower())})
        if len(jobs) >= MAX_ITEMS:
            errors.append(f"Truncated at {MAX_ITEMS} rows")
            break
    return {"jobs": jobs, "errors": errors}


class SuggestIn(BaseModel):
    jobs: list[JobRow]
    top: int = 3


@router.post("/suggest")
def suggest(body: SuggestIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    """Rank the executive's candidates for each job (local matcher, no AI cost)."""
    q = select(Candidate).where(Candidate.status == "active")
    if user.role == "executive":
        q = q.where(Candidate.assigned_executive_id == user.id)
    profiles = [(c, candidate_profile(db, c)) for c in db.scalars(q)]
    out = []
    for j in body.jobs[:MAX_ITEMS]:
        analysis = local_engine.analyse_jd(j.description, j.title, j.company)
        ranked = sorted(({"candidate_id": c.id, "full_name": c.full_name, "score": local_engine.match_candidate(p, analysis)["score"]}
                         for c, p in profiles), key=lambda r: -r["score"])
        out.append(ranked[: body.top])
    return out


class BatchIn(BaseModel):
    name: str
    template: str = "ats"
    generate_cover_letters: bool = True
    jobs: list[JobRow]
    process_now: bool = False


@router.post("/batches")
def create_batch(body: BatchIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    if not body.jobs:
        raise HTTPException(400, "Add at least one job")
    if len(body.jobs) > MAX_ITEMS:
        raise HTTPException(400, f"Maximum {MAX_ITEMS} jobs per batch")
    if body.template not in docgen.TEMPLATES:
        raise HTTPException(400, "Unknown template")
    b = BulkBatch(name=body.name, executive_id=user.id, template=body.template, generate_cover_letters=body.generate_cover_letters)
    db.add(b)
    db.flush()
    for row in body.jobs:
        if row.candidate_id:
            get_candidate_for(db, user, row.candidate_id)
        j = Job(**row.model_dump(exclude={"candidate_id"}), created_by=user.id)
        db.add(j)
        db.flush()
        db.add(BulkItem(batch_id=b.id, job_id=j.id, candidate_id=row.candidate_id, queued=body.process_now and bool(row.candidate_id)))
    audit(db, user.id, "bulk.batch_created", "bulk_batch", b.id, f"{b.name}: {len(body.jobs)} jobs")
    db.commit()
    return batch_detail(b.id, user, db)


@router.get("/batches")
def list_batches(user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    q = select(BulkBatch)
    if user.role == "executive":
        q = q.where(BulkBatch.executive_id == user.id)
    batches = list(db.scalars(q.order_by(BulkBatch.id.desc()).limit(50)))
    out = []
    for b in batches:
        counts = dict(db.execute(select(BulkItem.status, func.count()).where(BulkItem.batch_id == b.id).group_by(BulkItem.status)).all())
        out.append({"id": b.id, "name": b.name, "template": b.template, "created_at": iso(b.created_at),
                    "total": sum(counts.values()), "counts": counts})
    return out


def _batch(db: Session, user: User, bid: int) -> BulkBatch:
    b = db.get(BulkBatch, bid)
    if not b:
        raise HTTPException(404, "Batch not found")
    if user.role == "executive" and b.executive_id != user.id:
        raise HTTPException(403, "Not your batch")
    return b


@router.get("/batches/{bid}")
def batch_detail(bid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    b = _batch(db, user, bid)
    items = list(db.scalars(select(BulkItem).where(BulkItem.batch_id == bid).order_by(BulkItem.id)))
    counts: dict[str, int] = {}
    for i in items:
        counts[i.status] = counts.get(i.status, 0) + 1
    return {"id": b.id, "name": b.name, "template": b.template, "generate_cover_letters": b.generate_cover_letters,
            "created_at": iso(b.created_at), "counts": counts, "items": [bulk_item_out(i) for i in items]}


class ItemPatch(BaseModel):
    candidate_id: int | None


@router.patch("/items/{iid}")
def set_candidate(iid: int, body: ItemPatch, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    i = db.get(BulkItem, iid)
    if not i:
        raise HTTPException(404, "Item not found")
    _batch(db, user, i.batch_id)
    if i.status not in ("pending", "failed"):
        raise HTTPException(400, "Item already processed")
    if body.candidate_id:
        get_candidate_for(db, user, body.candidate_id)
    i.candidate_id = body.candidate_id
    db.commit()
    return bulk_item_out(i)


class ProcessIn(BaseModel):
    item_ids: list[int] | None = None


@router.post("/batches/{bid}/process")
def process(bid: int, body: ProcessIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    _batch(db, user, bid)
    q = select(BulkItem).where(BulkItem.batch_id == bid, BulkItem.status.in_(("pending", "failed")))
    if body.item_ids:
        q = q.where(BulkItem.id.in_(body.item_ids))
    n, skipped = 0, 0
    for i in db.scalars(q):
        if not i.candidate_id:
            skipped += 1
            continue
        i.status, i.queued, i.error = "pending", True, None
        n += 1
    audit(db, user.id, "bulk.queued", "bulk_batch", bid, f"{n} items queued")
    db.commit()
    return {"queued": n, "skipped_no_candidate": skipped}


@router.post("/items/{iid}/approve")
def approve(iid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    """Executive has reviewed the generated CV/cover letter for this item."""
    from .applications import update, AppPatch  # reuse checklist logic
    i = db.get(BulkItem, iid)
    if not i:
        raise HTTPException(404, "Item not found")
    _batch(db, user, i.batch_id)
    if i.status != "awaiting_review" or not i.application_id:
        raise HTTPException(400, "Item is not awaiting review")

    class _Req:  # minimal request stub for audit ip
        client = None
    update(i.application_id, AppPatch(checklist={"documents_reviewed": True, "gaps_reviewed": True}), _Req(), user, db)
    db.refresh(i)
    return bulk_item_out(i)
