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


# ---------- cookie auth, demo-account visibility, proxy IP, portal invite, GDPR audit scrub, AI PII redaction ----------

def test_cookie_auth_and_demo_config(client, monkeypatch):
    from app.routers import auth as auth_mod

    assert client.get("/api/auth/config").json()["demo_accounts"] is True
    monkeypatch.setattr(auth_mod.get_settings(), "environment", "production")
    assert client.get("/api/auth/config").json()["demo_accounts"] is False
    monkeypatch.setattr(auth_mod.get_settings(), "environment", "development")

    try:
        r = client.post("/api/auth/login", json={"email": AISHA, "password": "Exec123!"})
        assert r.status_code == 200
        assert "ukjp_token" in r.cookies
        assert "httponly" in r.headers.get("set-cookie", "").lower()
        assert client.get("/api/auth/me").status_code == 200
        client.post("/api/auth/logout")
        assert client.get("/api/auth/me").status_code == 401
    finally:
        client.cookies.clear()


def test_proxy_client_ip_and_rate_limiting(client, login):
    from app.db import SessionLocal
    from app.models import AuditLog

    bad_email = f"locked-{uuid.uuid4().hex[:6]}@example.com"
    for _ in range(5):
        r = client.post("/api/auth/login", json={"email": bad_email, "password": "wrong"},
                        headers={"X-Forwarded-For": "127.0.0.1"})
        assert r.status_code == 401
    assert client.post("/api/auth/login", json={"email": bad_email, "password": "wrong"},
                       headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 429

    # Another user behind the same proxy IP is NOT locked out.
    ok = client.post("/api/auth/login", json={"email": AISHA, "password": "Exec123!"},
                     headers={"X-Forwarded-For": "203.0.113.10"})
    client.cookies.clear()
    assert ok.status_code == 200
    with SessionLocal() as db:
        last_login = db.query(AuditLog).filter(AuditLog.action == "auth.login").order_by(AuditLog.id.desc()).first()
        assert last_login and last_login.ip == "203.0.113.10"


def test_portal_account_creation_and_gdpr_audit_scrubbing(client, login):
    from app.db import SessionLocal
    from app.models import AuditLog, StoredBlob

    h = login(AISHA)
    admin = login(ADMIN)
    email = f"real.cand.{uuid.uuid4().hex[:6]}@example.com"
    full_name = f"Zara Testperson {uuid.uuid4().hex[:4]}"
    created = client.post("/api/candidates", headers=h, json={
        "full_name": full_name, "email": email, "phone": "07700900999",
        "location": "Leeds", "consent_processing": True, "consent_applications": True,
    })
    assert created.status_code == 200, created.text
    cid = created.json()["id"]

    up = client.post(f"/api/candidates/{cid}/resumes", headers=h,
                     files=[("files", ("cv.txt", b"Zara Testperson\nSQL\n", "text/plain"))])
    assert up.status_code == 200

    # Enable portal login
    inv = client.post(f"/api/candidates/{cid}/portal-account", headers=h, json={"password": "CandPass123!"})
    assert inv.status_code == 200, inv.text

    # Candidate can log in and read /api/portal/me
    r_login = client.post("/api/auth/login", json={"email": email, "password": "CandPass123!"})
    assert r_login.status_code == 200, r_login.text
    cand_headers = {"Authorization": f"Bearer {r_login.json()['token']}"}
    client.cookies.clear()
    assert client.get("/api/portal/me", headers=cand_headers).json()["email"] == email

    # Erase candidate as Super Admin and verify audit logs and StoredBlob rows are scrubbed/deleted
    assert client.delete(f"/api/candidates/{cid}", headers=admin).status_code == 200
    with SessionLocal() as db:
        leaked = [a for a in db.query(AuditLog).all()
                  if (a.summary and (full_name.lower() in a.summary.lower() or email.lower() in a.summary.lower()))]
        assert not leaked, f"PII remained in audit logs: {[x.summary for x in leaked]}"
        blobs = [b.path for b in db.query(StoredBlob).all() if f"resumes/{cid}/" in b.path]
        assert not blobs


def test_ai_pii_redaction(client, login, monkeypatch):
    import json
    from app.services import ai as ai_mod

    prompts = []

    def create(**kw):
        prompts.append(json.dumps(kw["messages"]))
        user_txt = kw["messages"][-1]["content"]
        if "Analyse this UK job description" in user_txt:
            return _reply('{"required_skills": ["SQL"], "seniority": "mid"}')
        if "tailored, ATS-friendly UK CV" in user_txt:
            return _reply(json.dumps({
                "header": {"name": "[CANDIDATE_NAME]", "email": "", "phone": "", "location": "Leeds", "headline": "Data Analyst"},
                "summary": "[CANDIDATE_NAME] is an experienced Data Analyst.",
                "skills": ["SQL"], "experience": [], "education": [], "certifications": [], "additional": [], "gaps": [],
            }))
        if "cover letter" in user_txt:
            return _reply(json.dumps({"letter": "Dear Hiring Manager,\n\nI am writing to apply.\n\nYours faithfully,\n\n[CANDIDATE_NAME]"}))
        return _reply(json.dumps({"answers": [{"question": "Tell us about your SQL work", "answer": "[CANDIDATE_NAME] uses SQL daily."}]}))

    monkeypatch.setattr(ai_mod.settings, "redact_pii_for_ai", True)
    _fake_client(monkeypatch, create)

    h = login(AISHA)
    c = _my_candidate(client, h)
    cand = client.get(f"/api/candidates/{c['id']}", headers=h).json()
    job = _new_job(client, h)
    gen = client.post("/api/resumes/generate", headers=h, json={"candidate_id": c["id"], "job_id": job["id"], "with_cover_letter": True})
    assert gen.status_code == 200, gen.text
    rv = gen.json()["resume"]
    cl = gen.json()["cover_letter"]
    assert rv["content"]["header"]["name"] == cand["full_name"]
    assert rv["content"]["header"]["email"] == cand["email"]
    assert cand["full_name"] in cl["body"] and "[CANDIDATE_NAME]" not in cl["body"]

    app = client.post("/api/applications", headers=h, json={
        "candidate_id": c["id"], "job_id": job["id"], "resume_version_id": rv["id"], "cover_letter_id": cl["id"]
    }).json()
    ans = client.post(f"/api/applications/{app['id']}/answers", headers=h, json={"questions": ["Tell us about your SQL work"]})
    assert ans.status_code == 200
    assert cand["full_name"] in ans.json()[0]["answer"]

    joined = "\n".join(prompts)
    assert cand["email"] not in joined
    if cand.get("phone"):
        assert cand["phone"] not in joined
    if cand.get("work_authorisation"):
        assert cand["work_authorisation"] not in joined
    assert cand["full_name"] not in joined


def test_production_purge_demo_and_live_feeds(tmp_path, monkeypatch):
    import pytest
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker
    from app.config import get_settings
    from app.main import purge_demo_records
    from app.models import Application, AuditLog, Base, Candidate, Job, User
    from app.security import hash_password
    from app.services import integrations

    db_file = tmp_path / "purge_test.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _fk(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(eng)
    LocalSess = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)

    with LocalSess() as db:
        demo_admin = User(email="admin@jobagent.demo", full_name="Demo Admin", role="super_admin", password_hash=hash_password("Admin123!"))
        real_admin = User(email="admissions@aimuglobal.com", full_name="AIMU Global Admin", role="super_admin", password_hash=hash_password("RealPass123!"))
        db.add_all([demo_admin, real_admin])
        db.flush()

        demo_cand = Candidate(full_name="Demo Candidate", email="demo.cand@example.com", assigned_executive_id=demo_admin.id)
        real_cand = Candidate(full_name="Priya Sharma", email="priya.sharma@realclient.co.uk", assigned_executive_id=demo_admin.id)
        db.add_all([demo_cand, real_cand])
        db.flush()

        demo_job = Job(title="Sample Role", company="Harbourline", description="Demo job", url="https://careers.example.org/x", source="demo_feed", created_by=demo_admin.id)
        real_job = Job(title="Care Assistant", company="NHS Trust", description="Real UK job", url="https://www.jobs.nhs.uk/1", source="nhsjobs", created_by=real_admin.id)
        db.add_all([demo_job, real_job])
        db.flush()

        db.add(Application(candidate_id=demo_cand.id, executive_id=demo_admin.id, job_id=demo_job.id, company=demo_job.company, job_title=demo_job.title))
        db.add(Application(candidate_id=real_cand.id, executive_id=demo_admin.id, job_id=real_job.id, company=real_job.company, job_title=real_job.title))
        db.add(AuditLog(user_id=demo_admin.id, action="auth.login", entity_type="user", entity_id=demo_admin.id))
        db.commit()

        res = purge_demo_records(db)
        db.commit()
        assert res["demo_users_removed"] == 1 and res["demo_candidates_removed"] == 1
        assert db.query(User).filter(User.email.like("%@jobagent.demo")).count() == 0
        assert db.query(Candidate).filter(Candidate.email.like("%@example.com")).count() == 0
        assert db.query(Job).filter(Job.source == "demo_feed").count() == 0
        kept_admin = db.query(User).filter(User.email == "admissions@aimuglobal.com").first()
        kept_cand = db.query(Candidate).filter(Candidate.email == "priya.sharma@realclient.co.uk").first()
        assert kept_admin and kept_cand and kept_cand.assigned_executive_id is None
        assert db.query(Application).filter(Application.candidate_id == kept_cand.id).count() == 1

    monkeypatch.setattr(integrations.settings, "environment", "production")
    monkeypatch.setattr(get_settings(), "environment", "production")
    assert "demo_feed" not in [f["id"] for f in integrations.feeds_status()]
    with pytest.raises(RuntimeError, match="disabled in production"):
        integrations.search_feed("demo_feed", "analyst")


