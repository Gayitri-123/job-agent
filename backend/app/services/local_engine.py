"""Deterministic, offline engine. Used when no OpenAI key is configured and as a safe fallback.

It never invents facts: it only selects, reorders and re-presents information that already
exists in the candidate profile, and flags JD requirements the candidate does not evidence.
"""
import re
from collections import Counter
from datetime import date

from . import textkit as tk

ENGINE_NAME = "local-engine-v1"

REQ_HDR = re.compile(r"(essential|required|requirements|must[- ]have|what you('|’)ll need|you will (have|need)|about you|skills and experience|person specification|qualifications)", re.I)
PREF_HDR = re.compile(r"(desirable|nice[- ]to[- ]have|preferred|bonus|advantageous|would be a plus|ideally)", re.I)
RESP_HDR = re.compile(r"(responsibilities|what you('|’)ll do|duties|the role|day[- ]to[- ]day|key tasks|your role)", re.I)


def _is_header(line: str) -> bool:
    s = line.strip().rstrip(":")
    return 0 < len(s) < 60 and (line.strip().endswith(":") or s.isupper() or (len(s.split()) <= 6 and not s.endswith(".")))


# ---------------------------------------------------------------- JD analysis
def analyse_jd(description: str, title: str = "", company: str = "") -> dict:
    text = description or ""
    lines = [l.rstrip() for l in text.splitlines()]
    mode = None
    req_text, pref_text, resp_lines = [], [], []
    has_sections = False
    for raw in lines:
        line = raw.strip(" \t•*-–·")
        if not line:
            continue
        if _is_header(raw):
            if PREF_HDR.search(line):
                mode, has_sections = "pref", True
                continue
            if REQ_HDR.search(line):
                mode, has_sections = "req", True
                continue
            if RESP_HDR.search(line):
                mode, has_sections = "resp", True
                continue
        if PREF_HDR.search(line) and mode != "pref":
            pref_text.append(line)
            continue
        if mode == "req":
            req_text.append(line)
        elif mode == "pref":
            pref_text.append(line)
        elif mode == "resp":
            resp_lines.append(line)
            req_text.append(line)
        else:
            req_text.append(line)

    all_skills = tk.find_skills(text)
    pref_skills = [s for s in tk.find_skills("\n".join(pref_text)) if s in all_skills]
    req_skills = tk.find_skills("\n".join(req_text))
    if not has_sections:
        req_skills = [s for s in all_skills if s not in pref_skills]
    pref_skills = [s for s in pref_skills if s not in req_skills]
    # skills mentioned outside of sections still count as required context
    for s in all_skills:
        if s not in req_skills and s not in pref_skills:
            req_skills.append(s)

    quals_req = tk.find_qualifications("\n".join(req_text))
    quals_pref = [q for q in tk.find_qualifications("\n".join(pref_text)) if q not in quals_req]

    yrs = [int(m) for m in re.findall(r"(\d{1,2})\s*\+?\s*(?:years|yrs)", text.lower())]
    exp_years = min(yrs) if yrs else None

    low = text.lower()
    seniority = "mid"
    t = (title or "").lower()
    if re.search(r"\b(graduate|junior|trainee|apprentice|entry[- ]level|assistant)\b", t + " " + low[:300]):
        seniority = "entry"
    if re.search(r"\b(senior|lead|principal|head of|manager|director)\b", t):
        seniority = "senior"

    emp_type = "full_time"
    if re.search(r"\bpart[- ]time\b", low):
        emp_type = "part_time"
    elif re.search(r"\b(contract|fixed[- ]term|temporary|temp)\b", low):
        emp_type = "contract"

    salary = None
    m = re.search(r"£\s?\d[\d,]*(?:\.\d+)?k?(?:\s*(?:-|–|to)\s*£?\s?\d[\d,]*(?:\.\d+)?k?)?(?:\s*(?:per|p/|an|a)\s*(?:hour|annum|year|hr))?", text, re.I)
    if m:
        salary = m.group(0).strip()

    location = next((c for c in tk.UK_LOCATIONS if re.search(r"\b" + re.escape(c) + r"\b", text)), None)

    counts = Counter(tk.tokens(text))
    bigrams = Counter()
    toks = tk.tokens(text)
    for a, b in zip(toks, toks[1:]):
        bigrams[f"{a} {b}"] += 1
    keywords = [w for w, c in bigrams.most_common(8) if c >= 2]
    keywords += [w for w, c in counts.most_common(30) if c >= 2 and w not in " ".join(keywords)][: 15 - len(keywords)]

    docs = ["CV"]
    if re.search(r"cover(ing)? letter|supporting statement|personal statement", low):
        docs.append("Cover letter / supporting statement")
    if "portfolio" in low:
        docs.append("Portfolio")
    if re.search(r"\breferences?\b", low):
        docs.append("References")
    if re.search(r"right to work|eligib(le|ility) to work", low):
        docs.append("Right to work evidence")
    if "dbs" in low:
        docs.append("DBS check")

    return {
        "title": title, "company": company,
        "required_skills": req_skills[:25], "preferred_skills": pref_skills[:15],
        "qualifications_required": quals_req, "qualifications_preferred": quals_pref,
        "experience_years": exp_years, "seniority": seniority, "employment_type": emp_type,
        "salary": salary, "location": location, "keywords": keywords[:15],
        "responsibilities": resp_lines[:10], "required_documents": docs,
        "mentions_right_to_work": "right to work" in low or "sponsorship" in low,
        "engine": ENGINE_NAME,
    }


