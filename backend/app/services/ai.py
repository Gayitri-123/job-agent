"""AI facade. Uses OpenAI when OPENAI_API_KEY is set, otherwise the local engine.

All resume output goes through the fabrication guard regardless of engine, and all calls are
metered into the ai_usage table for cost reporting.
"""
import json
import logging
import re
from datetime import datetime

from sqlalchemy.orm import Session

from ..config import get_settings
from ..deps import get_setting
from sqlalchemy import func, select

from ..models import AIUsage, AuditLog
from .audit import audit
from . import local_engine as local
from .guard import guard_resume, guard_text_numbers

log = logging.getLogger("jobagent.ai")
settings = get_settings()

SYSTEM_RULES = """You are an expert UK recruitment consultant and CV writer working for a recruitment agency.
ABSOLUTE RULES:
- Use ONLY facts present in the CANDIDATE JSON. Never invent or embellish degrees, skills, employers, job titles,
  dates, certifications, metrics, figures or achievements.
- You may reorder, select, and rephrase existing facts for clarity and relevance to the job description, using UK
  English spelling and professional UK CV conventions (no photo, no date of birth, no marital status).
- If the job requires something the candidate does not have, DO NOT add it. List it in "gaps" instead.
- Keep every employer, job title and date exactly as given.
- Output valid JSON only."""


def provider() -> str:
    url = (settings.openai_base_url or "").lower()
    if not url or "api.openai.com" in url:
        return "openai"
    if "openrouter.ai" in url:
        return "openrouter"
    if ":11434" in url or "ollama" in url:
        return "ollama"
    return "custom"


PROVIDER_NAMES = {"openai": "OpenAI", "openrouter": "OpenRouter", "ollama": "Ollama", "custom": "The AI provider"}


class BudgetExceeded(Exception):
    pass


def month_cost(db: Session) -> float:
    start = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return float(db.scalar(select(func.coalesce(func.sum(AIUsage.cost_usd), 0.0)).where(AIUsage.created_at >= start)) or 0.0)


def budget_check(db: Session | None) -> None:
    """Refuse paid AI calls once this month's recorded cost reaches the admin budget (0 = no cap)."""
    if db is None:
        return
    budget = float(get_setting(db, "monthly_ai_budget_usd") or 0)
    if budget > 0:
        spent = month_cost(db)
        if spent >= budget:
            raise BudgetExceeded(f"Monthly AI budget of ${budget:,.2f} reached (${spent:,.2f} recorded this month) — "
                                 "AI calls are paused until next month or until a Super Admin raises the budget in Settings.")


def parse_json(text: str) -> dict:
    """Models without strict JSON mode sometimes wrap output in ``` fences or add prose."""
    text = (text or "").strip()
    try:
        return json.loads(text or "{}")
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise ValueError("AI response was not valid JSON")
        return json.loads(m.group(0))


def explain_error(e: Exception) -> str:
    """Plain-English reason an AI call failed (shown to executives and admins)."""
    if isinstance(e, BudgetExceeded):
        return str(e)
    name = PROVIDER_NAMES[provider()]
    msg = str(e)
    code = getattr(e, "status_code", None)
    if code == 402 or (code == 429 and ("credit" in msg.lower() or "quota" in msg.lower())):
        return f"{name} account has no credits remaining — add credits in the {name} billing settings."
    if code == 429:
        return f"{name} rate limit reached (free tiers allow few requests per day) — try again later."
    if code == 401:
        return f"{name} rejected the API key — check OPENAI_API_KEY."
    if code == 404:
        return f"Model '{settings.openai_model}' is not available on {name} — check OPENAI_MODEL."
    if code and code >= 500:
        return f"{name} service error — try again shortly."
    if isinstance(e, (ValueError, json.JSONDecodeError)):
        return f"{name} returned output that could not be read as JSON — try again, or use a stronger model."
    return f"{name} request failed: {msg[:160]}"


def ai_status(db: Session) -> dict:
    """'local' = no key; 'ok' = last OpenAI attempt succeeded (or none yet); 'degraded' = last attempt fell back."""
    engine = AIService(None).engine
    if not settings.openai_api_key:
        return {"engine": engine, "status": "local", "last_error": None, "last_error_at": None}
    fail = db.scalar(select(AuditLog).where(AuditLog.action == "ai.fallback").order_by(AuditLog.id.desc()).limit(1))
    ok = db.scalar(select(AIUsage).where(AIUsage.model == settings.openai_model).order_by(AIUsage.id.desc()).limit(1))
    degraded = bool(fail and (not ok or fail.created_at > ok.created_at))
    return {"engine": engine, "status": "degraded" if degraded else "ok",
            "last_error": fail.summary if degraded else None,
            "last_error_at": fail.created_at.isoformat() + "Z" if degraded else None}


def _should_redact() -> bool:
    return bool(settings.redact_pii_for_ai and provider() != "ollama")


