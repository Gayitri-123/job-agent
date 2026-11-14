"""Fabrication guard.

Every generated resume (AI or local) passes through `guard_resume` before it is saved. The guard
enforces that factual content can only come from the candidate record:

* contact details, employers, job titles, dates, education and certifications are forced back to
  the source values; anything not in the source is removed;
* skills must exist in the candidate's skills list or be literally evidenced in their record;
* any number (%, £, counts, years) in a rewritten bullet or summary must exist in the source,
  otherwise the original wording is restored;
* claims of degrees the candidate does not hold are removed from the summary.

Every intervention is recorded as a warning shown to the executive.
"""
import re

from . import textkit as tk

DEGREE_WORDS = re.compile(r"\b(bachelor'?s?|bsc|b\.sc|master'?s|msc|mba|phd|doctorate|degree)\b", re.I)
# A claimed degree level must match a level the candidate actually holds (a BSc does not license "PhD").
DEGREE_LEVELS = {
    "doctorate": re.compile(r"\b(phd|dphil|doctorate|doctoral)\b", re.I),
    "master's degree": re.compile(r"\b(master'?s?|msc|m\.sc|mba|meng|mres|llm)\b", re.I),
    "bachelor's degree": re.compile(r"\b(bachelor'?s?|bsc|b\.sc|beng|llb|ba \(hons\)|ba hons)\b", re.I),
}
# Named credentials / registrations commonly demanded by UK JDs.
CREDENTIALS = re.compile(
    r"\b(acca|cima|aca|aat|cipd|cipfa|prince2|pmp|apm|nmc|hcpc|gmc|gphc|cscs|sia|itil|comptia|ccna|cissp|cisa|"
    r"chartered|enhanced dbs|qts|ielts|cfa|ceng|rics|nebosh|iosh|forklift licen[cs]e|hgv|cpc)\b", re.I)
INSTITUTION = re.compile(r"\b(university of [a-z]+(?: [a-z]+)?|[a-z]+ university|oxford|cambridge|imperial college|lse|ucl)\b", re.I)


def claim_warnings(text: str, profile: dict) -> list[str]:
    """Qualifications, credentials and institutions named in free text must exist in the candidate record."""
    if not text:
        return []
    src = tk.candidate_source_text(profile).lower()
    quals = " ".join(f"{e.get('qualification', '')} {e.get('institution', '')}" for e in profile.get("education") or []).lower()
    out = []
    for level, rx in DEGREE_LEVELS.items():
        m = rx.search(text)
        if m and not rx.search(quals):
            out.append(f"Claims a {level} ('{m.group(0)}') that is not in the candidate's education record.")
    for m in {m.group(0) for m in CREDENTIALS.finditer(text)}:
        if not tk.contains_phrase(src, m.lower()):
            out.append(f"Mentions '{m}', which is not evidenced in the candidate record.")
    for m in {m.group(0) for m in INSTITUTION.finditer(text)}:
        if m.lower() not in src:
            out.append(f"Names institution '{m}', which is not in the candidate record.")
    return out


