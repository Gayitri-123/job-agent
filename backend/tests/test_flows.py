"""End-to-end API tests for the agency workflows and guard rails."""
import uuid

AISHA, TOM, ADMIN, MANAGER, CAND = ("aisha@jobagent.demo", "tom@jobagent.demo", "admin@jobagent.demo",
                                    "manager@jobagent.demo", "oliver.bennett@example.com")

JD = """Data Analyst
Essential:
- SQL
- Power BI
- Kubernetes
- ACCA qualification
- 3+ years experience
Desirable:
- Snowflake
Please include a cover letter."""


def _items(r):
    d = r.json()
    return d["items"] if isinstance(d, dict) and "items" in d else d


def _my_candidate(client, h, consent=True):
    cands = _items(client.get("/api/candidates", headers=h))
    return next(c for c in cands if bool(c.get("consent_processing", True)) == consent)


def _new_job(client, h, url=None, ref=None):
    ref = ref or f"T-{uuid.uuid4().hex[:6]}"
    r = client.post("/api/jobs", headers=h, json={"title": "Data Analyst", "company": f"Acme {ref} Ltd", "location": "Leeds",
                                                   "job_reference": ref, "url": url or f"https://acme.example/jobs/{ref}",
                                                   "description": JD})
    assert r.status_code == 200, r.text
    return r.json()


# ---------- auth & RBAC ----------

def test_login_rejects_bad_password(client):
    assert client.post("/api/auth/login", json={"email": AISHA, "password": "nope"}).status_code == 401


def test_unauthenticated_blocked(client):
    assert client.get("/api/candidates").status_code == 401


def test_executive_sees_only_assigned_candidates(client, login):
    mine = {c["id"] for c in _items(client.get("/api/candidates", headers=login(AISHA)))}
    toms = {c["id"] for c in _items(client.get("/api/candidates", headers=login(TOM)))}
    assert mine and toms and not (mine & toms)
    other = next(iter(toms))
    assert client.get(f"/api/candidates/{other}", headers=login(AISHA)).status_code in (403, 404)


def test_role_gates(client, login):
    assert client.get("/api/dashboard/admin", headers=login(AISHA)).status_code == 403
    assert client.get("/api/dashboard/admin", headers=login(MANAGER)).status_code == 200
    assert client.put("/api/settings", headers=login(MANAGER), json={"values": {"daily_target": 5}}).status_code == 403
    assert client.get("/api/candidates", headers=login(CAND)).status_code == 403
    assert client.get("/api/portal/me", headers=login(AISHA)).status_code == 403


# ---------- AI resume builder: no fabrication ----------

def test_resume_flags_gaps_and_never_invents_skills(client, login):
    h = login(AISHA)
    c = _my_candidate(client, h)
    cand = client.get(f"/api/candidates/{c['id']}", headers=h).json()
    job = _new_job(client, h)
    r = client.post("/api/resumes/generate", headers=h, json={"candidate_id": c["id"], "job_id": job["id"], "template": "ats"})
    assert r.status_code == 200, r.text
    rv = r.json()["resume"]
    own = {s.lower() for s in cand["skills"]}
    out_skills = rv["content"]["skills"]
    flat = [s for g in out_skills for s in (g["items"] if isinstance(g, dict) else [g])]
    assert flat and all(s.lower() in own for s in flat), f"invented skills: {set(map(str.lower, flat)) - own}"
    if "kubernetes" not in own:
        assert "kubernetes" in str(rv["match"]["flags"]).lower()
    # employers and dates are carried over unchanged
    src = {(e["company"], e.get("start")) for e in cand["experience"]}
    assert {(e["company"], e.get("start")) for e in rv["content"]["experience"]} <= src


def test_downloads_pdf_and_docx(client, login):
    h = login(AISHA)
    c = _my_candidate(client, h)
    job = _new_job(client, h)
    rid = client.post("/api/resumes/generate", headers=h, json={"candidate_id": c["id"], "job_id": job["id"]}).json()["resume"]["id"]
    pdf = client.get(f"/api/resumes/{rid}/download?format=pdf", headers=h)
    docx = client.get(f"/api/resumes/{rid}/download?format=docx", headers=h)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert docx.status_code == 200 and docx.content[:2] == b"PK"