def test_first_time_admin_setup_and_lockout(client):
    from app.db import SessionLocal
    from app.models import AppSetting, AuditLog, User

    assert client.get("/api/auth/config").json()["needs_setup"] is False
    assert client.post("/api/auth/setup", json={
        "full_name": "Late Admin", "email": "late@aimuglobal.com", "password": "StrongPass123!",
    }).status_code == 403

    with SessionLocal() as db:
        admins = db.query(User).filter(User.role == "super_admin", User.is_active.is_(True)).all()
        admin_ids = [a.id for a in admins]
        old_agency = (db.get(AppSetting, "agency_name").value if db.get(AppSetting, "agency_name") else None)
        for a in admins:
            a.is_active = False
        db.commit()

    setup_uid = None
    try:
        assert client.get("/api/auth/config").json()["needs_setup"] is True
        setup_email = f"setup.{uuid.uuid4().hex[:6]}@aimuglobal.com"
        r = client.post("/api/auth/setup", json={
            "agency_name": "AIMU Global",
            "full_name": "First Admin",
            "email": setup_email,
            "password": "StrongPass123!",
        })
        assert r.status_code == 200, r.text
        assert r.json()["user"]["role"] == "super_admin"
        assert "ukjp_token" in r.cookies
        setup_uid = r.json()["user"]["id"]
        assert client.post("/api/auth/setup", json={
            "full_name": "Second Admin", "email": "second@aimuglobal.com", "password": "StrongPass123!",
        }).status_code == 403
    finally:
        client.cookies.clear()
        with SessionLocal() as db:
            if setup_uid:
                db.query(AuditLog).filter(AuditLog.user_id == setup_uid).delete()
                db.query(User).filter(User.id == setup_uid).delete()
            if old_agency is not None:
                row = db.get(AppSetting, "agency_name")
                if row:
                    row.value = old_agency
            for aid in admin_ids:
                u = db.get(User, aid)
                if u:
                    u.is_active = True
            db.commit()


