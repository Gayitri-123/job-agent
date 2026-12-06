import threading

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import SessionLocal, get_db
from ..deps import MANAGERS, STAFF, get_candidate_for, get_setting, require_roles
from ..models import AGENT_TASK_STATUSES, AgentRun, AgentTask, Application, Candidate, OutboundEmail, User
from ..serializers import iso
from ..services import agent, integrations, mailer
from ..services.audit import audit
from ..utils import utcnow

router = APIRouter(prefix="/agent", tags=["job agent"])


def task_out(t: AgentTask) -> dict:
    return {"id": t.id, "run_id": t.run_id, "candidate_id": t.candidate_id, "candidate_name": t.candidate.full_name,
            "job_id": t.job_id, "job_title": t.job.title, "company": t.job.company, "location": t.job.location,
            "salary": t.job.salary, "job_url": t.job.url, "source": t.job.source, "application_id": t.application_id,
            "score": t.score, "route": t.route, "route_target": t.route_target, "status": t.status, "reason": t.reason,
            "created_at": iso(t.created_at), "updated_at": iso(t.updated_at)}


def run_out(r: AgentRun) -> dict:
    return {"id": r.id, "trigger": r.trigger, "status": r.status, "stats": r.stats, "log": r.log, "error": r.error,
            "candidate_id": r.candidate_id, "started_at": iso(r.started_at), "finished_at": iso(r.finished_at)}


def email_out(e: OutboundEmail, full: bool = False) -> dict:
    d = {"id": e.id, "kind": e.kind, "to": e.to_addr, "intended_to": e.intended_to, "subject": e.subject,
         "attachments": e.attachments, "mode": e.mode, "status": e.status, "error": e.error,
         "application_id": e.application_id, "created_at": iso(e.created_at)}
    if full:
        d |= {"body": e.body, "message_id": e.message_id}
    return d


def _scoped_tasks(user: User):
    q = select(AgentTask).join(Candidate, Candidate.id == AgentTask.candidate_id)
    if user.role == "executive":
        q = q.where(Candidate.assigned_executive_id == user.id)
    return q


def _task(db: Session, user: User, tid: int) -> AgentTask:
    t = db.get(AgentTask, tid)
    if not t:
        raise HTTPException(404, "Task not found")
    get_candidate_for(db, user, t.candidate_id)
    return t