def test_no_documents_without_consent(client, login):
    h = login(ADMIN)
    c = next(c for c in _items(client.get("/api/candidates", headers=h)) if not c["consent_processing"])
    job = _new_job(client, h)
    r = client.post("/api/resumes/generate", headers=h, json={"candidate_id": c["id"], "job_id": job["id"]})
    assert r.status_code == 400 and "consent" in r.text.lower()


# ---------- applications ----------

def _prepared_app(client, h, url=None):
    c = _my_candidate(client, h)
    job = _new_job(client, h, url=url)
    gen = client.post("/api/resumes/generate", headers=h, json={"candidate_id": c["id"], "job_id": job["id"],
                                                                "with_cover_letter": True}).json()
    r = client.post("/api/applications", headers=h, json={"candidate_id": c["id"], "job_id": job["id"],
                                                          "resume_version_id": gen["resume"]["id"],
                                                          "cover_letter_id": gen["cover_letter"]["id"]})
    assert r.status_code == 200, r.text
    return c, job, r.json()


def test_duplicate_application_detected(client, login):
    h = login(AISHA)
    c, job, _ = _prepared_app(client, h)
    r = client.post("/api/applications", headers=h, json={"candidate_id": c["id"], "job_id": job["id"]})
    assert r.status_code == 409
    # same employer + reference via a different URL is still a duplicate
    r = client.post("/api/applications/check-duplicate", headers=h,
                    json={"candidate_id": c["id"], "company": job["company"], "job_reference": job["job_reference"],
                          "url": "https://elsewhere.example/x"})
    assert r.status_code == 200 and r.json().get("duplicate")


def test_cannot_mark_applied_without_evidence(client, login):
    h = login(AISHA)
    _, _, app = _prepared_app(client, h)
    aid = app["id"]
    assert client.patch(f"/api/applications/{aid}", headers=h, json={"status": "applied"}).status_code == 400
    assert client.patch(f"/api/applications/{aid}", headers=h, json={"status": "interview"}).status_code == 400
    # checklist incomplete → refused
    r = client.post(f"/api/applications/{aid}/submit-manual", headers=h, data={"evidence": "Ref APP-123456"})
    assert r.status_code == 400 and "checklist" in r.text.lower()
    client.patch(f"/api/applications/{aid}", headers=h,
                 json={"checklist": {"gaps_reviewed": True, "documents_reviewed": True, "answers": True}})
    # checklist complete but no evidence → refused
    assert client.post(f"/api/applications/{aid}/submit-manual", headers=h, data={"evidence": ""}).status_code == 400
    r = client.post(f"/api/applications/{aid}/submit-manual", headers=h, data={"evidence": "Confirmation ref APP-123456"})
    assert r.status_code == 200 and r.json()["status"] == "applied" and r.json()["date_submitted"]


