from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .security import EncryptedString

ROLES = ("super_admin", "manager", "executive", "candidate")

APPLICATION_STATUSES = (
    "new", "jd_analysed", "resume_generated", "ready_for_review", "applied",
    "pending", "interview", "rejected", "offer", "failed",
)
# Statuses that count as a confirmed submission (require evidence).
SUBMITTED_STATUSES = ("applied", "pending", "interview", "rejected", "offer")

BULK_STATUSES = (
    "pending", "analysing", "resume_generated", "cover_letter_generated",
    "awaiting_review", "ready_to_apply", "submitted", "failed",
)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class User(TimestampMixin, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    daily_target: Mapped[int | None] = mapped_column(Integer, nullable=True)  # overrides global
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Candidate(TimestampMixin, Base):
    __tablename__ = "candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200), index=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    phone: Mapped[str | None] = mapped_column(EncryptedString(500), nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    headline: Mapped[str | None] = mapped_column(String(300), nullable=True)
    profile_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    education: Mapped[list] = mapped_column(JSON, default=list)
    experience: Mapped[list] = mapped_column(JSON, default=list)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    certifications: Mapped[list] = mapped_column(JSON, default=list)
    preferred_titles: Mapped[list] = mapped_column(JSON, default=list)
    preferred_locations: Mapped[list] = mapped_column(JSON, default=list)
    desired_salary: Mapped[str | None] = mapped_column(String(100), nullable=True)
    employment_type: Mapped[str] = mapped_column(String(20), default="full_time")  # full_time|part_time|either
    work_authorisation: Mapped[str | None] = mapped_column(EncryptedString(1000), nullable=True)
    notice_period: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active|paused|placed|archived

    assigned_executive_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)  # portal login

    # GDPR / consent
    consent_processing: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_applications: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_recorded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    candidate_can_view_documents: Mapped[bool] = mapped_column(Boolean, default=True)
    approval_required: Mapped[bool] = mapped_column(Boolean, default=False)
    deletion_requested_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    assigned_executive = relationship("User", foreign_keys=[assigned_executive_id])


class ResumeFile(TimestampMixin, Base):
    """Original resumes uploaded for a candidate."""
    __tablename__ = "resume_files"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(300))
    storage_path: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str] = mapped_column(String(100))
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class Job(TimestampMixin, Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300), index=True)
    company: Mapped[str] = mapped_column(String(300), index=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    salary: Mapped[str | None] = mapped_column(String(100), nullable=True)
    job_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    description: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(40), default="manual")  # manual|csv|reed|adzuna|demo_feed
    analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class ResumeVersion(TimestampMixin, Base):
    __tablename__ = "resume_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"), nullable=True, index=True)
    version: Mapped[int] = mapped_column(Integer)
    template: Mapped[str] = mapped_column(String(40), default="modern")
    content: Mapped[dict] = mapped_column(JSON)
    match: Mapped[dict] = mapped_column(JSON, default=dict)  # score, matched, gaps, guard warnings
    status: Mapped[str] = mapped_column(String(30), default="draft")  # draft|reviewed|candidate_approved
    engine: Mapped[str] = mapped_column(String(60), default="local")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    job = relationship("Job")


class CoverLetter(TimestampMixin, Base):
    __tablename__ = "cover_letters"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"), nullable=True, index=True)
    version: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="draft")
    engine: Mapped[str] = mapped_column(String(60), default="local")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    job = relationship("Job")


