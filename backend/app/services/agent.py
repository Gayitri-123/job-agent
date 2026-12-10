"""The job agent: finds jobs for each enrolled candidate, prepares tailored applications and sends them
through routes that permit it.

A run, per candidate:
  1. search the configured job feeds with the candidate's target roles and locations
  2. skip jobs already considered or already applied to, then score the rest against the candidate's record
  3. for matches at or above the minimum score, generate a tailored CV and cover letter (fabrication guard applies)
  4. pick a route:
       ats   – the advert is on an employer ATS registered in integrations.CHANNELS (automation must be enabled)
       email – the advert asks for applications by email; sent from the agency mailbox (see mailer.py)
       human – anything else (job boards, sites with logins/CAPTCHA): queued for an executive to apply by hand
  5. in "auto" mode, ATS/email applications with no required-skill gaps are sent straight away; everything
     else waits for an executive to approve it

Guard rails: separate per-candidate consent to automatic applying, daily caps per candidate and per agency, a
master switch, duplicate detection, and an application is only marked Applied with a confirmation (an ATS
confirmation id or an email actually delivered to the employer's address).
"""
import logging
import re
import threading
from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..deps import get_setting
from ..models import (AGENT_COUNTED, AppSetting, AgentProfile, AgentRun, AgentTask, Application, Candidate, CoverLetter, Job,
                      ResumeVersion, User)
from ..utils import utcnow
from . import careerops, docgen, integrations, local_engine, mailer
from .ai import AIService
from .audit import audit
from .dedupe import find_duplicate, norm_ref, norm_url
from .workflow import (build_checklist, candidate_profile, checklist_complete, create_application, ensure_analysis,
                       generate_cover_letter, generate_resume, mark_submitted)

log = logging.getLogger("jobagent.agent")
settings = get_settings()
UK = ZoneInfo("Europe/London")
_run_lock = threading.Lock()
_stop = threading.Event()
MAX_SEARCHES_PER_CANDIDATE = 6


class AgentBusy(RuntimeError):
    pass


# ------------------------------------------------------------------ helpers
def uk_today_start_utc(now: datetime | None = None) -> datetime:
    """Start of the current UK day as naive UTC (DB timestamps are naive UTC)."""
    now_uk = (now.replace(tzinfo=timezone.utc) if now else datetime.now(timezone.utc)).astimezone(UK)
    start_uk = datetime.combine(now_uk.date(), dtime(0), tzinfo=UK)
    return start_uk.astimezone(timezone.utc).replace(tzinfo=None)


def get_profile(db: Session, candidate_id: int, create: bool = False) -> AgentProfile | None:
    p = db.get(AgentProfile, candidate_id)
    if not p and create:
        p = AgentProfile(candidate_id=candidate_id, enabled=False, consent_auto_apply=False, keywords=[], locations=[])
        db.add(p)
        db.flush()
    return p


def not_eligible_reason(c: Candidate, p: AgentProfile | None) -> str | None:
    if not p or not p.enabled:
        return "Job Agent is switched off for this candidate"
    if c.status != "active":
        return f"Candidate status is {c.status}"
    if c.deletion_requested_at:
        return "Candidate has asked for their data to be erased"
    if not c.consent_processing:
        return "No consent to data processing"
    if not c.consent_applications:
        return "No consent to applications being made on their behalf"
    if not p.consent_auto_apply:
        return "No consent to automatic applying"
    if not c.assigned_executive_id:
        return "No executive assigned"
    return None


def search_plan(c: Candidate, p: AgentProfile) -> list[tuple[str, str]]:
    keywords = [k for k in (p.keywords or c.preferred_titles or [c.headline or ""]) if k and k.strip()]
    locations = [l for l in (p.locations or c.preferred_locations or [c.location or ""])] or [""]
    plan = [(k.strip(), l.strip()) for k in keywords[:3] for l in locations[:2]]
    return plan[:MAX_SEARCHES_PER_CANDIDATE]


def _location_ok(want: str, job_loc: str | None) -> bool:
    if not want or want.lower() == "remote" or not job_loc:
        return True
    return want.lower() in job_loc.lower() or job_loc.lower() in want.lower()


