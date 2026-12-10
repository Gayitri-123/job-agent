"""Job agent: consent and switches, routes, approval vs auto mode, caps, test mode vs live email."""
import pytest

ADMIN, AISHA, TOM, CAND = "admin@jobagent.demo", "aisha@jobagent.demo", "tom@jobagent.demo", "oliver.bennett@example.com"


def _cand(client, h, name):
    d = client.get("/api/candidates", headers=h, params={"q": name}).json()
    items = d["items"] if isinstance(d, dict) else d
    return next(c for c in items if c["full_name"] == name)


def _settings(client, login, **values):
    r = client.put("/api/settings", headers=login(ADMIN), json={"values": values})
    assert r.status_code == 200, r.text


def _enrol(client, h, cid, **extra):
    r = client.put(f"/api/agent/candidates/{cid}", headers=h, json={"consent_auto_apply": True, "enabled": True, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _run(client, h, cid=None):
    r = client.post("/api/agent/run", headers=h, json={"candidate_id": cid, "wait": True})
    assert r.status_code == 200, r.text
    run = r.json()
    assert not [l for l in run["log"] if "error –" in l], run["log"]
    return run


def _tasks(client, h, cid):
    return client.get("/api/agent/tasks", headers=h, params={"candidate_id": cid}).json()


@pytest.fixture(autouse=True)
def _reset(client, login):
    _settings(client, login, agent_enabled=True, agent_mode="approve", agent_min_score=40, automation_enabled=False,
              agent_daily_cap_per_candidate=5, agent_daily_cap_agency=100, agent_sources=["demo_feed"])
    yield
    _settings(client, login, agent_enabled=False, agent_mode="approve", automation_enabled=False, agent_sources=["demo_feed"])


def test_find_apply_email():
    from app.services.integrations import find_apply_email
    assert find_apply_email("Send your CV to Jobs@Acme.example.org.") == "jobs@acme.example.org"
    assert find_apply_email("Apply now. Questions? noreply@acme.example.org") is None
    assert find_apply_email("Head office: info@acme.example.org") is None


def test_switches_and_consent(client, login):
    h = login(AISHA)
    oliver = _cand(client, h, "Oliver Bennett")
    r = client.put(f"/api/agent/candidates/{oliver['id']}", headers=h, json={"enabled": True})
    assert r.status_code == 400 and "consent" in r.json()["detail"].lower()
    _settings(client, login, agent_enabled=False)
    assert client.post("/api/agent/run", headers=h, json={"wait": True}).status_code == 400


def test_approve_mode_routes_and_test_outbox(client, login):
    h = login(AISHA)
    oliver = _cand(client, h, "Oliver Bennett")
    _enrol(client, h, oliver["id"], locations=["Leeds"])
    run = _run(client, h, oliver["id"])
    assert run["status"] == "done", run
    assert run["stats"]["candidates"] == 1 and run["stats"]["jobs_found"] >= 3
    stored = next(r for r in client.get("/api/agent/runs", headers=h).json() if r["id"] == run["id"])
    assert stored["stats"] == run["stats"], "run stats must survive the per-job commits"
    tasks = _tasks(client, h, oliver["id"])
    by_company = {t["company"]: t for t in tasks}

    email = by_company["Brightwater Analytics Ltd"]
    assert email["route"] == "email" and email["route_target"] == "recruitment@brightwater-analytics.example.org"
    assert email["status"] == "awaiting_approval"
    # Sandbox ATS job, but controlled automation is off → a human has to apply.
    assert by_company["Kestrel Housing Association"]["route"] == "human"
    assert by_company["Kestrel Housing Association"]["status"] == "needs_human"
    assert all(t["candidate_id"] == oliver["id"] for t in tasks)

    # Another executive can't approve Aisha's candidate.
    assert client.post(f"/api/agent/tasks/{email['id']}/approve", headers=login(TOM)).status_code == 403

    r = client.post(f"/api/agent/tasks/{email['id']}/approve", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "test_sent"
    app = client.get(f"/api/applications/{email['application_id']}", headers=h).json()
    assert app["date_submitted"] is None, "test-mode email must not count as applied"
    out = client.get("/api/agent/outbox", headers=h).json()
    sent = next(e for e in out if e["application_id"] == email["application_id"])
    assert sent["mode"] == "outbox" and sent["to"] == "recruitment@brightwater-analytics.example.org"
    assert len(sent["attachments"]) == 2
    full = client.get(f"/api/agent/outbox/{sent['id']}", headers=h).json()
    assert "Oliver Bennett" in full["body"]

    # A second run doesn't consider the same jobs again.
    before = len(tasks)
    run2 = _run(client, h, oliver["id"])
    assert len(_tasks(client, h, oliver["id"])) == before
    assert run2["stats"]["seen_before"] >= 1


def test_auto_mode_ats_submits_with_confirmation(client, login):
    admin = login(ADMIN)
    james = _cand(client, admin, "James Whitaker")
    client.patch(f"/api/candidates/{james['id']}", headers=admin, json={"approval_required": False})
    _settings(client, login, agent_mode="auto", automation_enabled=True, agent_min_score=0)
    _enrol(client, admin, james["id"], keywords=["Python Developer"], locations=["London"])
    _run(client, admin, james["id"])
    lumen = next(t for t in _tasks(client, admin, james["id"]) if t["company"] == "Lumen Software Ltd")
    assert lumen["route"] == "ats"
    if lumen["status"] == "awaiting_approval":  # had JD gaps → approval needed even in auto mode
        assert "gap" in lumen["reason"].lower()
        lumen = client.post(f"/api/agent/tasks/{lumen['id']}/approve", headers=admin).json()
    assert lumen["status"] == "applied", lumen
    app = client.get(f"/api/applications/{lumen['application_id']}", headers=admin).json()
    assert app["status"] == "applied" and "Confirmation ID SBX-" in app["submission_evidence"]


def test_daily_cap(client, login):
    h = login(TOM)
    fatima = _cand(client, h, "Fatima Begum")
    _enrol(client, h, fatima["id"], daily_cap=1, min_score=0)
    _run(client, h, fatima["id"])
    counted = [t for t in _tasks(client, h, fatima["id"]) if t["status"] in ("awaiting_approval", "needs_human", "applied", "test_sent")]
    assert len(counted) == 1
    assert client.get(f"/api/agent/candidates/{fatima['id']}", headers=h).json()["applied_today"] == 1


def test_live_smtp_marks_applied_and_redirect_does_not(client, login, monkeypatch):
    from app.services import mailer
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, context=None): pass
        def login(self, u, p): pass
        def send_message(self, msg):
            sent.append(msg)
            return {}

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mailer.settings, "mail_mode", "smtp")
    monkeypatch.setattr(mailer.settings, "smtp_host", "smtp.example.org")
    monkeypatch.setattr(mailer.settings, "mail_from", "Agency <applications@agency.example.org>")

    admin = login(ADMIN)
    daniel = _cand(client, admin, "Daniel Kowalski")
    _enrol(client, admin, daniel["id"], keywords=["Warehouse"], locations=["Coventry"], min_score=0)
    _run(client, admin, daniel["id"])
    arden = next(t for t in _tasks(client, admin, daniel["id"]) if t["company"] == "Arden Logistics")
    assert arden["route"] == "email"

    monkeypatch.setattr(mailer.settings, "mail_redirect_to", "tester@agency.example.org")
    r = client.post(f"/api/agent/tasks/{arden['id']}/approve", headers=admin).json()
    assert r["status"] == "test_sent" and sent[-1]["To"] == "tester@agency.example.org"

    monkeypatch.setattr(mailer.settings, "mail_redirect_to", None)
    r = client.post(f"/api/agent/tasks/{arden['id']}/approve", headers=admin)
    assert r.status_code == 400  # already test_sent; not awaiting approval any more

    # A fresh task goes out live.
    other = next((t for t in _tasks(client, admin, daniel["id"]) if t["status"] == "needs_human"), None)
    from app.db import SessionLocal
    from app.models import AgentTask
    with SessionLocal() as db:
        t = db.get(AgentTask, arden["id"])
        t.status = "awaiting_approval"
        db.commit()
    r = client.post(f"/api/agent/tasks/{arden['id']}/approve", headers=admin).json()
    assert r["status"] == "applied", r
    assert sent[-1]["To"] == "hr@arden-logistics.example.org" and len(list(sent[-1].iter_attachments())) == 2
    assert sent[-1]["Reply-To"] and "@jobagent.demo" in sent[-1]["Reply-To"]
    app = client.get(f"/api/applications/{arden['application_id']}", headers=admin).json()
    assert app["status"] == "applied" and "Message-ID" in app["submission_evidence"]
    if other:
        assert client.post(f"/api/agent/tasks/{other['id']}/approve", headers=admin).status_code == 400


def test_reject_and_portal_withdrawal(client, login):
    h = login(AISHA)
    oliver = _cand(client, h, "Oliver Bennett")
    waiting = [t for t in _tasks(client, h, oliver["id"]) if t["status"] in ("awaiting_approval", "needs_human")]
    assert waiting
    r = client.post(f"/api/agent/tasks/{waiting[0]['id']}/reject", headers=h, json={"reason": "Wrong sector"}).json()
    assert r["status"] == "rejected"
    assert client.get(f"/api/applications/{waiting[0]['application_id']}", headers=h).json()["status"] == "failed"

    cand = login(CAND)
    me = client.get("/api/portal/me", headers=cand).json()
    assert me["consent_auto_apply"] is True
    client.post("/api/portal/consent", headers=cand, json={"consent_processing": True, "consent_applications": True,
                                                            "consent_auto_apply": False})
    prof = client.get(f"/api/agent/candidates/{oliver['id']}", headers=h).json()
    assert prof["enabled"] is False and prof["consent_auto_apply"] is False
    run = _run(client, login(ADMIN), oliver["id"])
    assert any("automatic applying" in line or "switched off" in line for line in run["log"])


def test_scheduler_due(client, login):
    from datetime import datetime
    from app.db import SessionLocal
    from app.services import agent
    _settings(client, login, agent_run_hour=7)
    with SessionLocal() as db:
        assert agent.due_now(db, datetime(2026, 1, 15, 6, 30)) is False   # 06:30 UK (GMT)
        assert agent.due_now(db, datetime(2026, 1, 15, 8, 0)) is True
    _settings(client, login, agent_enabled=False)
    with SessionLocal() as db:
        assert agent.due_now(db, datetime(2026, 1, 15, 8, 0)) is False


# ---------- UK sources: employers' careers pages, part-time filters, jobs pasted from LinkedIn ----------

def test_uk_location_filter():
    from app.services.company_boards import is_uk, title_matches
    yes = ["London", "Cardiff, London or Remote (UK)", "Remote (UK)", "Edinburgh, Scotland", "Belfast", "London; New York, USA"]
    no = ["Remote", "Paris, France", "New York", "Birmingham, Alabama", "London, Ontario, Canada", "Dublin, Ireland", ""]
    assert all(is_uk(x) for x in yes), [x for x in yes if not is_uk(x)]
    assert not any(is_uk(x) for x in no), [x for x in no if is_uk(x)]
    assert is_uk(None, "gb") and not is_uk(None, "us")
    assert title_matches("Senior Data Analyst", "Data Analyst") and not title_matches("Analytics Manager", "Data Analyst")


def _fake_board(monkeypatch):
    from app.services import company_boards as cb
    jd = ("We need a Data Analyst.\n\nEssential:\n- SQL\n- Excel\n- Power BI\n\nDesirable:\n- Python\n\n"
          "Apply on our careers site.")
    jobs = [
        {"title": "Data Analyst", "company": "acme", "location": "Leeds, United Kingdom", "country": None, "description": jd,
         "url": "https://job-boards.greenhouse.io/acme/jobs/1", "job_reference": "GH-1", "part_time": False},
        {"title": "Data Analyst", "company": "acme", "location": "Austin, Texas, USA", "country": None, "description": jd,
         "url": "https://job-boards.greenhouse.io/acme/jobs/2", "job_reference": "GH-2", "part_time": False},
        {"title": "Data Analyst (Part-Time)", "company": "acme", "location": "Leeds", "country": None, "description": jd,
         "url": "https://job-boards.greenhouse.io/acme/jobs/3", "job_reference": "GH-3", "part_time": True},
    ]
    monkeypatch.setitem(cb.FETCH, "greenhouse", lambda slug: jobs)
    cb._cache.clear()


def test_careers_pages_uk_only(client, login, monkeypatch):
    _fake_board(monkeypatch)
    from app.services import company_boards as cb
    assert [j["job_reference"] for j in cb.fetch_uk_jobs("greenhouse", "acme")] == ["GH-1", "GH-3"]
    assert [j["job_reference"] for j in cb.search([{"provider": "greenhouse", "slug": "acme"}], "data analyst", "Leeds", part_time=True)] == ["GH-3"]

    admin = login(ADMIN)
    r = client.get("/api/agent/boards/test", headers=admin, params={"provider": "greenhouse", "slug": "acme"})
    assert r.status_code == 200 and r.json()["uk_jobs"] == 2
    assert client.get("/api/agent/boards/test", headers=admin, params={"provider": "nope", "slug": "acme"}).status_code == 400
    bad = client.put("/api/settings", headers=admin, json={"values": {"agent_company_boards": [{"provider": "x", "slug": "y"}]}})
    assert bad.status_code == 400

    _settings(client, login, agent_sources=["company_boards"], agent_min_score=0,
              agent_company_boards=[{"provider": "greenhouse", "slug": "acme", "name": "Acme Analytics"}])
    try:
        harry = _cand(client, admin, "Harry Patel")
        _enrol(client, admin, harry["id"], keywords=["Data Analyst"], locations=["Leeds"])
        run = _run(client, admin, harry["id"])
        tasks = _tasks(client, admin, harry["id"])
        refs = {t["job_url"].rsplit("/", 1)[-1] for t in tasks}
        assert "2" not in refs, "a US job must never be used"
        assert tasks and all(t["company"] == "Acme Analytics" for t in tasks)
        assert all(t["source"] == "careers:greenhouse" for t in tasks)
        assert all(t["route"] in ("human", "none") for t in tasks)  # careers pages: apply on the employer's site
        assert run["stats"]["jobs_found"] >= 1
    finally:
        _settings(client, login, agent_sources=["demo_feed"])


def test_part_time_passed_to_reed(monkeypatch):
    from types import SimpleNamespace
    from app.services import integrations
    seen = {}

    def fake_get(url, params=None, **kw):
        seen.update(params or {})
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"results": []})
    monkeypatch.setattr(integrations.settings, "reed_api_key", "k")
    monkeypatch.setattr(integrations.httpx, "get", fake_get)
    integrations.search_feed("reed", "care assistant", "Bristol", part_time=True)
    assert seen.get("partTime") == "true" and seen.get("distanceFromLocation") == 15