# ---------------------------------------------------------------- matching
def match_candidate(profile: dict, analysis: dict) -> dict:
    src = tk.candidate_source_text(profile).lower()
    cand_skills = {tk.norm(s) for s in profile.get("skills") or []}

    def has(skill: str) -> bool:
        return tk.norm(skill) in cand_skills or tk.contains_phrase(src, skill)

    req = analysis.get("required_skills") or []
    pref = analysis.get("preferred_skills") or []
    matched_req = [s for s in req if has(s)]
    matched_pref = [s for s in pref if has(s)]
    missing_req = [s for s in req if not has(s)]
    missing_pref = [s for s in pref if not has(s)]

    cand_quals = set(tk.find_qualifications(src))
    q_req = analysis.get("qualifications_required") or []
    q_gaps = [q for q in q_req if q not in cand_quals]
    q_pref_gaps = [q for q in analysis.get("qualifications_preferred") or [] if q not in cand_quals]

    yrs = tk.total_experience_years(profile.get("experience") or [])
    need = analysis.get("experience_years")
    exp_gap = bool(need and yrs + 0.25 < need)

    skill_score = (len(matched_req) / len(req)) if req else 0.7
    pref_score = (len(matched_pref) / len(pref)) if pref else 0.7
    qual_score = 1 - (len(q_gaps) / len(q_req)) if q_req else 1.0
    exp_score = 1.0 if not need else min(1.0, yrs / need)
    title_bonus = 0.0
    jt = (analysis.get("title") or "").lower()
    titles = [t.lower() for t in (profile.get("preferred_titles") or [])] + \
             [(e.get("title") or "").lower() for e in (profile.get("experience") or [])[:2]]
    if jt and any(w in jt for t in titles for w in t.split() if len(w) > 3 and w not in tk.STOPWORDS):
        title_bonus = 0.08
    score = 100 * min(1.0, 0.5 * skill_score + 0.12 * pref_score + 0.18 * qual_score + 0.2 * exp_score + title_bonus)

    flags = []
    for s in missing_req:
        flags.append(f"Required skill not evidenced in candidate record: {s}")
    for q in q_gaps:
        flags.append(f"Required qualification not held: {q}")
    if exp_gap:
        flags.append(f"JD asks for {need}+ years' experience; candidate record shows ~{yrs} years")
    ct = profile.get("employment_type")
    if ct and analysis.get("employment_type") in ("full_time", "part_time") and ct != "either" and ct != analysis["employment_type"]:
        flags.append(f"Employment type mismatch: candidate prefers {ct.replace('_', '-')}, job is {analysis['employment_type'].replace('_', '-')}")

    return {
        "score": round(score), "matched_skills": matched_req + matched_pref,
        "missing_required": missing_req, "missing_preferred": missing_pref,
        "qualification_gaps": q_gaps, "qualification_preferred_gaps": q_pref_gaps,
        "candidate_years": yrs, "required_years": need, "experience_gap": exp_gap, "flags": flags,
    }


# ---------------------------------------------------------------- resume tailoring
def _jd_terms(analysis: dict) -> set[str]:
    return {t.lower() for t in (analysis.get("required_skills") or []) + (analysis.get("preferred_skills") or [])
            + (analysis.get("keywords") or [])}