def listing_key(listing: dict) -> str:
    return norm_url(listing.get("url")) or norm_ref(listing.get("company"), listing.get("job_reference"), listing.get("title")) or \
        f"{(listing.get('company') or '').lower()}|{(listing.get('title') or '').lower()}"


def find_listings(c: Candidate, p: AgentProfile, sources: list[str], notes: list[str], boards: list[dict] | None = None) -> list[dict]:
    """UK jobs from every selected source. Part-time only when the candidate wants part-time work."""
    seen, out = set(), []
    part_time = c.employment_type == "part_time"
    for source in sources:
        for kw, loc in search_plan(c, p):
            errors: list[str] = []
            try:
                # The demo feed ignores location, so filter it here; real feeds filter server-side.
                res = integrations.search_feed(source, kw, "" if source == "demo_feed" else loc, limit=20,
                                               part_time=part_time, boards=boards, errors=errors)
            except Exception as e:  # missing key, network, API error: note it and carry on
                notes.append(f"{source} search '{kw}' failed: {e}")
                continue
            for err in errors:
                if err not in notes:
                    notes.append(err)
            for j in res:
                if source == "demo_feed" and not _location_ok(loc, j.get("location")):
                    continue
                if not (j.get("title") and j.get("company") and j.get("description")):
                    continue
                k = listing_key(j)
                if k not in seen:
                    seen.add(k)
                    out.append(j)
    return out


def upsert_job(db: Session, listing: dict, user_id: int) -> Job:
    job = None
    if listing.get("url"):
        job = db.scalars(select(Job).where(Job.url == listing["url"])).first()
    if not job and listing.get("job_reference"):
        job = db.scalars(select(Job).where(Job.company == listing["company"], Job.job_reference == listing["job_reference"])).first()
    if job:
        return job
    job = Job(title=listing["title"][:300], company=listing["company"][:300], location=listing.get("location"),
              salary=listing.get("salary"), job_reference=listing.get("job_reference"), url=listing.get("url"),
              description=listing["description"], source=listing.get("source", "feed"), created_by=user_id)
    db.add(job)
    db.flush()
    return job


def pre_screen(db: Session, c: Candidate, p_profile: dict, job: Job) -> str | None:
    """Cheap checks before any AI spend. Returns a skip reason, or None to continue."""
    if c.employment_type == "full_time":
        txt = f"{job.title or ''} {job.description or ''}"
        if re.search(r"\bpart[\s-]?time\b|\bparttime\b", txt, re.I) and not re.search(r"\bfull[\s-]?time\b|\bfulltime\b", txt, re.I):
            return "Employment type mismatch: candidate wants full-time work, advert is part-time"
    live = careerops.check_liveness(job.url, job.source)
    if live["status"] == "expired":
        return f"Posting looks closed: {live['reason']}"
    wa = careerops.work_auth_blocker(c.work_authorisation, job.description)
    if wa:
        return wa
    leg = careerops.legitimacy(db, job)
    if any(f.startswith("Wording") for f in leg["flags"]):
        return "Possible ghost job: " + "; ".join(leg["flags"])
    t = careerops.triage(p_profile, job.title, job.description)
    if not t["go"]:
        return f"Triage: only {t['score']}% overlap with the candidate's skills and titles"
    return None


def counted_today(db: Session, candidate_id: int | None = None) -> int:
    q = select(func.count(AgentTask.id)).where(AgentTask.status.in_(AGENT_COUNTED), AgentTask.created_at >= uk_today_start_utc())
    if candidate_id:
        q = q.where(AgentTask.candidate_id == candidate_id)
    return db.scalar(q) or 0


def choose_route(db: Session, job: Job) -> tuple[str, str | None, str | None]:
    """(route, target, note)."""
    note = None
    channel = integrations.channel_for_url(job.url)
    if channel:
        if get_setting(db, "automation_enabled"):
            return "ats", channel.id, None
        note = f"{channel.name} accepts automated submissions, but controlled automation is switched off in Settings."
    email = integrations.find_apply_email(job.description)
    if email:
        return "email", email, note
    return "human", None, note or "This employer takes applications on its own website or a job board, which the agent doesn't submit to. Apply there, then record the confirmation."