def test_candidate_self_registration_and_cv_autofill(client, login):
    try:
        em = f"priya.{uuid.uuid4().hex[:6]}@realclient.co.uk"
        assert client.post("/api/auth/register", json={
            "full_name": "Priya Patel", "email": em, "password": "short", "consent_processing": True,
        }).status_code == 400
        assert client.post("/api/auth/register", json={
            "full_name": "Priya Patel", "email": em, "password": "Password123!", "consent_processing": False,
        }).status_code == 400

        r = client.post("/api/auth/register", json={
            "full_name": "Priya Patel",
            "email": em,
            "password": "Password123!",
            "location": "Manchester",
            "employment_type": "part_time",
            "consent_processing": True,
            "consent_applications": True,
        })
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["user"]["role"] == "candidate" and "ukjp_token" in r.cookies
        cid = d["user"]["candidate_id"]

        # Duplicate registration is rejected.
        assert client.post("/api/auth/register", json={
            "full_name": "Priya Patel", "email": em, "password": "Password123!", "consent_processing": True,
        }).status_code == 409

        # Self-uploaded CV auto-populates empty skills/experience fields.
        cv = b"Priya Patel\nSkills\nPython, SQL, Power BI\nExperience\nData Analyst at Leeds Co 2022 - Present\n- Built SQL reports and dashboards\n"
        up = client.post(f"/api/candidates/{cid}/resumes", files=[("files", ("cv.txt", cv, "text/plain"))])
        assert up.status_code == 200, up.text
        me = client.get("/api/portal/me").json()
        assert me["employment_type"] == "part_time"
        assert {s.lower() for s in me["skills"]} >= {"python", "sql", "power bi"}
        assert len(me["experience"]) >= 1

        # Super Admin can disable public candidate sign-up.
        admin = login(ADMIN)
        assert client.put("/api/settings", headers=admin, json={"values": {"allow_candidate_signup": False}}).status_code == 200
        assert client.get("/api/auth/config").json()["allow_registration"] is False
        assert client.post("/api/auth/register", json={
            "full_name": "Blocked User", "email": f"blocked.{uuid.uuid4().hex[:6]}@realclient.co.uk",
            "password": "Password123!", "consent_processing": True,
        }).status_code == 403
    finally:
        client.cookies.clear()
        client.put("/api/settings", headers=login(ADMIN), json={"values": {"allow_candidate_signup": True}})