def test_controlled_automation_only_for_approved_channels(client, login):
    h, admin = login(AISHA), login(ADMIN)
    _, _, app = _prepared_app(client, h, url=f"https://sandbox-ats.example.org/jobs/{uuid.uuid4().hex[:6]}")
    aid = app["id"]
    client.patch(f"/api/applications/{aid}", headers=h,
                 json={"checklist": {"gaps_reviewed": True, "documents_reviewed": True, "answers": True}})
    assert client.post(f"/api/applications/{aid}/submit-automated", headers=h).status_code == 403  # disabled by default
    assert client.put("/api/settings", headers=admin, json={"values": {"automation_enabled": True}}).status_code == 200
    try:
        r = client.post(f"/api/applications/{aid}/submit-automated", headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "applied" and "SBX-" in r.json()["submission_evidence"]
        _, _, other = _prepared_app(client, h)  # not an approved integration
        assert client.post(f"/api/applications/{other['id']}/submit-automated", headers=h).status_code == 400
    finally:
        client.put("/api/settings", headers=admin, json={"values": {"automation_enabled": False}})


# ---------- bulk processing ----------

def test_bulk_batch_processes_to_awaiting_review(client, login):
    from app.services import worker
    h = login(AISHA)
    c = _my_candidate(client, h)
    jobs = [{"title": f"Analyst {i}", "company": f"Bulk Co {uuid.uuid4().hex[:5]}", "description": JD, "candidate_id": c["id"]}
            for i in range(3)]
    r = client.post("/api/bulk/batches", headers=h, json={"name": "test batch", "jobs": jobs, "process_now": True})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    while worker.run_once():
        pass
    items = client.get(f"/api/bulk/batches/{bid}", headers=h).json()["items"]
    assert len(items) == 3 and all(i["status"] == "awaiting_review" for i in items), [i["status"] for i in items]


# ---------- GDPR ----------

def test_uploaded_files_encrypted_at_rest(client, login, tmpdir_root):
    h = login(AISHA)
    c = _my_candidate(client, h)
    body = b"Jane Example\nSkills: SQL, Excel\nExperience: Analyst at Example Ltd 2020-2024\n"
    r = client.post(f"/api/candidates/{c['id']}/resumes", headers=h, files=[("files", ("cv.txt", body, "text/plain"))])
    assert r.status_code == 200, r.text
    fid = r.json()["files"][0]["id"]
    stored = list((tmpdir_root / "storage" / "resumes" / str(c["id"])).glob("*"))
    assert stored and all(body not in p.read_bytes() for p in stored)
    assert client.get(f"/api/candidates/{c['id']}/resumes/{fid}/download", headers=h).content == body


def test_portal_export_deletion_and_erasure(client, login):
    ch = login(CAND)
    me = client.get("/api/portal/me", headers=ch).json()
    exp = client.get("/api/portal/export", headers=ch)
    assert exp.status_code == 200 and exp.json()["profile"]["email"] == me["email"]
    assert client.get(f"/api/candidates/{me['id']}/export", headers=login(MANAGER)).status_code == 200
    assert client.post("/api/portal/deletion-request", headers=ch).status_code == 200
    assert client.delete(f"/api/candidates/{me['id']}", headers=login(MANAGER)).status_code == 403
    assert client.delete(f"/api/candidates/{me['id']}", headers=login(ADMIN)).status_code == 200
    assert client.get(f"/api/candidates/{me['id']}", headers=login(ADMIN)).status_code == 404
    assert client.post("/api/auth/login", json={"email": CAND, "password": "Candidate123!"}).status_code == 401


# ---------- OpenAI failure is surfaced, not hidden ----------

def test_openai_failure_falls_back_and_is_reported(client, login, monkeypatch):
    import httpx
    import openai
    from app.services import ai as ai_mod

    class NoCredits:
        class chat:
            class completions:
                @staticmethod
                def create(**_):
                    resp = httpx.Response(429, request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"))
                    raise openai.RateLimitError("You have no credits remaining.", response=resp, body=None)

    monkeypatch.setattr(ai_mod.settings, "openai_api_key", "sk-test")
    real_init = ai_mod.AIService.__init__

    def fake_init(self, db, user_id=None):
        real_init(self, db, user_id)
        self.client = NoCredits()
    monkeypatch.setattr(ai_mod.AIService, "__init__", fake_init)

    h = login(AISHA)
    c = _my_candidate(client, h)
    job = _new_job(client, h)
    assert "no credits" in job["analysis"]["engine_fallback"].lower()
    r = client.post("/api/resumes/generate", headers=h, json={"candidate_id": c["id"], "job_id": job["id"], "with_cover_letter": True})
    assert r.status_code == 200, r.text
    rv, cl = r.json()["resume"], r.json()["cover_letter"]
    assert rv["engine"] == "local-engine-v1" and "no credits" in rv["match"]["engine_fallback"].lower()
    assert any("AI provider was unavailable" in w for w in cl["warnings"])
    health = client.get("/api/health").json()
    assert health["ai_status"] == "degraded" and "no credits" in health["ai_last_error"].lower()
    st = client.get("/api/dashboard/admin", headers=login(ADMIN)).json()["ai"]["status"]
    assert st["status"] == "degraded"
    audit = client.get("/api/audit", headers=login(ADMIN)).json()
    rows = audit["items"] if isinstance(audit, dict) else audit
    assert any(a["action"] == "ai.fallback" for a in rows)


# ---------- AI budget cap + OpenRouter-compatible providers ----------

def _fake_client(monkeypatch, create):
    from types import SimpleNamespace
    from app.services import ai as ai_mod
    monkeypatch.setattr(ai_mod.settings, "openai_api_key", "sk-test")
    real_init = ai_mod.AIService.__init__

    def fake_init(self, db, user_id=None):
        real_init(self, db, user_id)
        self.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(ai_mod.AIService, "__init__", fake_init)


def _reply(content):
    from types import SimpleNamespace
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
                           usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50))


