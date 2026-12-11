from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import STAFF, client_ip, get_candidate_for, get_setting, require_roles
from ..models import Candidate, Job, User
from ..serializers import job_out
from ..services import integrations, local_engine
from ..services.ai import AIService
from ..services.audit import audit
from ..services.parser import MAX_BYTES, extract_text, kind_for
from ..services.workflow import candidate_profile, ensure_analysis

router = APIRouter(prefix="/jobs", tags=["jobs"])


class JobIn(BaseModel):
    title: str
    company: str
    description: str
    location: str | None = None
    salary: str | None = None
    job_reference: str | None = None
    url: str | None = None
    source: str = "manual"
    analyse: bool = True


def create_job(db: Session, user: User, body: JobIn) -> Job:
    if not body.description.strip():
        raise HTTPException(400, "Job description is required")
    j = Job(**body.model_dump(exclude={"analyse"}), created_by=user.id)
    db.add(j)
    db.flush()
    if body.analyse:
        ensure_analysis(db, AIService(db, user.id), j)
    audit(db, user.id, "job.created", "job", j.id, f"{j.title} @ {j.company}")
    return j


@router.get("")
def list_jobs(q: str | None = None, limit: int = 100, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    query = select(Job)
    if q:
        like = f"%{q.lower()}%"
        query = query.where(or_(func.lower(Job.title).like(like), func.lower(Job.company).like(like)))
    return [job_out(j, full=False) for j in db.scalars(query.order_by(Job.id.desc()).limit(limit))]


@router.post("")
def add_job(body: JobIn, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    j = create_job(db, user, body)
    db.commit()
    return job_out(j)


@router.post("/upload")
async def upload_jd(file: UploadFile = File(...), title: str = Form(""), company: str = Form(""),
                    url: str = Form(""), job_reference: str = Form(""),
                    user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    kind = kind_for(file.filename, file.content_type)
    if not kind:
        raise HTTPException(400, "Only PDF, DOCX or TXT job descriptions are supported")
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(400, "File exceeds 10 MB")
    text = extract_text(data, kind)
    first = next((l.strip() for l in text.splitlines() if l.strip()), "Untitled role")
    j = create_job(db, user, JobIn(title=title or first[:200], company=company or "Unknown employer", description=text,
                                   url=url or None, job_reference=job_reference or None, source="upload"))
    db.commit()
    return job_out(j)


@router.get("/feeds")
def feeds(user: User = Depends(require_roles(*STAFF))):
    return integrations.feeds_status()


class FeedSearch(BaseModel):
    source: str = "demo_feed"
    keywords: str = ""
    location: str = ""
    part_time: bool = False


@router.post("/feeds/search")
def feed_search(body: FeedSearch, request: Request, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    try:
        boards = get_setting(db, "agent_company_boards") or [] if body.source == "company_boards" else None
        return integrations.search_feed(body.source, body.keywords, body.location, part_time=body.part_time,
                                        boards=boards, user_ip=client_ip(request))
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Feed error: {e}")


class UrlImportIn(BaseModel):
    url: str


@router.post("/import-url")
def import_job_url(body: UrlImportIn, user: User = Depends(require_roles(*STAFF))):
    """Fetch a public job posting URL and extract title, company, location, salary, and description."""
    import json
    import re
    from ..services import careerops
    from ..services.company_boards import html_to_text

    url = (body.url or "").strip()
    try:
        careerops._assert_public_url(url)
        status, html = careerops._fetch(url)
    except ValueError as e:
        raise HTTPException(400, f"Invalid or disallowed URL: {e}")
    except Exception as e:
        raise HTTPException(502, f"Could not fetch URL: {type(e).__name__}")

    if status >= 400 or not html.strip():
        raise HTTPException(422, f"Employer page returned HTTP {status}. Paste the job description manually.")
    low = html[:8000].lower()
    if any(w in low for w in ("cf-browser-verification", "captcha", "verify you are human", "access denied")):
        raise HTTPException(422, "This site blocks automated fetching (anti-bot/login wall). Please paste the job description manually.")

    title = company = location = salary = description = ""
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            payload = json.loads(m.group(1))
        except Exception:
            continue
        items = payload if isinstance(payload, list) else (payload.get("@graph") if isinstance(payload, dict) and "@graph" in payload else [payload])
        for obj in items:
            if not isinstance(obj, dict) or obj.get("@type") != "JobPosting":
                continue
            title = str(obj.get("title") or title).strip()
            org = obj.get("hiringOrganization")
            if isinstance(org, dict):
                company = str(org.get("name") or company).strip()
            loc = obj.get("jobLocation")
            if isinstance(loc, list) and loc:
                loc = loc[0]
            if isinstance(loc, dict):
                addr = loc.get("address") if isinstance(loc.get("address"), dict) else {}
                location = ", ".join(str(addr.get(k)).strip() for k in ("addressLocality", "addressRegion") if addr.get(k)) or location
            sal = obj.get("baseSalary")
            if isinstance(sal, dict):
                val = sal.get("value") if isinstance(sal.get("value"), dict) else {}
                cur = sal.get("currency") or "£"
                mn, mx = val.get("minValue"), val.get("maxValue")
                if mn and mx:
                    salary = f"{cur}{mn} - {cur}{mx}"
                elif mn or val.get("value"):
                    salary = f"{cur}{mn or val.get('value')}"
            if obj.get("description"):
                description = html_to_text(str(obj["description"]))
            break
        if description:
            break

    if not title:
        mh = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S | re.I) or re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
        if mh:
            title = html_to_text(mh.group(1))[:200]
    if not description:
        description = html_to_text(html)[:12000]
    return {"url": url, "title": title, "company": company, "location": location, "salary": salary, "description": description}


@router.get("/{jid}")
def get_job(jid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    j = db.get(Job, jid)
    if not j:
        raise HTTPException(404, "Job not found")
    return job_out(j)


@router.post("/{jid}/analyse")
def analyse(jid: int, request: Request, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    j = db.get(Job, jid)
    if not j:
        raise HTTPException(404, "Job not found")
    ensure_analysis(db, AIService(db, user.id), j, force=True)
    audit(db, user.id, "job.analysed", "job", j.id, j.title, ip=client_ip(request))
    db.commit()
    return job_out(j)


@router.get("/{jid}/match/{cid}")
def match(jid: int, cid: int, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    j = db.get(Job, jid)
    if not j:
        raise HTTPException(404, "Job not found")
    c = get_candidate_for(db, user, cid)
    analysis = ensure_analysis(db, AIService(db, user.id), j)
    db.commit()
    return local_engine.match_candidate(candidate_profile(db, c), analysis)


@router.get("/{jid}/suggest-candidates")
def suggest(jid: int, limit: int = 5, user: User = Depends(require_roles(*STAFF)), db: Session = Depends(get_db)):
    j = db.get(Job, jid)
    if not j:
        raise HTTPException(404, "Job not found")
    analysis = ensure_analysis(db, AIService(db, user.id), j)
    db.commit()
    q = select(Candidate).where(Candidate.status == "active")
    if user.role == "executive":
        q = q.where(Candidate.assigned_executive_id == user.id)
    res = []
    for c in db.scalars(q):
        m = local_engine.match_candidate(candidate_profile(db, c), analysis)
        res.append({"candidate_id": c.id, "full_name": c.full_name, "headline": c.headline, "score": m["score"],
                    "matched_skills": m["matched_skills"][:6], "gaps": len(m["flags"])})
    return sorted(res, key=lambda r: -r["score"])[:limit]