def test_import_job_from_linkedin(client, login):
    h = login(AISHA)
    oliver = _cand(client, h, "Oliver Bennett")
    jd = "Data Analyst for our Leeds team.\n\nEssential:\n- SQL\n- Excel\n\nDesirable:\n- Power BI"
    body = {"url": "https://www.linkedin.com/jobs/view/4012345678/", "title": "Data Analyst", "company": "Northern Rail Data",
            "location": "Leeds, England", "description": jd, "candidate_ids": [oliver["id"]]}
    r = client.post("/api/agent/import", headers=h, json=body)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["source"] == "linkedin"
    t = d["tasks"][0]
    assert t["status"] == "needs_human" and "LinkedIn" in t["reason"] and t["application_id"]
    again = client.post("/api/agent/import", headers=h, json=body)
    assert again.status_code == 400 and "already has application" in again.json()["detail"]
    abroad = client.post("/api/agent/import", headers=h, json={**body, "url": None, "company": "Elsewhere", "location": "Bangalore, India"})
    assert abroad.status_code == 400 and "UK jobs only" in abroad.json()["detail"]
    other = _cand(client, login(TOM), "Fatima Begum")
    assert client.post("/api/agent/import", headers=h, json={**body, "company": "X", "candidate_ids": [other["id"]]}).status_code == 403


