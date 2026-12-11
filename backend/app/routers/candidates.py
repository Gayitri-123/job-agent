import re
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import MANAGERS, STAFF, client_ip, get_candidate_for, require_roles
from ..models import (AgentProfile, AgentTask, Application, ApplicationReply, AuditLog, BulkItem, Candidate, CoverLetter,
                      OutboundEmail, ResumeFile, ResumeVersion, User)
from ..security import hash_password
from ..serializers import (application_out, audit_out, candidate_out, letter_out, resume_file_out, resume_out)
from ..services import storage
from ..services.ai import AIService
from ..services.audit import audit
from ..services.gdpr import export_response
from ..services.parser import MAX_BYTES, extract_text, kind_for
from ..utils import utcnow

router = APIRouter(prefix="/candidates", tags=["candidates"])


class CandidateIn(BaseModel):
    full_name: str
    email: str
    phone: str | None = None
    location: str | None = None
    headline: str | None = None
    profile_summary: str | None = None
    education: list[dict] = []
    experience: list[dict] = []
    skills: list[str] = []
    certifications: list[dict] = []
    preferred_titles: list[str] = []
    preferred_locations: list[str] = []
    desired_salary: str | None = None
    employment_type: str = "full_time"
    work_authorisation: str | None = None
    notice_period: str | None = None
    status: str = "active"
    assigned_executive_id: int | None = None
    consent_processing: bool = False
    consent_applications: bool = False
    candidate_can_view_documents: bool = True
    approval_required: bool = False
    portal_password: str | None = None


class CandidatePatch(BaseModel):
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    headline: str | None = None
    profile_summary: str | None = None
    education: list[dict] | None = None
    experience: list[dict] | None = None
    skills: list[str] | None = None
    certifications: list[dict] | None = None
    preferred_titles: list[str] | None = None
    preferred_locations: list[str] | None = None
    desired_salary: str | None = None
    employment_type: str | None = None
    work_authorisation: str | None = None
    notice_period: str | None = None
    status: str | None = None
    consent_processing: bool | None = None
    consent_applications: bool | None = None
    candidate_can_view_documents: bool | None = None
    approval_required: bool | None = None


def _scoped(q, user: User):
    if user.role == "executive":
        q = q.where(Candidate.assigned_executive_id == user.id)
    return q


