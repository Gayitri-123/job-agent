"""Shared text utilities: skill vocabulary, normalisation, date maths, phrase matching."""
import re
from datetime import date
from functools import lru_cache

SKILL_VOCAB = [
    # software / data / IT
    "python", "java", "javascript", "typescript", "c#", "c++", "go", "rust", "php", "ruby", "kotlin", "swift",
    "sql", "postgresql", "mysql", "sql server", "mongodb", "redis", "nosql", "react", "next.js", "angular",
    "vue", "node.js", "django", "fastapi", "flask", "spring boot", ".net", "asp.net", "html", "css", "tailwind",
    "rest apis", "graphql", "microservices", "docker", "kubernetes", "terraform", "aws", "azure", "gcp",
    "ci/cd", "github actions", "jenkins", "git", "linux", "agile", "scrum", "kanban", "jira", "tdd",
    "unit testing", "selenium", "cypress", "devops", "machine learning", "deep learning", "nlp", "llms",
    "pandas", "numpy", "scikit-learn", "pytorch", "tensorflow", "power bi", "tableau", "looker", "excel",
    "advanced excel", "vba", "data analysis", "data visualisation", "data modelling", "etl", "dbt",
    "airflow", "spark", "snowflake", "databricks", "statistics", "r", "a/b testing", "google analytics",
    "it support", "active directory", "office 365", "networking", "itil", "cyber security", "servicenow",
    # business / finance / admin
    "stakeholder management", "project management", "prince2", "budgeting", "forecasting",
    "financial reporting", "management accounts", "month-end close", "reconciliations", "accounts payable",
    "accounts receivable", "payroll", "vat returns", "sage", "xero", "quickbooks", "sap", "ifrs",
    "audit", "risk management", "compliance", "aml", "kyc", "procurement", "supply chain", "logistics",
    "inventory management", "crm", "salesforce", "hubspot", "b2b sales", "account management",
    "business development", "lead generation", "negotiation", "customer service", "complaint handling",
    "data entry", "administration", "diary management", "minute taking", "microsoft office", "recruitment",
    "onboarding", "employee relations", "hr administration", "cipd",
    # marketing / creative
    "digital marketing", "seo", "ppc", "google ads", "social media", "content writing", "copywriting",
    "email marketing", "mailchimp", "brand management", "market research", "adobe creative suite",
    "photoshop", "figma", "ux design", "ui design", "wordpress",
    # health & social care / education
    "personal care", "medication administration", "care planning", "safeguarding", "dementia care",
    "manual handling", "infection control", "first aid", "patient care", "clinical assessment",
    "wound care", "phlebotomy", "nmc registration", "care certificate", "dbs", "send",
    "behaviour management", "lesson planning", "classroom support", "phonics", "eyfs",
    # operations / warehouse / retail / hospitality
    "forklift", "counterbalance forklift", "reach truck", "picking and packing", "stock control",
    "warehouse operations", "health and safety", "food hygiene", "cash handling", "visual merchandising",
    "retail sales", "till operation", "team leadership", "line management", "coaching", "rota planning",
    "kpi reporting", "lean", "six sigma", "continuous improvement", "driving licence",
    # soft skills (only matched when stated explicitly)
    "communication", "teamwork", "problem solving", "time management", "attention to detail",
    "presentation skills", "report writing", "multitasking",
]

SYNONYMS = {
    "js": "javascript", "ts": "typescript", "postgres": "postgresql", "nodejs": "node.js", "node": "node.js",
    "reactjs": "react", "react.js": "react", "nextjs": "next.js", "k8s": "kubernetes", "ms excel": "excel",
    "microsoft excel": "excel", "powerbi": "power bi", "amazon web services": "aws", "microsoft azure": "azure",
    "google cloud": "gcp", "ml": "machine learning", "sklearn": "scikit-learn", "ms office": "microsoft office",
    "customer services": "customer service", "data visualization": "data visualisation",
    "data modeling": "data modelling", "fork lift": "forklift", "flt": "forklift", "ci cd": "ci/cd",
    "rest api": "rest apis", "restful apis": "rest apis", "full uk driving licence": "driving licence",
    "uk driving licence": "driving licence", "driving license": "driving licence", "seo optimisation": "seo",
    "special educational needs": "send", "stakeholder engagement": "stakeholder management",
}

