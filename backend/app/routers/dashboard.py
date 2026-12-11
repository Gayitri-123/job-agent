import csv
import io
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import MANAGERS, STAFF, get_setting, require_roles
from ..models import (DEFAULT_SETTINGS, SUBMITTED_STATUSES, AIUsage, AppSetting, Application, AuditLog, BulkItem,
                      Candidate, CoverLetter, Job, ResumeVersion, User)
from ..serializers import application_out, audit_out
from ..services import integrations
from ..services.ai import AIService, ai_status
from ..services.audit import audit

router = APIRouter(tags=["dashboards & admin"])
PREP = ("new", "jd_analysed", "resume_generated", "ready_for_review")


def _day(d: date) -> tuple[datetime, datetime]:
    a = datetime(d.year, d.month, d.day)
    return a, a + timedelta(days=1)


def _target(db: Session, u: User) -> int:
    return u.daily_target or int(get_setting(db, "daily_target") or 100)


def _count(db, model, *conds) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*conds)) or 0


def executive_stats(db: Session, u: User, d: date) -> dict:
    a, b = _day(d)
    submitted = _count(db, Application, Application.executive_id == u.id, Application.date_submitted >= a,
                       Application.date_submitted < b, Application.status.in_(SUBMITTED_STATUSES))
    return {
        "jobs_processed": _count(db, Application, Application.executive_id == u.id, Application.date_prepared >= a, Application.date_prepared < b),
        "resumes_generated": _count(db, ResumeVersion, ResumeVersion.created_by == u.id, ResumeVersion.created_at >= a, ResumeVersion.created_at < b),
        "cover_letters_generated": _count(db, CoverLetter, CoverLetter.created_by == u.id, CoverLetter.created_at >= a, CoverLetter.created_at < b),
        "submitted": submitted,
        "failed": _count(db, Application, Application.executive_id == u.id, Application.status == "failed",
                         Application.updated_at >= a, Application.updated_at < b),
    }