def _key(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _best_source_bullet(bullet: str, sources: list[str]) -> str | None:
    bt = set(tk.tokens(bullet))
    best, best_score = None, 0.0
    for s in sources:
        st = set(tk.tokens(s))
        if not st:
            continue
        sc = len(bt & st) / len(bt | st)
        if sc > best_score:
            best, best_score = s, sc
    return best


def guard_resume(content: dict, profile: dict, fallback_summary: str) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    src_text = tk.candidate_source_text(profile)
    src_lower = src_text.lower()
    src_numbers = tk.numbers_in(src_text)
    yrs = tk.total_experience_years(profile.get("experience") or [])
    allowed_numbers = src_numbers | {str(int(yrs)), str(int(yrs) + 0)} | {str(i) for i in range(0, int(yrs) + 1)}

    out: dict = {}
    # header — always from source
    src_titles = [e.get("title") for e in profile.get("experience") or [] if e.get("title")]
    headline = (content.get("header") or {}).get("headline") or ""
    if headline and _key(headline) not in {_key(profile.get("headline"))} | {_key(t) for t in src_titles}:
        if not any(_key(t) and _key(t) in _key(headline) for t in src_titles + [profile.get("headline") or ""]):
            warnings.append(f"Headline '{headline}' is not a title the candidate has held — replaced.")
            headline = profile.get("headline") or (src_titles[0] if src_titles else "")
    out["header"] = {
        "name": profile.get("full_name"), "email": profile.get("email"), "phone": profile.get("phone"),
        "location": profile.get("location"), "headline": headline or profile.get("headline") or (src_titles[0] if src_titles else ""),
    }

    # summary
    summary = content.get("summary") or ""
    bad_nums = tk.numbers_in(summary) - allowed_numbers
    has_degree = bool(DEGREE_WORDS.search(" ".join(e.get("qualification", "") for e in profile.get("education") or [])))
    if bad_nums:
        warnings.append(f"Summary contained figures not in the candidate record ({', '.join(sorted(bad_nums))}) — replaced with a verified summary.")
        summary = fallback_summary
    elif DEGREE_WORDS.search(summary) and not has_degree:
        warnings.append("Summary referenced a degree the candidate does not hold — replaced with a verified summary.")
        summary = fallback_summary
    elif claims := claim_warnings(summary, profile):
        warnings.extend(c + " Summary replaced with a verified summary." for c in claims)
        summary = fallback_summary
    out["summary"] = summary

    # skills
    cand_skills = {tk.norm(s) for s in profile.get("skills") or []}
    skills = []
    for s in content.get("skills") or []:
        n = tk.norm(s)
        if n in cand_skills or tk.contains_phrase(src_lower, n):
            if n not in {tk.norm(x) for x in skills}:
                skills.append(s)
        else:
            warnings.append(f"Removed skill not evidenced in candidate record: '{s}'.")
    out["skills"] = skills

    # experience
    src_exp = profile.get("experience") or []
    used = set()
    exp_out = []
    for e in content.get("experience") or []:
        idx = next((i for i, s in enumerate(src_exp) if i not in used and _key(s.get("company")) == _key(e.get("company"))
                    and (_key(s.get("title")) == _key(e.get("title")) or _key(s.get("title")) in _key(e.get("title")) or _key(e.get("title")) in _key(s.get("title")))), None)
        if idx is None:
            idx = next((i for i, s in enumerate(src_exp) if i not in used and _key(s.get("company")) == _key(e.get("company"))), None)
        if idx is None:
            warnings.append(f"Removed role not in candidate history: '{e.get('title')}' at '{e.get('company')}'.")
            continue
        used.add(idx)
        s = src_exp[idx]
        src_bullets = s.get("bullets") or []
        role_nums = tk.numbers_in(" ".join(src_bullets))
        bullets = []
        for b in e.get("bullets") or []:
            extra = tk.numbers_in(b) - role_nums
            if extra:
                orig = _best_source_bullet(b, src_bullets)
                warnings.append(f"{s.get('company')}: bullet introduced figures not in the source ({', '.join(sorted(extra))}) — original wording restored.")
                if orig and orig not in bullets:
                    bullets.append(orig)
            elif b not in bullets:
                bullets.append(b)
        exp_out.append({"title": s.get("title"), "company": s.get("company"), "location": s.get("location"),
                        "start": s.get("start"), "end": s.get("end"), "bullets": bullets or src_bullets[:3]})
    for i, s in enumerate(src_exp):
        if i not in used:
            warnings.append(f"Restored omitted role to avoid an unexplained gap: {s.get('title')} at {s.get('company')}.")
            exp_out.append({k: s.get(k) for k in ("title", "company", "location", "start", "end")} | {"bullets": (s.get("bullets") or [])[:3]})
    # keep reverse-chronological order of the source
    order = {_key(s.get("company")) + _key(s.get("start")): i for i, s in enumerate(src_exp)}
    exp_out.sort(key=lambda e: order.get(_key(e.get("company")) + _key(e.get("start")), 999))
    out["experience"] = exp_out

    # education & certifications — source only, allow reordering
    def restrict(items, src_items, label, keyf):
        src_map = {keyf(x): x for x in src_items}
        res = []
        for it in items or []:
            k = keyf(it)
            if k in src_map:
                res.append(src_map.pop(k))
            else:
                warnings.append(f"Removed {label} not in candidate record: '{it.get('qualification') or it.get('name')}'.")
        return res + list(src_map.values())
    out["education"] = restrict(content.get("education"), profile.get("education") or [], "education entry",
                                lambda x: _key(x.get("qualification")) + _key(x.get("institution")))
    out["certifications"] = restrict(content.get("certifications"), profile.get("certifications") or [], "certification",
                                     lambda x: _key(x.get("name")))
    # additional lines must be evidenced
    add = []
    for a in content.get("additional") or []:
        if a == "Seeking part-time hours" or tk.contains_phrase(src_lower, a.lower()) or all(
                tk.contains_phrase(src_lower, w) for w in tk.tokens(a)):
            add.append(a)
        else:
            warnings.append(f"Removed unverified additional information: '{a}'.")
    out["additional"] = add
    return out, warnings


def guard_text_numbers(text: str, profile: dict, extra_allowed: str = "") -> list[str]:
    """Flag figures in free text (cover letters / answers) that do not appear in the candidate record."""
    src = tk.candidate_source_text(profile)
    yrs = int(tk.total_experience_years(profile.get("experience") or []))
    allowed = tk.numbers_in(src) | tk.numbers_in(extra_allowed) | tk.numbers_in(profile.get("phone") or "") \
        | {str(i) for i in range(0, yrs + 1)}
    # dates in the letter header are fine
    body = re.sub(r"\b\d{1,2} [A-Z][a-z]+ \d{4}\b", "", text)
    bad = tk.numbers_in(body) - allowed
    return [f"Figure '{n}' does not appear in the candidate record — verify before sending." for n in sorted(bad)] \
        + [c + " Verify before sending." for c in claim_warnings(text, profile)]