# Qualifications / credentials: (label, regex applied to lowercased text)
QUALIFICATION_PATTERNS = [
    ("Bachelor's degree", r"\b(bachelor'?s?|bsc|b\.sc|ba hons|ba \(hons\)|beng|undergraduate degree|degree in|degree-level|degree level|honours degree|2:1|2\.1 degree|first class)\b"),
    ("Master's degree", r"\b(master'?s|msc|m\.sc|ma in|meng|mba|postgraduate degree)\b"),
    ("PhD", r"\b(phd|doctorate)\b"),
    ("A-levels", r"\ba[- ]levels?\b"),
    ("GCSE English & Maths", r"\bgcses?\b"),
    ("NVQ / Diploma in Health & Social Care", r"\b(nvq|qcf|rqf)\b.*\b(level [23]|care)\b|\bdiploma in health and social care\b"),
    ("ACCA", r"\bacca\b"), ("ACA", r"\baca\b"), ("CIMA", r"\bcima\b"), ("AAT", r"\baat\b"),
    ("CIPD", r"\bcipd\b"), ("PRINCE2", r"\bprince ?2\b"), ("PMP", r"\bpmp\b"),
    ("CSCS card", r"\bcscs\b"), ("SIA licence", r"\bsia\b"), ("NMC registration", r"\bnmc\b"),
    ("Enhanced DBS", r"\bdbs\b"), ("Care Certificate", r"\bcare certificate\b"),
    ("HGV / C+E licence", r"\b(hgv|class 1|c\+e|cpc)\b"), ("Forklift licence", r"\b(forklift|flt|counterbalance|reach truck) (licen[cs]e|certificat)"),
    ("Full UK driving licence", r"\b(full uk driving licen[cs]e|full driving licen[cs]e|clean driving licen[cs]e|uk driving licen[cs]e)\b"),
    ("QTS", r"\b(qts|qualified teacher status)\b"), ("First Aid certificate", r"\bfirst aid (certificate|trained|qualified|at work)\b"),
    ("Food Hygiene certificate", r"\b(food hygiene|food safety) (certificate|level)\b"),
    ("IOSH", r"\biosh\b"), ("NEBOSH", r"\bnebosh\b"), ("AWS certification", r"\baws certified\b"),
    ("Azure certification", r"\b(az-\d{3}|azure (fundamentals|administrator|developer) )"),
    ("CompTIA", r"\bcomptia\b"), ("ITIL", r"\bitil\b"), ("Scrum certification", r"\b(csm|psm|certified scrummaster|scrum master certification)\b"),
]

STOPWORDS = set("""a about above after again against all also am an and any are as at be because been before being
below between both but by can could did do does doing down during each few for from further had has have having he
her here hers herself him himself his how i if in into is it its itself just me more most my myself no nor not now
of off on once only or other our ours ourselves out over own same she should so some such than that the their
theirs them themselves then there these they this those through to too under until up very was we were what when
where which while who whom why will with would you your yours yourself yourselves role team work working within
across ability able including include includes join us our we'll you'll you’ll we’re etc using use well new strong
excellent good great experience experienced required requirements essential desirable must ideally candidate
candidates applicant successful company job position responsibilities duties key skills skill knowledge years year
per day week month salary hours full part time based office remote hybrid opportunity apply application please
looking seeking help support ensure provide make take within across need needs want offer benefits package uk
""".split())

UK_LOCATIONS = [
    "London", "Manchester", "Birmingham", "Leeds", "Glasgow", "Edinburgh", "Liverpool", "Bristol", "Sheffield",
    "Newcastle", "Nottingham", "Leicester", "Cardiff", "Belfast", "Southampton", "Brighton", "Reading", "Oxford",
    "Cambridge", "Milton Keynes", "Coventry", "Bradford", "York", "Aberdeen", "Exeter", "Norwich", "Swansea",
    "Plymouth", "Derby", "Wolverhampton", "Stoke-on-Trent", "Luton", "Slough", "Peterborough", "Remote",
]

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def norm(s: str) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip().lower())
    return SYNONYMS.get(s, s)


