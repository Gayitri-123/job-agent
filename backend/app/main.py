import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import Base, engine, ensure_schema_columns
from .routers import agent as agent_router, applications, auth, bulk, candidates, dashboard, documents, insights, jobs, portal
from .services import agent, worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
settings = get_settings()


def check_config() -> None:
    weak = settings.secret_key == "dev-only-secret-change-me" or len(settings.secret_key) < 32
    if settings.environment == "production":
        problems = [m for bad, m in ((weak, "SECRET_KEY must be a random value of 32+ characters"),
                                     (not settings.encryption_key, "ENCRYPTION_KEY must be set (Fernet key)"),
                                     (not settings.cors_origins.strip() or any("localhost" in o or "127.0.0.1" in o for o in settings.cors_origins.split(",")), "CORS_ORIGINS must list only your real front-end origins"),
                                     (settings.database_url.startswith("sqlite"), "use PostgreSQL, not SQLite")) if bad]
        if problems:
            raise RuntimeError("Insecure production configuration: " + "; ".join(problems))
    elif weak:
        logging.getLogger("jobagent").warning("Using a development SECRET_KEY – never use this configuration with real candidate data.")


def purge_demo_records(db) -> dict:
    """Remove all fictional @jobagent.demo / @example.com demo accounts, candidates, jobs, and artefacts."""
    from sqlalchemy import delete, func, or_, select, update
    from .models import (AIUsage, AgentProfile, AgentRun, AgentTask, Application, ApplicationReply, AuditLog,
                         BulkBatch, BulkItem, Candidate, CoverLetter, Job, OutboundEmail, ResumeFile,
                         ResumeVersion, User)
    from .services import storage

    demo_uids = list(db.scalars(select(User.id).where(
        or_(func.lower(User.email).like("%@jobagent.demo"), func.lower(User.email) == "oliver.bennett@example.com")
    )))
    demo_cids = list(db.scalars(select(Candidate.id).where(func.lower(Candidate.email).like("%@example.com"))))

    if demo_cids:
        for f in db.scalars(select(ResumeFile).where(ResumeFile.candidate_id.in_(demo_cids))):
            storage.delete(f.storage_path)
        for a in db.scalars(select(Application).where(Application.candidate_id.in_(demo_cids))):
            if a.evidence_file:
                storage.delete(a.evidence_file)
        demo_app_ids = list(db.scalars(select(Application.id).where(Application.candidate_id.in_(demo_cids))))
        if demo_app_ids:
            db.execute(delete(ApplicationReply).where(ApplicationReply.application_id.in_(demo_app_ids)))
            db.execute(delete(OutboundEmail).where(OutboundEmail.application_id.in_(demo_app_ids)))
        db.execute(delete(AgentTask).where(AgentTask.candidate_id.in_(demo_cids)))
        db.execute(delete(AgentProfile).where(AgentProfile.candidate_id.in_(demo_cids)))
        db.execute(delete(BulkItem).where(BulkItem.candidate_id.in_(demo_cids)))
        db.execute(delete(Application).where(Application.candidate_id.in_(demo_cids)))
        db.execute(delete(CoverLetter).where(CoverLetter.candidate_id.in_(demo_cids)))
        db.execute(delete(ResumeVersion).where(ResumeVersion.candidate_id.in_(demo_cids)))
        db.execute(delete(ResumeFile).where(ResumeFile.candidate_id.in_(demo_cids)))
        db.execute(delete(Candidate).where(Candidate.id.in_(demo_cids)))

    if demo_uids:
        demo_batch_ids = list(db.scalars(select(BulkBatch.id).where(BulkBatch.executive_id.in_(demo_uids))))
        if demo_batch_ids:
            db.execute(delete(BulkItem).where(BulkItem.batch_id.in_(demo_batch_ids)))
            db.execute(delete(BulkBatch).where(BulkBatch.id.in_(demo_batch_ids)))
        db.execute(delete(OutboundEmail).where(OutboundEmail.recipient_user_id.in_(demo_uids)))
        db.execute(delete(AIUsage).where(AIUsage.user_id.in_(demo_uids)))
        db.execute(delete(AuditLog).where(
            or_(AuditLog.user_id.in_(demo_uids), (AuditLog.entity_type == "user") & AuditLog.entity_id.in_(demo_uids))
        ))
        db.execute(update(Candidate).where(Candidate.assigned_executive_id.in_(demo_uids)).values(assigned_executive_id=None))
        db.execute(update(Candidate).where(Candidate.user_id.in_(demo_uids)).values(user_id=None))
        db.execute(update(ResumeFile).where(ResumeFile.uploaded_by.in_(demo_uids)).values(uploaded_by=None))
        db.execute(update(Job).where(Job.created_by.in_(demo_uids)).values(created_by=None))
        db.execute(update(ResumeVersion).where(ResumeVersion.created_by.in_(demo_uids)).values(created_by=None))
        db.execute(update(CoverLetter).where(CoverLetter.created_by.in_(demo_uids)).values(created_by=None))
        db.execute(update(Application).where(Application.executive_id.in_(demo_uids)).values(executive_id=None))
        db.execute(update(AgentRun).where(AgentRun.triggered_by.in_(demo_uids)).values(triggered_by=None))
        db.execute(update(AgentTask).where(AgentTask.decided_by.in_(demo_uids)).values(decided_by=None))
        db.execute(update(ApplicationReply).where(ApplicationReply.created_by.in_(demo_uids)).values(created_by=None))
        db.execute(delete(User).where(User.id.in_(demo_uids)))

    demo_job_ids = list(db.scalars(select(Job.id).where(or_(Job.source == "demo_feed", Job.url.like("%example.org%")))))
    if demo_job_ids:
        referenced: set[int] = set()
        for col in (Application.job_id, BulkItem.job_id, AgentTask.job_id, ResumeVersion.job_id, CoverLetter.job_id):
            referenced.update(db.scalars(select(col).where(col.is_not(None), col.in_(demo_job_ids))))
        unreferenced = [jid for jid in demo_job_ids if jid not in referenced]
        if unreferenced:
            db.execute(delete(Job).where(Job.id.in_(unreferenced)))

    return {"demo_users_removed": len(demo_uids), "demo_candidates_removed": len(demo_cids)}


