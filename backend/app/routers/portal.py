"""Candidate self-service portal."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import client_ip, require_roles
from ..models import Application, Candidate, Job, ResumeFile, ResumeVersion, User
from ..serializers import candidate_out, iso, resume_file_out, resume_out
from ..services import agent, local_engine
from ..services.audit import audit
from ..services.gdpr import export_response
from ..services.workflow import candidate_profile, ensure_analysis
from ..utils import utcnow

router = APIRouter(prefix="/portal", tags=["candidate portal"])


def _me(db: Session, user: User) -> Candidate:
    c = db.scalar(select(Candidate).where(Candidate.user_id == user.id))
    if not c:
        raise HTTPException(404, "No candidate profile linked to this account")
    return c


@router.get("/me")
def me(user: User = Depends(require_roles("candidate")), db: Session = Depends(get_db)):
    c = _me(db, user)
    apps = db.scalars(select(Application).where(Application.candidate_id == c.id).order_by(Application.id.desc()))
    versions = db.scalars(select(ResumeVersion).where(ResumeVersion.candidate_id == c.id).order_by(ResumeVersion.id.desc())) \
        if c.candidate_can_view_documents else []
    files = db.scalars(select(ResumeFile).where(ResumeFile.candidate_id == c.id).order_by(ResumeFile.id.desc()))
    return {
        **candidate_out(c, full=True),
        "applications": [{"id": a.id, "company": a.company, "job_title": a.job_title, "status": a.status,
                          "date_prepared": iso(a.date_prepared), "date_submitted": iso(a.date_submitted),
                          "resume_version_id": a.resume_version_id} for a in apps],
        "resume_versions": [resume_out(r, full=False) for r in versions],
        "resume_files": [resume_file_out(f) for f in files],
        "consent_auto_apply": bool((p := agent.get_profile(db, c.id)) and p.consent_auto_apply),
        "agent_enabled": bool(p and p.enabled),
    }


class PortalPatch(BaseModel):
    headline: str | None = None
    skills: list[str] | None = None
    phone: str | None = None
    location: str | None = None
    preferred_titles: list[str] | None = None
    preferred_locations: list[str] | None = None
    desired_salary: str | None = None
    employment_type: str | None = None
    notice_period: str | None = None
    work_authorisation: str | None = None


@router.patch("/me")
def update_me(body: PortalPatch, request: Request, user: User = Depends(require_roles("candidate")), db: Session = Depends(get_db)):
    c = _me(db, user)
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(c, k, v)
    audit(db, user.id, "candidate.self_updated", "candidate", c.id, ", ".join(data.keys()), ip=client_ip(request))
    db.commit()
    return me(user, db)


class ConsentIn(BaseModel):
    consent_processing: bool
    consent_applications: bool
    consent_auto_apply: bool | None = None


@router.post("/consent")
def consent(body: ConsentIn, request: Request, user: User = Depends(require_roles("candidate")), db: Session = Depends(get_db)):
    c = _me(db, user)
    c.consent_processing, c.consent_applications = body.consent_processing, body.consent_applications
    c.consent_recorded_at = utcnow()
    auto = body.consent_auto_apply
    if auto is not None or not body.consent_applications:
        p = agent.get_profile(db, c.id, create=True)
        auto = bool(auto) and body.consent_applications
        if p.consent_auto_apply != auto:
            p.consent_auto_apply, p.consent_recorded_at = auto, utcnow()
        if not auto:
            p.enabled = False
    audit(db, user.id, "candidate.consent", "candidate", c.id,
          f"processing={body.consent_processing}, applications={body.consent_applications}, auto_apply={auto}", ip=client_ip(request))
    db.commit()
    return me(user, db)


@router.get("/export")
def export_mine(request: Request, user: User = Depends(require_roles("candidate")), db: Session = Depends(get_db)):
    c = _me(db, user)
    audit(db, user.id, "candidate.data_exported", "candidate", c.id, "Self-service data export", ip=client_ip(request))
    db.commit()
    return export_response(db, c)


@router.post("/deletion-request")
def deletion_request(request: Request, user: User = Depends(require_roles("candidate")), db: Session = Depends(get_db)):
    c = _me(db, user)
    c.deletion_requested_at = utcnow()
    c.status = "paused"
    audit(db, user.id, "candidate.deletion_requested", "candidate", c.id, "Right to erasure requested", ip=client_ip(request))
    db.commit()
    return {"ok": True, "message": "Your deletion request has been recorded. The agency will action it within one month, as required by UK GDPR."}


@router.get("/jobs")
def portal_jobs(user: User = Depends(require_roles("candidate")), db: Session = Depends(get_db)):
    """Matched jobs from the agency's job list that the candidate can request an application for."""
    c = _me(db, user)
    prof = candidate_profile(db, c)
    applied_job_ids = set(db.scalars(select(Application.job_id).where(Application.candidate_id == c.id, Application.job_id.is_not(None))))
    out = []
    for j in db.scalars(select(Job).order_by(Job.id.desc()).limit(60)):
        if j.source == "demo_feed":
            continue
        analysis = j.analysis or local_engine.analyse_jd(j.description, j.title, j.company)
        m = local_engine.match_candidate(prof, analysis)
        out.append({
            "id": j.id,
            "title": j.title,
            "company": j.company,
            "location": j.location,
            "salary": j.salary,
            "url": j.url,
            "score": m["score"],
            "matched_skills": m["matched_skills"][:5],
            "already_requested": j.id in applied_job_ids,
        })
    return sorted(out, key=lambda x: -x["score"])[:20]


@router.post("/jobs/{jid}/request")
def request_job_application(jid: int, request: Request, user: User = Depends(require_roles("candidate")), db: Session = Depends(get_db)):
    """Candidate requests their recruiter to prepare/submit an application for this job."""
    c = _me(db, user)
    if not c.consent_processing:
        raise HTTPException(400, "Please enable data processing consent under Consent & privacy first.")
    j = db.get(Job, jid)
    if not j:
        raise HTTPException(404, "Job not found")
    existing = db.scalar(select(Application).where(Application.candidate_id == c.id, Application.job_id == j.id))
    if existing:
        return {"ok": True, "application_id": existing.id, "status": existing.status}
    from ..services.ai import AIService
    ensure_analysis(db, AIService(db, user.id), j)
    app = Application(
        candidate_id=c.id,
        executive_id=c.assigned_executive_id,
        job_id=j.id,
        company=j.company,
        job_title=j.title,
        job_reference=j.job_reference,
        application_url=j.url,
        status="jd_analysed",
        date_prepared=utcnow(),
        notes="Requested by candidate via Candidate Portal",
    )
    db.add(app)
    db.flush()
    audit(db, user.id, "application.candidate_requested", "application", app.id, f"{j.title} @ {j.company}", ip=client_ip(request))
    db.commit()
    return {"ok": True, "application_id": app.id, "status": app.status}