# ------------------------------------------------------------------ submitting
def _who(user: User | None) -> str:
    return user.full_name if user else "Job Agent"


def submit_task(db: Session, task: AgentTask, user: User | None) -> AgentTask:
    """Send one prepared application through its route. `user` is the approving executive, or None for auto mode."""
    a = db.get(Application, task.application_id)
    c = db.get(Candidate, task.candidate_id)
    job = db.get(Job, task.job_id)
    actor = user.id if user else a.executive_id
    if a.date_submitted:
        task.status, task.reason = "applied", "Already submitted"
        return task
    p = get_profile(db, c.id)
    blocked = not_eligible_reason(c, p) if p else "Job Agent is switched off for this candidate"
    if blocked:
        task.status, task.reason = "failed", f"Not sent: {blocked}"
        return task
    if task.route == "human":
        raise ValueError("This application has to be submitted by hand on the employer's site.")
    rv0 = db.get(ResumeVersion, a.resume_version_id)
    problems = careerops.pre_send_problems(db, c, job, candidate_profile(db, c), rv0.content if rv0 else None)
    if problems:
        task.status, task.reason = "failed", "Not sent: " + "; ".join(problems)[:500]
        a.failure_reason = task.reason
        return task

    # A human approver vouches for the review; in auto mode the agent only gets here when there were no gaps.
    reviewed = {"ok": True, "by": _who(user) if user else "Job Agent (auto: no gaps found)", "at": utcnow().isoformat()}
    a.checklist = {**(a.checklist or {}), "gaps_reviewed": reviewed, "documents_reviewed": reviewed,
                   "answers": {"ok": True}}
    a.checklist = build_checklist(db, a, c)
    if not checklist_complete(a.checklist):
        missing = [v["label"] for v in a.checklist.values() if not v["ok"]]
        task.status, task.reason = "awaiting_approval", "Checklist incomplete: " + "; ".join(missing)
        return task

    rv = db.get(ResumeVersion, a.resume_version_id)
    cl = db.get(CoverLetter, a.cover_letter_id) if a.cover_letter_id else None
    agency = get_setting(db, "agency_name") or "Job Agent"

    if task.route == "ats":
        channel = integrations.CHANNELS.get(task.route_target or "")
        if not channel or not get_setting(db, "automation_enabled"):
            task.status, task.reason = "awaiting_approval", "Automated ATS submission is switched off in Settings."
            return task
        per_min = int(get_setting(db, "automation_rate_per_minute") or 2)
        if not integrations.limiter.allow(f"{channel.id}:agent", per_min):
            task.status, task.reason = "awaiting_approval", f"ATS rate limit reached ({per_min}/min). Approve again shortly."
            return task
        payload = {"candidate": {"name": c.full_name, "email": c.email}, "job_reference": a.job_reference,
                   "resume_pdf": docgen.resume_pdf(rv.content, rv.template), "cover_letter": cl.body if cl else None,
                   "answers": a.answers}
        audit(db, actor, "automation.attempt", "application", a.id, f"agent → {channel.id}")
        res = channel.submit(payload)
        if not res.ok or not res.confirmation_id:
            task.status, task.reason = "failed", f"{channel.name} did not confirm: {res.message}"
            a.failure_reason = task.reason
            return task
        mark_submitted(db, a, f"agent:integration:{channel.id}", f"Confirmation ID {res.confirmation_id} ({res.message})", actor)
        task.status, task.reason = "applied", f"Submitted to {channel.name}. Confirmation {res.confirmation_id}."
        return task

    # email route
    subject = f"Application for {job.title}" + (f" (ref {job.job_reference})" if job.job_reference else "") + f" – {c.full_name}"
    body = (cl.body if cl else f"Please find attached the CV of {c.full_name} for the {job.title} role.") + \
        f"\n\n—\nSent by {agency} on behalf of {c.full_name}, with their consent. CV attached."
    first = c.full_name.replace(" ", "_")
    attachments = [mailer.Attachment(f"{first}_CV.pdf", docgen.resume_pdf(rv.content, rv.template))]
    if cl:
        attachments.append(mailer.Attachment(f"{first}_Cover_Letter.pdf", docgen.letter_pdf(cl.body, c.full_name)))
    exec_user = db.get(User, a.executive_id) if a.executive_id else user
    reply_to = exec_user.email if exec_user and exec_user.email else None
    em = mailer.send(db, kind="application", to=task.route_target, subject=subject, body=body, attachments=attachments,
                     reply_to=reply_to, application_id=a.id)
    audit(db, actor, "agent.email", "application", a.id, f"{em.mode}/{em.status} → {task.route_target}")
    if em.status == "failed":
        task.status, task.reason = "failed", f"Email not sent: {em.error}"
        a.failure_reason = task.reason
    elif em.mode == "smtp" and em.status == "sent":
        mark_submitted(db, a, "agent:email", f"Emailed to {task.route_target}; Message-ID {em.message_id}", actor)
        task.status, task.reason = "applied", f"Emailed to {task.route_target}."
    else:
        where = "kept in the outbox" if em.mode == "outbox" else f"sent to the test address {em.to_addr}"
        task.status = "test_sent"
        task.reason = f"Test mode: the email was {where}, not sent to the employer, so it doesn't count as applied."
    return task