@router.get("/dashboard/executive")
def exec_dashboard(executive_id: int | None = None, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    if executive_id and user.role in MANAGERS:
        u = db.get(User, executive_id)
        if not u:
            raise HTTPException(404, "Executive not found")
    else:
        u = user
    today = date.today()
    stats = executive_stats(db, u, today)
    target = _target(db, u)
    week = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        s = executive_stats(db, u, d)
        week.append({"date": d.isoformat(), "label": d.strftime("%a"), "submitted": s["submitted"],
                     "prepared": s["jobs_processed"], "resumes": s["resumes_generated"], "target": target})
    pending_review = _count(db, Application, Application.executive_id == u.id, Application.status.in_(PREP))
    failed_total = _count(db, Application, Application.executive_id == u.id, Application.status == "failed")
    assigned = _count(db, Candidate, Candidate.assigned_executive_id == u.id, Candidate.status == "active")
    queue = _count(db, BulkItem, BulkItem.queued.is_(True), BulkItem.status.in_(("pending", "analysing")))
    recent = db.scalars(select(AuditLog).where(AuditLog.user_id == u.id, AuditLog.action.notin_(("auth.login",)))
                        .order_by(AuditLog.id.desc()).limit(15))
    upcoming = db.scalars(select(Application).where(Application.executive_id == u.id, Application.status.in_(PREP))
                          .order_by(Application.id.desc()).limit(8))
    status_breakdown = dict(db.execute(select(Application.status, func.count()).where(Application.executive_id == u.id)
                                       .group_by(Application.status)).all())
    return {
        "executive": {"id": u.id, "full_name": u.full_name},
        "today": stats | {"pending_review": pending_review, "failed_total": failed_total, "assigned_candidates": assigned,
                          "target": target, "remaining": max(0, target - stats["submitted"]),
                          "progress_pct": round(100 * stats["submitted"] / target, 1) if target else 0},
        "week": week, "week_total_submitted": sum(w["submitted"] for w in week), "queue_depth": queue,
        "status_breakdown": status_breakdown,
        "recent_activity": [audit_out(a) for a in recent],
        "work_queue": [application_out(a) for a in upcoming],
    }


def _period_start(period: str) -> datetime:
    today = date.today()
    if period == "today":
        d = today
    elif period == "week":
        d = today - timedelta(days=today.weekday())
    elif period == "month":
        d = today.replace(day=1)
    else:
        d = today - timedelta(days=30)
    return datetime(d.year, d.month, d.day)


def executive_table(db: Session, start: datetime) -> list[dict]:
    rows = []
    for u in db.scalars(select(User).where(User.role == "executive").order_by(User.full_name)):
        prepared = _count(db, Application, Application.executive_id == u.id, Application.date_prepared >= start)
        submitted = _count(db, Application, Application.executive_id == u.id, Application.date_submitted >= start,
                           Application.status.in_(SUBMITTED_STATUSES))
        interviews = _count(db, Application, Application.executive_id == u.id, Application.date_submitted >= start,
                            Application.status.in_(("interview", "offer")))
        rows.append({
            "executive_id": u.id, "name": u.full_name, "active": u.is_active,
            "last_login_at": u.last_login_at.isoformat() + "Z" if u.last_login_at else None,
            "candidates": _count(db, Candidate, Candidate.assigned_executive_id == u.id),
            "prepared": prepared, "submitted": submitted,
            "resumes": _count(db, ResumeVersion, ResumeVersion.created_by == u.id, ResumeVersion.created_at >= start),
            "cover_letters": _count(db, CoverLetter, CoverLetter.created_by == u.id, CoverLetter.created_at >= start),
            "failed": _count(db, Application, Application.executive_id == u.id, Application.status == "failed", Application.updated_at >= start),
            "interviews": interviews, "today_submitted": executive_stats(db, u, date.today())["submitted"], "target": _target(db, u),
        })
    return rows


@router.get("/dashboard/admin")
def admin_dashboard(period: str = "month", user: User = Depends(require_roles(*MANAGERS)), db: Session = Depends(get_db)):
    start = _period_start(period)
    today = date.today()
    totals = {
        "candidates": _count(db, Candidate),
        "active_candidates": _count(db, Candidate, Candidate.status == "active"),
        "executives": _count(db, User, User.role == "executive"),
        "active_executives_today": db.scalar(select(func.count(func.distinct(AuditLog.user_id))).join(User, User.id == AuditLog.user_id)
                                             .where(User.role == "executive", AuditLog.created_at >= _day(today)[0])) or 0,
        "jobs": _count(db, Job),
        "resumes": _count(db, ResumeVersion),
        "cover_letters": _count(db, CoverLetter),
        "confirmed_applications": _count(db, Application, Application.status.in_(SUBMITTED_STATUSES)),
        "interviews": _count(db, Application, Application.status.in_(("interview", "offer"))),
        "offers": _count(db, Application, Application.status == "offer"),
        "failed": _count(db, Application, Application.status == "failed"),
        "pending_review": _count(db, Application, Application.status.in_(PREP)),
        "deletion_requests": _count(db, Candidate, Candidate.deletion_requested_at.is_not(None)),
        # candidates whose record has not been touched within the retention window (review for erasure)
        "retention_due": _count(db, Candidate, Candidate.updated_at < datetime.now() - timedelta(days=int(get_setting(db, "retention_days") or 365))),
        "unassigned_candidates": _count(db, Candidate, Candidate.assigned_executive_id.is_(None)),
    }
    days = 30
    series = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        a, b = _day(d)
        series.append({
            "date": d.isoformat(), "label": d.strftime("%d %b"),
            "submitted": _count(db, Application, Application.date_submitted >= a, Application.date_submitted < b, Application.status.in_(SUBMITTED_STATUSES)),
            "prepared": _count(db, Application, Application.date_prepared >= a, Application.date_prepared < b),
            "ai_cost": round(db.scalar(select(func.coalesce(func.sum(AIUsage.cost_usd), 0)).where(AIUsage.created_at >= a, AIUsage.created_at < b)) or 0, 4),
            "ai_calls": _count(db, AIUsage, AIUsage.created_at >= a, AIUsage.created_at < b),
        })
    ai_by_op = [{"operation": op, "calls": n, "cost": round(c or 0, 4), "tokens": int(t or 0)} for op, n, c, t in db.execute(
        select(AIUsage.operation, func.count(), func.sum(AIUsage.cost_usd), func.sum(AIUsage.prompt_tokens + AIUsage.completion_tokens))
        .where(AIUsage.created_at >= start).group_by(AIUsage.operation)).all()]
    month_start = datetime(today.year, today.month, 1)
    ai_month = db.scalar(select(func.coalesce(func.sum(AIUsage.cost_usd), 0)).where(AIUsage.created_at >= month_start)) or 0
    failed = db.scalars(select(Application).where(Application.status == "failed").order_by(Application.updated_at.desc()).limit(10))
    failed_bulk = db.scalars(select(BulkItem).where(BulkItem.status == "failed").order_by(BulkItem.updated_at.desc()).limit(10))
    status_breakdown = dict(db.execute(select(Application.status, func.count()).group_by(Application.status)).all())
    return {
        "period": period, "totals": totals, "series": series, "executives": executive_table(db, start),
        "ai": {"by_operation": ai_by_op, "month_cost": round(ai_month, 4), "budget": get_setting(db, "monthly_ai_budget_usd"),
               "engine": AIService(None).engine, "status": ai_status(db)},
        "failed_applications": [application_out(a) | {"failure_reason": a.failure_reason} for a in failed],
        "failed_bulk_items": [{"id": i.id, "job_title": i.job.title, "company": i.job.company, "error": i.error,
                               "candidate_name": i.candidate.full_name if i.candidate else None} for i in failed_bulk],
        "status_breakdown": status_breakdown,
        "assignment": [{"executive_id": r["executive_id"], "name": r["name"], "candidates": r["candidates"]} for r in executive_table(db, start)]
        + [{"executive_id": None, "name": "Unassigned", "candidates": totals["unassigned_candidates"]}],
    }


@router.get("/reports/executives.csv")
def export_exec(period: str = "month", user: User = Depends(require_roles(*MANAGERS)), db: Session = Depends(get_db)):
    rows = executive_table(db, _period_start(period))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()) if rows else ["executive_id"])
    w.writeheader()
    w.writerows(rows)
    audit(db, user.id, "report.exported", None, None, f"Executive performance ({period})")
    db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="executive_performance_{period}.csv"'})


