"""UK GDPR helpers: subject access request (Art. 15) / data portability (Art. 20) export."""
import json

from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Application, AuditLog, Candidate, CoverLetter, ResumeFile, ResumeVersion
from ..serializers import application_out, audit_out, candidate_out, letter_out, resume_file_out, resume_out
from ..utils import utcnow


def export_candidate(db: Session, c: Candidate) -> dict:
    by = lambda m: db.scalars(select(m).where(m.candidate_id == c.id).order_by(m.id))  # noqa: E731
    return {
        "export_generated_at": utcnow().isoformat() + "Z",
        "controller_note": "Personal data held by the agency about you, provided under UK GDPR Articles 15 and 20. "
                           "Original uploaded files are available on request in their original format.",
        "profile": candidate_out(c, full=True),
        "uploaded_resumes": [resume_file_out(f) for f in by(ResumeFile)],
        "generated_resumes": [resume_out(r) for r in by(ResumeVersion)],
        "cover_letters": [letter_out(x) for x in by(CoverLetter)],
        "applications": [application_out(a, full=True) for a in by(Application)],
        "processing_log": [audit_out(a) for a in db.scalars(
            select(AuditLog).where(AuditLog.entity_type == "candidate", AuditLog.entity_id == c.id).order_by(AuditLog.id))],
    }


def export_response(db: Session, c: Candidate) -> Response:
    body = json.dumps(export_candidate(db, c), indent=2, default=str)
    return Response(body, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="candidate-{c.id}-data-export.json"'})