def approve_task(db: Session, task: AgentTask, user: User) -> AgentTask:
    if task.status not in ("awaiting_approval", "failed"):
        raise ValueError(f"Task is {task.status}, not awaiting approval")
    task.decided_by = user.id
    submit_task(db, task, user)
    audit(db, user.id, "agent.approved", "agent_task", task.id, f"{task.status}: {task.reason or ''}"[:200])
    return task


def reject_task(db: Session, task: AgentTask, user: User, reason: str | None) -> AgentTask:
    if task.status not in ("awaiting_approval", "needs_human", "failed"):
        raise ValueError(f"Task is {task.status}; it can't be rejected now")
    a = db.get(Application, task.application_id) if task.application_id else None
    if a and a.date_submitted:
        raise ValueError("Application was already submitted")
    task.status, task.decided_by = "rejected", user.id
    task.reason = f"Rejected by {user.full_name}" + (f": {reason}" if reason else "")
    if a:
        a.status, a.failure_reason = "failed", task.reason
    audit(db, user.id, "agent.rejected", "agent_task", task.id, task.reason[:200])
    return task


def sync_task(db: Session, task: AgentTask) -> AgentTask:
    """Reflect manual submissions/failures made on the application page."""
    if task.application_id and task.status in ("needs_human", "awaiting_approval", "test_sent"):
        a = db.get(Application, task.application_id)
        if a and a.date_submitted:
            task.status, task.reason = "applied", f"Submitted ({a.submission_method})"
        elif a and a.status == "failed":
            task.status, task.reason = "rejected", a.failure_reason or "Marked failed"
    return task


# ------------------------------------------------------------------ preparing one application
SOURCE_NAMES = {"linkedin": "LinkedIn", "indeed": "Indeed", "indeedflex": "Indeed Flex", "totaljobs": "Totaljobs",
                "cv-library": "CV-Library", "cvlibrary": "CV-Library", "reed": "Reed", "adzuna": "Adzuna",
                "jooble": "Jooble", "careerjet": "Careerjet", "jobtoday": "Job Today", "adia": "Adia",
                "stint": "Stint", "coople": "Coople", "monster": "Monster", "guardian": "Guardian Jobs",
                "glassdoor": "Glassdoor", "findajob": "Find a Job (GOV.UK)", "jobsite": "Jobsite", "nhsjobs": "NHS Jobs"}


def source_from_url(url: str | None) -> str | None:
    from urllib.parse import urlparse
    host = urlparse(url or "").netloc.lower().removeprefix("www.").removeprefix("uk.")
    if not host:
        return None
    if "gov.uk" in host and "findajob" in host:
        return "findajob"
    if "jobs.nhs.uk" in host:
        return "nhsjobs"
    if "indeedflex" in host.replace("-", ""):
        return "indeedflex"
    if "cv-library" in host or "cvlibrary" in host:
        return "cv-library"
    return next((k for k in SOURCE_NAMES if k in host.replace(".", "").replace("-", "")), None)


