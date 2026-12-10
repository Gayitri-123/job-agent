"""Company career pages: read jobs straight from employers' own careers sites, UK roles only.

Many employers run their careers page on an applicant tracking system that publishes the open jobs
through a public, documented job-board API meant for exactly this kind of reuse (embedding on other
sites, job aggregators). No login, key or scraping is involved:

  greenhouse       https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true
  lever            https://api.lever.co/v0/postings/{slug}?mode=json
  ashby            https://api.ashbyhq.com/posting-api/job-board/{slug}
  workable         https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true
  smartrecruiters  https://api.smartrecruiters.com/v1/companies/{slug}/postings?country=gb

The slug is the employer's name in their careers-page URL, e.g. job-boards.greenhouse.io/monzo → "monzo".
Applying still happens on the employer's own page (these APIs are read-only), so these jobs are queued for
an executive unless the advert asks for email applications.
"""
import html
import logging
import re
import threading
import time

import httpx

log = logging.getLogger("jobagent.boards")
PROVIDERS = {
    "greenhouse": "Greenhouse",
    "lever": "Lever",
    "ashby": "Ashby",
    "workable": "Workable",
    "smartrecruiters": "SmartRecruiters",
    "recruitee": "Recruitee",
}
CACHE_SECONDS = 30 * 60
UA = {"User-Agent": "JobAgent/1.0 (+job board reader)"}
_cache: dict[tuple[str, str], tuple[float, list[dict]]] = {}
_lock = threading.Lock()

# ------------------------------------------------------------------ UK detection
UK_WORDS = re.compile(r"\b(uk|u\.k\.|united kingdom|great britain|britain|england|scotland|wales|northern ireland|gb)\b", re.I)
UK_PLACES = (
    "london", "manchester", "birmingham", "leeds", "glasgow", "edinburgh", "bristol", "cardiff", "liverpool", "sheffield",
    "newcastle", "nottingham", "leicester", "coventry", "belfast", "southampton", "brighton", "cambridge", "oxford", "reading",
    "milton keynes", "aberdeen", "dundee", "york", "bath", "exeter", "plymouth", "norwich", "derby", "swansea", "sunderland",
    "wolverhampton", "stoke", "portsmouth", "bournemouth", "swindon", "peterborough", "luton", "hull", "preston", "salford",
    "stockport", "solihull", "worcester", "gloucester", "cheltenham", "guildford", "basingstoke", "slough", "watford", "chester",
    "lancaster", "bradford", "wakefield", "huddersfield", "middlesbrough", "inverness", "stirling", "warrington", "bolton",
    "wigan", "rugby", "northampton", "ipswich", "colchester", "chelmsford", "canterbury", "maidstone", "crawley", "lincoln",
    "harrogate", "durham", "bedford", "st albans", "farnborough", "telford", "wrexham", "newport", "london area", "greater london",
)
NOT_UK = re.compile(r"\b(usa|united states|u\.s\.|new york|new jersey|new hampshire|new england|nyc|san francisco|canada|ontario|alabama|massachusetts|australia|new south wales|"
                    r"tasmania|new zealand|south africa|india|ireland \(republic\)|dublin)\b", re.I)
UK_COUNTRIES = {"gb", "uk", "gbr", "united kingdom", "great britain", "england", "scotland", "wales", "northern ireland"}


def _part_is_uk(part: str) -> bool:
    if UK_WORDS.search(part):
        return True
    if NOT_UK.search(part):  # "Birmingham, Alabama", "London, Ontario"
        return False
    low = part.lower()
    return any(re.search(rf"\b{re.escape(p)}\b", low) for p in UK_PLACES)


def is_uk(location: str | None, country: str | None = None) -> bool:
    """True if the job is (also) based in the UK. A list like "London; New York" counts as UK."""
    if country:
        return country.strip().lower() in UK_COUNTRIES
    parts = [x.strip() for x in re.split(r"[;|/]|\bor\b|\n", location or "") if x.strip()]
    return any(_part_is_uk(x) for x in parts)


# ------------------------------------------------------------------ text helpers
_TAG = re.compile(r"<[^>]+>")


def html_to_text(s: str | None) -> str:
    s = html.unescape(s or "")
    s = re.sub(r"(?i)<\s*(br|/p|/li|/h\d|/div)\s*/?>", "\n", s)
    s = re.sub(r"(?i)<\s*li[^>]*>", "\n- ", s)
    s = html.unescape(_TAG.sub("", s))
    s = re.sub(r"[ \t ]+", " ", s)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", s).strip()