def display_skills(profile: dict, skills: list[str]) -> list[str]:
    """Show skills in the candidate's own casing ("Power BI", not the matcher's "power bi")."""
    canon = {tk.norm(x): x for x in profile.get("skills") or []}
    return [canon.get(tk.norm(s), s if any(ch.isupper() for ch in s) else s.title() if len(s) > 4 else s.upper()) for s in skills]


def build_summary(profile: dict, analysis: dict, match: dict) -> str:
    exp = profile.get("experience") or []
    yrs = tk.total_experience_years(exp)
    recent = exp[0] if exp else None
    top = [s for s in match.get("matched_skills", [])][:3] or [s for s in (profile.get("skills") or [])][:3]
    top = display_skills(profile, top)
    skills_phrase = ", ".join(top[:-1]) + (f" and {top[-1]}" if len(top) > 1 else (top[0] if top else ""))
    target = analysis.get("title") or "the role"
    if recent and yrs >= 1:
        yrs_txt = f"{int(yrs)}+ years'" if yrs >= 2 else "over a year's"
        s1 = f"{profile.get('headline') or recent.get('title')} with {yrs_txt} experience"
        s1 += f", bringing practical strengths in {skills_phrase}." if skills_phrase else "."
        s2 = f"Currently {recent.get('title')} at {recent.get('company')}." if tk.parse_date(recent.get("end"), True) >= date.today().replace(day=1) \
            else f"Most recently {recent.get('title')} at {recent.get('company')}."
    else:
        edu = (profile.get("education") or [{}])[0]
        lead = f"{edu.get('qualification')} graduate" if edu.get("qualification") else (profile.get("headline") or "Motivated candidate")
        if edu.get("institution"):
            lead += f" ({edu.get('institution')})"
        s1 = f"{lead} with a solid grounding in {skills_phrase}." if skills_phrase else f"{lead}."
        s2 = (f"Includes practical experience as {recent.get('title')} at {recent.get('company')}." if recent else "")
    s3 = f"Seeking {'an' if target[:1].lower() in 'aeiou' else 'a'} {target} position where these skills can add value from day one."
    return " ".join(p for p in (s1, s2, s3) if p)


def tailor_resume(profile: dict, analysis: dict, template: str = "modern") -> tuple[dict, dict]:
    match = match_candidate(profile, analysis)
    terms = _jd_terms(analysis)
    src = tk.candidate_source_text(profile).lower()
    req = [tk.norm(s) for s in analysis.get("required_skills") or []]
    pref = [tk.norm(s) for s in analysis.get("preferred_skills") or []]

    skills = list(dict.fromkeys(profile.get("skills") or []))
    lower_existing = {tk.norm(s) for s in skills}
    evidenced = [s for s in req + pref if s not in lower_existing and tk.contains_phrase(src, s)]

    def rank(s: str) -> tuple:
        n = tk.norm(s)
        return (0 if n in req else 1 if n in pref else 2 if n in terms else 3,)
    ordered = sorted(skills, key=rank) + [s.title() if s.islower() and len(s) > 3 else s.upper() if len(s) <= 3 else s for s in evidenced]
    ordered = ordered[:18]

    experience = []
    for i, e in enumerate(profile.get("experience") or []):
        bullets = list(e.get("bullets") or [])
        bullets = sorted(bullets, key=lambda b: -tk.overlap_score(b, terms))
        if i >= 3:
            bullets = bullets[:3]
        experience.append({**{k: e.get(k) for k in ("title", "company", "location", "start", "end")}, "bullets": bullets})

    certs = sorted(profile.get("certifications") or [], key=lambda c: -tk.overlap_score(c.get("name", ""), terms))

    content = {
        "header": {
            "name": profile.get("full_name"), "email": profile.get("email"), "phone": profile.get("phone"),
            "location": profile.get("location"), "headline": profile.get("headline") or (experience[0]["title"] if experience else ""),
        },
        "summary": build_summary(profile, analysis, match),
        "skills": ordered,
        "experience": experience,
        "education": profile.get("education") or [],
        "certifications": certs,
        "additional": _additional(profile, analysis),
    }
    match["evidenced_skills_added"] = evidenced
    return content, match


def _additional(profile: dict, analysis: dict) -> list[str]:
    out = []
    if profile.get("employment_type") == "part_time":
        out.append("Seeking part-time hours")
    src = tk.candidate_source_text(profile).lower()
    if "Full UK driving licence" in tk.find_qualifications(src):
        out.append("Full UK driving licence")
    return out