def test_source_detection_for_all_uk_platforms():
    from app.services.agent import SOURCE_NAMES, source_from_url
    cases = {
        "https://www.totaljobs.com/job/data-analyst/abc": ("totaljobs", "Totaljobs"),
        "https://www.cv-library.co.uk/job/221100/Data-Analyst": ("cv-library", "CV-Library"),
        "https://indeedflex.co.uk/jobs/warehouse": ("indeedflex", "Indeed Flex"),
        "https://jobtoday.com/gb/job/waiter-123": ("jobtoday", "Job Today"),
        "https://www.adia.com/uk/shifts/1": ("adia", "Adia"),
        "https://stint.co/uk/roles/1": ("stint", "Stint"),
        "https://www.coople.com/uk/jobs/1": ("coople", "Coople"),
        "https://gb.jooble.org/desc/123": ("jooble", "Jooble"),
        "https://www.careerjet.co.uk/jobad/gb123": ("careerjet", "Careerjet"),
        "https://findajob.dwp.gov.uk/details/12345": ("findajob", "Find a Job (GOV.UK)"),
        "https://www.jobs.nhs.uk/candidate/jobadvert/C9999": ("nhsjobs", "NHS Jobs"),
    }
    for url, (expected_key, expected_label) in cases.items():
        key = source_from_url(url)
        assert key == expected_key, f"{url} -> {key} (expected {expected_key})"
        assert SOURCE_NAMES[key] == expected_label


