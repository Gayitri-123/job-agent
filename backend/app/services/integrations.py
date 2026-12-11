"""Integration points.

Job feeds: only official, authorised APIs (Reed Jobseeker API, Adzuna API) plus a demo feed.
Application channels: by default every application is submitted by an executive through the
employer's official portal. Automated submission is only available for channels registered here
whose terms explicitly permit it (e.g. an employer's own ATS API with credentials issued to the
agency). Automation is rate-limited, audited, and requires a confirmation id from the channel
before an application can be marked as Applied. No CAPTCHA/OTP/anti-bot circumvention exists or
will be added.
"""
import re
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
    # Adverts that accept applications by email (example.org addresses never receive mail).
    {"title": "Data Analyst", "company": "Brightwater Analytics Ltd", "location": "Leeds", "salary": "£30,000 - £36,000",
     "job_reference": "BWA-DA-15", "url": "https://careers.example.org/brightwater/da-15",
     "description": "Brightwater Analytics is growing its Leeds data team.\n\nYou will:\n- Write SQL to prepare reporting datasets\n- Build and maintain Power BI dashboards\n- Analyse trends in Excel and present findings\n\nEssential:\n- SQL\n- Excel\n- Power BI\n\nDesirable:\n- Python\n\nTo apply, email your CV and a short cover letter to recruitment@brightwater-analytics.example.org quoting BWA-DA-15."},
    {"title": "Senior Care Assistant", "company": "Oakfield Care Group", "location": "Bristol", "salary": "£13.10 per hour",
     "job_reference": "OCG-SCA-7", "url": "https://careers.example.org/oakfield/sca-7",
     "description": "Senior Care Assistant, part-time.\n\nResponsibilities:\n- Lead personal care on shift\n- Medication administration\n- Keep care planning records up to date\n\nEssential:\n- Experience in personal care\n- Understanding of safeguarding\n\nDesirable:\n- Care Certificate\n\nApplications by email only: send your CV to jobs@oakfield-care.example.org"},
    {"title": "Warehouse Team Leader", "company": "Arden Logistics", "location": "Coventry", "salary": "£27,500",
     "job_reference": "AL-WTL-3", "url": "https://careers.example.org/arden/wtl-3",
     "description": "Warehouse Team Leader, days.\n\nDuties:\n- Lead a team of warehouse operatives\n- Picking and packing targets\n- Stock control and health and safety\n\nEssential:\n- Warehouse operations experience\n\nDesirable:\n- Counterbalance forklift licence\n\nPlease send your CV to hr@arden-logistics.example.org"},
    # Adverts on the sandbox ATS (accepts automated submissions).
    {"title": "Reporting Analyst", "company": "Kestrel Housing Association", "location": "Leeds", "salary": "£31,000",
     "job_reference": "KHA-RA-88", "url": "https://sandbox-ats.example.org/kestrel/ra-88",
     "description": "Reporting Analyst (hybrid, Leeds).\n\nYou will:\n- Produce monthly performance reports\n- Maintain SQL queries and Excel models\n- Support Power BI dashboard development\n\nEssential:\n- SQL\n- Excel\n\nDesirable:\n- Power BI\n- Python"},
    {"title": "Python Developer", "company": "Lumen Software Ltd", "location": "London", "salary": "£58,000",
     "job_reference": "LUM-PY-21", "url": "https://sandbox-ats.example.org/lumen/py-21",
     "description": "Python Developer, 3+ years' experience.\n\nRequirements:\n- Python\n- FastAPI or Django\n- PostgreSQL\n- REST APIs\n- Docker\n\nNice to have:\n- AWS"},
]


_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_APPLY_WORDS = re.compile(r"\b(apply|application|applications|cv|resume|send|email|e-mail|forward)\b", re.I)


def find_apply_email(text: str | None) -> str | None:
    """The address an advert asks applications to be emailed to, if any. Only addresses mentioned close to
    words like 'apply', 'CV' or 'send' count, so a footer contact or no-reply address is not used."""
    for m in _EMAIL.finditer(text or ""):
        addr = m.group(0).rstrip(".")
        if re.match(r"(no-?reply|donotreply|do-not-reply)@", addr, re.I):
            continue
        window = (text or "")[max(0, m.start() - 120): m.start()]
        if _APPLY_WORDS.search(window):
            return addr.lower()
    return None