# ---------------------------------------------------------------- cover letter
def _as_first_person(bullet: str) -> str:
    b = bullet.strip().rstrip(".")
    if not b:
        return ""
    return "I " + b[0].lower() + b[1:]


def cover_letter(profile: dict, job: dict, analysis: dict) -> str:
    match = match_candidate(profile, analysis)
    exp = profile.get("experience") or []
    terms = _jd_terms(analysis)
    name = profile.get("full_name") or ""
    title = job.get("title") or analysis.get("title") or "the advertised role"
    company = job.get("company") or "your organisation"
    ref = f" (Ref: {job['job_reference']})" if job.get("job_reference") else ""
    yrs = tk.total_experience_years(exp)
    top = display_skills(profile, match["matched_skills"][:3] or (profile.get("skills") or [])[:3])
    skills_phrase = ", ".join(top[:-1]) + (f" and {top[-1]}" if len(top) > 1 else (top[0] if top else ""))

    contact = " | ".join(x for x in [profile.get("location"), profile.get("email"), profile.get("phone")] if x)
    paras = []
    if exp and yrs >= 1:
        art = "an" if (exp[0].get("title") or "")[:1].lower() in "aeiou" else "a"
        who = f"As {art} {exp[0].get('title')} with {int(yrs)}+ years' experience" if yrs >= 2 else f"As {art} {exp[0].get('title')}"
        paras.append(f"I am writing to apply for the {title} position at {company}{ref}. {who}, I believe my background"
                     + (f" in {skills_phrase}" if skills_phrase else "") + " aligns closely with what you are looking for.")
    else:
        edu = (profile.get("education") or [{}])[0]
        paras.append(f"I am writing to apply for the {title} position at {company}{ref}. "
                     + (f"Having completed my {edu.get('qualification')} at {edu.get('institution')}, " if edu.get("qualification") else "")
                     + (f"I have developed skills in {skills_phrase} that I am keen to apply in this role." if skills_phrase else "I am keen to build my career in this area."))
    if exp:
        e0 = exp[0]
        bl = sorted(e0.get("bullets") or [], key=lambda b: -tk.overlap_score(b, terms))[:2]
        is_current = tk.parse_date(e0.get("end"), True) >= date.today().replace(day=1)
        if bl:
            lead = f"In my {'current' if is_current else 'most recent'} role at {e0.get('company')}, "
            body = _as_first_person(bl[0]).replace("I ", "", 1)
            p = lead + "I " + body + "."
            if len(bl) > 1:
                p += " " + _as_first_person(bl[1]) + "."
            paras.append(p)
        if len(exp) > 1 and exp[1].get("bullets"):
            e1 = exp[1]
            b = sorted(e1["bullets"], key=lambda x: -tk.overlap_score(x, terms))[0]
            paras.append(f"Previously, as {e1.get('title')} at {e1.get('company')}, " + _as_first_person(b) + ".")
    quals = [e.get("qualification") for e in profile.get("education") or [] if e.get("qualification")]
    certs = [c.get("name") for c in profile.get("certifications") or [] if c.get("name")]
    rel_certs = sorted(certs, key=lambda c: -tk.overlap_score(c, terms))[:2]
    if (quals and exp) or rel_certs:
        s = "I also hold " + (f"a {quals[0]}" if quals and exp else "")
        if rel_certs:
            s += (" and " if quals and exp else "") + " and ".join(rel_certs)
        paras.append(s + ".")
    paras.append(f"I would welcome the opportunity to discuss how I could contribute to {company}. "
                 "Thank you for taking the time to consider my application.")

    today = date.today().strftime("%-d %B %Y")
    return "\n\n".join([
        f"{name}\n{contact}", today, f"Hiring Manager\n{company}", f"Re: Application for {title}{ref}",
        "Dear Hiring Manager,", *paras, f"Yours faithfully,\n\n{name}",
    ])


# ---------------------------------------------------------------- application answers
STANDARD_QUESTIONS = [
    "Do you have the right to work in the UK?",
    "Will you now or in the future require visa sponsorship?",
    "What is your notice period?",
    "What are your salary expectations?",
    "Why are you interested in this role?",
    "Briefly describe your relevant experience.",
]

