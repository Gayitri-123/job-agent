"""Pre-send checks and analytics inspired by career-ops (https://github.com/career-ops-hq/career-ops).

1  liveness            – is the posting still open?
2  cv_fact_check       – do the CV's titles / employers / numbers exist in the candidate record?
3  legitimacy          – repost / ghost-job signals
4  work_auth_blocker   – "no sponsorship" JD vs a candidate who needs sponsorship
5  follow_ups, classify_reply – chase cadence and employer-reply classification
6  funnel, patterns, calibration – outcome analytics
7  triage              – cheap, zero-AI first-pass score
8  skill_gaps          – recurring missing skills across a candidate's evaluated jobs
Every check returns plain data; callers decide whether to block or just warn.
"""
import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Application, Candidate, Job, ResumeVersion
from ..utils import utcnow
from . import textkit as tk
from .guard import guard_text_numbers

settings = get_settings()


# ------------------------------------------------------------------ 1. liveness
EXPIRED_PHRASES = re.compile(
    r"(no longer (available|accepting)|position (has been )?(filled|closed)|job (has )?expired|"
    r"vacancy (has )?(closed|expired)|this (job|role|vacancy) is (closed|no longer)|applications? (are )?closed|"
    r"page (you are looking for )?(not found|doesn'?t exist))", re.I)


def check_liveness(url: str | None, source: str | None = None, fetch=None) -> dict:
    """{'status': live|expired|unknown, 'reason': str}. Only a definite signal (404/410 or 'closed' wording)
    counts as expired; network trouble is 'unknown' and never blocks. `fetch(url) -> (status, text)` is injectable."""
    if not url or source == "demo_feed" or not settings.liveness_check:
        return {"status": "unknown", "reason": "Not checked"}
    try:
        status, text = (fetch or _fetch)(url)
    except Exception as e:  # DNS, TLS, timeout...
        return {"status": "unknown", "reason": f"Could not check: {type(e).__name__}"}
    if status in (404, 410):
        return {"status": "expired", "reason": f"Posting returns HTTP {status}"}
    if status < 400 and EXPIRED_PHRASES.search(text[:20000]):
        return {"status": "expired", "reason": "Page says the role is closed"}
    return {"status": "live", "reason": f"HTTP {status}"} if status < 400 else {"status": "unknown", "reason": f"HTTP {status}"}


def _assert_public_url(url: str) -> None:
    u = urllib.parse.urlparse(url)
    if u.scheme.lower() not in ("http", "https") or not u.hostname:
        raise ValueError("not http(s)")
    host = u.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("non-public host blocked")
    ips: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    try:
        ips.append(ipaddress.ip_address(host))
    except ValueError:
        for info in socket.getaddrinfo(host, None):
            ips.append(ipaddress.ip_address(info[4][0].split("%", 1)[0]))
    for ip in ips:
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise ValueError("non-public host blocked")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _assert_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(url: str) -> tuple[int, str]:
    _assert_public_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (JobAgent liveness check)"})
    opener = urllib.request.build_opener(_SafeRedirectHandler)
    try:
        with opener.open(req, timeout=settings.liveness_timeout) as r:
            return r.status, r.read(60000).decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, ""


# ------------------------------------------------------------------ 2. CV fact-check
def cv_fact_check(content: dict, profile: dict) -> list[str]:
    """Problems in a tailored CV versus the candidate record (titles, employers, numbers)."""
    out = []
    src = {(e.get("company") or "").strip().lower(): (e.get("title") or "").strip().lower()
           for e in profile.get("experience") or []}
    for e in content.get("experience") or []:
        co, title = (e.get("company") or "").strip().lower(), (e.get("title") or "").strip().lower()
        if co not in src:
            out.append(f"Employer '{e.get('company')}' is not in the candidate record")
        elif title != src[co]:
            out.append(f"Title '{e.get('title')}' at {e.get('company')} differs from the record ('{src[co]}')")
    text = " ".join([content.get("summary") or ""] + [b for e in content.get("experience") or [] for b in e.get("bullets") or []])
    out += guard_text_numbers(text, profile)
    return out


# ------------------------------------------------------------------ 3. legitimacy / reposts
def legitimacy(db: Session, job: Job) -> dict:
    """Observations, not verdicts. level: ok | caution."""
    flags = []
    same = db.scalars(select(Job).where(Job.company == job.company, Job.title == job.title, Job.id != job.id)).all()
    if same:
        oldest = min(j.created_at for j in same)
        flags.append(f"Seen {len(same) + 1} times (first {oldest:%d %b %Y}): possible repost or evergreen ad")
    desc = job.description or ""
    if len(desc) < 200:
        flags.append("Very short description")
    if not job.salary:
        flags.append("No salary shown")
    if re.search(r"\b(talent pool|future opportunities|evergreen|always hiring)\b", desc, re.I):
        flags.append("Wording suggests a talent-pool ad rather than a live vacancy")
    if job.created_at and (utcnow() - job.created_at) > timedelta(days=60):
        flags.append("Advert is over 60 days old")
    serious = bool(same) or any(f.startswith("Wording") or f.startswith("Advert") for f in flags)
    return {"level": "caution" if serious else "ok", "flags": flags}