@router.get("")
def list_candidates(q: str | None = None, skill: str | None = None, executive_id: int | None = None,
                    status: str | None = None, unassigned: bool = False, limit: int = 200, offset: int = 0,
                    user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    query = _scoped(select(Candidate), user)
    if q:
        like = f"%{q.lower()}%"
        query = query.where(or_(func.lower(Candidate.full_name).like(like), func.lower(Candidate.email).like(like),
                                func.lower(Candidate.headline).like(like), func.lower(Candidate.location).like(like)))
    if executive_id:
        query = query.where(Candidate.assigned_executive_id == executive_id)
    if unassigned:
        query = query.where(Candidate.assigned_executive_id.is_(None))
    if status:
        query = query.where(Candidate.status == status)
    rows = list(db.scalars(query.order_by(Candidate.updated_at.desc())))
    if skill:
        wanted = [s.strip().lower() for s in skill.split(",") if s.strip()]
        rows = [c for c in rows if all(any(w in s.lower() for s in (c.skills or [])) for w in wanted)]
    total = len(rows)
    rows = rows[offset: offset + limit]
    ids = [c.id for c in rows]
    counts = dict(db.execute(select(Application.candidate_id, func.count()).where(Application.candidate_id.in_(ids))
                             .group_by(Application.candidate_id)).all()) if ids else {}
    out = []
    for c in rows:
        d = candidate_out(c)
        d["applications"] = counts.get(c.id, 0)
        out.append(d)
    return {"total": total, "items": out}


@router.get("/skills")
def skill_facets(user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    counts: dict[str, int] = {}
    for skills in db.scalars(_scoped(select(Candidate.skills), user)):
        for s in skills or []:
            counts[s] = counts.get(s, 0) + 1
    return sorted(({"skill": k, "count": v} for k, v in counts.items()), key=lambda x: -x["count"])[:80]


@router.post("/parse-cv")
async def parse_cv_preview(file: UploadFile = File(...), user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    """Read a CV without saving it, so the Add-candidate form can be pre-filled before the record exists."""
    kind = kind_for(file.filename, file.content_type)
    if not kind:
        raise HTTPException(400, "Only PDF, DOCX or TXT files are supported")
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(400, "File exceeds 10 MB")
    try:
        text = extract_text(data, kind)
    except Exception as e:
        raise HTTPException(400, f"Could not read file ({e})")
    if not (text or "").strip():
        raise HTTPException(400, "No readable text found. Scanned/image-only PDFs are not supported.")
    parsed = AIService(db, user.id).parse_resume(text)
    db.commit()
    return parsed


@router.post("")
def create_candidate(body: CandidateIn, request: Request, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    data = body.model_dump()
    portal_pw = (data.pop("portal_password", None) or "").strip() or None
    data["email"] = (data["email"] or "").strip()
    if user.role == "executive":
        data["assigned_executive_id"] = user.id
    if portal_pw:
        if len(portal_pw) < 8:
            raise HTTPException(400, "Password must be at least 8 characters")
        em = data["email"].lower()
        if db.scalar(select(User.id).where(func.lower(User.email) == em)):
            raise HTTPException(409, "Email already has a user login")
        u = User(email=em, full_name=data["full_name"], role="candidate", password_hash=hash_password(portal_pw), is_active=True)
        db.add(u)
        db.flush()
        data["user_id"] = u.id
    c = Candidate(**data)
    if body.consent_processing or body.consent_applications:
        c.consent_recorded_at = utcnow()
    db.add(c)
    db.flush()
    audit(db, user.id, "candidate.created", "candidate", c.id, c.full_name, ip=client_ip(request))
    db.commit()
    return candidate_out(c, full=True)


@router.get("/{cid}")
def get_candidate(cid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    c = get_candidate_for(db, user, cid)
    files = db.scalars(select(ResumeFile).where(ResumeFile.candidate_id == cid).order_by(ResumeFile.id.desc()))
    versions = db.scalars(select(ResumeVersion).where(ResumeVersion.candidate_id == cid).order_by(ResumeVersion.version.desc()))
    letters = db.scalars(select(CoverLetter).where(CoverLetter.candidate_id == cid).order_by(CoverLetter.version.desc()))
    apps = db.scalars(select(Application).where(Application.candidate_id == cid).order_by(Application.id.desc()))
    return {**candidate_out(c, full=True), "resume_files": [resume_file_out(f) for f in files],
            "resume_versions": [resume_out(r, full=False) for r in versions],
            "cover_letters": [letter_out(lt, full=False) for lt in letters],
            "applications": [application_out(a) for a in apps]}


@router.get("/{cid}/history")
def candidate_history(cid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    get_candidate_for(db, user, cid)
    app_ids = list(db.scalars(select(Application.id).where(Application.candidate_id == cid)))
    rv_ids = list(db.scalars(select(ResumeVersion.id).where(ResumeVersion.candidate_id == cid)))
    cl_ids = list(db.scalars(select(CoverLetter.id).where(CoverLetter.candidate_id == cid)))
    rows = db.scalars(select(AuditLog).where(or_(
        (AuditLog.entity_type == "candidate") & (AuditLog.entity_id == cid),
        (AuditLog.entity_type == "application") & AuditLog.entity_id.in_(app_ids or [-1]),
        (AuditLog.entity_type == "resume_version") & AuditLog.entity_id.in_(rv_ids or [-1]),
        (AuditLog.entity_type == "cover_letter") & AuditLog.entity_id.in_(cl_ids or [-1]),
    )).order_by(AuditLog.id.desc()).limit(200))
    return [audit_out(a) for a in rows]


@router.patch("/{cid}")
def update_candidate(cid: int, body: CandidatePatch, request: Request, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    c = get_candidate_for(db, user, cid)
    data = body.model_dump(exclude_unset=True)
    consent_changed = any(k in data and data[k] != getattr(c, k) for k in ("consent_processing", "consent_applications"))
    for k, v in data.items():
        setattr(c, k, v)
    if consent_changed:
        c.consent_recorded_at = utcnow()
    audit(db, user.id, "candidate.updated", "candidate", c.id, f"Updated {', '.join(data.keys())}", ip=client_ip(request))
    db.commit()
    return candidate_out(c, full=True)


class AssignIn(BaseModel):
    executive_id: int | None
    candidate_ids: list[int] | None = None


@router.post("/assign")
def bulk_assign(body: AssignIn, request: Request, user: User = Depends(require_roles(*MANAGERS)), db: Session = Depends(get_db)):
    if body.executive_id:
        ex = db.get(User, body.executive_id)
        if not ex or ex.role != "executive":
            raise HTTPException(400, "Not an executive")
    n = 0
    for cid in body.candidate_ids or []:
        c = db.get(Candidate, cid)
        if c:
            c.assigned_executive_id = body.executive_id
            n += 1
            audit(db, user.id, "candidate.assigned", "candidate", c.id, f"Assigned to executive #{body.executive_id}", ip=client_ip(request))
    db.commit()
    return {"updated": n}


# ------------------------------------------------------------------ resumes (original uploads)
@router.post("/{cid}/resumes")
async def upload_resumes(cid: int, request: Request, files: list[UploadFile] = File(...),
                         user: User = Depends(require_roles(*STAFF, "candidate")), db: Session = Depends(get_db)):
    c = get_candidate_for(db, user, cid)
    saved = []
    has_primary = db.scalar(select(func.count()).select_from(ResumeFile).where(ResumeFile.candidate_id == cid, ResumeFile.is_primary.is_(True)))
    for f in files:
        kind = kind_for(f.filename, f.content_type)
        if not kind:
            raise HTTPException(400, f"{f.filename}: only PDF, DOCX or TXT are supported")
        data = await f.read()
        if len(data) > MAX_BYTES:
            raise HTTPException(400, f"{f.filename}: file exceeds 10 MB")
        try:
            text = extract_text(data, kind)
        except Exception as e:
            raise HTTPException(400, f"{f.filename}: could not read file ({e})")
        rf = ResumeFile(candidate_id=c.id, filename=f.filename, storage_path=storage.save(data, f"resumes/{c.id}", kind),
                        mime_type=f.content_type or kind, extracted_text=text, uploaded_by=user.id, is_primary=not has_primary)
        has_primary = True
        db.add(rf)
        db.flush()
        audit(db, user.id, "resume_file.uploaded", "candidate", c.id, f.filename, ip=client_ip(request))
        saved.append(rf)
    db.commit()
    parsed = AIService(db, user.id).parse_resume(saved[0].extracted_text) if saved else None
    if user.role == "candidate" and parsed:
        for k in ("phone", "location", "headline", "profile_summary", "notice_period", "work_authorisation"):
            if not getattr(c, k) and parsed.get(k):
                setattr(c, k, parsed[k])
        if parsed.get("employment_type") == "part_time" and c.employment_type == "full_time" and not c.preferred_titles:
            c.employment_type = "part_time"
        for k in ("skills", "experience", "education", "certifications", "preferred_titles", "preferred_locations"):
            if not (getattr(c, k) or []) and (parsed.get(k) or []):
                setattr(c, k, parsed[k])
    db.commit()
    return {"files": [resume_file_out(r) for r in saved], "parsed": parsed}


@router.post("/{cid}/resumes/{fid}/parse")
def parse_file(cid: int, fid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    get_candidate_for(db, user, cid)
    f = db.get(ResumeFile, fid)
    if not f or f.candidate_id != cid:
        raise HTTPException(404, "File not found")
    parsed = AIService(db, user.id).parse_resume(f.extracted_text)
    db.commit()
    return parsed


@router.post("/{cid}/resumes/{fid}/primary")
def set_primary(cid: int, fid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    get_candidate_for(db, user, cid)
    for f in db.scalars(select(ResumeFile).where(ResumeFile.candidate_id == cid)):
        f.is_primary = f.id == fid
    db.commit()
    return {"ok": True}


@router.get("/{cid}/resumes/{fid}/download")
def download_file(cid: int, fid: int, request: Request, user: User = Depends(require_roles(*STAFF, "candidate")), db: Session = Depends(get_db)):
    get_candidate_for(db, user, cid)
    f = db.get(ResumeFile, fid)
    if not f or f.candidate_id != cid:
        raise HTTPException(404, "File not found")
    audit(db, user.id, "resume_file.downloaded", "candidate", cid, f.filename, ip=client_ip(request))
    db.commit()
    return Response(storage.load(f.storage_path), media_type=f.mime_type,
                    headers={"Content-Disposition": f'attachment; filename="{f.filename}"'})


@router.delete("/{cid}/resumes/{fid}")
def delete_file(cid: int, fid: int, request: Request, user: User = Depends(require_roles(*STAFF, "candidate")), db: Session = Depends(get_db)):
    get_candidate_for(db, user, cid)
    f = db.get(ResumeFile, fid)
    if not f or f.candidate_id != cid:
        raise HTTPException(404, "File not found")
    name = f.filename
    was_primary = f.is_primary
    storage.delete(f.storage_path)
    db.delete(f)
    db.flush()
    if was_primary:
        nxt = db.scalar(select(ResumeFile).where(ResumeFile.candidate_id == cid).order_by(ResumeFile.id.desc()))
        if nxt:
            nxt.is_primary = True
    audit(db, user.id, "resume_file.deleted", "candidate", cid, name, ip=client_ip(request))
    db.commit()
    return {"ok": True}


class PortalAccountIn(BaseModel):
    password: str


@router.post("/{cid}/portal-account")
def setup_portal_account(cid: int, body: PortalAccountIn, request: Request,
                         user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    """Create or reset a candidate's self-service portal login linked to this candidate record."""
    c = get_candidate_for(db, user, cid)
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    em = c.email.lower().strip()
    u = db.get(User, c.user_id) if c.user_id else None
    if u:
        clash = db.scalar(select(User).where(func.lower(User.email) == em, User.id != u.id))
        if clash:
            raise HTTPException(409, "Email is already used by another user account")
        u.email = em
        u.full_name = c.full_name
        u.password_hash = hash_password(body.password)
        u.role = "candidate"
        u.is_active = True
    else:
        existing = db.scalar(select(User).where(func.lower(User.email) == em))
        if existing:
            linked_other = db.scalar(select(Candidate.id).where(Candidate.user_id == existing.id, Candidate.id != c.id))
            if existing.role != "candidate" or linked_other:
                raise HTTPException(409, "Email is already used by another user account")
            existing.full_name = c.full_name
            existing.password_hash = hash_password(body.password)
            existing.is_active = True
            u = existing
        else:
            u = User(email=em, full_name=c.full_name, role="candidate", password_hash=hash_password(body.password), is_active=True)
            db.add(u)
            db.flush()
        c.user_id = u.id
    audit(db, user.id, "candidate.portal_account", "candidate", c.id, f"Portal login enabled/reset ({em})", ip=client_ip(request))
    db.commit()
    return {"ok": True, "user_id": u.id, "email": em}


# ------------------------------------------------------------------ GDPR erasure
@router.get("/{cid}/export")
def export_data(cid: int, request: Request, user: User = Depends(require_roles(*MANAGERS)), db: Session = Depends(get_db)):
    """Subject access request export (UK GDPR Art. 15/20)."""
    c = get_candidate_for(db, user, cid)
    audit(db, user.id, "candidate.data_exported", "candidate", c.id, "Subject access export", ip=client_ip(request))
    db.commit()
    return export_response(db, c)


@router.delete("/{cid}")
def erase_candidate(cid: int, request: Request, user: User = Depends(require_roles("super_admin")), db: Session = Depends(get_db)):
    """Right to erasure: permanently removes the candidate, uploaded files, generated documents,
    applications and bulk items. Only an audit entry (candidate id + initials) is kept."""
    c = db.get(Candidate, cid)
    if not c:
        raise HTTPException(404, "Candidate not found")
    for f in db.scalars(select(ResumeFile).where(ResumeFile.candidate_id == cid)):
        storage.delete(f.storage_path)
    for a in db.scalars(select(Application).where(Application.candidate_id == cid)):
        if a.evidence_file:
            storage.delete(a.evidence_file)
    app_ids = list(db.scalars(select(Application.id).where(Application.candidate_id == cid)))
    rv_ids = list(db.scalars(select(ResumeVersion.id).where(ResumeVersion.candidate_id == cid)))
    cl_ids = list(db.scalars(select(CoverLetter.id).where(CoverLetter.candidate_id == cid)))
    task_ids = list(db.scalars(select(AgentTask.id).where(AgentTask.candidate_id == cid)))

    if app_ids:
        db.execute(delete(ApplicationReply).where(ApplicationReply.application_id.in_(app_ids)))
        db.execute(delete(OutboundEmail).where(OutboundEmail.application_id.in_(app_ids)))
    db.execute(delete(AgentTask).where(AgentTask.candidate_id == cid))
    db.execute(delete(AgentProfile).where(AgentProfile.candidate_id == cid))
    db.execute(delete(BulkItem).where(BulkItem.candidate_id == cid))
    db.execute(delete(Application).where(Application.candidate_id == cid))
    db.execute(delete(CoverLetter).where(CoverLetter.candidate_id == cid))
    db.execute(delete(ResumeVersion).where(ResumeVersion.candidate_id == cid))
    db.execute(delete(ResumeFile).where(ResumeFile.candidate_id == cid))
    portal_user = db.get(User, c.user_id) if c.user_id else None
    name = c.full_name
    email = c.email
    db.delete(c)
    if portal_user:
        portal_user.is_active = False
        portal_user.email = f"erased-{portal_user.id}@erased.invalid"
        portal_user.full_name = "Erased user"

    audit_conds = [(AuditLog.entity_type == "candidate") & (AuditLog.entity_id == cid)]
    if app_ids:
        audit_conds.append((AuditLog.entity_type == "application") & AuditLog.entity_id.in_(app_ids))
    if rv_ids:
        audit_conds.append((AuditLog.entity_type == "resume_version") & AuditLog.entity_id.in_(rv_ids))
    if cl_ids:
        audit_conds.append((AuditLog.entity_type == "cover_letter") & AuditLog.entity_id.in_(cl_ids))
    if task_ids:
        audit_conds.append((AuditLog.entity_type == "agent_task") & AuditLog.entity_id.in_(task_ids))
    if portal_user:
        audit_conds.append((AuditLog.entity_type == "user") & (AuditLog.entity_id == portal_user.id))
    if name:
        audit_conds.append(func.lower(AuditLog.summary).contains(name.lower()))
    if email:
        audit_conds.append(func.lower(AuditLog.summary).contains(email.lower()))

    scrub_rx = re.compile("|".join(re.escape(x) for x in (name, email) if x), re.I) if (name or email) else None
    for row in db.scalars(select(AuditLog).where(or_(*audit_conds))):
        if row.summary and scrub_rx:
            row.summary = scrub_rx.sub(f"[erased candidate #{cid}]", row.summary)
        row.details = None

    audit(db, user.id, "candidate.erased", "candidate", cid, f"GDPR erasure of candidate #{cid}",
          {"initials": "".join(p[0] for p in name.split() if p)}, ip=client_ip(request))
    db.commit()
    return {"ok": True}