def _reed_full_description(job_id: int | str | None, snippet: str, api_key: str) -> str:
    """Reed's /search endpoint returns a truncated ~250-char snippet. Fetch the full description from
    /jobs/{jobId} when the snippet looks truncated; fall back to the snippet on any error."""
    if not job_id or len(snippet) >= 500:
        return snippet
    try:
        r = httpx.get(f"https://www.reed.co.uk/api/1.0/jobs/{job_id}", auth=(api_key, ""), timeout=10)
        if r.status_code == 200:
            from .company_boards import html_to_text
            full = html_to_text(r.json().get("jobDescription") or "")
            if len(full) > len(snippet):
                return full
    except Exception:
        pass
    return snippet


def _parse_findajob(html_text: str, part_time: bool = False, limit: int = 20) -> list[dict]:
    """Parse UK government DWP Find a Job search results page."""
    if "Sorry, there is a problem with the service" in html_text or "service is unavailable" in html_text.lower():
        raise RuntimeError("GOV.UK Find a Job service is temporarily unavailable")
    from .company_boards import html_to_text
    out = []
    # Match each search result block on findajob.dwp.gov.uk
    blocks = re.findall(r'<div[^>]+class="[^"]*search-result[^"]*"[^>]*>(.*?)</div>\s*</div>', html_text, re.S | re.I)
    if not blocks:
        blocks = re.split(r'<h3[^>]*>', html_text)[1:]
    for b in blocks:
        m_link = re.search(r'href="(https?://findajob\.dwp\.gov\.uk/details/(\d+)[^"]*)"[^>]*>(.*?)</a>', b, re.S | re.I)
        if not m_link:
            continue
        url, ref, raw_title = m_link.group(1), m_link.group(2), html_to_text(m_link.group(3))
        if not raw_title:
            continue
        m_co = re.search(r'<li[^>]*>\s*<strong>\s*(.*?)\s*</strong>', b, re.S | re.I) or \
            re.search(r'class="[^"]*company[^"]*"[^>]*>(.*?)</', b, re.S | re.I)
        company = html_to_text(m_co.group(1)) if m_co else "UK Employer (Find a Job)"
        m_loc = re.search(r'<span>\s*([A-Za-z][^<]{1,80})\s*</span>', b, re.S | re.I)
        loc = html_to_text(m_loc.group(1)) if m_loc else "UK"
        m_sal = re.search(r'(£[\d,]+(?:\.\d{2})?(?:\s*(?:to|-|–)\s*£?[\d,]+(?:\.\d{2})?)?[^<\n]{0,30})', b, re.I)
        salary = html_to_text(m_sal.group(1)) if m_sal else None
        desc = html_to_text(b)
        if part_time and "part" not in (raw_title + " " + desc).lower():
            continue
        out.append({"title": raw_title, "company": company, "location": loc, "salary": salary,
                    "job_reference": f"FAJ-{ref}", "url": url, "description": desc, "source": "findajob"})
        if len(out) >= limit:
            break
    return out


def _parse_nhsjobs(xml_text: str, part_time: bool = False, limit: int = 20, server_filtered_part_time: bool = False) -> list[dict]:
    """Parse NHS Jobs (England & Wales) official search XML/JSON or RSS feed."""
    import xml.etree.ElementTree as ET
    from .company_boards import html_to_text
    out = []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return out
    items = root.findall(".//vacancyDetails") or root.findall(".//item")
    for it in items:
        def val(*tags: str) -> str:
            for t in tags:
                el = it.find(t)
                if el is not None and el.text:
                    return el.text.strip()
            return ""
        title = html_to_text(val("title", "jobTitle"))
        if not title:
            continue
        company = html_to_text(val("employer", "employerName", "author")) or "NHS"
        nested_locs = [html_to_text(el.text) for el in it.findall(".//location") if el.text and el.text.strip()]
        loc = "; ".join(dict.fromkeys(l for l in nested_locs if l)) or html_to_text(val("location", "employerLocation")) or "UK"
        salary = html_to_text(val("salary", "salaryText")) or None
        url = val("url", "link", "jobUrl")
        ref = val("id", "reference", "jobReference", "guid") or (url.rsplit("/", 1)[-1] if url else "")
        desc = html_to_text(val("description", "jobSummary", "summary")) or title
        pattern = val("workingPattern", "contractType")
        has_pt_word = "part" in (title + " " + desc + " " + pattern).lower()
        if part_time:
            if pattern and not has_pt_word:
                continue
            if not pattern and not server_filtered_part_time and not has_pt_word:
                continue
            if not has_pt_word:
                desc = f"{desc}\n\nWorking pattern: Part-time"
        out.append({"title": title, "company": company, "location": loc, "salary": salary,
                    "job_reference": f"NHS-{ref}" if ref and not str(ref).startswith("NHS-") else (ref or None),
                    "url": url, "description": desc, "source": "nhsjobs"})
        if len(out) >= limit:
            break
    return out