@router.get("/audit")
def audit_log(entity_type: str | None = None, user_id: int | None = None, action: str | None = None, limit: int = 100,
              offset: int = 0, user: User = Depends(require_roles(*MANAGERS)), db: Session = Depends(get_db)):
    q = select(AuditLog)
    if entity_type:
        q = q.where(AuditLog.entity_type == entity_type)
    if user_id:
        q = q.where(AuditLog.user_id == user_id)
    if action:
        q = q.where(AuditLog.action.like(f"{action}%"))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    return {"total": total, "items": [audit_out(a) for a in db.scalars(q.order_by(AuditLog.id.desc()).limit(min(limit, 500)).offset(offset))]}


# ------------------------------------------------------------------ settings
@router.get("/settings")
def get_settings_(user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    out = dict(DEFAULT_SETTINGS)
    for s in db.scalars(select(AppSetting)):
        out[s.key] = s.value
    cfg = get_settings()
    if not integrations._demo_allowed():
        out["agent_sources"] = [s for s in (out.get("agent_sources") or []) if s != "demo_feed"]
    out["_runtime"] = {"ai_engine": AIService(None).engine, "openai_configured": bool(cfg.openai_api_key),
                       "database": cfg.database_url.split(":")[0], "worker_in_process": cfg.run_worker}
    return out


class SettingsIn(BaseModel):
    values: dict


def _validate_setting(k: str, v) -> str | None:
    if k == "agent_mode" and v not in ("approve", "auto"):
        return "agent_mode must be 'approve' or 'auto'"
    valid_sources = {f["id"] for f in integrations.feeds_status()}
    if k == "agent_sources" and (not isinstance(v, list) or set(v) - valid_sources):
        return f"agent_sources must be a list of {', '.join(sorted(valid_sources))}"
    if k == "agent_company_boards":
        from ..services.company_boards import PROVIDERS
        if not isinstance(v, list) or len(v) > 200:
            return "agent_company_boards must be a list (max 200)"
        for b in v:
            if not isinstance(b, dict) or b.get("provider") not in PROVIDERS or not str(b.get("slug") or "").strip():
                return f"Each careers page needs a system ({', '.join(PROVIDERS)}) and a company name"
    if k == "agent_run_hour" and not (isinstance(v, int) and 0 <= v <= 23):
        return "agent_run_hour must be 0-23"
    if k in ("agent_daily_cap_per_candidate", "agent_daily_cap_agency", "agent_min_score") and not (isinstance(v, int) and v >= 0):
        return f"{k} must be a whole number of 0 or more"
    if k == "allow_candidate_signup" and not isinstance(v, bool):
        return "allow_candidate_signup must be true or false"
    return None


@router.put("/settings")
def put_settings(body: SettingsIn, user: User = Depends(require_roles("super_admin")), db: Session = Depends(get_db)):
    for k, v in body.values.items():
        if k not in DEFAULT_SETTINGS:
            raise HTTPException(400, f"Unknown setting {k}")
        err = _validate_setting(k, v)
        if err:
            raise HTTPException(400, err)
        row = db.get(AppSetting, k)
        if row:
            row.value = v
        else:
            db.add(AppSetting(key=k, value=v))
    audit(db, user.id, "settings.updated", None, None, ", ".join(f"{k}={v}" for k, v in body.values.items()))
    db.commit()
    return get_settings_(user, db)


@router.get("/integrations")
def list_integrations(user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    return {
        "job_feeds": integrations.feeds_status(),
        "application_channels": [{"id": c.id, "name": c.name, "automated": c.automated,
                                  "hosts": [h for h, cid in integrations.CHANNEL_HOSTS.items() if cid == c.id]}
                                 for c in integrations.available_channels()],
        "automation_enabled": bool(get_setting(db, "automation_enabled")),
        "rate_per_minute": get_setting(db, "automation_rate_per_minute"),
        "policy": "Automated submission is only available for registered channels whose terms permit it. "
                  "No CAPTCHA, OTP or anti-bot circumvention. Applications are only marked Applied with a confirmation.",
    }


@router.get("/notifications")
def notifications(user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    from ..services import careerops
    exec_id = None if user.role in MANAGERS else user.id
    cand_q = select(Candidate)
    if exec_id:
        cand_q = cand_q.where(Candidate.assigned_executive_id == exec_id)
    deletions = list(db.scalars(cand_q.where(Candidate.deletion_requested_at.is_not(None))))
    week_ago = datetime.now() - timedelta(days=7)
    signups = list(db.scalars(cand_q.where(Candidate.created_at >= week_ago, Candidate.user_id.is_not(None)).order_by(Candidate.id.desc()).limit(5)))
    followups = careerops.follow_ups(db, exec_id)
    overdue = [f for f in followups if f.get("overdue")]
    items = []
    for c in deletions:
        items.append({"id": f"del-{c.id}", "tone": "red", "title": f"GDPR erasure requested: {c.full_name}", "href": f"/candidates/{c.id}"})
    for f in overdue[:5]:
        items.append({"id": f"fu-{f['application_id']}", "tone": "amber", "title": f"Overdue follow-up: {f['candidate']} ({f['company']})", "href": f"/applications/{f['application_id']}"})
    for c in signups:
        items.append({"id": f"reg-{c.id}", "tone": "teal", "title": f"Portal candidate: {c.full_name}", "href": f"/candidates/{c.id}"})
    return {
        "count": len(deletions) + len(overdue),
        "deletions": len(deletions),
        "overdue_followups": len(overdue),
        "recent_signups": len(signups),
        "items": items[:10],
    }