def test_executive_creates_users_and_no_demo_feed_by_default(client, login, monkeypatch):
    from app.config import get_settings
    from app.services import integrations

    aisha_h = login(AISHA)
    tom_h = login(TOM)

    # 1. Executive can list users, scoped to staff + only their own assigned candidates' portal accounts.
    tom_cand_email = f"tom.cand.{uuid.uuid4().hex[:6]}@realclient.co.uk"
    tom_cand = client.post("/api/candidates", headers=tom_h, json={
        "full_name": "Tom Candidate", "email": tom_cand_email, "portal_password": "CandPass123!",
    })
    assert tom_cand.status_code == 200, tom_cand.text
    users_for_aisha = client.get("/api/users", headers=aisha_h)
    assert users_for_aisha.status_code == 200, users_for_aisha.text
    assert all(u["email"] != tom_cand_email for u in users_for_aisha.json())

    # 2. Executive can create an executive and a candidate via /api/users (auto-linked & assigned to Aisha).
    new_exec_email = f"new.exec.{uuid.uuid4().hex[:6]}@aimuglobal.com"
    r_ex = client.post("/api/users", headers=aisha_h, json={
        "full_name": "New Exec", "email": new_exec_email, "role": "executive", "password": "ExecPass123!",
    })
    assert r_ex.status_code == 200, r_ex.text

    new_cand_email = f"new.cand.{uuid.uuid4().hex[:6]}@realclient.co.uk"
    r_ca = client.post("/api/users", headers=aisha_h, json={
        "full_name": "New Portal Cand", "email": new_cand_email, "role": "candidate", "password": "CandPass123!",
    })
    assert r_ca.status_code == 200, r_ca.text

    try:
        r_login = client.post("/api/auth/login", json={"email": new_cand_email, "password": "CandPass123!"})
        assert r_login.status_code == 200
        me = client.get("/api/portal/me").json()
        assert me["email"] == new_cand_email and "Aisha" in (me["assigned_executive_name"] or "")
    finally:
        client.cookies.clear()

    # 3. Executive can also create a candidate with portal_password directly on /api/candidates.
    direct_email = f"direct.cand.{uuid.uuid4().hex[:6]}@realclient.co.uk"
    r_dir = client.post("/api/candidates", headers=aisha_h, json={
        "full_name": "Direct Portal Cand", "email": direct_email, "portal_password": "DirectPass123!",
    })
    assert r_dir.status_code == 200, r_dir.text
    try:
        assert client.post("/api/auth/login", json={"email": direct_email, "password": "DirectPass123!"}).status_code == 200
    finally:
        client.cookies.clear()

    # 4. Executive cannot create managers/super_admins or edit existing users.
    assert client.post("/api/users", headers=aisha_h, json={
        "full_name": "Nope", "email": "nope.mgr@aimuglobal.com", "role": "manager", "password": "ExecPass123!",
    }).status_code == 403
    assert client.post("/api/users", headers=aisha_h, json={
        "full_name": "Nope", "email": "nope.adm@aimuglobal.com", "role": "super_admin", "password": "ExecPass123!",
    }).status_code == 403
    assert client.patch(f"/api/users/{r_ex.json()['id']}", headers=aisha_h, json={"is_active": False}).status_code == 403

    # 5. demo_feed is disabled by default even in development when enable_demo_feed is False.
    monkeypatch.setattr(integrations.settings, "enable_demo_feed", False)
    monkeypatch.setattr(get_settings(), "enable_demo_feed", False)
    assert "demo_feed" not in [f["id"] for f in integrations.feeds_status()]