NEEDS = "[NEEDS CANDIDATE CONFIRMATION]"


def draft_answers(profile: dict, job: dict, analysis: dict, questions: list[str] | None = None) -> list[dict]:
    qs = questions or STANDARD_QUESTIONS
    match = match_candidate(profile, analysis)
    exp = profile.get("experience") or []
    wa = (profile.get("work_authorisation") or "").strip()
    out = []
    for q in qs:
        ql = q.lower()
        ans, source = NEEDS, "needs_confirmation"
        if "sponsor" in ql:
            if re.search(r"(no|not|without)\b.{0,20}sponsor", wa.lower()):
                ans, source = "No – I do not require visa sponsorship.", "candidate_profile"
            elif "sponsor" in wa.lower():
                ans, source = wa, "candidate_profile"
        elif "right to work" in ql or "eligible to work" in ql:
            if wa:
                ans, source = wa, "candidate_profile"
        elif "notice" in ql:
            if profile.get("notice_period"):
                ans, source = profile["notice_period"], "candidate_profile"
        elif "salary" in ql:
            if profile.get("desired_salary"):
                ans, source = profile["desired_salary"], "candidate_profile"
        elif "why" in ql and ("role" in ql or "interested" in ql or "apply" in ql):
            sk = ", ".join(match["matched_skills"][:3])
            ans = (f"The {job.get('title')} role at {job.get('company')} is a strong fit for my experience"
                   + (f" in {sk}" if sk else "") + ". I am keen to apply these skills in a role that matches my career goals.")
            source = "generated_from_profile"
        elif "experience" in ql or "background" in ql:
            if exp:
                e = exp[0]
                b = (e.get("bullets") or [""])[0]
                ans = f"I am {'currently' if (e.get('end') or '').lower() in ('present', 'current') else 'most recently'} {e.get('title')} at {e.get('company')}. {b}".strip()
                source = "generated_from_profile"
        out.append({"question": q, "answer": ans, "source": source, "verified": source == "candidate_profile"})
    return out


# ---------------------------------------------------------------- resume parsing
SECTION_RX = {
    "summary": re.compile(r"^(profile|personal profile|professional summary|summary|about me|personal statement)\b", re.I),
    "experience": re.compile(r"^(experience|work experience|employment|employment history|work history|professional experience|career history)\b", re.I),
    "education": re.compile(r"^(education|education and qualifications|academic)\b", re.I),
    "skills": re.compile(r"^(skills|key skills|technical skills|core skills|competencies|core competencies)\b", re.I),
    "certifications": re.compile(r"^(certifications?|certificates|qualifications|training|licences|licenses)\b", re.I),
}
DATE_RANGE = re.compile(
    r"((?:[A-Za-z]{3,9}\.?\s+)?\d{4}|\d{1,2}/\d{4})\s*(?:-|–|—|to)\s*((?:[A-Za-z]{3,9}\.?\s+)?\d{4}|\d{1,2}/\d{4}|present|current|now|date)",
    re.I)