def _demo_allowed() -> bool:
    s = get_settings()
    if not (settings.enable_demo_feed or s.enable_demo_feed):
        return False
    return (settings.environment != "production" and s.environment != "production") or settings.allow_demo_in_production or s.allow_demo_in_production


def search_feed(source: str, keywords: str, location: str = "", limit: int = 20, part_time: bool = False,
                boards: list[dict] | None = None, errors: list[str] | None = None,
                user_ip: str | None = None) -> list[dict]:
    """UK jobs only: Reed is UK-only, Adzuna/Jooble/Careerjet are queried on their UK endpoints,
    Find a Job (GOV.UK) and NHS Jobs are official UK public services, and careers pages are filtered to UK roles."""
    if source == "company_boards":
        from . import company_boards
        if not boards:
            raise RuntimeError("No employers' careers pages added yet (Settings → Job Agent)")
        return company_boards.search(boards, keywords, location, part_time, limit, errors)
    if source == "demo_feed":
        if not _demo_allowed():
            raise RuntimeError("Demo feed is disabled in production")
        kw = keywords.lower().split()
        res = [j for j in DEMO_FEED if not kw or any(k in (j["title"] + " " + j["description"]).lower() for k in kw)]
        if part_time:
            res = [j for j in res if "part" in (j["title"] + j["description"]).lower()]
        return [j | {"source": "demo_feed"} for j in res][:limit]
    if source == "reed":
        if not settings.reed_api_key:
            raise RuntimeError("REED_API_KEY not configured")
        params = {"keywords": keywords, "locationName": location, "resultsToTake": limit}
        if location:
            params["distanceFromLocation"] = 15
        if part_time:
            params["partTime"] = "true"
        r = httpx.get("https://www.reed.co.uk/api/1.0/search", params=params, auth=(settings.reed_api_key, ""), timeout=20)
        r.raise_for_status()
        out = []
        for j in r.json().get("results", [])[:limit]:
            jid = j.get("jobId")
            desc = _reed_full_description(jid, j.get("jobDescription") or "", settings.reed_api_key)
            if (part_time or j.get("partTime")) and "part" not in (j.get("jobTitle", "") + " " + desc).lower():
                desc = f"{desc}\n\nEmployment type: Part-time".strip()
            out.append({"title": j.get("jobTitle"), "company": j.get("employerName"), "location": j.get("locationName"),
                        "salary": f"£{j['minimumSalary']:,.0f} - £{j['maximumSalary']:,.0f}" if j.get("minimumSalary") and j.get("maximumSalary") else None,
                        "job_reference": str(jid), "url": j.get("jobUrl"), "description": desc,
                        "source": "reed"})
        return out
    if source == "adzuna":
        if not (settings.adzuna_app_id and settings.adzuna_app_key):
            raise RuntimeError("ADZUNA_APP_ID / ADZUNA_APP_KEY not configured")
        r = httpx.get("https://api.adzuna.com/v1/api/jobs/gb/search/1", params={
            "app_id": settings.adzuna_app_id, "app_key": settings.adzuna_app_key, "what": keywords, "where": location,
            "results_per_page": limit, "content-type": "application/json", **({"part_time": 1} if part_time else {})}, timeout=20)
        r.raise_for_status()
        return [{"title": j.get("title"), "company": (j.get("company") or {}).get("display_name"),
                 "location": (j.get("location") or {}).get("display_name"),
                 "salary": f"£{j['salary_min']:,.0f} - £{j['salary_max']:,.0f}" if j.get("salary_min") and j.get("salary_max") else None,
                 "job_reference": str(j.get("id")), "url": j.get("redirect_url"), "description": j.get("description") or "",
                 "source": "adzuna"} for j in r.json().get("results", [])]
    if source == "findajob":
        params = {"q": f"{keywords} part time".strip() if part_time else keywords, "w": location or "UK"}
        r = httpx.get("https://findajob.dwp.gov.uk/search", params=params,
                      headers={"User-Agent": "JobAgent/1.0 (+UK recruitment assistant)",
                               "Accept": "text/html,application/xhtml+xml"},
                      timeout=12, follow_redirects=True)
        r.raise_for_status()
        return _parse_findajob(r.text, part_time=part_time, limit=limit)
    if source == "nhsjobs":
        params = {"keyword": keywords, "location": location}
        if part_time:
            params["workingPattern"] = "part-time"
        r = httpx.get("https://www.jobs.nhs.uk/api/v1/search_xml", params=params,
                      headers={"User-Agent": "JobAgent/1.0 (+UK recruitment assistant)"}, timeout=20, follow_redirects=True)
        if r.status_code >= 400 or "<" not in r.text[:100] or "<html" in r.text[:300].lower():
            r = httpx.get("https://www.jobs.nhs.uk/candidate/search/results", params={**params, "xml": "true"},
                          headers={"User-Agent": "JobAgent/1.0 (+UK recruitment assistant)"}, timeout=20, follow_redirects=True)
        r.raise_for_status()
        return _parse_nhsjobs(r.text, part_time=part_time, limit=limit, server_filtered_part_time=part_time)
    if source == "jooble":
        if not settings.jooble_api_key:
            raise RuntimeError("JOOBLE_API_KEY not configured")
        from .company_boards import html_to_text
        q = f"{keywords} part time".strip() if part_time else keywords
        loc = f"{location}, UK" if location and "uk" not in location.lower() else (location or "United Kingdom")
        r = httpx.post(f"https://gb.jooble.org/api/{settings.jooble_api_key}",
                       json={"keywords": q, "location": loc, "ResultOnPage": limit}, timeout=20)
        r.raise_for_status()
        return [{"title": html_to_text(j.get("title")), "company": j.get("company") or "UK Employer",
                 "location": j.get("location") or loc, "salary": j.get("salary") or None,
                 "job_reference": str(j.get("id") or ""), "url": j.get("link"),
                 "description": html_to_text(j.get("snippet") or j.get("title") or ""),
                 "source": "jooble"} for j in r.json().get("jobs", [])[:limit]]
    if source == "careerjet":
        if not settings.careerjet_affid:
            raise RuntimeError("CAREERJET_AFFID not configured")
        from .company_boards import html_to_text
        params = {"locale_code": "en_GB", "affid": settings.careerjet_affid, "keywords": keywords,
                  "location": location or "UK", "pagesize": limit,
                  "user_ip": user_ip or settings.careerjet_user_ip, "user_agent": "JobAgent/1.0"}
        if part_time:
            params["contractperiod"] = "p"
        r = httpx.get("https://public.api.careerjet.net/search", params=params, timeout=20)
        r.raise_for_status()
        return [{"title": html_to_text(j.get("title")), "company": j.get("company") or "UK Employer",
                 "location": j.get("locations") or location or "UK", "salary": j.get("salary") or None,
                 "job_reference": None, "url": j.get("url"),
                 "description": html_to_text(j.get("description") or j.get("title") or ""),
                 "source": "careerjet"} for j in (r.json().get("jobs") or [])[:limit]]
    raise ValueError(f"Unknown feed: {source}")