STOP = {"and", "the", "for", "with", "of", "in", "to", "a", "an", "or", "at", "on"}


def title_matches(title: str, keywords: str) -> bool:
    """Every meaningful word of the search appears in the job title ("data analyst" matches "Senior Data Analyst")."""
    words = [w for w in re.findall(r"[a-z0-9+#]+", keywords.lower()) if w not in STOP and len(w) > 1]
    t = title.lower()
    return bool(words) and all(re.search(rf"\b{re.escape(w)}", t) for w in words)


def _part_time(*texts: str | None) -> bool:
    joined = " ".join(t for t in texts if t)
    if not re.search(r"\bpart[\s-]?time\b|\bparttime\b", joined, re.I):
        return False
    return not re.search(r"\b(no|not|cannot offer|unable to offer)\s+part[\s-]?time\b", joined, re.I)


# ------------------------------------------------------------------ providers
def _get(url: str, params: dict | None = None) -> httpx.Response:
    r = httpx.get(url, params=params, headers=UA, timeout=25, follow_redirects=True)
    if r.status_code == 404:
        raise LookupError("not found – check the company name in their careers-page URL")
    r.raise_for_status()
    return r


def _greenhouse(slug: str) -> list[dict]:
    d = _get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", {"content": "true"}).json()
    out = []
    for j in d.get("jobs", []):
        loc = (j.get("location") or {}).get("name") or ""
        desc = html_to_text(j.get("content"))
        meta_txt = " ".join(str(m.get("value") or "") for m in (j.get("metadata") or []) if isinstance(m, dict))
        out.append({"title": j.get("title"), "company": j.get("company_name") or slug, "location": loc, "country": None,
                    "description": desc, "url": j.get("absolute_url"),
                    "job_reference": f"GH-{j.get('id')}", "part_time": _part_time(j.get("title"), desc, meta_txt)})
    return out


def _lever(slug: str) -> list[dict]:
    d = _get(f"https://api.lever.co/v0/postings/{slug}", {"mode": "json"}).json()
    if isinstance(d, dict):
        raise LookupError(d.get("error") or "unexpected response")
    out = []
    for j in d:
        cat = j.get("categories") or {}
        parts = [j.get("descriptionPlain") or ""]
        for lst in j.get("lists") or []:
            parts.append(f"{lst.get('text', '')}:\n{html_to_text(lst.get('content'))}")
        parts.append(j.get("additionalPlain") or "")
        locs = cat.get("allLocations") or [cat.get("location") or ""]
        out.append({"title": j.get("text"), "company": slug, "location": "; ".join(l for l in locs if l),
                    "country": j.get("country"), "description": "\n\n".join(p for p in parts if p).strip(),
                    "url": j.get("hostedUrl"), "job_reference": f"LV-{j.get('id', '')[:12]}",
                    "part_time": _part_time(j.get("text"), cat.get("commitment"))})
    return out


def _ashby(slug: str) -> list[dict]:
    d = _get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}").json()
    out = []
    for j in d.get("jobs", []):
        if j.get("isListed") is False:
            continue
        addr = ((j.get("address") or {}).get("postalAddress") or {})
        locs = [j.get("location") or ""] + [(s.get("location") or "") for s in j.get("secondaryLocations") or []]
        uk = is_uk(None, addr.get("addressCountry")) if addr.get("addressCountry") else None
        out.append({"title": j.get("title"), "company": slug, "location": "; ".join(l for l in locs if l),
                    "country": "gb" if uk else addr.get("addressCountry"),
                    "description": j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml")),
                    "url": j.get("jobUrl"), "job_reference": f"AS-{(j.get('id') or '')[:12]}",
                    "part_time": _part_time(j.get("title"), j.get("employmentType"))})
        # A job based abroad may also list a UK office as a secondary location.
        if uk is False and any(is_uk(l) for l in locs[1:]):
            out[-1]["country"] = "gb"
    return out


def _workable(slug: str) -> list[dict]:
    d = _get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}", {"details": "true"}).json()
    out = []
    for j in d.get("jobs", []):
        locs = j.get("locations") or [{"country": j.get("country"), "city": j.get("city"), "countryCode": None}]
        uk_loc = next((l for l in locs if is_uk(None, l.get("countryCode") or l.get("country") or "")), None)
        loc = ", ".join(x for x in ((uk_loc or locs[0]).get("city"), (uk_loc or locs[0]).get("country")) if x)
        out.append({"title": j.get("title"), "company": d.get("name") or slug, "location": loc,
                    "country": "gb" if uk_loc else (locs[0].get("countryCode") or locs[0].get("country") or "?"),
                    "description": html_to_text(j.get("description")) or j.get("title"), "url": j.get("url") or j.get("shortlink"),
                    "job_reference": f"WK-{j.get('shortcode')}", "part_time": _part_time(j.get("title"), j.get("employment_type"))})
    return out


