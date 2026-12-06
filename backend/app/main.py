import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import Base, engine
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


def bootstrap_on_startup() -> None:
    if not (settings.seed_demo_on_startup or settings.bootstrap_admin_email or settings.bootstrap_agency_name):
        return
    if settings.seed_demo_on_startup:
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
            if ag and ag.value == DEFAULT_SETTINGS["agency_name"]:
                ag.value = settings.bootstrap_agency_name
        if settings.reed_api_key:
            src = db.get(AppSetting, "agent_sources")
            if src and src.value == ["demo_feed"]:
                src.value = ["reed", "findajob", "nhsjobs", "company_boards"]
        if settings.bootstrap_admin_email and settings.bootstrap_admin_password and len(settings.bootstrap_admin_password) >= 8:
            em = settings.bootstrap_admin_email.lower().strip()
            if not db.scalar(select(User).where(func.lower(User.email) == em)):
                db.add(User(
                    email=em,
                    full_name=settings.bootstrap_admin_name,
                    role="super_admin",
                    password_hash=hash_password(settings.bootstrap_admin_password),
                ))
                logging.getLogger("jobagent").info("Bootstrapped super_admin account %s", em)
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    check_config()
    Base.metadata.create_all(engine)  # use Alembic migrations in production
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