def feeds_status() -> list[dict]:
    feeds = []
    if _demo_allowed():
        feeds.append({"id": "demo_feed", "name": "Demo feed (sample UK jobs)", "configured": True})
    feeds.extend([
        {"id": "reed", "name": "Reed.co.uk Jobseeker API (free key)", "configured": bool(settings.reed_api_key)},
        {"id": "adzuna", "name": "Adzuna UK API (free key; aggregates Totaljobs, CV-Library & UK boards)", "configured": bool(settings.adzuna_app_id and settings.adzuna_app_key)},
        {"id": "findajob", "name": "GOV.UK Find a Job (official DWP UK feed — no key needed)", "configured": True},
        {"id": "nhsjobs", "name": "NHS Jobs UK (official healthcare feed — no key needed)", "configured": True},
        {"id": "company_boards", "name": "Employers' careers pages (UK roles — no key needed)", "configured": True},
        {"id": "jooble", "name": "Jooble UK API (free key; aggregates UK job boards)", "configured": bool(settings.jooble_api_key)},
        {"id": "careerjet", "name": "Careerjet UK API (free key; aggregates UK job boards)", "configured": bool(settings.careerjet_affid)},
    ])
    return feeds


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


class GreenhouseBoardChannel(Channel):
    """Official Greenhouse Job Board API submission (requires GREENHOUSE_BOARD_API_KEY issued for the board)."""
    id = "greenhouse_board"
    name = "Greenhouse Job Board API (official employer API)"
    automated = True

    def submit(self, payload: dict) -> SubmissionResult:
        if not settings.greenhouse_board_api_key:
            return SubmissionResult(False, None, "GREENHOUSE_BOARD_API_KEY not configured — submit via the employer portal")
        url = payload.get("application_url") or ""
        m = re.search(r"greenhouse\.io/([^/]+)/jobs/(\d+)", url, re.I)
        if not m:
            return SubmissionResult(False, None, "Could not parse Greenhouse board slug and job ID from URL")
        slug, job_id = m.group(1), m.group(2)
        cand = payload.get("candidate") or {}
        name_parts = (cand.get("name") or "").strip().split(" ", 1)
        first_name = name_parts[0] or "Candidate"
        last_name = name_parts[1] if len(name_parts) > 1 else first_name
        files = {}
        if payload.get("resume_pdf"):
            files["resume"] = ("cv.pdf", payload["resume_pdf"], "application/pdf")
        if payload.get("cover_letter"):
            files["cover_letter"] = ("cover_letter.txt", payload["cover_letter"].encode("utf-8"), "text/plain")
        try:
            r = httpx.post(
                f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{job_id}",
                auth=(settings.greenhouse_board_api_key, ""),
                data={"first_name": first_name, "last_name": last_name, "email": cand.get("email") or ""},
                files=files or None,
                timeout=20,
            )
            if r.status_code in (200, 201):
                data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
                conf_id = str(data.get("id") or f"GH-{job_id}-{uuid.uuid4().hex[:6].upper()}")
                return SubmissionResult(True, conf_id, "Submitted via Greenhouse Job Board API")
            return SubmissionResult(False, None, f"Greenhouse API returned HTTP {r.status_code}")
        except Exception as e:
            return SubmissionResult(False, None, f"Greenhouse API error: {type(e).__name__}")


_ALL_CHANNELS: dict[str, Channel] = {c.id: c for c in [GreenhouseBoardChannel(), SandboxATSChannel()]}
# Applications whose URL host matches are eligible for the automated channel.
CHANNEL_HOSTS = {
    "boards.greenhouse.io": "greenhouse_board",
    "job-boards.greenhouse.io": "greenhouse_board",
    "sandbox-ats.example.org": "sandbox_ats",
}


def available_channels() -> list[Channel]:
    return [c for c in _ALL_CHANNELS.values() if c.id != "sandbox_ats" or _demo_allowed()]


CHANNELS: dict[str, Channel] = _ALL_CHANNELS


def channel_for_url(url: str | None) -> Channel | None:
    from urllib.parse import urlparse
    if not url:
        return None
    host = urlparse(url).netloc.lower()
    cid = CHANNEL_HOSTS.get(host)
    if cid == "sandbox_ats" and not _demo_allowed():
        return None
    if cid == "greenhouse_board" and not settings.greenhouse_board_api_key:
        return None
    return _ALL_CHANNELS.get(cid) if cid else None