def prepare_application(db: Session, c: Candidate, job: Job, exec_user: User, mode: str, base: dict,
                        fallback_score: float | None = None) -> AgentTask:
    """Tailored CV + cover letter + application + routing decision for one job. Sends straight away in auto mode
    when allowed. Caller commits."""
    tpl = "part_time" if c.employment_type == "part_time" else (get_setting(db, "default_template") or "modern")
    rv = generate_resume(db, exec_user, c, job, tpl)
    cl, _ = generate_cover_letter(db, exec_user, c, job)
    app, _dup = create_application(db, exec_user, c, job, rv, cl, status="ready_for_review", allow_duplicate=False)
    app.notes = "Prepared by Job Agent"
    route, target, route_note = choose_route(db, job)
    src = source_from_url(job.url)
    if route == "human" and (job.source or "").startswith("careers:"):
        route_note = (f"Apply on {job.company}'s careers page (use the Advert link). The CV and cover letter are ready; "
                      f"once applied, record the confirmation on the application.")
    elif route == "human" and src:
        route_note = (f"Apply on {SOURCE_NAMES[src]} (the agent doesn't submit on job boards). The CV and cover letter are "
                      f"ready; once applied, record the confirmation on the application.")
    task = AgentTask(**base, application_id=app.id, score=(rv.match or {}).get("score", fallback_score), route=route,
                     route_target=target, status="awaiting_approval")
    db.add(task)
    db.flush()
    gaps = (rv.match or {}).get("flags") or []
    if route == "human":
        task.status, task.reason = "needs_human", route_note
    elif mode == "auto" and not gaps and not c.approval_required:
        submit_task(db, task, None)
    else:
        why = []
        if mode != "auto":
            why.append("the agency requires approval of each application")
        if gaps:
            why.append(f"{len(gaps)} gap(s) to review: " + "; ".join(gaps[:3]))
        if c.approval_required:
            why.append("candidate must approve their CV first")
        task.status, task.reason = "awaiting_approval", "Waiting for approval: " + ", ".join(why) + "."
        if route_note:
            task.reason += " " + route_note
    audit(db, exec_user.id, "agent.prepared", "agent_task", task.id,
          f"{c.full_name} → {job.title} @ {job.company}: {task.route}/{task.status}")
    return task


# ------------------------------------------------------------------ the run
def _process_candidate(db: Session, run: AgentRun, c: Candidate, p: AgentProfile, ctx: dict) -> None:
    st, notes = ctx["stats"], ctx["notes"]
    cap = p.daily_cap if p.daily_cap is not None else int(get_setting(db, "agent_daily_cap_per_candidate") or 5)
    min_score = p.min_score if p.min_score is not None else int(get_setting(db, "agent_min_score") or 60)
    used = counted_today(db, c.id)
    if used >= cap:
        notes.append(f"{c.full_name}: daily cap of {cap} already reached")
        return
    exec_user = db.get(User, c.assigned_executive_id)
    listings = find_listings(c, p, ctx["sources"], notes, ctx.get("boards"))
    st["jobs_found"] += len(listings)
    known = set(db.scalars(select(AgentTask.dedupe_key).where(AgentTask.candidate_id == c.id)))
    profile = candidate_profile(db, c)
    for listing in listings:
        if used >= cap:
            notes.append(f"{c.full_name}: stopped at daily cap of {cap}")
            break
        if ctx["agency_used"] >= ctx["agency_cap"]:
            notes.append(f"Agency daily cap of {ctx['agency_cap']} reached")
            ctx["agency_full"] = True
            break
        key = listing_key(listing)
        if key in known:
            st["seen_before"] += 1
            continue
        known.add(key)
        job = upsert_job(db, listing, exec_user.id)
        base = dict(run_id=run.id, candidate_id=c.id, job_id=job.id, dedupe_key=key)
        dup = find_duplicate(db, c.id, job.company, job.job_reference, job.url, job.title)
        if dup:
            db.add(AgentTask(**base, route="none", status="skipped", reason=f"Already has application #{dup.id} for this job", application_id=dup.id))
            st["skipped"] += 1
            db.commit()
            continue
        screen = pre_screen(db, c, profile, job)
        if screen:
            db.add(AgentTask(**base, route="none", status="skipped", reason=screen))
            st["skipped"] += 1
            db.commit()
            continue
        analysis = ensure_analysis(db, AIService(db, exec_user.id), job)
        m = local_engine.match_candidate(candidate_profile(db, c), analysis)
        if m["score"] < min_score:
            db.add(AgentTask(**base, route="none", score=m["score"], status="skipped", reason=f"Match {m['score']}% is below the minimum of {min_score}%"))
            st["skipped"] += 1
            db.commit()
            continue

        task = prepare_application(db, c, job, exec_user, ctx["mode"], base, fallback_score=m["score"])
        st[task.status] = st.get(task.status, 0) + 1
        used += 1
        ctx["agency_used"] += 1
        db.commit()
    p.last_run_at = utcnow()
    db.commit()