# ------------------------------------------------------------------ 4. work authorisation
NO_SPONSOR = re.compile(
    r"(no (visa )?sponsorship|(unable|not able|cannot|can'?t|will not|won'?t|do not|don'?t) (to )?(offer |provide )?(visa )?sponsor|"
    r"sponsorship (is )?(not|unavailable)|must (already )?(have|hold) the (full )?right to work)", re.I)
NEEDS_SPONSOR = re.compile(r"\b(sponsor|sponsorship|visa|require[sd]? (a )?(work )?permit|tier 2|skilled worker)\b", re.I)
HAS_RIGHT = re.compile(r"(british|uk citizen|settled|indefinite leave|ilr|pre-?settled|full right to work|no restrictions)", re.I)


def work_auth_blocker(candidate_auth: str | None, job_text: str | None) -> str | None:
    """Reason string when the job refuses sponsorship and the candidate appears to need it, else None."""
    if not candidate_auth or not job_text or not NO_SPONSOR.search(job_text):
        return None
    if re.search(r"no sponsorship (is )?(required|needed)|sponsorship (is )?not (required|needed)", candidate_auth, re.I):
        return None
    if HAS_RIGHT.search(candidate_auth) and not re.search(r"\b(require|need|without)\b.*\bsponsor", candidate_auth, re.I):
        return None
    if NEEDS_SPONSOR.search(candidate_auth):
        return "Job does not offer sponsorship but the candidate's work authorisation suggests they need it"
    return None


# ------------------------------------------------------------------ 5. follow-ups and replies
FOLLOW_UP_DAYS = (7, 14, 21)
OPEN_STATUSES = ("applied", "pending")


def follow_ups(db: Session, executive_id: int | None = None, now=None) -> list[dict]:
    now = now or utcnow()
    q = select(Application).where(Application.status.in_(OPEN_STATUSES), Application.date_submitted.is_not(None))
    if executive_id:
        q = q.where(Application.executive_id == executive_id)
    out = []
    for a in db.scalars(q.order_by(Application.date_submitted)):
        age = (now - a.date_submitted).days
        stage = max((i for i, d in enumerate(FOLLOW_UP_DAYS, 1) if age >= d), default=0)
        if not stage:
            continue
        out.append({"application_id": a.id, "candidate": a.candidate.full_name, "company": a.company, "job_title": a.job_title,
                    "days_since_applied": age, "stage": stage, "overdue": age > FOLLOW_UP_DAYS[min(stage, 3) - 1] + 3,
                    "draft": (f"Hello, I'm following up on the application for {a.job_title} submitted on "
                              f"{a.date_submitted:%d %b %Y} on behalf of {a.candidate.full_name}. "
                              f"Please let us know if you need anything further.")})
    return out


REPLY_RULES = (
    ("offer", "offer", re.compile(r"\b(pleased to offer|offer of employment|job offer|we would like to offer)\b", re.I)),
    ("rejected", "rejected", re.compile(r"\b(unfortunately|regret to inform|not (been )?successful|not progress|other candidates|"
                                        r"will not be (taking|moving)|position has been filled|decided not to)\b", re.I)),
    ("interview", "interview", re.compile(r"\b(interview|invite you|schedule a (call|chat)|availability|assessment|"
                                          r"phone screen|next stage)\b", re.I)),
    ("acknowledged", "pending", re.compile(r"\b(received your application|thank you for applying|under review|"
                                           r"will be in touch|reviewing)\b", re.I)),
)


def classify_reply(text: str) -> dict:
    """{'classification', 'suggested_status'}; first matching rule wins (offer > rejection > interview > ack)."""
    for label, status, rx in REPLY_RULES:
        if rx.search(text or ""):
            return {"classification": label, "suggested_status": status}
    return {"classification": "unclear", "suggested_status": None}


# ------------------------------------------------------------------ 6. analytics
STAGES = ("applied", "pending", "interview", "offer", "rejected")


def _submitted(db: Session) -> list[Application]:
    return db.scalars(select(Application).where(Application.date_submitted.is_not(None))).all()


def funnel(db: Session) -> dict:
    apps = _submitted(db)
    c = Counter(a.status for a in apps)
    n = len(apps)
    reached_interview = c["interview"] + c["offer"]
    return {"submitted": n, "by_status": {s: c[s] for s in STAGES},
            "interview_rate": round(100 * reached_interview / n, 1) if n else 0.0,
            "offer_rate": round(100 * c["offer"] / n, 1) if n else 0.0,
            "rejection_rate": round(100 * c["rejected"] / n, 1) if n else 0.0}


def _score(db: Session, a: Application) -> float | None:
    rv = db.get(ResumeVersion, a.resume_version_id) if a.resume_version_id else None
    return (rv.match or {}).get("score") if rv else None


