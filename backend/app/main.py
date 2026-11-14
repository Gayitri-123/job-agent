import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import Base, engine
from .routers import applications, auth, bulk, candidates, dashboard, documents, jobs, portal
from .services import worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
settings = get_settings()


def check_config() -> None:
    weak = settings.secret_key == "dev-only-secret-change-me" or len(settings.secret_key) < 32
    if settings.environment == "production":
        problems = [m for bad, m in ((weak, "SECRET_KEY must be a random value of 32+ characters"),
                                     (not settings.encryption_key, "ENCRYPTION_KEY must be set (Fernet key)"),
                                     (settings.database_url.startswith("sqlite"), "use PostgreSQL, not SQLite")) if bad]
        if problems:
            raise RuntimeError("Insecure production configuration: " + "; ".join(problems))
    elif weak:
        logging.getLogger("jobagent").warning("Using a development SECRET_KEY – never use this configuration with real candidate data.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    check_config()
    Base.metadata.create_all(engine)  # use Alembic migrations in production
    if settings.run_worker:
        worker.start_background()
    yield
    worker.stop()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition"])

for r in (auth.router, candidates.router, jobs.router, documents.router, applications.router, bulk.router,
          dashboard.router, portal.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health")
def health():
    from .db import SessionLocal
    from .services.ai import ai_status
    with SessionLocal() as db:
        st = ai_status(db)
    return {"ok": True, "ai_engine": st["engine"], "ai_status": st["status"], "ai_last_error": st["last_error"]}