def test_findajob_nhsjobs_jooble_careerjet_and_reed_full_desc(monkeypatch):
    from types import SimpleNamespace
    from app.services import integrations

    # 1. GOV.UK Find a Job parser
    html_sample = """
    <div class="search-result">
      <h3><a href="https://findajob.dwp.gov.uk/details/98765">Warehouse Operative (Part-Time)</a></h3>
      <ul>
        <li><strong>Midlands Logistics Ltd</strong></li>
        <li><span>Coventry, West Midlands</span></li>
        <li>£12.50 per hour</li>
      </ul>
      <p>Part-time warehouse picking and packing role in Coventry.</p>
    </div>
    </div>
    """
    monkeypatch.setattr(integrations.httpx, "get", lambda url, **kw: SimpleNamespace(
        status_code=200, text=html_sample, raise_for_status=lambda: None))
    faj = integrations.search_feed("findajob", "warehouse", "Coventry", part_time=True)
    assert len(faj) == 1 and faj[0]["source"] == "findajob"
    assert faj[0]["job_reference"] == "FAJ-98765" and faj[0]["company"] == "Midlands Logistics Ltd"

    # 2. NHS Jobs XML parser
    xml_sample = """<?xml version="1.0" encoding="UTF-8"?>
    <nhsJobs>
      <vacancyDetails>
        <id>12345</id>
        <title>Staff Nurse (Band 5)</title>
        <employer>Birmingham NHS Trust</employer>
        <location>Birmingham</location>
        <salary>£29,970 - £36,483</salary>
        <url>https://www.jobs.nhs.uk/candidate/jobadvert/12345</url>
        <description>Registered Adult Nurse required for acute medical ward.</description>
        <workingPattern>Full-time</workingPattern>
      </vacancyDetails>
    </nhsJobs>"""
    monkeypatch.setattr(integrations.httpx, "get", lambda url, **kw: SimpleNamespace(
        status_code=200, text=xml_sample, raise_for_status=lambda: None))
    nhs = integrations.search_feed("nhsjobs", "nurse", "Birmingham", part_time=False)
    assert len(nhs) == 1 and nhs[0]["source"] == "nhsjobs" and nhs[0]["job_reference"] == "NHS-12345"
    assert integrations.search_feed("nhsjobs", "nurse", "Birmingham", part_time=True) == []

    # 3. Jooble UK API
    monkeypatch.setattr(integrations.settings, "jooble_api_key", "jb-key")
    monkeypatch.setattr(integrations.httpx, "post", lambda url, **kw: SimpleNamespace(
        status_code=200, raise_for_status=lambda: None,
        json=lambda: {"jobs": [{"id": 555, "title": "<b>Data Analyst</b>", "company": "Jooble Co",
                                "location": "Leeds", "salary": "£35,000", "link": "https://gb.jooble.org/j/555",
                                "snippet": "SQL and Power BI role"}]}))
    jb = integrations.search_feed("jooble", "data analyst", "Leeds")
    assert len(jb) == 1 and jb[0]["title"] == "Data Analyst" and jb[0]["source"] == "jooble"

    # 4. Careerjet UK API
    monkeypatch.setattr(integrations.settings, "careerjet_affid", "cj-key")
    monkeypatch.setattr(integrations.httpx, "get", lambda url, **kw: SimpleNamespace(
        status_code=200, raise_for_status=lambda: None,
        json=lambda: {"jobs": [{"title": "Assistant Accountant", "company": "CJ Firm", "locations": "Manchester",
                                "salary": "£32,000", "url": "https://www.careerjet.co.uk/j/1",
                                "description": "Month-end close and Xero"}]}))
    cj = integrations.search_feed("careerjet", "accountant", "Manchester")
    assert len(cj) == 1 and cj[0]["company"] == "CJ Firm" and cj[0]["source"] == "careerjet"

    # 5. Reed full description expansion
    monkeypatch.setattr(integrations.settings, "reed_api_key", "reed-key")
    def fake_reed_get(url, **kw):
        if "/jobs/999" in url:
            return SimpleNamespace(status_code=200, json=lambda: {"jobDescription": "<p>Full detailed description with SQL, Python, Power BI and stakeholder management responsibilities.</p>"})
        return SimpleNamespace(status_code=200, raise_for_status=lambda: None,
                               json=lambda: {"results": [{"jobId": 999, "jobTitle": "Data Analyst", "employerName": "Reed Co",
                                                          "locationName": "Leeds", "jobUrl": "https://www.reed.co.uk/jobs/999",
                                                          "jobDescription": "Short snippet..."}]})
    monkeypatch.setattr(integrations.httpx, "get", fake_reed_get)
    rd = integrations.search_feed("reed", "data analyst", "Leeds")
    assert len(rd) == 1 and "stakeholder management responsibilities" in rd[0]["description"]