@router.get("/overview")
def overview(user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    since = agent.uk_today_start_utc()
    q = _scoped_tasks(user).subquery()
    today = dict(db.execute(select(q.c.status, func.count()).where(q.c.created_at >= since).group_by(q.c.status)).all())
    open_ = dict(db.execute(select(q.c.status, func.count()).where(q.c.status.in_(("awaiting_approval", "needs_human")))
                            .group_by(q.c.status)).all())
    enrolled = select(func.count()).select_from(agent.AgentProfile).join(Candidate, Candidate.id == agent.AgentProfile.candidate_id) \
        .where(agent.AgentProfile.enabled.is_(True))
    if user.role == "executive":
        enrolled = enrolled.where(Candidate.assigned_executive_id == user.id)
    last = db.scalars(select(AgentRun).order_by(AgentRun.id.desc()).limit(1)).first()
    configured = {f["id"]: f for f in integrations.feeds_status()}
    return {
        "enabled": bool(get_setting(db, "agent_enabled")),
        "mode": get_setting(db, "agent_mode"),
        "run_hour": get_setting(db, "agent_run_hour"),
        "caps": {"per_candidate": get_setting(db, "agent_daily_cap_per_candidate"), "agency": get_setting(db, "agent_daily_cap_agency"),
                 "agency_used_today": agent.counted_today(db)},
        "min_score": get_setting(db, "agent_min_score"),
        "sources": [{"id": s, "name": configured.get(s, {}).get("name", s), "configured": configured.get(s, {}).get("configured", False)}
                    for s in get_setting(db, "agent_sources") or []],
        "automation_enabled": bool(get_setting(db, "automation_enabled")),
        "mail": mailer.status(),
        "running": agent._run_lock.locked(),
        "last_run": run_out(last) if last else None,
        "enrolled_candidates": db.scalar(enrolled) or 0,
        "today": today, "open": open_,
    }


class RunIn(BaseModel):
    candidate_id: int | None = None
    wait: bool = False  # run synchronously (tests, small agencies); default runs in the background


@router.post("/run")
def run_now(body: RunIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    if not get_setting(db, "agent_enabled"):
        raise HTTPException(400, "Job Agent is switched off. A Super Admin can turn it on in Settings.")
    if body.candidate_id:
        get_candidate_for(db, user, body.candidate_id)
    if agent._run_lock.locked():
        raise HTTPException(409, "The agent is already running.")
    exec_id = user.id if user.role == "executive" else None
    if body.wait:
        try:
            r = agent.run_agent(db, "manual", user, body.candidate_id, exec_id)
        except agent.AgentBusy as e:
            raise HTTPException(409, str(e))
        return run_out(r)
    uid = user.id

    def bg():
        with SessionLocal() as s:
            try:
                agent.run_agent(s, "manual", s.get(User, uid), body.candidate_id, exec_id)
            except agent.AgentBusy:
                pass
    threading.Thread(target=bg, name="agent-manual-run", daemon=True).start()
    return {"started": True}


@router.get("/runs")
def runs(limit: int = 20, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    return [run_out(r) for r in db.scalars(select(AgentRun).order_by(AgentRun.id.desc()).limit(min(limit, 100)))]


@router.get("/tasks")
def tasks(status: str | None = None, candidate_id: int | None = None, limit: int = 100,
          user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    q = _scoped_tasks(user)
    if status:
        bad = set(status.split(",")) - set(AGENT_TASK_STATUSES)
        if bad:
            raise HTTPException(400, f"Unknown status: {', '.join(bad)}")
        q = q.where(AgentTask.status.in_(status.split(",")))
    if candidate_id:
        q = q.where(AgentTask.candidate_id == candidate_id)
    rows = db.scalars(q.order_by(AgentTask.id.desc()).limit(min(limit, 500))).all()
    for t in rows:
        agent.sync_task(db, t)
    db.commit()
    return [task_out(t) for t in rows]


@router.post("/tasks/{tid}/approve")
def approve(tid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    t = _task(db, user, tid)
    try:
        agent.approve_task(db, t, user)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return task_out(t)


class RejectIn(BaseModel):
    reason: str | None = None


@router.post("/tasks/{tid}/reject")
def reject(tid: int, body: RejectIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    t = _task(db, user, tid)
    try:
        agent.reject_task(db, t, user, (body.reason or "").strip() or None)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return task_out(t)


# ------------------------------------------------------------------ per-candidate settings
def profile_out(db: Session, c: Candidate) -> dict:
    p = agent.get_profile(db, c.id)
    plan_p = p or agent.AgentProfile(keywords=[], locations=[])
    return {"candidate_id": c.id, "enabled": bool(p and p.enabled), "consent_auto_apply": bool(p and p.consent_auto_apply),
            "consent_recorded_at": iso(p.consent_recorded_at) if p else None,
            "keywords": (p.keywords if p else []) or [], "locations": (p.locations if p else []) or [],
            "daily_cap": p.daily_cap if p else None, "min_score": p.min_score if p else None,
            "last_run_at": iso(p.last_run_at) if p else None,
            "effective": {"searches": [{"keywords": k, "location": l} for k, l in agent.search_plan(c, plan_p)],
                          "daily_cap": (p.daily_cap if p and p.daily_cap is not None else get_setting(db, "agent_daily_cap_per_candidate")),
                          "min_score": (p.min_score if p and p.min_score is not None else get_setting(db, "agent_min_score"))},
            "not_eligible_reason": agent.not_eligible_reason(c, p) if p else "Job Agent is switched off for this candidate",
            "applied_today": agent.counted_today(db, c.id)}


class ProfileIn(BaseModel):
    enabled: bool | None = None
    consent_auto_apply: bool | None = None
    keywords: list[str] | None = None
    locations: list[str] | None = None
    daily_cap: int | None = Field(None, ge=0, le=50)
    min_score: int | None = Field(None, ge=0, le=100)


@router.get("/candidates/{cid}")
def get_profile(cid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    return profile_out(db, get_candidate_for(db, user, cid))


@router.put("/candidates/{cid}")
def put_profile(cid: int, body: ProfileIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    c = get_candidate_for(db, user, cid)
    p = agent.get_profile(db, c.id, create=True)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("enabled") and not (p.consent_auto_apply or changes.get("consent_auto_apply")):
        raise HTTPException(400, "Record the candidate's consent to automatic applying before turning the agent on.")
    if "consent_auto_apply" in changes and changes["consent_auto_apply"] != p.consent_auto_apply:
        p.consent_auto_apply = changes["consent_auto_apply"]
        p.consent_recorded_at = utcnow()
        if not p.consent_auto_apply:
            p.enabled = False
        audit(db, user.id, "consent.auto_apply", "candidate", c.id, f"auto-apply consent {'given' if p.consent_auto_apply else 'withdrawn'}")
    for k in ("enabled", "daily_cap", "min_score"):
        if k in changes:
            setattr(p, k, changes[k])
    for k in ("keywords", "locations"):
        if k in changes:
            setattr(p, k, [x.strip() for x in changes[k] or [] if x and x.strip()][:10])
    audit(db, user.id, "agent.profile", "candidate", c.id, ", ".join(f"{k}={v}" for k, v in changes.items())[:400])
    db.commit()
    return profile_out(db, c)


# ------------------------------------------------------------------ outbox
@router.get("/outbox")
def outbox(limit: int = 50, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    q = select(OutboundEmail)
    if user.role == "executive":
        mine = select(Application.id).where(Application.executive_id == user.id)
        q = q.where((OutboundEmail.application_id.in_(mine)) | (OutboundEmail.recipient_user_id == user.id))
    return [email_out(e) for e in db.scalars(q.order_by(OutboundEmail.id.desc()).limit(min(limit, 200)))]


@router.get("/outbox/{eid}")
def outbox_item(eid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    e = db.get(OutboundEmail, eid)
    if not e:
        raise HTTPException(404, "Email not found")
    if user.role == "executive":
        a = db.get(Application, e.application_id) if e.application_id else None
        if not ((a and a.executive_id == user.id) or e.recipient_user_id == user.id):
            raise HTTPException(403, "Not your email")
    return email_out(e, full=True)


@router.post("/summary/preview")
def summary_preview(user: User = Depends(require_roles(*MANAGERS, "executive")), db: Session = Depends(get_db)):
    """Today's summary text for the current executive (or nothing to report)."""
    return {"text": agent.summary_for(db, user, agent.uk_today_start_utc()) or "Nothing from Job Agent today yet."}


# ------------------------------------------------------------------ jobs found by hand (LinkedIn etc.)
class ImportIn(BaseModel):
    url: str | None = None
    title: str = Field(min_length=2, max_length=300)
    company: str = Field(min_length=1, max_length=300)
    location: str = Field(min_length=2, max_length=200)
    salary: str | None = None
    job_reference: str | None = None
    description: str = Field(min_length=40)
    candidate_ids: list[int] = Field(min_length=1, max_length=50)


@router.post("/import")
def import_job(body: ImportIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    """Paste a UK job found on LinkedIn or any other site; the agent prepares an application for each candidate."""
    cands = [get_candidate_for(db, user, cid) for cid in dict.fromkeys(body.candidate_ids)]
    listing = body.model_dump(exclude={"candidate_ids"})
    listing["url"] = (listing.get("url") or "").strip() or None
    try:
        job, tasks = agent.import_job(db, user, listing, cands)
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))
    db.commit()
    return {"job_id": job.id, "source": job.source, "tasks": [task_out(t) for t in tasks]}


@router.get("/boards/test")
def test_board(provider: str, slug: str, user: User = Depends(require_roles(*MANAGERS))):
    """Check a careers page before adding it: how many UK jobs it has right now."""
    from ..services import company_boards
    try:
        jobs = company_boards.fetch_uk_jobs(provider, slug, use_cache=False)
    except (ValueError, LookupError) as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Couldn't read that careers page: {e}")
    return {"provider": provider, "slug": slug, "uk_jobs": len(jobs),
            "sample": [{"title": j["title"], "location": j.get("location")} for j in jobs[:5]]}


@router.get("/boards/providers")
def board_providers(user: User = Depends(require_roles(*STAFF))):
    from ..services import company_boards
    return [{"id": k, "name": v} for k, v in company_boards.PROVIDERS.items()]
