"""DB-backed queue worker for bulk AI processing.

Items flagged `queued=True` with status `pending` are claimed and processed one at a time:
pending → analysing → resume_generated → cover_letter_generated → awaiting_review (or failed).
Runs in-process by default (RUN_WORKER=true); for scale, set RUN_WORKER=false on API nodes and
run `python -m app.worker` as separate processes (row claiming is atomic via UPDATE ... WHERE status).
"""
import logging
import threading
import time
from datetime import timedelta

from sqlalchemy import select, update

from ..config import get_settings
from ..db import SessionLocal
from ..models import BulkBatch, BulkItem, Candidate, User
from ..utils import utcnow
from .audit import audit
from .workflow import create_application, ensure_analysis, generate_cover_letter, generate_resume
from .ai import AIService

log = logging.getLogger("jobagent.worker")
settings = get_settings()
_stop = threading.Event()


STALE_AFTER = timedelta(minutes=15)
MAX_ATTEMPTS = 3


def recover_stale(db) -> int:
    """Items stuck in `analysing` (worker crashed mid-item): retry them, or fail them after MAX_ATTEMPTS."""
    cutoff = utcnow() - STALE_AFTER
    stale = db.scalars(select(BulkItem).where(BulkItem.status == "analysing", BulkItem.updated_at < cutoff)).all()
    for it in stale:
        if it.attempts >= MAX_ATTEMPTS:
            it.status, it.queued, it.error = "failed", False, f"Processing did not finish after {it.attempts} attempts"
        else:
            it.status = "pending"
    if stale:
        db.commit()
    return len(stale)


def _claim(db) -> BulkItem | None:
    recover_stale(db)
    item_id = db.scalar(select(BulkItem.id).where(BulkItem.queued.is_(True), BulkItem.status == "pending")
                        .order_by(BulkItem.id).limit(1))
    if not item_id:
        return None
    res = db.execute(update(BulkItem).where(BulkItem.id == item_id, BulkItem.status == "pending")
                     .values(status="analysing", attempts=BulkItem.attempts + 1))
    db.commit()
    if res.rowcount != 1:
        return None
    return db.get(BulkItem, item_id)


def process_item(db, item: BulkItem) -> None:
    batch = db.get(BulkBatch, item.batch_id)
    user = db.get(User, batch.executive_id)
    job = item.job
    try:
        if not item.candidate_id:
            raise ValueError("No candidate selected for this job")
        c = db.get(Candidate, item.candidate_id)
        if not c.consent_processing:
            raise ValueError("Candidate has not consented to data processing")
        ensure_analysis(db, AIService(db, user.id), job)
        db.commit()
        rv = generate_resume(db, user, c, job, batch.template)
        item.resume_version_id, item.match_score, item.status = rv.id, rv.match.get("score"), "resume_generated"
        db.commit()
        cl = None
        if batch.generate_cover_letters:
            cl, _ = generate_cover_letter(db, user, c, job)
            item.cover_letter_id, item.status = cl.id, "cover_letter_generated"
            db.commit()
        app, dup = create_application(db, user, c, job, rv, cl, status="ready_for_review")
        if dup:
            item.application_id = dup.id
            item.status, item.error = "failed", f"Duplicate: candidate already has application #{dup.id} for this job"
        else:
            item.application_id = app.id
            item.status = "awaiting_review"
        item.queued = False
        db.commit()
    except Exception as e:
        db.rollback()
        item = db.get(BulkItem, item.id)
        item.status, item.error, item.queued = "failed", str(e)[:500], False
        audit(db, batch.executive_id, "bulk.item_failed", "bulk_item", item.id, str(e)[:200])
        db.commit()
        log.warning("bulk item %s failed: %s", item.id, e)


def run_once() -> bool:
    with SessionLocal() as db:
        item = _claim(db)
        if not item:
            return False
        process_item(db, item)
        return True


def loop():
    log.info("bulk worker started")
    while not _stop.is_set():
        try:
            if not run_once():
                _stop.wait(settings.worker_poll_seconds)
        except Exception:  # keep the worker alive
            log.exception("worker error")
            _stop.wait(2)


def start_background() -> threading.Thread:
    t = threading.Thread(target=loop, name="bulk-worker", daemon=True)
    t.start()
    return t


def stop():
    _stop.set()