def test_nhs_nested_location_greenhouse_desc_part_time_and_template(client, login, monkeypatch):
    from types import SimpleNamespace
    from app.db import SessionLocal
    from app.models import Candidate, Job, ResumeVersion, User
    from app.services import agent as agent_svc, company_boards as cb, integrations

    # 1. NHS nested <locations><location> + server-filtered part-time preservation
    xml_nested = """<?xml version="1.0" encoding="UTF-8"?>
    <nhsJobs><vacancyDetails>
      <id>5779013</id><reference>C9824-26</reference><title>Nursing Associate</title>
      <employer>Central London Trust</employer><description>Join our district nursing team.</description>
      <url>https://beta.jobs.nhs.uk/candidate/jobadvert/C9824-26</url>
      <locations><location>London, E1 1FR</location></locations>
    </vacancyDetails></nhsJobs>"""
    nhs_pt = integrations._parse_nhsjobs(xml_nested, part_time=True, server_filtered_part_time=True)
    assert len(nhs_pt) == 1 and nhs_pt[0]["location"] == "London, E1 1FR"
    assert "part-time" in nhs_pt[0]["description"].lower()

    # 2. Greenhouse part-time detection from HTML content (not just title)
    monkeypatch.setattr(cb, "_get", lambda url, params=None: SimpleNamespace(json=lambda: {
        "jobs": [{"id": 77, "title": "Support Specialist", "company_name": "Acme",
                  "location": {"name": "London, UK"}, "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/77",
                  "content": "<p>This is a Part-time (20 hours/week) role based in London.</p>"}]
    }))
    gh_jobs = cb._greenhouse("acme")
    assert len(gh_jobs) == 1 and gh_jobs[0]["part_time"] is True

    # 3. Full-time candidate skips part-time-only job in pre_screen; part-time candidate gets part_time CV template
    with SessionLocal() as db:
        ft = db.query(Candidate).filter(Candidate.employment_type == "full_time").first()
        pt = db.query(Candidate).filter(Candidate.employment_type == "part_time").first()
        u = db.query(User).filter(User.role == "executive").first()
        pt_job = Job(title="Care Support Worker", company="Bristol Care Co", location="Bristol",
                     description="Part-time role, 20 hours per week. Personal care and safeguarding.", source="manual", created_by=u.id)
        db.add(pt_job)
        db.flush()
        reason = agent_svc.pre_screen(db, ft, {"skills": ft.skills}, pt_job)
        assert reason and "full-time" in reason.lower()
        t = agent_svc.prepare_application(db, pt, pt_job, u, "approve",
                                          {"run_id": None, "candidate_id": pt.id, "job_id": pt_job.id, "dedupe_key": f"pt-{pt_job.id}"})
        rv = db.query(ResumeVersion).filter(ResumeVersion.candidate_id == pt.id, ResumeVersion.job_id == pt_job.id).first()
        assert rv and rv.template == "part_time" and t.id
        db.rollback()