def patterns(db: Session) -> dict:
    """Advance rate (interview or offer) by submission channel, by score band and by company; plus top rejection causes."""
    apps = _submitted(db)

    def rate(group: dict) -> list[dict]:
        return sorted(({"key": k, "applications": len(v), "advanced": sum(a.status in ("interview", "offer") for a in v),
                        "advance_rate": round(100 * sum(a.status in ("interview", "offer") for a in v) / len(v), 1)}
                       for k, v in group.items()), key=lambda r: -r["applications"])
    by_channel, by_band, by_company = {}, {}, {}
    for a in apps:
        by_channel.setdefault(a.submission_method or "unknown", []).append(a)
        s = _score(db, a)
        lo = None if s is None else min(int(s // 10) * 10, 90)
        band = "unknown" if lo is None else f"{lo}-{lo + 9 if lo < 90 else 100}"
        by_band.setdefault(band, []).append(a)
        by_company.setdefault(a.company, []).append(a)
    reasons = Counter((a.failure_reason or "").strip()[:80] for a in db.scalars(
        select(Application).where(Application.status.in_(("rejected", "failed")))) if a.failure_reason)
    return {"by_channel": rate(by_channel), "by_score_band": rate(by_band), "by_company": rate(by_company)[:15],
            "top_failure_reasons": [{"reason": r, "count": n} for r, n in reasons.most_common(5)]}


def calibration(db: Session) -> dict:
    """Do higher match scores predict better outcomes? Advisory only."""
    adv, non = [], []
    for a in _submitted(db):
        s = _score(db, a)
        if s is None or a.status in ("applied", "pending"):
            continue
        (adv if a.status in ("interview", "offer") else non).append(s)
    avg = lambda xs: round(sum(xs) / len(xs), 1) if xs else None  # noqa: E731
    a_avg, n_avg = avg(adv), avg(non)
    verdict = ("Not enough resolved applications yet" if not adv or not non else
               "Scores look predictive" if a_avg > n_avg + 5 else "Scores do not separate outcomes yet")
    return {"advanced_avg_score": a_avg, "not_advanced_avg_score": n_avg, "advanced": len(adv),
            "not_advanced": len(non), "verdict": verdict}


# ------------------------------------------------------------------ 7. triage
def triage(profile: dict, job_title: str, job_description: str) -> dict:
    """Zero-AI go/no-go: overlap of candidate skills and titles with the job text. score 0-100."""
    text = f"{job_title} {job_description}".lower()
    skills = [s for s in profile.get("skills") or [] if s]
    hits = [s for s in skills if tk.contains_phrase(text, s)]
    skill_part = len(hits) / min(len(skills), 12) if skills else 0.0
    titles = [t.lower() for t in (profile.get("preferred_titles") or [])] + \
             [(e.get("title") or "").lower() for e in (profile.get("experience") or [])[:2]]
    words = {w for t in titles for w in re.findall(r"[a-z]{4,}", t) if w not in tk.STOPWORDS}
    jt = job_title.lower()
    title_part = 1.0 if any(w in jt for w in words) else 0.0
    score = round(100 * min(1.0, 0.7 * min(skill_part, 1.0) + 0.3 * title_part))
    return {"score": score, "matched_skills": hits[:10], "title_match": bool(title_part),
            "go": score >= 15}


# ------------------------------------------------------------------ 8. skill gaps
GAP_RX = re.compile(r"Required skill not evidenced in candidate record: (.+)$")


def skill_gaps(db: Session, candidate_id: int, top: int = 10) -> dict:
    rvs = db.scalars(select(ResumeVersion).where(ResumeVersion.candidate_id == candidate_id)).all()
    seen_jobs, counter = set(), Counter()
    for rv in rvs:
        if rv.job_id in seen_jobs:
            continue
        seen_jobs.add(rv.job_id)
        for f in (rv.match or {}).get("flags") or []:
            m = GAP_RX.match(f)
            if m:
                counter[m.group(1).strip().lower()] += 1
    return {"candidate_id": candidate_id, "jobs_evaluated": len(seen_jobs),
            "gaps": [{"skill": s, "jobs": n} for s, n in counter.most_common(top)],
            "advice": [f"'{s}' is missing in {n} of {len(seen_jobs)} evaluated jobs: consider evidencing or learning it"
                       for s, n in counter.most_common(3) if n >= 2]}


# ------------------------------------------------------------------ combined pre-send gate
def pre_send_problems(db: Session, c: Candidate, job: Job, profile: dict, cv_content: dict | None) -> list[str]:
    """Blocking problems only (expired posting, sponsorship mismatch, CV not backed by the record)."""
    problems = []
    live = check_liveness(job.url, job.source)
    if live["status"] == "expired":
        problems.append(f"Posting looks closed: {live['reason']}")
    wa = work_auth_blocker(c.work_authorisation, job.description)
    if wa:
        problems.append(wa)
    if cv_content:
        problems += [f"CV check: {p}" for p in cv_fact_check(cv_content, profile)]
    return problems
