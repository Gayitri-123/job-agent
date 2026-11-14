import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import STAFF, client_ip, get_candidate_for, require_roles
from ..models import Application, Candidate, CoverLetter, Job, ResumeVersion, User
from ..serializers import letter_out, resume_out
from ..services import docgen, local_engine
from ..services.audit import audit
from ..services.guard import guard_resume, guard_text_numbers
from ..services.workflow import build_checklist, candidate_profile, generate_cover_letter, generate_resume

router = APIRouter(tags=["documents"])

MIME = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", s or "").strip("_")[:60]


def _doc_access(db: Session, user: User, candidate_id: int) -> Candidate:
    c = get_candidate_for(db, user, candidate_id)
    if user.role == "candidate" and not c.candidate_can_view_documents:
        raise HTTPException(403, "Document access is not enabled for your account")
    return c


@router.get("/templates")
def templates(user: User = Depends(require_roles(*STAFF, "candidate"))):
    return [{"id": k, "name": v["name"], "description": v["desc"], "order": v["order"]} for k, v in docgen.TEMPLATES.items()]


class GenerateIn(BaseModel):
    candidate_id: int
    job_id: int
    template: str = "modern"
    with_cover_letter: bool = False


@router.post("/resumes/generate")
def generate(body: GenerateIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    c = get_candidate_for(db, user, body.candidate_id)
    if not c.consent_processing:
        raise HTTPException(400, "Candidate has not consented to data processing. Record consent before generating documents.")
    job = db.get(Job, body.job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if body.template not in docgen.TEMPLATES:
        raise HTTPException(400, "Unknown template")
    rv = generate_resume(db, user, c, job, body.template)
    out = {"resume": resume_out(rv)}
    if body.with_cover_letter:
        cl, warnings = generate_cover_letter(db, user, c, job)
        out["cover_letter"] = letter_out(cl) | {"warnings": warnings}
    db.commit()
    return out


@router.get("/resumes/{rid}")
def get_resume(rid: int, user: User = Depends(require_roles(*STAFF, "candidate")), db: Session = Depends(get_db)):
    rv = db.get(ResumeVersion, rid)
    if not rv:
        raise HTTPException(404, "Resume not found")
    c = _doc_access(db, user, rv.candidate_id)
    out = resume_out(rv)
    if user.role != "candidate":
        p = candidate_profile(db, c)
        out["original"] = {"header": {"name": p["full_name"], "email": p["email"], "phone": p["phone"],
                                      "location": p["location"], "headline": p["headline"]},
                           "summary": p["summary"], "skills": p["skills"], "experience": p["experience"],
                           "education": p["education"], "certifications": p["certifications"], "additional": []}
        if rv.job:
            out["job"] = {"id": rv.job.id, "title": rv.job.title, "company": rv.job.company, "analysis": rv.job.analysis}
    return out


class ResumePatch(BaseModel):
    content: dict | None = None
    template: str | None = None
    status: str | None = None


@router.patch("/resumes/{rid}")
def edit_resume(rid: int, body: ResumePatch, request: Request, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    rv = db.get(ResumeVersion, rid)
    if not rv:
        raise HTTPException(404, "Resume not found")
    c = get_candidate_for(db, user, rv.candidate_id)
    if body.content is not None:
        # Executive edits are kept as written, but checked against the candidate record and flagged.
        _, warnings = guard_resume(body.content, candidate_profile(db, c), body.content.get("summary", ""))
        # executive edits are saved as written, so phrase the guard's findings as items to verify
        warnings = [re.sub(r"\s*(—\s*)?(Summary )?(replaced with a verified summary|original wording restored|replaced)\.?", ".", w)
                    .replace("..", ".").replace("Removed skill", "Skill").replace("Removed ", "") + " (kept as you wrote it — verify before use)" for w in warnings]
        rv.content = body.content
        rv.match = {**(rv.match or {}), "edit_warnings": warnings}
        if rv.status == "candidate_approved":
            rv.status = "reviewed"
    if body.template:
        if body.template not in docgen.TEMPLATES:
            raise HTTPException(400, "Unknown template")
        rv.template = body.template
    if body.status in ("draft", "reviewed"):
        rv.status = body.status
    audit(db, user.id, "resume.edited", "resume_version", rv.id, f"CV v{rv.version} edited", ip=client_ip(request))
    db.commit()
    return resume_out(rv)


@router.post("/resumes/{rid}/approve")
def approve_resume(rid: int, request: Request, user: User = Depends(require_roles(*STAFF, "candidate")), db: Session = Depends(get_db)):
    rv = db.get(ResumeVersion, rid)
    if not rv:
        raise HTTPException(404, "Resume not found")
    c = _doc_access(db, user, rv.candidate_id)
    rv.status = "candidate_approved" if user.role == "candidate" else "reviewed"
    for a in db.scalars(select(Application).where(Application.resume_version_id == rv.id)):
        a.checklist = build_checklist(db, a, c)
    audit(db, user.id, "resume.approved", "resume_version", rv.id, f"CV v{rv.version} marked {rv.status}", ip=client_ip(request))
    db.commit()
    return resume_out(rv)


@router.get("/resumes/{rid}/download")
def download_resume(rid: int, request: Request, format: str = "pdf", template: str | None = None,
                    user: User = Depends(require_roles(*STAFF, "candidate")), db: Session = Depends(get_db)):
    rv = db.get(ResumeVersion, rid)
    if not rv:
        raise HTTPException(404, "Resume not found")
    c = _doc_access(db, user, rv.candidate_id)
    tpl = template or rv.template
    if format == "docx":
        data = docgen.resume_docx(rv.content, tpl)
    elif format == "pdf":
        data = docgen.resume_pdf(rv.content, tpl)
    else:
        raise HTTPException(400, "format must be pdf or docx")
    audit(db, user.id, "resume.downloaded", "resume_version", rv.id, f"{format.upper()} v{rv.version}", ip=client_ip(request))
    db.commit()
    name = f"{_safe(c.full_name)}_CV_{_safe(rv.job.company if rv.job else '')}_v{rv.version}.{format}"
    return Response(data, media_type=MIME[format], headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/resumes/{rid}/preview")
def preview_resume(rid: int, template: str | None = None, user: User = Depends(require_roles(*STAFF, "candidate")), db: Session = Depends(get_db)):
    rv = db.get(ResumeVersion, rid)
    if not rv:
        raise HTTPException(404, "Resume not found")
    _doc_access(db, user, rv.candidate_id)
    return Response(docgen.resume_pdf(rv.content, template or rv.template), media_type="application/pdf",
                    headers={"Content-Disposition": "inline"})


# ------------------------------------------------------------------ cover letters
class LetterIn(BaseModel):
    candidate_id: int
    job_id: int


@router.post("/cover-letters/generate")
def gen_letter(body: LetterIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    c = get_candidate_for(db, user, body.candidate_id)
    if not c.consent_processing:
        raise HTTPException(400, "Candidate has not consented to data processing.")
    job = db.get(Job, body.job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    cl, warnings = generate_cover_letter(db, user, c, job)
    db.commit()
    return letter_out(cl) | {"warnings": warnings}


@router.get("/cover-letters/{lid}")
def get_letter(lid: int, user: User = Depends(require_roles(*STAFF, "candidate")), db: Session = Depends(get_db)):
    cl = db.get(CoverLetter, lid)
    if not cl:
        raise HTTPException(404, "Cover letter not found")
    c = _doc_access(db, user, cl.candidate_id)
    return letter_out(cl) | {"warnings": guard_text_numbers(cl.body, candidate_profile(db, c),
                                                            " ".join(str(x or "") for x in [cl.job.title if cl.job else "", cl.job.job_reference if cl.job else ""]))}


class LetterPatch(BaseModel):
    body: str | None = None
    status: str | None = None


@router.patch("/cover-letters/{lid}")
def edit_letter(lid: int, body: LetterPatch, request: Request, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    cl = db.get(CoverLetter, lid)
    if not cl:
        raise HTTPException(404, "Cover letter not found")
    c = get_candidate_for(db, user, cl.candidate_id)
    if body.body is not None:
        cl.body = body.body
    if body.status in ("draft", "reviewed"):
        cl.status = body.status
    audit(db, user.id, "cover_letter.edited", "cover_letter", cl.id, f"Cover letter v{cl.version} edited", ip=client_ip(request))
    db.commit()
    return letter_out(cl) | {"warnings": guard_text_numbers(cl.body, candidate_profile(db, c))}


@router.get("/cover-letters/{lid}/download")
def download_letter(lid: int, request: Request, format: str = "pdf", user: User = Depends(require_roles(*STAFF, "candidate")), db: Session = Depends(get_db)):
    cl = db.get(CoverLetter, lid)
    if not cl:
        raise HTTPException(404, "Cover letter not found")
    c = _doc_access(db, user, cl.candidate_id)
    if format not in MIME:
        raise HTTPException(400, "format must be pdf or docx")
    data = docgen.letter_docx(cl.body) if format == "docx" else docgen.letter_pdf(cl.body, c.full_name)
    audit(db, user.id, "cover_letter.downloaded", "cover_letter", cl.id, format.upper(), ip=client_ip(request))
    db.commit()
    name = f"{_safe(c.full_name)}_CoverLetter_{_safe(cl.job.company if cl.job else '')}_v{cl.version}.{format}"
    return Response(data, media_type=MIME[format], headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/questions/standard")
def standard_questions(user: User = Depends(require_roles(*STAFF))):
    return local_engine.STANDARD_QUESTIONS
