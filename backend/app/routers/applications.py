import csv
import io
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import STAFF, client_ip, get_candidate_for, get_setting, require_roles
from ..models import APPLICATION_STATUSES, Application, BulkItem, Candidate, CoverLetter, Job, ResumeVersion, User
from ..serializers import application_out, iso, letter_out, resume_out
from ..services import docgen, integrations, storage
from ..services.ai import AIService
from ..services.audit import audit
from ..services.dedupe import find_duplicate
from ..services.workflow import build_checklist, candidate_profile, checklist_complete, create_application, ensure_analysis, job_meta
from ..utils import utcnow

router = APIRouter(prefix="/applications", tags=["applications"])

PREP = ("new", "jd_analysed", "resume_generated", "ready_for_review")
POST_SUBMIT = ("pending", "interview", "rejected", "offer")


def _get(db: Session, user: User, aid: int) -> tuple[Application, Candidate]:
    a = db.get(Application, aid)
    if not a:
        raise HTTPException(404, "Application not found")
    c = get_candidate_for(db, user, a.candidate_id)
    return a, c


def _filtered(user: User, status, candidate_id, executive_id, company, title, date_from, date_to, q):
    query = select(Application)
    if user.role == "executive":
        query = query.where(Application.executive_id == user.id)
    if status:
        query = query.where(Application.status.in_(status.split(",")))
    if candidate_id:
        query = query.where(Application.candidate_id == candidate_id)
    if executive_id:
        query = query.where(Application.executive_id == executive_id)
    if company:
        query = query.where(func.lower(Application.company).like(f"%{company.lower()}%"))
    if title:
        query = query.where(func.lower(Application.job_title).like(f"%{title.lower()}%"))
    if date_from:
        query = query.where(Application.date_prepared >= datetime.fromisoformat(date_from))
    if date_to:
        query = query.where(Application.date_prepared < datetime.fromisoformat(date_to + "T23:59:59"))
    if q:
        like = f"%{q.lower()}%"
        query = query.join(Candidate, Candidate.id == Application.candidate_id).where(or_(
            func.lower(Application.company).like(like), func.lower(Application.job_title).like(like),
            func.lower(Candidate.full_name).like(like)))
    return query


@router.get("")
def list_applications(status: str | None = None, candidate_id: int | None = None, executive_id: int | None = None,
                      company: str | None = None, title: str | None = None, date_from: str | None = None,
                      date_to: str | None = None, q: str | None = None, limit: int = 50, offset: int = 0,
                      user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    query = _filtered(user, status, candidate_id, executive_id, company, title, date_from, date_to, q)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(Application.id.desc()).limit(min(limit, 500)).offset(offset))
    sub = query.subquery()
    by_status = dict(db.execute(select(sub.c.status, func.count()).group_by(sub.c.status)).all()) if total else {}
    return {"total": total, "by_status": by_status, "items": [application_out(a) for a in rows]}


@router.get("/export.csv")
def export_csv(status: str | None = None, candidate_id: int | None = None, executive_id: int | None = None,
               company: str | None = None, title: str | None = None, date_from: str | None = None,
               date_to: str | None = None, q: str | None = None,
               user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    query = _filtered(user, status, candidate_id, executive_id, company, title, date_from, date_to, q)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "candidate_id", "candidate", "executive", "company", "job_title", "job_reference", "application_url",
                "resume_version_id", "cover_letter_id", "status", "date_prepared", "date_submitted", "submission_method", "has_evidence"])
    for a in db.scalars(query.order_by(Application.id.desc())):
        w.writerow([a.id, a.candidate_id, a.candidate.full_name if a.candidate else "", a.executive.full_name if a.executive else "",
                    a.company, a.job_title, a.job_reference or "", a.application_url or "", a.resume_version_id or "",
                    a.cover_letter_id or "", a.status, iso(a.date_prepared) or "", iso(a.date_submitted) or "",
                    a.submission_method or "", bool(a.submission_evidence or a.evidence_file)])
    audit(db, user.id, "report.exported", "application", None, "Applications CSV")
    db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="applications.csv"'})


class DupCheck(BaseModel):
    candidate_id: int
    company: str | None = None
    job_reference: str | None = None
    url: str | None = None
    title: str | None = None


