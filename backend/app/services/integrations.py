"""Integration points.

Job feeds: only official, authorised APIs (Reed Jobseeker API, Adzuna API) plus a demo feed.
Application channels: by default every application is submitted by an executive through the
employer's official portal. Automated submission is only available for channels registered here
whose terms explicitly permit it (e.g. an employer's own ATS API with credentials issued to the
agency). Automation is rate-limited, audited, and requires a confirmation id from the channel
before an application can be marked as Applied. No CAPTCHA/OTP/anti-bot circumvention exists or
will be added.
"""
import threading
import time
import uuid
from dataclasses import dataclass

import httpx

from ..config import get_settings

settings = get_settings()


# ------------------------------------------------------------------ job feeds
DEMO_FEED = [
    {"title": "Junior Data Analyst", "company": "Harbourline Insurance Ltd", "location": "Leeds", "salary": "£28,000 - £32,000",
     "job_reference": "HL-DA-0412", "url": "https://careers.example.org/harbourline/da-0412",
     "description": "Harbourline is hiring a Junior Data Analyst.\n\nWhat you'll do:\n- Build Power BI dashboards for claims teams\n- Write SQL queries against our data warehouse\n- Clean and analyse data in Excel and Python\n\nEssential:\n- SQL\n- Excel\n- Strong communication\n\nDesirable:\n- Python\n- Power BI\n\nFull-time, hybrid (2 days in Leeds office). You must have the right to work in the UK."},
    {"title": "Care Assistant (Part-Time)", "company": "Willowmead Care Homes", "location": "Bristol", "salary": "£12.60 per hour",
     "job_reference": "WM-CA-221", "url": "https://careers.example.org/willowmead/ca-221",
     "description": "Part-time Care Assistant, 24 hours per week.\n\nResponsibilities:\n- Personal care and support with daily living\n- Medication administration (training provided)\n- Maintain accurate care planning records\n\nEssential:\n- Experience in personal care\n- Understanding of safeguarding\n- Enhanced DBS (or willingness to obtain)\n\nDesirable:\n- Care Certificate\n- Dementia care experience"},
    {"title": "Python Backend Developer", "company": "Northbridge Fintech", "location": "London", "salary": "£55,000 - £65,000",
     "job_reference": "NBF-PY-77", "url": "https://careers.example.org/northbridge/py-77",
     "description": "We're looking for a Python Backend Developer with 3+ years' experience.\n\nRequirements:\n- Python, FastAPI or Django\n- PostgreSQL\n- REST APIs\n- Docker\n- Git and CI/CD\n\nNice to have:\n- AWS\n- Kubernetes\n- Experience in financial services\n\nPlease include a cover letter."},
    {"title": "Warehouse Operative", "company": "Midlands Distribution Co", "location": "Coventry", "salary": "£11.90 per hour",
     "job_reference": "MDC-WO-19", "url": "https://careers.example.org/mdc/wo-19",
     "description": "Warehouse Operative – full-time, days.\n\nDuties:\n- Picking and packing customer orders\n- Stock control and inventory management\n- Follow health and safety procedures\n\nEssential:\n- Previous warehouse operations experience\n\nDesirable:\n- Counterbalance forklift licence\n- Reach truck"},
    {"title": "Assistant Accountant", "company": "Fenwick & Rowe LLP", "location": "Manchester", "salary": "£30,000 - £35,000",
     "job_reference": "FR-AA-03", "url": "https://careers.example.org/fenwick/aa-03",
     "description": "Assistant Accountant for a growing practice.\n\nResponsibilities:\n- Month-end close and reconciliations\n- Prepare management accounts\n- VAT returns\n\nRequirements:\n- AAT qualified or ACCA part-qualified\n- Xero or Sage\n- Advanced Excel\n\nDesirable:\n- Payroll experience"},
]


