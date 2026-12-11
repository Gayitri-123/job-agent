"""Plain-dict serialisers (kept explicit so sensitive fields are never leaked by accident)."""
from .models import Application, AuditLog, BulkItem, Candidate, CoverLetter, Job, ResumeFile, ResumeVersion, User


def iso(dt):
    return dt.isoformat() + "Z" if dt else None


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "is_active": u.is_active,
            "daily_target": u.daily_target, "last_login_at": iso(u.last_login_at), "created_at": iso(u.created_at)}


def candidate_out(c: Candidate, full: bool = False, viewer_role: str = "executive") -> dict:
    d = {"id": c.id, "full_name": c.full_name, "email": c.email, "location": c.location, "headline": c.headline,
         "skills": c.skills or [], "preferred_titles": c.preferred_titles or [], "preferred_locations": c.preferred_locations or [],
         "employment_type": c.employment_type, "status": c.status, "assigned_executive_id": c.assigned_executive_id,
         "assigned_executive_name": c.assigned_executive.full_name if c.assigned_executive else None,
         "consent_processing": c.consent_processing, "consent_applications": c.consent_applications,
         "deletion_requested_at": iso(c.deletion_requested_at), "created_at": iso(c.created_at), "updated_at": iso(c.updated_at)}
    if full:
        d |= {"phone": c.phone, "profile_summary": c.profile_summary, "education": c.education or [],
              "experience": c.experience or [], "certifications": c.certifications or [], "desired_salary": c.desired_salary,
              "work_authorisation": c.work_authorisation, "notice_period": c.notice_period,
              "consent_recorded_at": iso(c.consent_recorded_at), "candidate_can_view_documents": c.candidate_can_view_documents,
              "approval_required": c.approval_required, "user_id": c.user_id}
    return d


def resume_file_out(f: ResumeFile) -> dict:
    return {"id": f.id, "filename": f.filename, "mime_type": f.mime_type, "is_primary": f.is_primary,
            "text_preview": (f.extracted_text or "")[:400], "created_at": iso(f.created_at)}


def job_out(j: Job, full: bool = True) -> dict:
    d = {"id": j.id, "title": j.title, "company": j.company, "location": j.location, "salary": j.salary,
         "job_reference": j.job_reference, "url": j.url, "source": j.source, "created_at": iso(j.created_at),
         "analysed": bool(j.analysis)}
    if full:
        d |= {"description": j.description, "analysis": j.analysis}
    return d


def resume_out(r: ResumeVersion, full: bool = True) -> dict:
    d = {"id": r.id, "candidate_id": r.candidate_id, "job_id": r.job_id, "version": r.version, "template": r.template,
         "status": r.status, "engine": r.engine, "score": (r.match or {}).get("score"), "created_at": iso(r.created_at),
         "updated_at": iso(r.updated_at), "job_title": r.job.title if r.job else None, "company": r.job.company if r.job else None}
    if full:
        d |= {"content": r.content, "match": r.match}
    return d


def letter_out(c: CoverLetter, full: bool = True) -> dict:
    d = {"id": c.id, "candidate_id": c.candidate_id, "job_id": c.job_id, "version": c.version, "status": c.status,
         "engine": c.engine, "created_at": iso(c.created_at), "job_title": c.job.title if c.job else None,
         "company": c.job.company if c.job else None}
    if full:
        d["body"] = c.body
    return d


def application_out(a: Application, full: bool = False) -> dict:
    d = {"id": a.id, "candidate_id": a.candidate_id, "candidate_name": a.candidate.full_name if a.candidate else None,
         "executive_id": a.executive_id, "executive_name": a.executive.full_name if a.executive else None,
         "job_id": a.job_id, "company": a.company, "job_title": a.job_title, "job_reference": a.job_reference,
         "application_url": a.application_url, "resume_version_id": a.resume_version_id, "cover_letter_id": a.cover_letter_id,
         "status": a.status, "date_prepared": iso(a.date_prepared), "date_submitted": iso(a.date_submitted),
         "submission_method": a.submission_method, "duplicate_of_id": a.duplicate_of_id, "created_at": iso(a.created_at),
         "updated_at": iso(a.updated_at), "has_evidence": bool(a.submission_evidence or a.evidence_file)}
    if full:
        d |= {"submission_evidence": a.submission_evidence, "evidence_file": bool(a.evidence_file), "answers": a.answers or [],
              "checklist": a.checklist or {}, "notes": a.notes, "failure_reason": a.failure_reason,
              "interview_at": iso(a.interview_at), "interview_notes": a.interview_notes, "placement_fee": a.placement_fee}
    return d


def bulk_item_out(i: BulkItem) -> dict:
    return {"id": i.id, "batch_id": i.batch_id, "job_id": i.job_id, "job_title": i.job.title, "company": i.job.company,
            "job_url": i.job.url, "candidate_id": i.candidate_id, "candidate_name": i.candidate.full_name if i.candidate else None,
            "status": i.status, "queued": i.queued, "match_score": i.match_score, "resume_version_id": i.resume_version_id,
            "cover_letter_id": i.cover_letter_id, "application_id": i.application_id, "error": i.error,
            "updated_at": iso(i.updated_at)}


def audit_out(a: AuditLog) -> dict:
    return {"id": a.id, "user_id": a.user_id, "user_name": a.user.full_name if a.user else "System", "action": a.action,
            "entity_type": a.entity_type, "entity_id": a.entity_id, "summary": a.summary, "details": a.details,
            "created_at": iso(a.created_at)}