def run_agent(db: Session, trigger: str, user: User | None = None, candidate_id: int | None = None,
              executive_id: int | None = None) -> AgentRun:
    if not _run_lock.acquire(blocking=False):
        raise AgentBusy("The agent is already running. Try again when it finishes.")
    try:
        # Counts live in a plain dict: the per-job commits expire the ORM object and would discard in-place changes.
        stats = {"candidates": 0, "jobs_found": 0, "seen_before": 0, "skipped": 0}
        run = AgentRun(trigger=trigger, triggered_by=user.id if user else None, candidate_id=candidate_id, status="running",
                       stats=dict(stats), log=[])
        db.add(run)
        db.commit()
        run_id = run.id
        notes: list[str] = []
        try:
            configured = {f["id"] for f in integrations.feeds_status() if f["configured"]}
            wanted = get_setting(db, "agent_sources") or ["demo_feed"]
            sources = [s for s in wanted if s in configured]
            for s in set(wanted) - configured:
                notes.append(f"Feed {s} skipped: API key not configured")
            ctx = {"sources": sources, "mode": get_setting(db, "agent_mode") or "approve", "notes": notes,
                   "agency_cap": int(get_setting(db, "agent_daily_cap_agency") or 100), "agency_used": counted_today(db),
                   "agency_full": False, "stats": stats, "boards": get_setting(db, "agent_company_boards") or []}
            q = select(Candidate).join(AgentProfile, AgentProfile.candidate_id == Candidate.id).where(AgentProfile.enabled.is_(True))
            if candidate_id:
                q = select(Candidate).where(Candidate.id == candidate_id)
            if executive_id:
                q = q.where(Candidate.assigned_executive_id == executive_id)
            for c in db.scalars(q.order_by(Candidate.id)).all():
                p = get_profile(db, c.id)
                reason = not_eligible_reason(c, p)
                if reason:
                    notes.append(f"{c.full_name}: skipped – {reason}")
                    continue
                stats["candidates"] += 1
                try:
                    _process_candidate(db, run, c, p, ctx)
                except Exception as e:  # one candidate's failure shouldn't stop the run
                    db.rollback()
                    log.exception("agent failed for candidate %s", c.id)
                    notes.append(f"{c.full_name}: error – {e}")
                if ctx["agency_full"]:
                    break
            status, error = "done", None
        except Exception as e:
            db.rollback()
            log.exception("agent run failed")
            status, error = "failed", str(e)[:500]
        run = db.get(AgentRun, run_id)
        run.status, run.error = status, error
        run.log = notes[:200]
        run.stats = dict(stats)
        run.finished_at = utcnow()
        audit(db, user.id if user else None, "agent.run", "agent_run", run.id,
              f"{trigger}: " + ", ".join(f"{k}={v}" for k, v in run.stats.items()))
        db.commit()
        if trigger == "schedule" and get_setting(db, "agent_daily_summary"):
            send_summaries(db, run)
            db.commit()
        return run
    finally:
        _run_lock.release()


# ------------------------------------------------------------------ daily summary
LABEL = {"applied": "Applied", "test_sent": "Sent in test mode", "awaiting_approval": "Waiting for your approval",
         "needs_human": "Needs you to apply by hand", "failed": "Failed"}