def bootstrap_on_startup() -> None:
    prod_live = (settings.environment == "production" and not settings.allow_demo_in_production) or settings.purge_demo_data
    if not (prod_live or settings.seed_demo_on_startup or settings.bootstrap_admin_email or settings.bootstrap_agency_name):
        return
    if settings.seed_demo_on_startup and not prod_live:
        from .seed import seed
        seed()
    from sqlalchemy import func, select
    from .db import SessionLocal
    from .models import AppSetting, DEFAULT_SETTINGS, User
    from .security import hash_password
    with SessionLocal() as db:
        for k, v in DEFAULT_SETTINGS.items():
            if not db.get(AppSetting, k):
                db.add(AppSetting(key=k, value=v))
        db.flush()
        if settings.bootstrap_agency_name:
            ag = db.get(AppSetting, "agency_name")
            if ag and ag.value in (DEFAULT_SETTINGS["agency_name"], "Job Agent Recruitment", ""):
                ag.value = settings.bootstrap_agency_name
        if settings.bootstrap_admin_email and settings.bootstrap_admin_password and len(settings.bootstrap_admin_password) >= 8:
            em = settings.bootstrap_admin_email.lower().strip()
            existing = db.scalar(select(User).where(func.lower(User.email) == em))
            if not existing:
                db.add(User(
                    email=em,
                    full_name=settings.bootstrap_admin_name,
                    role="super_admin",
                    password_hash=hash_password(settings.bootstrap_admin_password),
                ))
                logging.getLogger("jobagent").info("Bootstrapped super_admin account %s", em)
            else:
                existing.role = "super_admin"
                existing.is_active = True
                if settings.bootstrap_force_password_reset:
                    existing.password_hash = hash_password(settings.bootstrap_admin_password)
        if prod_live:
            res = purge_demo_records(db)
            if res["demo_users_removed"] or res["demo_candidates_removed"]:
                logging.getLogger("jobagent").info("Purged demo records: %s", res)
            ag = db.get(AppSetting, "agency_name")
            if ag and ag.value == "Job Agent Recruitment":
                ag.value = settings.bootstrap_agency_name or "AIMU Global"
            live_feeds = [fid for fid, ok in (
                ("reed", bool(settings.reed_api_key)),
                ("adzuna", bool(settings.adzuna_app_id and settings.adzuna_app_key)),
                ("jooble", bool(settings.jooble_api_key)),
                ("careerjet", bool(settings.careerjet_affid)),
                ("nhsjobs", True),
                ("company_boards", True),
            ) if ok]
            src = db.get(AppSetting, "agent_sources")
            if src:
                cur_sources = list(src.value or [])
                had_demo = "demo_feed" in cur_sources
                cleaned = [s for s in cur_sources if s != "demo_feed"]
                if had_demo or not cleaned:
                    merged = list(dict.fromkeys(([f for f in live_feeds if f != "company_boards"] if had_demo else []) + cleaned + live_feeds))
                    src.value = live_feeds if had_demo and not cleaned else merged if had_demo else live_feeds
            DEAD_BOARDS = {
                ("greenhouse", "starlingbank"),
                ("greenhouse", "skyscanner"),
                ("greenhouse", "checkoutcom"),
                ("greenhouse", "octopusenergy"),
                ("greenhouse", "clearbank"),
            }
            boards_row = db.get(AppSetting, "agent_company_boards")
            if boards_row and isinstance(boards_row.value, list):
                if any((b.get("provider"), b.get("slug")) in DEAD_BOARDS for b in boards_row.value if isinstance(b, dict)):
                    kept = [b for b in boards_row.value if isinstance(b, dict) and (b.get("provider"), b.get("slug")) not in DEAD_BOARDS]
                    kept_keys = {(b.get("provider"), b.get("slug")) for b in kept}
                    for b in DEFAULT_SETTINGS["agent_company_boards"]:
                        if (b["provider"], b["slug"]) not in kept_keys:
                            kept.append(b)
                    boards_row.value = kept
            if not db.scalar(select(User.id).where(User.role == "super_admin", User.is_active.is_(True))):
                logging.getLogger("jobagent").warning(
                    "No active super_admin account exists! Set BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD (8+ chars) in environment variables and restart."
                )
        elif settings.reed_api_key:
            src = db.get(AppSetting, "agent_sources")
            if src and src.value == ["demo_feed"]:
                src.value = ["reed", "nhsjobs", "company_boards"]
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    check_config()
    Base.metadata.create_all(engine)  # use Alembic migrations in production
    ensure_schema_columns(engine)
    bootstrap_on_startup()
    if settings.run_worker:
        worker.start_background()
    if settings.run_agent_scheduler:
        agent.start_scheduler()
    yield
    worker.stop()
    agent.stop()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition"])

for r in (auth.router, candidates.router, jobs.router, documents.router, applications.router, bulk.router,
          dashboard.router, portal.router, agent_router.router, insights.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health")
def health():
    from .db import SessionLocal
    from .services.ai import ai_status
    with SessionLocal() as db:
        st = ai_status(db)
    return {"ok": True, "ai_engine": st["engine"], "ai_status": st["status"], "ai_last_error": st["last_error"] if settings.environment != "production" else None}