class Application(TimestampMixin, Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    executive_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"), nullable=True)
    company: Mapped[str] = mapped_column(String(300), index=True)
    job_title: Mapped[str] = mapped_column(String(300), index=True)
    job_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    application_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    resume_version_id: Mapped[int | None] = mapped_column(ForeignKey("resume_versions.id"), nullable=True)
    cover_letter_id: Mapped[int | None] = mapped_column(ForeignKey("cover_letters.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="new", index=True)
    date_prepared: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    date_submitted: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    submission_method: Mapped[str | None] = mapped_column(String(40), nullable=True)  # manual_portal|integration
    submission_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_file: Mapped[str | None] = mapped_column(String(500), nullable=True)
    answers: Mapped[list] = mapped_column(JSON, default=list)
    checklist: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    interview_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    interview_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    placement_fee: Mapped[str | None] = mapped_column(String(100), nullable=True)
    dedupe_url: Mapped[str | None] = mapped_column(String(1000), nullable=True, index=True)
    dedupe_ref: Mapped[str | None] = mapped_column(String(500), nullable=True, index=True)
    duplicate_of_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    candidate = relationship("Candidate")
    executive = relationship("User")


class BulkBatch(TimestampMixin, Base):
    __tablename__ = "bulk_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    executive_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    template: Mapped[str] = mapped_column(String(40), default="ats")
    generate_cover_letters: Mapped[bool] = mapped_column(Boolean, default=True)


class BulkItem(TimestampMixin, Base):
    __tablename__ = "bulk_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("bulk_batches.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"))
    candidate_id: Mapped[int | None] = mapped_column(ForeignKey("candidates.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    queued: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    resume_version_id: Mapped[int | None] = mapped_column(ForeignKey("resume_versions.id"), nullable=True)
    cover_letter_id: Mapped[int | None] = mapped_column(ForeignKey("cover_letters.id"), nullable=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id"), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)

    job = relationship("Job")
    candidate = relationship("Candidate")


class AgentProfile(TimestampMixin, Base):
    """Per-candidate settings for the automatic job agent (a separate table so existing databases
    pick it up through create_all)."""
    __tablename__ = "agent_profiles"
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Explicit consent to applications being sent automatically (separate from consent_applications).
    consent_auto_apply: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_recorded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    keywords: Mapped[list] = mapped_column(JSON, default=list)   # empty → candidate.preferred_titles
    locations: Mapped[list] = mapped_column(JSON, default=list)  # empty → candidate.preferred_locations
    daily_cap: Mapped[int | None] = mapped_column(Integer, nullable=True)     # overrides agency default
    min_score: Mapped[int | None] = mapped_column(Integer, nullable=True)     # overrides agency default
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    candidate = relationship("Candidate")


AGENT_TASK_STATUSES = ("awaiting_approval", "needs_human", "applied", "test_sent", "skipped", "rejected", "failed")
# Statuses that use up a candidate's daily agent allowance.
AGENT_COUNTED = ("awaiting_approval", "needs_human", "applied", "test_sent")


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    trigger: Mapped[str] = mapped_column(String(20))  # schedule|manual
    triggered_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    candidate_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # set when run for one candidate
    status: Mapped[str] = mapped_column(String(20), default="running")  # running|done|failed
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    log: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AgentTask(TimestampMixin, Base):
    """One decision the agent made about one job for one candidate."""
    __tablename__ = "agent_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("agent_runs.id"), nullable=True, index=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), index=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id"), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(1000), index=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    route: Mapped[str] = mapped_column(String(20), default="human")  # email|ats|human
    route_target: Mapped[str | None] = mapped_column(String(500), nullable=True)  # email address or ATS channel id
    status: Mapped[str] = mapped_column(String(30), index=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    candidate = relationship("Candidate")
    job = relationship("Job")


class OutboundEmail(Base):
    """Every email the agent sends (or, in test mode, writes to the outbox instead of sending)."""
    __tablename__ = "outbound_emails"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # application|summary
    to_addr: Mapped[str] = mapped_column(String(320))
    intended_to: Mapped[str | None] = mapped_column(String(320), nullable=True)  # original recipient when redirected
    subject: Mapped[str] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text)
    attachments: Mapped[list] = mapped_column(JSON, default=list)  # [{name, size}]
    message_id: Mapped[str | None] = mapped_column(String(300), nullable=True)
    mode: Mapped[str] = mapped_column(String(20))  # outbox|smtp|redirect
    status: Mapped[str] = mapped_column(String(20))  # outbox|sent|failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id"), nullable=True, index=True)
    recipient_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


class AIUsage(Base):
    __tablename__ = "ai_usage"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    operation: Mapped[str] = mapped_column(String(60))
    model: Mapped[str] = mapped_column(String(80))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    user = relationship("User")


class ApplicationReply(TimestampMixin, Base):
    """An employer reply pasted against an application, with its automatic classification."""
    __tablename__ = "application_replies"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    classification: Mapped[str] = mapped_column(String(30))
    suggested_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    applied_status: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class StoredBlob(Base):
    """DB mirror for encrypted uploaded files so ephemeral container filesystems never lose CVs or evidence."""
    __tablename__ = "stored_blobs"
    path: Mapped[str] = mapped_column(String(500), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON)


DEFAULT_SETTINGS = {
    "daily_target": 100,
    "agency_name": "AIMU Global",
    "require_human_review": True,
    "allow_candidate_signup": True,
    "automation_enabled": False,
    "automation_rate_per_minute": 2,
    "retention_days": 365,
    "default_template": "modern",
    "monthly_ai_budget_usd": 250,
    # Job agent
    "agent_enabled": False,
    "agent_mode": "approve",           # approve = executive approves each application; auto = agent sends by itself
    "agent_run_hour": 7,               # daily run, UK time (0-23)
    "agent_daily_cap_per_candidate": 5,
    "agent_daily_cap_agency": 100,
    "agent_min_score": 60,             # minimum match score (0-100) before the agent prepares an application
    "agent_sources": ["nhsjobs", "company_boards"],  # real UK feeds by default
    # Employers whose careers pages the agent reads (public job-board APIs). Examples; replace with the agency's targets.
    "agent_company_boards": [
        {"provider": "greenhouse", "slug": "monzo", "name": "Monzo"},
        {"provider": "greenhouse", "slug": "deliveroo", "name": "Deliveroo"},
        {"provider": "workable", "slug": "starling-bank", "name": "Starling Bank"},
        {"provider": "greenhouse", "slug": "gocardless", "name": "GoCardless"},
        {"provider": "greenhouse", "slug": "tide", "name": "Tide"},
        {"provider": "greenhouse", "slug": "canonical", "name": "Canonical"},
        {"provider": "ashby", "slug": "wayve", "name": "Wayve"},
        {"provider": "ashby", "slug": "synthesia", "name": "Synthesia"},
        {"provider": "ashby", "slug": "multiverse", "name": "Multiverse"},
        {"provider": "ashby", "slug": "oaknorth", "name": "OakNorth"},
        {"provider": "ashby", "slug": "incident", "name": "incident.io"},
        {"provider": "ashby", "slug": "marshmallow", "name": "Marshmallow"},
        {"provider": "smartrecruiters", "slug": "BoschGroup", "name": "Bosch"},
        {"provider": "smartrecruiters", "slug": "Wise", "name": "Wise"},
    ],
    "agent_daily_summary": True,
}
