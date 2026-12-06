"""Core business operations shared by API routes and the background worker."""
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Application, BulkItem, Candidate, CoverLetter, Job, ResumeFile, ResumeVersion, User
from .ai import AIService
from .audit import audit
from .dedupe import find_duplicate, norm_ref, norm_url
from ..utils import utcnow


def candidate_profile(db: Session, c: Candidate) -> dict:
    primary = db.scalars(select(ResumeFile).where(ResumeFile.candidate_id == c.id)
                         .order_by(ResumeFile.is_primary.desc(), ResumeFile.id.desc())).first()
    return {
        "full_name": c.full_name, "email": c.email, "phone": c.phone, "location": c.location,
        "headline": c.headline, "summary": c.profile_summary, "education": c.education or [],
        "experience": c.experience or [], "skills": c.skills or [], "certifications": c.certifications or [],
        "preferred_titles": c.preferred_titles or [], "employment_type": c.employment_type,
        "desired_salary": c.desired_salary, "notice_period": c.notice_period,
        "work_authorisation": c.work_authorisation,
        "raw_resume_text": (primary.extracted_text if primary else "")[:20000],
    }


def job_meta(j: Job) -> dict:
    return {"title": j.title, "company": j.company, "location": j.location, "job_reference": j.job_reference,
            "url": j.url, "salary": j.salary}


def ensure_analysis(db: Session, ai: AIService, job: Job, force: bool = False) -> dict:
    if job.analysis and not force:
        return job.analysis
    job.analysis = ai.analyse_jd(job.description, job.title, job.company)
    if not job.location and job.analysis.get("location"):
        job.location = job.analysis["location"]
    if not job.salary and job.analysis.get("salary"):
        job.salary = job.analysis["salary"]
    db.flush()
    return job.analysis


def next_version(db: Session, model, candidate_id: int) -> int:
    return (db.scalar(select(func.max(model.version)).where(model.candidate_id == candidate_id)) or 0) + 1


def generate_resume(db: Session, user: User, c: Candidate, job: Job, template: str) -> ResumeVersion:
    ai = AIService(db, user.id)
    analysis = ensure_analysis(db, ai, job)
    content, match, engine = ai.tailor_resume(candidate_profile(db, c), analysis, template)
    rv = ResumeVersion(candidate_id=c.id, job_id=job.id, version=next_version(db, ResumeVersion, c.id),
                       template=template, content=content, match=match, engine=engine, created_by=user.id)
    db.add(rv)
    db.flush()
    audit(db, user.id, "resume.generated", "resume_version", rv.id,
          f"CV v{rv.version} for {c.full_name} → {job.title} @ {job.company} (match {match.get('score')}%)",
          {"guard_warnings": len(match.get("guard_warnings", [])), "gaps": len(match.get("flags", []))})
    return rv


def generate_cover_letter(db: Session, user: User, c: Candidate, job: Job) -> tuple[CoverLetter, list[str]]:
    ai = AIService(db, user.id)
    analysis = ensure_analysis(db, ai, job)
    body, warnings, engine = ai.cover_letter(candidate_profile(db, c), job_meta(job), analysis)
    cl = CoverLetter(candidate_id=c.id, job_id=job.id, version=next_version(db, CoverLetter, c.id), body=body,
                     engine=engine, created_by=user.id)
    db.add(cl)
    db.flush()
    audit(db, user.id, "cover_letter.generated", "cover_letter", cl.id, f"Cover letter v{cl.version} for {c.full_name} → {job.title}")
    return cl, warnings


def build_checklist(db: Session, app: Application, c: Candidate) -> dict:
    job = db.get(Job, app.job_id) if app.job_id else None
    docs = (job.analysis or {}).get("required_documents", ["CV"]) if job else ["CV"]
    needs_cl = any("cover" in d.lower() for d in docs)
    rv = db.get(ResumeVersion, app.resume_version_id) if app.resume_version_id else None
    unresolved = [a for a in (app.answers or []) if a.get("source") == "needs_confirmation"]
    prev = app.checklist or {}
    items = {
        "consent": {"label": "Candidate has consented to applications being made on their behalf", "ok": bool(c.consent_applications), "auto": True},
        "resume": {"label": "Tailored CV attached", "ok": bool(app.resume_version_id), "auto": True},
        "cover_letter": {"label": "Cover letter attached" + (" (requested by employer)" if needs_cl else " (optional)"),
                         "ok": bool(app.cover_letter_id) or not needs_cl, "auto": True},
        "gaps_reviewed": {"label": "JD gaps reviewed – nothing fabricated", "ok": bool(prev.get("gaps_reviewed", {}).get("ok")), "auto": False},
        "documents_reviewed": {"label": "Executive has reviewed CV and cover letter", "ok": bool(prev.get("documents_reviewed", {}).get("ok")), "auto": False},
        "answers": {"label": "Application answers verified" + (f" ({len(unresolved)} need candidate confirmation)" if unresolved else ""),
                    "ok": not unresolved and bool(prev.get("answers", {}).get("ok", not app.answers)), "auto": False},
        "duplicate": {"label": "No duplicate application for this candidate", "ok": not app.duplicate_of_id, "auto": True},
    }
    if c.approval_required:
        items["candidate_approval"] = {"label": "Candidate has approved this CV", "ok": bool(rv and rv.status == "candidate_approved"), "auto": True}
    return items


def checklist_complete(cl: dict) -> bool:
    return all(v.get("ok") for v in cl.values())


def create_application(db: Session, user: User, c: Candidate, job: Job, rv: ResumeVersion | None,
                       cl: CoverLetter | None, status: str = "resume_generated", allow_duplicate: bool = False) -> tuple[Application, Application | None]:
    dup = find_duplicate(db, c.id, job.company, job.job_reference, job.url, job.title)
    if dup and not allow_duplicate:
        return dup, dup
    executive_id = c.assigned_executive_id if user.role != "executive" else user.id
    app = Application(candidate_id=c.id, executive_id=executive_id or user.id, job_id=job.id, company=job.company,
                      job_title=job.title, job_reference=job.job_reference, application_url=job.url,
                      resume_version_id=rv.id if rv else None, cover_letter_id=cl.id if cl else None,
                      status=status, date_prepared=utcnow(), dedupe_url=norm_url(job.url),
                      dedupe_ref=norm_ref(job.company, job.job_reference, job.title),
                      duplicate_of_id=dup.id if dup else None)
    db.add(app)
    db.flush()
    app.checklist = build_checklist(db, app, c)
    audit(db, user.id, "application.created", "application", app.id, f"{c.full_name} → {job.title} @ {job.company}",
          {"duplicate_of": dup.id if dup else None})
    return app, None


def mark_submitted(db: Session, a: Application, method: str, evidence: str, user_id: int | None, ip: str | None = None) -> None:
    """Record a confirmed submission. Callers must already hold confirmation evidence."""
    a.status = "applied"
    a.date_submitted = utcnow()
    a.submission_method = method
    a.submission_evidence = evidence
    for bi in db.scalars(select(BulkItem).where(BulkItem.application_id == a.id)):
        bi.status = "submitted"
    audit(db, user_id, "application.submitted", "application", a.id, f"{method}: {evidence[:120]}", ip=ip)