def summary_for(db: Session, executive: User, since: datetime) -> str | None:
    rows = db.scalars(select(AgentTask).join(Candidate, Candidate.id == AgentTask.candidate_id)
                      .where(Candidate.assigned_executive_id == executive.id, AgentTask.created_at >= since,
                             AgentTask.status.in_(tuple(LABEL))).order_by(AgentTask.status, AgentTask.id)).all()
    if not rows:
        return None
    lines = [f"Hi {executive.full_name.split()[0]},", "", "Here's what Job Agent did for your candidates today:", ""]
    for status, label in LABEL.items():
        group = [t for t in rows if t.status == status]
        if group:
            lines.append(f"{label} ({len(group)})")
            lines += [f"  • {t.candidate.full_name} – {t.job.title} at {t.job.company} ({t.score:.0f}% match)" for t in group[:25]]
            lines.append("")
    lines.append("Open the Job Agent page to approve or reject waiting applications.")
    return "\n".join(lines)


def send_summaries(db: Session, run: AgentRun) -> int:
    since = uk_today_start_utc()
    sent = 0
    for u in db.scalars(select(User).where(User.role == "executive", User.is_active.is_(True))):
        text = summary_for(db, u, since)
        if text:
            mailer.send(db, kind="summary", to=u.email, subject=f"Job Agent daily summary – {datetime.now(UK):%d %b %Y}",
                        body=text, recipient_user_id=u.id)
            sent += 1
    return sent


# ------------------------------------------------------------------ scheduler
def due_now(db: Session, now: datetime | None = None) -> bool:
    if not get_setting(db, "agent_enabled"):
        return False
    now_uk = (now.replace(tzinfo=timezone.utc) if now else datetime.now(timezone.utc)).astimezone(UK)
    if now_uk.hour < int(get_setting(db, "agent_run_hour") or 7):
        return False
    start = uk_today_start_utc(now)
    return not db.scalar(select(func.count(AgentRun.id)).where(AgentRun.trigger == "schedule", AgentRun.started_at >= start))


def claim_schedule_slot(db: Session) -> bool:
    """Atomically claim today's scheduled run (primary-key insert), so several processes can't all run it."""
    key = f"agent_schedule_claim:{datetime.now(UK):%Y-%m-%d}"
    try:
        db.add(AppSetting(key=key, value=utcnow().isoformat()))
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False


def scheduler_loop() -> None:
    from ..db import SessionLocal
    log.info("agent scheduler started")
    while not _stop.wait(60):
        try:
            with SessionLocal() as db:
                if due_now(db) and claim_schedule_slot(db):
                    run_agent(db, "schedule")
        except AgentBusy:
            pass
        except Exception:
            log.exception("agent scheduler error")


def start_scheduler() -> threading.Thread:
    t = threading.Thread(target=scheduler_loop, name="agent-scheduler", daemon=True)
    t.start()
    return t


def stop() -> None:
    _stop.set()


# ------------------------------------------------------------------ jobs added by hand (LinkedIn etc.)
def import_job(db: Session, user: User, listing: dict, candidates: list[Candidate]) -> tuple[Job, list[AgentTask]]:
    """An executive pastes a job they found (e.g. on LinkedIn). The agent prepares an application for each chosen
    candidate, exactly as for jobs it finds itself, without the minimum-score filter."""
    from . import company_boards
    if not company_boards.is_uk(listing.get("location")):
        raise ValueError("UK jobs only: give a UK location (a town or city, or 'Remote (UK)').")
    src = source_from_url(listing.get("url"))
    listing = {**listing, "source": src or "manual"}
    job = upsert_job(db, listing, user.id)
    key = listing_key(listing)
    tasks = []
    for c in candidates:
        if not c.consent_processing or not c.consent_applications:
            raise ValueError(f"{c.full_name} hasn't consented to applications being made for them.")
        dup = find_duplicate(db, c.id, job.company, job.job_reference, job.url, job.title)
        if dup:
            raise ValueError(f"{c.full_name} already has application #{dup.id} for this job.")
        exec_user = db.get(User, c.assigned_executive_id) if c.assigned_executive_id else user
        # Manual imports are an executive's own choice, so they never auto-send.
        tasks.append(prepare_application(db, c, job, exec_user, "approve",
                                         dict(run_id=None, candidate_id=c.id, job_id=job.id, dedupe_key=key)))
    return job, tasks