def _ai_safe_profile(profile: dict) -> dict:
    skip = {"raw_resume_text", "work_authorisation"}
    if _should_redact():
        skip |= {"email", "phone"}
    out = {k: v for k, v in profile.items() if k not in skip}
    if _should_redact() and out.get("full_name"):
        out["full_name"] = "[CANDIDATE_NAME]"
    return out


def _unredact(text: str, profile: dict) -> str:
    return re.sub(r"\[CANDIDATE_NAME\]", profile.get("full_name") or "", text, flags=re.I)


class AIService:
    def __init__(self, db: Session | None, user_id: int | None = None):
        self.db = db
        self.user_id = user_id
        self.client = None
        if settings.openai_api_key:
            from openai import OpenAI
            headers = {"X-Title": "Job Agent"} if provider() == "openrouter" else None
            self.client = OpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url or None,
                                 default_headers=headers, timeout=90, max_retries=1)

    @property
    def engine(self) -> str:
        return f"{provider()}:{settings.openai_model}" if self.client else local.ENGINE_NAME

    # ------------------------------------------------------------------ internals
    def _fallback(self, op: str, e: Exception) -> str:
        reason = explain_error(e)
        log.warning("AI %s failed, using local engine: %s", op, e)
        if self.db:
            audit(self.db, self.user_id, "ai.fallback", None, None, reason, {"operation": op, "error": str(e)[:500]})
        return reason

    def _meter(self, op: str, model: str, pt: int = 0, ct: int = 0):
        if not self.db:
            return
        free = model == local.ENGINE_NAME or model.endswith(":free") or provider() == "ollama"
        cost = 0.0 if free else (pt * settings.openai_price_in + ct * settings.openai_price_out) / 1_000_000
        self.db.add(AIUsage(user_id=self.user_id, operation=op, model=model, prompt_tokens=pt,
                            completion_tokens=ct, cost_usd=round(cost, 6)))

    def _chat_json(self, op: str, user_prompt: str, temperature: float = 0.2) -> dict:
        import openai
        budget_check(self.db)
        kwargs = dict(model=settings.openai_model, temperature=temperature,
                      messages=[{"role": "system", "content": SYSTEM_RULES}, {"role": "user", "content": user_prompt}])
        try:
            resp = self.client.chat.completions.create(**kwargs, response_format={"type": "json_object"})
        except openai.BadRequestError as e:
            if "response_format" not in str(e) and "json" not in str(e).lower():
                raise
            resp = self.client.chat.completions.create(**kwargs)  # model lacks JSON mode; parse leniently below
        u = resp.usage
        self._meter(op, settings.openai_model, u.prompt_tokens if u else 0, u.completion_tokens if u else 0)
        return parse_json(resp.choices[0].message.content)

    # ------------------------------------------------------------------ JD analysis
    def analyse_jd(self, description: str, title: str = "", company: str = "") -> dict:
        base = local.analyse_jd(description, title, company)
        if not self.client:
            self._meter("analyse_jd", local.ENGINE_NAME)
            return base
        try:
            data = self._chat_json("analyse_jd", f"""Analyse this UK job description. Return JSON with keys:
required_skills (list of short skill names), preferred_skills, qualifications_required, qualifications_preferred,
experience_years (int or null), seniority (entry|mid|senior), employment_type (full_time|part_time|contract),
salary (string or null), location (string or null), keywords (top 15 ATS keywords), responsibilities (list),
required_documents (list).

JOB TITLE: {title}
COMPANY: {company}
DESCRIPTION:
{description[:12000]}""")
            merged = {**base, **{k: v for k, v in data.items() if v not in (None, "", [])}}
            merged["engine"] = self.engine
            return merged
        except Exception as e:  # pragma: no cover - network
            base["engine_fallback"] = self._fallback("analyse_jd", e)
            return base

    # ------------------------------------------------------------------ resume
    def tailor_resume(self, profile: dict, analysis: dict, template: str) -> tuple[dict, dict, str]:
        local_content, match = local.tailor_resume(profile, analysis, template)
        fallback_summary = local_content["summary"]
        content, engine = local_content, local.ENGINE_NAME
        if self.client:
            try:
                safe_profile = _ai_safe_profile(profile)
                data = self._chat_json("tailor_resume", f"""Create a tailored, ATS-friendly UK CV for the job below.
Return JSON with keys: header {{name,email,phone,location,headline}}, summary (3-4 sentences, job-specific),
skills (list, most relevant first, ONLY from candidate), experience (list of {{title,company,location,start,end,bullets}}
in the same order as the candidate; you may rephrase/reorder bullets to emphasise JD-relevant achievements but must
not add facts or figures), education, certifications, additional (list), gaps (list of JD requirements the candidate
does not evidence).

JOB ANALYSIS: {json.dumps({k: analysis.get(k) for k in ('title','company','required_skills','preferred_skills','qualifications_required','keywords','experience_years')})}

CANDIDATE: {json.dumps(safe_profile, default=str)[:14000]}""")
                if isinstance(data.get("summary"), str) and _should_redact():
                    data["summary"] = _unredact(data["summary"], profile)
                content, engine = data, self.engine
                if data.get("gaps"):
                    match.setdefault("ai_gaps", data.get("gaps"))
            except Exception as e:  # pragma: no cover - network
                match["engine_fallback"] = self._fallback("tailor_resume", e)
        else:
            self._meter("tailor_resume", local.ENGINE_NAME)
        guarded, warnings = guard_resume(content, profile, fallback_summary)
        match["guard_warnings"] = warnings
        return guarded, match, engine

    # ------------------------------------------------------------------ cover letter
    def cover_letter(self, profile: dict, job: dict, analysis: dict) -> tuple[str, list[str], str]:
        body, engine = local.cover_letter(profile, job, analysis), local.ENGINE_NAME
        notes: list[str] = []
        if self.client:
            try:
                safe_profile = _ai_safe_profile(profile)
                name_note = " Use [CANDIDATE_NAME] as the candidate's name placeholder." if _should_redact() else ""
                data = self._chat_json("cover_letter", f"""Write a concise UK-format cover letter (max 350 words) for this job.
Use only candidate facts. Address "Dear Hiring Manager," and close "Yours faithfully," unless a named contact is given.{name_note}
Return JSON {{"letter": "..."}}.

JOB: {json.dumps(job, default=str)[:6000]}
JOB ANALYSIS: {json.dumps({k: analysis.get(k) for k in ('required_skills','keywords')})}
CANDIDATE: {json.dumps(safe_profile, default=str)[:12000]}""", temperature=0.4)
                if data.get("letter"):
                    raw_letter = _unredact(data["letter"], profile) if _should_redact() else data["letter"]
                    body, engine = raw_letter, self.engine
            except Exception as e:  # pragma: no cover - network
                notes.append("Written by the built-in engine because the AI provider was unavailable: " + self._fallback("cover_letter", e))
        else:
            self._meter("cover_letter", local.ENGINE_NAME)
        extra = " ".join(str(job.get(k) or "") for k in ("title", "company", "job_reference"))
        return body, notes + guard_text_numbers(body, profile, extra), engine

    # ------------------------------------------------------------------ answers
    def draft_answers(self, profile: dict, job: dict, analysis: dict, questions: list[str] | None) -> list[dict]:
        answers = local.draft_answers(profile, job, analysis, questions)
        if self.client and questions:
            unknown = [a for a in answers if a["source"] == "needs_confirmation"
                       and not any(w in a["question"].lower() for w in ("right to work", "sponsor", "notice", "salary"))]
            if unknown:
                try:
                    safe_profile = _ai_safe_profile(profile)
                    data = self._chat_json("draft_answers", f"""Draft answers to these application questions using ONLY the
candidate data. If the data does not contain the answer, reply exactly "{local.NEEDS}".
Return JSON {{"answers": [{{"question": "...", "answer": "..."}}]}}.
QUESTIONS: {json.dumps([a['question'] for a in unknown])}
JOB: {job.get('title')} at {job.get('company')}
CANDIDATE: {json.dumps(safe_profile, default=str)[:10000]}""")
                    amap = {a.get("question"): a.get("answer") for a in data.get("answers", [])}
                    for a in answers:
                        if a in unknown and amap.get(a["question"]) and amap[a["question"]] != local.NEEDS:
                            ans_txt = _unredact(amap[a["question"]], profile) if _should_redact() else amap[a["question"]]
                            a["answer"], a["source"], a["verified"] = ans_txt, "generated_from_profile", False
                except Exception as e:  # pragma: no cover
                    self._fallback("draft_answers", e)
        else:
            self._meter("draft_answers", local.ENGINE_NAME)
        for a in answers:
            if a["source"] == "generated_from_profile":
                a["warnings"] = guard_text_numbers(a["answer"], profile)
        return answers

    # ------------------------------------------------------------------ parsing
    def parse_resume(self, text: str) -> dict:
        parsed = local.parse_resume_text(text)
        if not self.client:
            self._meter("parse_resume", local.ENGINE_NAME)
            return parsed | {"engine": local.ENGINE_NAME}
        try:
            data = self._chat_json("parse_resume", f"""Extract structured data from this CV text. Copy values verbatim; do not infer.
Return JSON: full_name, email, phone, location, headline, profile_summary, skills (list),
experience (list of {{title, company, location, start, end, bullets}}) newest first,
education (list of {{qualification, institution, start, end, grade}}), certifications (list of {{name, issuer, year}}).

CV TEXT:
{text[:15000]}""", temperature=0)
            merged = {**parsed, **{k: v for k, v in data.items() if v}}
            return local.enrich_parsed(merged, text) | {"engine": self.engine}
        except Exception as e:  # pragma: no cover
            return parsed | {"engine": local.ENGINE_NAME, "engine_fallback": self._fallback("parse_resume", e)}