def parse_resume_text(text: str) -> dict:
    lines = [l.strip() for l in (text or "").splitlines()]
    nonempty = [l for l in lines if l]
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text or "")
    phone = re.search(r"(\+44\s?\d{2,4}|\(?0\d{2,4}\)?)[\s\d]{6,12}\d", text or "")
    name = nonempty[0] if nonempty else ""
    if email and email.group(0) in name:
        name = ""
    sections: dict[str, list[str]] = {k: [] for k in SECTION_RX}
    current = None
    for l in lines:
        hdr = l.rstrip(":").strip()
        hit = next((k for k, rx in SECTION_RX.items() if rx.match(hdr) and len(hdr) < 45), None)
        if hit:
            current = hit
            continue
        if current and l:
            sections[current].append(l)

    experience = []
    cur = None
    for l in sections["experience"]:
        m = DATE_RANGE.search(l)
        if m:
            head = DATE_RANGE.sub("", l).strip(" |,–-")
            title, company = head, ""
            for sep in (" at ", " | ", " – ", " - ", ", "):
                if sep in head:
                    title, company = [x.strip() for x in head.split(sep, 1)]
                    break
            if not head and cur and not cur["bullets"]:
                cur["start"], cur["end"] = m.group(1), m.group(2).title()
                continue
            cur = {"title": title, "company": company, "location": "", "start": m.group(1), "end": m.group(2).title(), "bullets": []}
            experience.append(cur)
        elif cur:
            b = l.lstrip("•*-–· ").strip()
            if l[:1] in "•*-–·" or len(b) > 40:
                cur["bullets"].append(b)
            elif not cur["company"]:
                cur["company"] = b
            elif not cur["location"]:
                cur["location"] = b

    education = []
    for l in sections["education"]:
        m = DATE_RANGE.search(l) or re.search(r"(\d{4})", l)
        clean = DATE_RANGE.sub("", l).strip(" |,–-")
        if not clean:
            continue
        parts = re.split(r"\s+(?:at|–|-|\|)\s+|,\s*", clean, maxsplit=1)
        education.append({
            "qualification": parts[0], "institution": parts[1] if len(parts) > 1 else "",
            "start": m.group(1) if m and m.lastindex and m.lastindex >= 2 else "",
            "end": (m.group(2) if m and m.lastindex and m.lastindex >= 2 else (m.group(1) if m else "")),
            "grade": "",
        })

    skills_raw = " , ".join(sections["skills"])
    skills = [s.strip(" •*-–·") for s in re.split(r"[,;|•\n]", skills_raw) if 1 < len(s.strip(" •*-–·")) < 40]
    if not skills:
        skills = [s.title() if len(s) > 3 else s.upper() for s in tk.find_skills(text)]

    certs = []
    for l in sections["certifications"]:
        y = re.search(r"(19|20)\d{2}", l)
        n = re.sub(r"\(?(19|20)\d{2}\)?", "", l).strip(" •*-–·,|")
        if n:
            certs.append({"name": n, "issuer": "", "year": y.group(0) if y else ""})

    out = {
        "full_name": name, "email": email.group(0) if email else "", "phone": phone.group(0).strip() if phone else "",
        "profile_summary": " ".join(sections["summary"])[:1500], "experience": experience, "education": education,
        "skills": list(dict.fromkeys(skills))[:40], "certifications": certs,
    }
    return enrich_parsed(out, text)


_POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b")
_WORK_AUTH = re.compile(
    r"([^\n.]*\b(right to work in the uk|british citizen|settled status|pre-settled status|indefinite leave to remain|"
    r"skilled worker visa|graduate visa|student visa|full right to work|eligible to work in the uk)\b[^\n.]*)", re.I)
_NOTICE = re.compile(r"(?:notice period|notice)\s*[:\-]?\s*([^\n.;|]{1,40})|(available immediately|immediate start)", re.I)
_PT_WANTED = re.compile(r"(seeking|looking for|available for|interested in|open to)[^.\n]{0,50}part[- ]time", re.I)


def enrich_parsed(p: dict, text: str) -> dict:
    """Fill location, headline, preferences and similar fields that can be read from the CV. Only fills blanks."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    head = lines[:15]
    if not p.get("location"):
        loc = ""
        for l in head:
            m = next((c for c in tk.UK_LOCATIONS if c != "Remote" and re.search(r"\b" + re.escape(c) + r"\b", l, re.I)), None)
            if m:
                loc = m
                break
        p["location"] = loc
    if not p.get("headline"):
        hl = ""
        for l in head[1:6]:
            if "@" in l or re.search(r"\d{5,}", l) or len(l) > 80 or SECTION_RX["summary"].match(l):
                continue
            if _POSTCODE.search(l) or any(re.search(r"\b" + re.escape(c) + r"\b", l, re.I) for c in tk.UK_LOCATIONS):
                continue
            hl = l
            break
        if not hl and p.get("experience"):
            hl = p["experience"][0].get("title") or ""
        p["headline"] = hl
    if not p.get("preferred_titles"):
        titles = [t for t in (p.get("headline"), (p.get("experience") or [{}])[0].get("title")) if t]
        p["preferred_titles"] = list(dict.fromkeys(titles))[:2]
    if not p.get("preferred_locations"):
        p["preferred_locations"] = [p["location"]] if p.get("location") else []
    if not p.get("work_authorisation"):
        m = _WORK_AUTH.search(text or "")
        p["work_authorisation"] = m.group(1).strip()[:200] if m else ""
    if not p.get("notice_period"):
        m = _NOTICE.search(text or "")
        p["notice_period"] = ((m.group(1) or m.group(2)).strip() if m else "")[:60]
    if not p.get("employment_type"):
        p["employment_type"] = "part_time" if _PT_WANTED.search(text or "") else ""
    return p