def test_cv_autofill(client, login):
    cv = b"""Priya Sharma
Senior Data Analyst
priya.sharma@realclient.co.uk | 07700 900123 | Leeds, LS1 4AP

Profile
Analyst with SQL and Power BI experience. Right to work in the UK (settled status).

Experience
Senior Data Analyst | Acme Ltd
Jan 2021 - Present
- Built dashboards in Power BI used by 40 managers

Skills
SQL, Power BI, Excel
"""
    h = login(AISHA)
    r = client.post("/api/candidates/parse-cv", headers=h, files={"file": ("cv.txt", cv, "text/plain")})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["full_name"] == "Priya Sharma" and d["email"] == "priya.sharma@realclient.co.uk"
    assert d["location"] == "Leeds" and d["headline"] == "Senior Data Analyst"
    assert "Leeds" in d["preferred_locations"] and d["preferred_titles"]
    assert "settled" in d["work_authorisation"].lower()
    pub = client.post("/api/auth/parse-cv", files={"file": ("cv.txt", cv, "text/plain")})
    assert pub.status_code == 200 and pub.json()["full_name"] == "Priya Sharma"
    assert client.post("/api/auth/parse-cv", files={"file": ("x.exe", b"x", "application/octet-stream")}).status_code == 400


def test_new_features_end_to_end(client, login, monkeypatch):
    h = login(AISHA)
    # 1. Notifications endpoint works for staff
    notif = client.get("/api/notifications", headers=h)
    assert notif.status_code == 200 and "items" in notif.json()

    # 2. Job URL importer extracts JSON-LD JobPosting cleanly (mocked network fetch)
    from app.services import careerops
    html = '''<html><head><script type="application/ld+json">{
      "@type":"JobPosting","title":"BI Analyst","hiringOrganization":{"name":"Leeds Tech"},
      "jobLocation":{"address":{"addressLocality":"Leeds","addressRegion":"West Yorkshire"}},
      "baseSalary":{"currency":"£","value":{"minValue":35000,"maxValue":42000}},
      "description":"<p>Build Power BI and SQL dashboards.</p>"
    }</script></head><body></body></html>'''
    monkeypatch.setattr(careerops, "_assert_public_url", lambda u: None)
    monkeypatch.setattr(careerops, "_fetch", lambda u: (200, html))
    imp = client.post("/api/jobs/import-url", headers=h, json={"url": "https://jobs.example.co.uk/1"})
    assert imp.status_code == 200, imp.text
    assert imp.json()["title"] == "BI Analyst" and imp.json()["company"] == "Leeds Tech"

    # 3. Application interview/placement details + follow-up email outbox + reply classification
    c_new = client.post("/api/candidates", headers=h, json={
        "full_name": "IV Test", "email": f"iv.{uuid.uuid4().hex[:6]}@realclient.co.uk",
        "skills": ["SQL", "Power BI"], "consent_processing": True, "consent_applications": True,
    }).json()
    job = _new_job(client, h)
    gen = client.post("/api/resumes/generate", headers=h, json={"candidate_id": c_new["id"], "job_id": job["id"], "with_cover_letter": True}).json()
    app = client.post("/api/applications", headers=h, json={
        "candidate_id": c_new["id"], "job_id": job["id"],
        "resume_version_id": gen["resume"]["id"], "cover_letter_id": gen["cover_letter"]["id"],
    }).json()
    up = client.patch(f"/api/applications/{app['id']}", headers=h, json={
        "checklist": {"gaps_reviewed": True, "documents_reviewed": True, "answers": True},
    })
    assert up.status_code == 200
    sub = client.post(f"/api/applications/{app['id']}/submit-manual", headers=h, data={"evidence": "REF-999"})
    assert sub.status_code == 200
    iv = client.patch(f"/api/applications/{app['id']}", headers=h, json={
        "status": "offer",
        "interview_at": "2026-12-20T10:00:00",
        "interview_notes": "Teams link",
        "placement_fee": "£5,000",
    })
    assert iv.status_code == 200 and iv.json()["placement_fee"] == "£5,000"
    fu = client.post(f"/api/insights/applications/{app['id']}/send-followup", headers=h, json={
        "to_email": "hr@employer.co.uk", "subject": "Follow-up", "body": "Checking in on application.",
    })
    assert fu.status_code == 200 and fu.json()["ok"] is True

    # 4. Candidate portal jobs + request application + change/forgot/reset password + resume delete
    cand_em = f"portal.{uuid.uuid4().hex[:6]}@realclient.co.uk"
    reg = client.post("/api/auth/register", json={
        "full_name": "Portal Tester", "email": cand_em, "password": "CandPass123!",
        "consent_processing": True, "consent_applications": True,
    })
    assert reg.status_code == 200, reg.text
    client.cookies.clear()
    ch = {"Authorization": f"Bearer {reg.json()['token']}"}
    pj = client.get("/api/portal/jobs", headers=ch)
    assert pj.status_code == 200 and len(pj.json()) >= 1
    req = client.post(f"/api/portal/jobs/{job['id']}/request", headers=ch)
    assert req.status_code == 200 and req.json()["application_id"]

    # Upload and delete resume file
    cand_id = client.get("/api/portal/me", headers=ch).json()["id"]
    up_cv = client.post(f"/api/candidates/{cand_id}/resumes", headers=ch,
                        files={"files": ("temp.txt", b"Test CV\nSkills: SQL", "text/plain")})
    assert up_cv.status_code == 200
    fid = up_cv.json()["files"][0]["id"]
    assert client.delete(f"/api/candidates/{cand_id}/resumes/{fid}", headers=ch).status_code == 200

    # Password reset flow (create disposable user so we don't mutate cached fixture password)
    em = f"pwtest.{uuid.uuid4().hex[:6]}@aimuglobal.com"
    cu = client.post("/api/users", headers=login(ADMIN), json={
        "full_name": "PW Test", "email": em, "role": "executive", "password": "OldPass123!",
    })
    assert cu.status_code == 200
    assert client.post("/api/auth/forgot-password", json={"email": em}).status_code == 200
    from app.db import SessionLocal
    from app.models import OutboundEmail
    from sqlalchemy import select
    with SessionLocal() as db:
        mail = db.scalars(select(OutboundEmail).where(OutboundEmail.to_addr == em, OutboundEmail.kind == "password_reset")
                          .order_by(OutboundEmail.id.desc())).first()
        tok = [ln.strip() for ln in mail.body.splitlines() if ln.strip().startswith("eyJ")][0]
    assert client.post("/api/auth/reset-password", json={"token": tok, "new_password": "NewPass123!"}).status_code == 200
    # Reusing the same token must fail
    assert client.post("/api/auth/reset-password", json={"token": tok, "new_password": "Another123!"}).status_code == 400
    try:
        r_new = client.post("/api/auth/login", json={"email": em, "password": "NewPass123!"})
        assert r_new.status_code == 200
        # Change password while logged in
        assert client.post("/api/auth/change-password", json={
            "current_password": "NewPass123!", "new_password": "Changed123!",
        }).status_code == 200
    finally:
        client.cookies.clear()
