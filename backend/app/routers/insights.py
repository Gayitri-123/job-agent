"""career-ops style checks and analytics."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import MANAGERS, STAFF, get_candidate_for, require_roles
from ..models import Application, ApplicationReply, Job, User
from ..services import careerops
from ..services.audit import audit
from ..services.workflow import candidate_profile
from ..utils import utcnow

router = APIRouter(prefix="/insights", tags=["insights"])


def _app_for(db: Session, user: User, app_id: int) -> Application:
    a = db.get(Application, app_id)
    if not a:
        raise HTTPException(404, "Application not found")
    get_candidate_for(db, user, a.candidate_id)
    return a


@router.get("/funnel")
def funnel(user: User = Depends(require_roles(*MANAGERS)), db: Session = Depends(get_db)):
    return careerops.funnel(db)


@router.get("/patterns")
def patterns(user: User = Depends(require_roles(*MANAGERS)), db: Session = Depends(get_db)):
    return {**careerops.patterns(db), "calibration": careerops.calibration(db)}


@router.get("/follow-ups")
def follow_ups(user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    return careerops.follow_ups(db, None if user.role in MANAGERS else user.id)


@router.get("/skill-gaps/{candidate_id}")
def skill_gaps(candidate_id: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    get_candidate_for(db, user, candidate_id)
    return careerops.skill_gaps(db, candidate_id)


class TriageIn(BaseModel):
    candidate_id: int
    title: str
    description: str


@router.post("/triage")
def triage(body: TriageIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    c = get_candidate_for(db, user, body.candidate_id)
    return careerops.triage(candidate_profile(db, c), body.title, body.description)


@router.get("/jobs/{job_id}/checks")
def job_checks(job_id: int, candidate_id: int | None = None, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    out = {"liveness": careerops.check_liveness(job.url, job.source), "legitimacy": careerops.legitimacy(db, job)}
    if candidate_id:
        c = get_candidate_for(db, user, candidate_id)
        out["work_authorisation"] = careerops.work_auth_blocker(c.work_authorisation, job.description)
        out["triage"] = careerops.triage(candidate_profile(db, c), job.title, job.description)
    return out


class ReplyIn(BaseModel):
    text: str
    apply_suggestion: bool = False


@router.post("/applications/{app_id}/replies")
def add_reply(app_id: int, body: ReplyIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    a = _app_for(db, user, app_id)
    res = careerops.classify_reply(body.text)
    applied = False
    if body.apply_suggestion and res["suggested_status"] and a.date_submitted:
        # Only move forward from a submitted state; "pending" (acknowledgement) never overrides a later status.
        if not (res["suggested_status"] == "pending" and a.status != "applied"):
            a.status, applied = res["suggested_status"], True
    r = ApplicationReply(application_id=a.id, text=body.text[:5000], classification=res["classification"],
                         suggested_status=res["suggested_status"], applied_status=applied, created_by=user.id)
    db.add(r)
    audit(db, user.id, "application.reply", "application", a.id, f"{res['classification']} (status applied: {applied})")
    db.commit()
    return {"id": r.id, **res, "applied_status": applied, "status": a.status}


@router.get("/applications/{app_id}/replies")
def list_replies(app_id: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    a = _app_for(db, user, app_id)
    return [{"id": r.id, "text": r.text, "classification": r.classification, "suggested_status": r.suggested_status,
             "applied_status": r.applied_status, "created_at": r.created_at.isoformat()}
            for r in db.scalars(select(ApplicationReply).where(ApplicationReply.application_id == a.id).order_by(ApplicationReply.id))]


class FollowUpSendIn(BaseModel):
    to_email: str
    subject: str
    body: str


@router.post("/applications/{app_id}/send-followup")
def send_followup(app_id: int, body: FollowUpSendIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    from ..services import mailer
    a = _app_for(db, user, app_id)
    to = (body.to_email or "").strip()
    if "@" not in to or "." not in to:
        raise HTTPException(400, "Enter a valid employer contact email")
    if not (body.body or "").strip():
        raise HTTPException(400, "Follow-up message cannot be empty")
    row = mailer.send(
        db,
        kind="followup",
        to=to,
        subject=(body.subject or f"Follow-up: {a.job_title} application").strip(),
        body=body.body.strip(),
        reply_to=user.email,
        application_id=a.id,
    )
    audit(db, user.id, "application.followup_sent", "application", a.id, f"Follow-up to {to} ({row.status})")
    db.commit()
    return {"ok": row.status != "failed", "status": row.status, "error": row.error, "mode": row.mode}