_REVERSE_SYN: dict[str, list[str]] = {}
for _k, _v in SYNONYMS.items():
    _REVERSE_SYN.setdefault(_v, []).append(_k)


@lru_cache(maxsize=4096)
def phrase_regex(phrase: str) -> re.Pattern:
    alts = [phrase.lower()] + _REVERSE_SYN.get(phrase.lower(), [])
    return re.compile(r"(?<![\w+#])(?:" + "|".join(re.escape(a) for a in alts) + r")(?![\w+#])")


def contains_phrase(text_lower: str, phrase: str) -> bool:
    """Whole-phrase match, including known synonyms (e.g. 'postgres' matches 'postgresql')."""
    return bool(phrase_regex(phrase.lower()).search(text_lower))


def find_skills(text: str, extra_vocab: list[str] | None = None) -> list[str]:
    t = (text or "").lower()
    found: list[str] = []
    vocab = list(SKILL_VOCAB) + [norm(v) for v in (extra_vocab or [])]
    for s in vocab:
        if s and s not in found and contains_phrase(t, s):
            found.append(s)
    # drop generic terms subsumed by more specific ones
    if "advanced excel" in found and "excel" in found:
        found.remove("excel")
    if "counterbalance forklift" in found and "forklift" in found:
        found.remove("forklift")
    return found


def find_qualifications(text: str) -> list[str]:
    t = (text or "").lower()
    return [label for label, rx in QUALIFICATION_PATTERNS if re.search(rx, t)]


def parse_date(s: str | None, default_today: bool = False) -> date | None:
    if not s:
        return date.today() if default_today else None
    t = s.strip().lower()
    if t in ("present", "current", "now", "ongoing", "to date", "date"):
        return date.today()
    m = re.match(r"(\d{4})-(\d{1,2})", t)
    if m:
        return date(int(m.group(1)), max(1, min(12, int(m.group(2)))), 1)
    m = re.match(r"([a-z]{3})[a-z]*\.?\s+(\d{4})", t)
    if m and m.group(1) in MONTHS:
        return date(int(m.group(2)), MONTHS[m.group(1)], 1)
    m = re.match(r"(\d{1,2})/(\d{4})", t)
    if m:
        return date(int(m.group(2)), max(1, min(12, int(m.group(1)))), 1)
    m = re.search(r"(\d{4})", t)
    if m:
        return date(int(m.group(1)), 1, 1)
    return date.today() if default_today else None


def total_experience_years(experience: list[dict]) -> float:
    spans = []
    for e in experience or []:
        a = parse_date(e.get("start"))
        b = parse_date(e.get("end"), default_today=True)
        if a and b and b >= a:
            spans.append((a, b))
    spans.sort()
    merged: list[list[date]] = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    days = sum((b - a).days for a, b in merged)
    return round(days / 365.25, 1)


def numbers_in(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")}


def tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z+#./-]{2,}", (text or "").lower()) if w not in STOPWORDS]


def overlap_score(text: str, terms: set[str]) -> int:
    t = (text or "").lower()
    return sum(1 for term in terms if term and contains_phrase(t, term))


def candidate_source_text(profile: dict) -> str:
    parts = [profile.get("headline") or "", profile.get("summary") or "", " ".join(profile.get("skills") or [])]
    for e in profile.get("experience") or []:
        parts += [e.get("title", ""), e.get("company", ""), " ".join(e.get("bullets") or [])]
    for ed in profile.get("education") or []:
        parts += [ed.get("qualification", ""), ed.get("institution", ""), ed.get("grade", "") or ""]
    for c in profile.get("certifications") or []:
        parts += [c.get("name", ""), c.get("issuer", "") or ""]
    parts.append(profile.get("work_authorisation") or "")
    parts.append(profile.get("raw_resume_text") or "")
    return "\n".join(p for p in parts if p)