def search_feed(source: str, keywords: str, location: str = "", limit: int = 20) -> list[dict]:
    if source == "demo_feed":
        kw = keywords.lower().split()
        res = [j for j in DEMO_FEED if not kw or any(k in (j["title"] + " " + j["description"]).lower() for k in kw)]
        return [j | {"source": "demo_feed"} for j in res][:limit]
    if source == "reed":
        if not settings.reed_api_key:
            raise RuntimeError("REED_API_KEY not configured")
        r = httpx.get("https://www.reed.co.uk/api/1.0/search", params={"keywords": keywords, "locationName": location,
                      "resultsToTake": limit}, auth=(settings.reed_api_key, ""), timeout=20)
        r.raise_for_status()
        return [{"title": j.get("jobTitle"), "company": j.get("employerName"), "location": j.get("locationName"),
                 "salary": f"£{j['minimumSalary']:,.0f} - £{j['maximumSalary']:,.0f}" if j.get("minimumSalary") and j.get("maximumSalary") else None,
                 "job_reference": str(j.get("jobId")), "url": j.get("jobUrl"), "description": j.get("jobDescription") or "",
                 "source": "reed"} for j in r.json().get("results", [])]
    if source == "adzuna":
        if not (settings.adzuna_app_id and settings.adzuna_app_key):
            raise RuntimeError("ADZUNA_APP_ID / ADZUNA_APP_KEY not configured")
        r = httpx.get("https://api.adzuna.com/v1/api/jobs/gb/search/1", params={
            "app_id": settings.adzuna_app_id, "app_key": settings.adzuna_app_key, "what": keywords, "where": location,
            "results_per_page": limit, "content-type": "application/json"}, timeout=20)
        r.raise_for_status()
        return [{"title": j.get("title"), "company": (j.get("company") or {}).get("display_name"),
                 "location": (j.get("location") or {}).get("display_name"),
                 "salary": f"£{j['salary_min']:,.0f} - £{j['salary_max']:,.0f}" if j.get("salary_min") and j.get("salary_max") else None,
                 "job_reference": str(j.get("id")), "url": j.get("redirect_url"), "description": j.get("description") or "",
                 "source": "adzuna"} for j in r.json().get("results", [])]
    raise ValueError(f"Unknown feed: {source}")


def feeds_status() -> list[dict]:
    return [
        {"id": "demo_feed", "name": "Demo feed (sample UK jobs)", "configured": True},
        {"id": "reed", "name": "Reed.co.uk Jobseeker API", "configured": bool(settings.reed_api_key)},
        {"id": "adzuna", "name": "Adzuna UK API", "configured": bool(settings.adzuna_app_id and settings.adzuna_app_key)},
    ]


# ------------------------------------------------------------------ application channels
class RateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str, per_minute: int) -> bool:
        now = time.time()
        with self._lock:
            hits = [h for h in self._hits.get(key, []) if now - h < 60]
            if len(hits) >= per_minute:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            return True


limiter = RateLimiter()


@dataclass
class SubmissionResult:
    ok: bool
    confirmation_id: str | None
    message: str


class Channel:
    id = "base"
    name = "Base"
    automated = False

    def submit(self, payload: dict) -> SubmissionResult:  # pragma: no cover - interface
        raise NotImplementedError


class SandboxATSChannel(Channel):
    """A sandbox employer ATS used to demonstrate controlled automation end-to-end.
    Replace with a real adapter (e.g. an employer's Greenhouse/Workable *job board API* with
    agency-issued credentials) only where that employer's terms permit agency submissions."""
    id = "sandbox_ats"
    name = "Sandbox ATS (demo, permits API submissions)"
    automated = True

    def submit(self, payload: dict) -> SubmissionResult:
        if not payload.get("resume_pdf"):
            return SubmissionResult(False, None, "Resume document missing")
        return SubmissionResult(True, f"SBX-{uuid.uuid4().hex[:10].upper()}", "Accepted by sandbox ATS")


CHANNELS: dict[str, Channel] = {c.id: c for c in [SandboxATSChannel()]}
# Applications whose URL host matches are eligible for the automated channel.
CHANNEL_HOSTS = {"sandbox-ats.example.org": "sandbox_ats"}


def channel_for_url(url: str | None) -> Channel | None:
    from urllib.parse import urlparse
    if not url:
        return None
    host = urlparse(url).netloc.lower()
    cid = CHANNEL_HOSTS.get(host)
    return CHANNELS.get(cid) if cid else None