def _smartrecruiters(slug: str) -> list[dict]:
    d = _get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings", {"country": "gb", "limit": 100}).json()
    out = []
    for j in d.get("content", []):
        loc = j.get("location") or {}
        out.append({"title": j.get("name"), "company": (j.get("company") or {}).get("name") or slug,
                    "location": loc.get("fullLocation") or loc.get("city"), "country": loc.get("country"),
                    "description": None, "url": f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}",
                    "job_reference": f"SR-{j.get('id')}", "detail_url": j.get("ref"),
                    "part_time": _part_time(j.get("name"), (j.get("typeOfEmployment") or {}).get("label"))})
    return out


def _recruitee(slug: str) -> list[dict]:
    d = _get(f"https://{slug}.recruitee.com/api/offers").json()
    out = []
    for j in d.get("offers", []):
        loc = j.get("location") or j.get("city") or ""
        desc = html_to_text((j.get("description") or "") + "\n\n" + (j.get("requirements") or ""))
        out.append({"title": j.get("title"), "company": j.get("company_name") or slug, "location": loc,
                    "country": j.get("country_code") or j.get("country"),
                    "description": desc,
                    "url": j.get("careers_url"), "job_reference": f"RC-{j.get('id')}",
                    "part_time": _part_time(j.get("title"), j.get("employment_type_code"), desc)})
    return out


FETCH = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby, "workable": _workable, "smartrecruiters": _smartrecruiters,
         "recruitee": _recruitee}


def _smartrecruiters_detail(job: dict) -> None:
    """SmartRecruiters lists jobs without the text; fetch it only for jobs we're actually going to use."""
    if job.get("description") or not job.get("detail_url"):
        return
    try:
        d = _get(job["detail_url"]).json()
        secs = (d.get("jobAd") or {}).get("sections") or {}
        job["description"] = "\n\n".join(html_to_text((secs.get(k) or {}).get("text"))
                                         for k in ("jobDescription", "qualifications", "additionalInformation", "companyDescription")
                                         if (secs.get(k) or {}).get("text"))
        job["url"] = d.get("postingUrl") or job["url"]
    except Exception as e:
        log.info("smartrecruiters detail failed: %s", e)


def fetch_uk_jobs(provider: str, slug: str, use_cache: bool = True) -> list[dict]:
    """All UK jobs currently on one employer's careers page (cached for 30 minutes)."""
    if provider not in FETCH:
        raise ValueError(f"Unknown careers-page system: {provider}")
    slug = slug.strip().strip("/")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", slug):
        raise ValueError("Company name must be the part of the careers-page URL, e.g. 'monzo'")
    key = (provider, slug.lower())
    with _lock:
        hit = _cache.get(key)
        if use_cache and hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    jobs = [j for j in FETCH[provider](slug) if j.get("title") and is_uk(j.get("location"), j.get("country"))]
    with _lock:
        _cache[key] = (time.time(), jobs)
    return jobs


def search(boards: list[dict], keywords: str, location: str = "", part_time: bool = False, limit: int = 20,
           errors: list[str] | None = None) -> list[dict]:
    """Jobs across the agency's chosen employers whose title matches the search, UK only."""
    out = []
    want = (location or "").strip().lower()
    for b in boards or []:
        name = b.get("name") or b.get("slug")
        try:
            jobs = fetch_uk_jobs(b.get("provider", ""), b.get("slug", ""))
        except Exception as e:
            if errors is not None:
                errors.append(f"Careers page {name} ({PROVIDERS.get(b.get('provider'), b.get('provider'))}): {e}")
            continue
        for j in jobs:
            if not title_matches(j["title"], keywords):
                continue
            if part_time and not j.get("part_time"):
                continue
            if want and want != "remote" and want not in (j.get("location") or "").lower():
                continue
            if want == "remote" and "remote" not in (j.get("location") or "").lower():
                continue
            _smartrecruiters_detail(j)  # no-op except for SmartRecruiters
            if not j.get("description"):
                continue
            out.append({"title": j["title"], "company": b.get("name") or j["company"], "location": j.get("location"),
                        "salary": None, "job_reference": j.get("job_reference"), "url": j.get("url"),
                        "description": j["description"], "source": f"careers:{b.get('provider')}"})
            if len(out) >= limit:
                return out
    return out