def test_budget_cap_stops_paid_ai_calls(client, login, monkeypatch):
    from app.db import SessionLocal
    from app.models import AIUsage
    calls = []
    _fake_client(monkeypatch, lambda **kw: calls.append(kw) or _reply('{"required_skills": ["SQL"]}'))
    admin = login(ADMIN)
    old = client.get("/api/settings", headers=admin).json()["monthly_ai_budget_usd"]
    with SessionLocal() as db:
        row = AIUsage(user_id=None, operation="test_spend", model="test-cost", prompt_tokens=0, completion_tokens=0, cost_usd=5.0)
        db.add(row)
        db.commit()
        rid = row.id
    try:
        client.put("/api/settings", headers=admin, json={"values": {"monthly_ai_budget_usd": 1}})
        job = _new_job(client, login(AISHA))
        assert not calls, "AI provider was called despite the budget being exhausted"
        assert "budget" in job["analysis"]["engine_fallback"].lower()
        assert client.get("/api/dashboard/admin", headers=admin).json()["ai"]["status"]["status"] == "degraded"
        client.put("/api/settings", headers=admin, json={"values": {"monthly_ai_budget_usd": 0}})  # 0 = no cap
        _new_job(client, login(AISHA))
        assert calls, "with no cap the AI provider should be called"
    finally:
        client.put("/api/settings", headers=admin, json={"values": {"monthly_ai_budget_usd": old}})
        with SessionLocal() as db:
            db.query(AIUsage).filter(AIUsage.id == rid).delete()
            db.commit()


def test_openrouter_model_without_json_mode(client, login, monkeypatch):
    import httpx
    import openai
    from app.services import ai as ai_mod
    monkeypatch.setattr(ai_mod.settings, "openai_base_url", "https://openrouter.ai/api/v1")
    monkeypatch.setattr(ai_mod.settings, "openai_model", "meta-llama/llama-3.3-70b-instruct:free")
    seen = []

    def create(**kw):
        seen.append("response_format" in kw)
        if "response_format" in kw:
            resp = httpx.Response(400, request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"))
            raise openai.BadRequestError("response_format is not supported by this model", response=resp, body=None)
        return _reply('Sure! ```json\n{"required_skills": ["SQL", "Power BI"], "seniority": "mid"}\n```')

    _fake_client(monkeypatch, create)
    job = _new_job(client, login(AISHA))
    assert seen == [True, False]
    assert job["analysis"]["engine"] == "openrouter:meta-llama/llama-3.3-70b-instruct:free"
    assert "engine_fallback" not in job["analysis"]
    err = openai.APIStatusError("Insufficient credits", response=httpx.Response(402, request=httpx.Request("POST", "https://x")), body=None)
    assert ai_mod.explain_error(err).startswith("OpenRouter account has no credits")


def test_free_models_record_zero_cost(monkeypatch):
    from app.services import ai as ai_mod
    monkeypatch.setattr(ai_mod.settings, "openai_api_key", None)
    added = []
    svc = ai_mod.AIService(type("DB", (), {"add": lambda self, row: added.append(row)})())
    svc._meter("x", "meta-llama/llama-3.3-70b-instruct:free", 10_000, 10_000)
    svc._meter("x", "gpt-4o-mini", 1_000_000, 0)
    assert added[0].cost_usd == 0.0
    assert added[1].cost_usd == ai_mod.settings.openai_price_in
