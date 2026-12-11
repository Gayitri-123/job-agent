from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_settings

def normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


_url = normalize_database_url(get_settings().database_url)
_kwargs = {"check_same_thread": False} if _url.startswith("sqlite") else {}
engine = create_engine(_url, connect_args=_kwargs, pool_pre_ping=True)
if _url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _fk_pragma(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_schema_columns(target_engine=engine) -> None:
    """Safely add new columns to existing SQLite/PostgreSQL tables when upgrading without Alembic."""
    insp = inspect(target_engine)
    if not insp.has_table("applications"):
        return
    cols = {c["name"] for c in insp.get_columns("applications")}
    dt_type = "TIMESTAMP" if target_engine.dialect.name == "postgresql" else "DATETIME"
    stmts = []
    if "interview_at" not in cols:
        stmts.append(f"ALTER TABLE applications ADD COLUMN interview_at {dt_type}")
    if "interview_notes" not in cols:
        stmts.append("ALTER TABLE applications ADD COLUMN interview_notes TEXT")
    if "placement_fee" not in cols:
        stmts.append("ALTER TABLE applications ADD COLUMN placement_fee VARCHAR(100)")
    if stmts:
        with target_engine.begin() as conn:
            for s in stmts:
                conn.execute(text(s))