@router.post("/check-duplicate")
def check_duplicate(body: DupCheck, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    get_candidate_for(db, user, body.candidate_id)
    d = find_duplicate(db, body.candidate_id, body.company, body.job_reference, body.url, body.title)
    return {"duplicate": bool(d), "application": application_out(d) if d else None}


class AppIn(BaseModel):
    candidate_id: int
    job_id: int
    resume_version_id: int | None = None
    cover_letter_id: int | None = None
    allow_duplicate: bool = False
    notes: str | None = None


@router.post("")
def create(body: AppIn, request: Request, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    c = get_candidate_for(db, user, body.candidate_id)
    job = db.get(Job, body.job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    rv = db.get(ResumeVersion, body.resume_version_id) if body.resume_version_id else None
    cl = db.get(CoverLetter, body.cover_letter_id) if body.cover_letter_id else None
    if (rv and rv.candidate_id != c.id) or (cl and cl.candidate_id != c.id):
        raise HTTPException(400, "Documents belong to a different candidate")
    status = "resume_generated" if rv else ("jd_analysed" if job.analysis else "new")
    app, dup = create_application(db, user, c, job, rv, cl, status=status, allow_duplicate=body.allow_duplicate)
    if dup:
        raise HTTPException(409, {"message": f"Duplicate: {c.full_name} already has application #{dup.id} for this job "
                                             f"({dup.status}).", "duplicate_id": dup.id})
    app.notes = body.notes
    db.commit()
    return application_out(app, full=True)


@router.get("/{aid}")
def get_app(aid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    a, c = _get(db, user, aid)
    a.checklist = build_checklist(db, a, c)
    db.commit()
    job = db.get(Job, a.job_id) if a.job_id else None
    rv = db.get(ResumeVersion, a.resume_version_id) if a.resume_version_id else None
    cl = db.get(CoverLetter, a.cover_letter_id) if a.cover_letter_id else None
    channel = integrations.channel_for_url(a.application_url)
    return application_out(a, full=True) | {
        "job": {"id": job.id, "title": job.title, "company": job.company, "description": job.description,
                "analysis": job.analysis, "url": job.url, "location": job.location, "salary": job.salary} if job else None,
        "resume": resume_out(rv) if rv else None, "cover_letter": letter_out(cl) if cl else None,
        "candidate": {"id": c.id, "full_name": c.full_name, "consent_applications": c.consent_applications,
                      "approval_required": c.approval_required},
        "checklist_complete": checklist_complete(a.checklist),
        "automation": {"available": bool(channel), "channel": channel.name if channel else None,
                       "enabled": bool(get_setting(db, "automation_enabled"))},
        "resume_versions": [resume_out(r, full=False) for r in db.scalars(select(ResumeVersion).where(ResumeVersion.candidate_id == c.id).order_by(ResumeVersion.id.desc()).limit(20))],
        "cover_letters": [letter_out(x, full=False) for x in db.scalars(select(CoverLetter).where(CoverLetter.candidate_id == c.id).order_by(CoverLetter.id.desc()).limit(20))],
    }


class AppPatch(BaseModel):
    notes: str | None = None
    status: str | None = None
    failure_reason: str | None = None
    resume_version_id: int | None = None
    cover_letter_id: int | None = None
    answers: list[dict] | None = None
    checklist: dict[str, bool] | None = None  # manual items only


@router.patch("/{aid}")
def update(aid: int, body: AppPatch, request: Request, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    a, c = _get(db, user, aid)
    changes = body.model_dump(exclude_unset=True)
    if body.status is not None:
        s = body.status
        if s not in APPLICATION_STATUSES:
            raise HTTPException(400, "Invalid status")
        if s == "applied":
            raise HTTPException(400, "Use the submit action with confirmation evidence to mark as Applied.")
        if s in POST_SUBMIT and not a.date_submitted:
            raise HTTPException(400, "Application has no confirmed submission yet.")
        if s in PREP and a.date_submitted:
            raise HTTPException(400, "Application already submitted; cannot move back to preparation.")
        if s == "failed" and not (body.failure_reason or a.failure_reason):
            raise HTTPException(400, "Give a failure reason.")
        audit(db, user.id, "application.status", "application", a.id, f"{a.status} → {s}", ip=client_ip(request))
        a.status = s
        for bi in db.scalars(select(BulkItem).where(BulkItem.application_id == a.id)):
            if s == "failed":
                bi.status, bi.error = "failed", body.failure_reason or a.failure_reason
    for k in ("notes", "failure_reason"):
        if k in changes:
            setattr(a, k, changes[k])
    if body.resume_version_id is not None:
        rv = db.get(ResumeVersion, body.resume_version_id)
        if not rv or rv.candidate_id != c.id:
            raise HTTPException(400, "Invalid resume version")
        a.resume_version_id = rv.id
    if body.cover_letter_id is not None:
        cl = db.get(CoverLetter, body.cover_letter_id)
        if not cl or cl.candidate_id != c.id:
            raise HTTPException(400, "Invalid cover letter")
        a.cover_letter_id = cl.id
    if body.answers is not None:
        a.answers = body.answers
    cl_state = dict(a.checklist or {})
    for k, v in (body.checklist or {}).items():
        if k in ("gaps_reviewed", "documents_reviewed", "answers"):
            cl_state[k] = {**cl_state.get(k, {}), "ok": bool(v)}
    a.checklist = cl_state
    a.checklist = build_checklist(db, a, c)
    if a.status in PREP and checklist_complete(a.checklist) and a.resume_version_id:
        a.status = "ready_for_review"
    if body.checklist:
        audit(db, user.id, "application.checklist", "application", a.id, ", ".join(f"{k}={'✓' if v else '✗'}" for k, v in body.checklist.items()))
        if body.checklist.get("documents_reviewed"):
            for bi in db.scalars(select(BulkItem).where(BulkItem.application_id == a.id, BulkItem.status == "awaiting_review")):
                bi.status = "ready_to_apply"
    db.commit()
    return get_app(aid, user, db)


class AnswersIn(BaseModel):
    questions: list[str] | None = None


@router.post("/{aid}/answers")
def draft_answers(aid: int, body: AnswersIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    a, c = _get(db, user, aid)
    job = db.get(Job, a.job_id)
    ai = AIService(db, user.id)
    analysis = ensure_analysis(db, ai, job)
    a.answers = ai.draft_answers(candidate_profile(db, c), job_meta(job), analysis, body.questions)
    a.checklist = {**(a.checklist or {}), "answers": {"ok": False}}
    a.checklist = build_checklist(db, a, c)
    audit(db, user.id, "application.answers_drafted", "application", a.id, f"{len(a.answers)} answers drafted")
    db.commit()
    return a.answers


def _mark_submitted(db: Session, a: Application, method: str, evidence: str, user: User, request: Request):
    a.status = "applied"
    a.date_submitted = utcnow()
    a.submission_method = method
    a.submission_evidence = evidence
    for bi in db.scalars(select(BulkItem).where(BulkItem.application_id == a.id)):
        bi.status = "submitted"
    audit(db, user.id, "application.submitted", "application", a.id, f"{method}: {evidence[:120]}", ip=client_ip(request))


@router.post("/{aid}/submit-manual")
async def submit_manual(aid: int, request: Request, evidence: str = Form(""), file: UploadFile | None = File(None),
                        user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    """Executive confirms they submitted via the employer's official portal. Requires evidence
    (confirmation reference/email text and/or a screenshot/PDF)."""
    a, c = _get(db, user, aid)
    if a.date_submitted:
        raise HTTPException(400, "Already submitted")
    a.checklist = build_checklist(db, a, c)
    if get_setting(db, "require_human_review") and not checklist_complete(a.checklist):
        missing = [v["label"] for v in a.checklist.values() if not v["ok"]]
        raise HTTPException(400, {"message": "Complete the pre-submission checklist first.", "missing": missing})
    evidence = (evidence or "").strip()
    if file is not None and file.filename:
        data = await file.read()
        if len(data) > 10 * 1024 * 1024:
            raise HTTPException(400, "Evidence file exceeds 10 MB")
        ext = (file.filename.rsplit(".", 1)[-1] or "bin").lower()[:5]
        if ext not in ("png", "jpg", "jpeg", "pdf", "txt", "eml", "webp"):
            raise HTTPException(400, "Evidence must be an image, PDF, TXT or EML file")
        a.evidence_file = storage.save(data, f"evidence/{a.id}", ext)
    if len(evidence) < 6 and not a.evidence_file:
        raise HTTPException(400, "Provide submission confirmation (reference number, confirmation email text or screenshot).")
    _mark_submitted(db, a, "manual_portal", evidence or "Evidence file attached", user, request)
    db.commit()
    return get_app(aid, user, db)


@router.post("/{aid}/submit-automated")
def submit_automated(aid: int, request: Request, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    a, c = _get(db, user, aid)
    if a.date_submitted:
        raise HTTPException(400, "Already submitted")
    if not get_setting(db, "automation_enabled"):
        raise HTTPException(403, "Controlled automation is disabled by the administrator.")
    channel = integrations.channel_for_url(a.application_url)
    if not channel:
        raise HTTPException(400, "No approved integration exists for this employer. Submit via the official portal.")
    a.checklist = build_checklist(db, a, c)
    if not checklist_complete(a.checklist):
        raise HTTPException(400, {"message": "Complete the pre-submission checklist first.",
                                  "missing": [v["label"] for v in a.checklist.values() if not v["ok"]]})
    per_min = int(get_setting(db, "automation_rate_per_minute") or 2)
    if not integrations.limiter.allow(f"{channel.id}:{user.id}", per_min):
        audit(db, user.id, "automation.rate_limited", "application", a.id, channel.id)
        db.commit()
        raise HTTPException(429, f"Rate limit reached ({per_min}/min for {channel.name}). Try again shortly.")
    rv = db.get(ResumeVersion, a.resume_version_id)
    cl = db.get(CoverLetter, a.cover_letter_id) if a.cover_letter_id else None
    payload = {"candidate": {"name": c.full_name, "email": c.email}, "job_reference": a.job_reference,
               "resume_pdf": docgen.resume_pdf(rv.content, rv.template) if rv else None,
               "cover_letter": cl.body if cl else None, "answers": a.answers}
    audit(db, user.id, "automation.attempt", "application", a.id, channel.id)
    res = channel.submit(payload)
    if not res.ok or not res.confirmation_id:
        a.failure_reason = res.message
        audit(db, user.id, "automation.failed", "application", a.id, res.message)
        db.commit()
        raise HTTPException(502, f"Submission not confirmed: {res.message}")
    _mark_submitted(db, a, f"integration:{channel.id}", f"Confirmation ID {res.confirmation_id} ({res.message})", user, request)
    db.commit()
    return get_app(aid, user, db)
