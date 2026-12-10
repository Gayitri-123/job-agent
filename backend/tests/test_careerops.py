from datetime import timedelta

from app.db import SessionLocal
from app.models import Application, Job
from app.services import careerops as co
from app.utils import utcnow

PROFILE = {"skills": ["Python", "SQL", "Docker"], "preferred_titles": ["Data Analyst"],
           "experience": [{"company": "Acme", "title": "Data Analyst", "bullets": ["Cut reporting time by 40%"]}]}


def test_liveness_signals(monkeypatch):
    monkeypatch.setattr(co.settings, "liveness_check", True)
    assert co.check_liveness("http://x", fetch=lambda u: (404, ""))["status"] == "expired"
    assert co.check_liveness("http://x", fetch=lambda u: (200, "Sorry, this job has expired"))["status"] == "expired"
    assert co.check_liveness("http://x", fetch=lambda u: (200, "Apply now"))["status"] == "live"
    assert co.check_liveness("http://x", fetch=lambda u: (503, ""))["status"] == "unknown"

    def boom(u):
        raise TimeoutError()
    assert co.check_liveness("http://x", fetch=boom)["status"] == "unknown"
    assert co.check_liveness("http://x", source="demo_feed", fetch=lambda u: (404, ""))["status"] == "unknown"


def test_liveness_blocks_ssrf(monkeypatch):
    monkeypatch.setattr(co.settings, "liveness_check", True)

    def must_not_call(*a, **kw):
        raise AssertionError("network opener must not be called for private/loopback URLs")
    monkeypatch.setattr(co.urllib.request, "build_opener", must_not_call)

    for url in ("http://127.0.0.1:8010/api/health", "http://169.254.169.254/latest/meta-data/", "http://localhost:8010/"):
        res = co.check_liveness(url, source="manual")
        assert res["status"] == "unknown" and "ValueError" in res["reason"]


def test_cv_fact_check():
    ok = {"summary": "Analyst with 40% gains", "experience": [{"company": "Acme", "title": "Data Analyst", "bullets": ["Cut time by 40%"]}]}
    assert co.cv_fact_check(ok, PROFILE) == []
    bad = {"summary": "Delivered 300% growth", "experience": [{"company": "Acme", "title": "Head of Data", "bullets": []},
                                                              {"company": "Globex", "title": "CTO", "bullets": []}]}
    msgs = " ".join(co.cv_fact_check(bad, PROFILE))
    assert "Head of Data" in msgs and "Globex" in msgs and "300" in msgs


def test_work_auth():
    jd = "Unfortunately we are unable to offer visa sponsorship."
    assert co.work_auth_blocker("Skilled Worker visa – sponsorship required for new employer", jd)
    assert co.work_auth_blocker("British citizen – full right to work, no sponsorship required", jd) is None
    assert co.work_auth_blocker("Skilled Worker visa", "Great role, apply now") is None


def test_triage():
    assert co.triage(PROFILE, "Senior Data Analyst", "We use Python and SQL daily")["go"]
    assert not co.triage(PROFILE, "Plumber", "Fix pipes and boilers")["go"]


def test_reply_classification():
    assert co.classify_reply("We'd like to invite you to an interview")["suggested_status"] == "interview"
    assert co.classify_reply("Unfortunately you were not successful")["suggested_status"] == "rejected"
    assert co.classify_reply("We are pleased to offer you the role")["classification"] == "offer"
    assert co.classify_reply("Thank you for applying, under review")["classification"] == "acknowledged"
    assert co.classify_reply("hello")["suggested_status"] is None


def test_legitimacy_and_repost(client):
    with SessionLocal() as db:
        j1 = Job(title="Zed Analyst", company="Repostco", description="x" * 300, source="manual")
        j2 = Job(title="Zed Analyst", company="Repostco", description="Always hiring for future opportunities " + "x" * 300, source="manual")
        db.add_all([j1, j2])
        db.flush()
        res = co.legitimacy(db, j2)
        assert res["level"] == "caution" and any("Seen 2 times" in f for f in res["flags"])
        db.rollback()


def test_follow_up_cadence_and_analytics(client):
    with SessionLocal() as db:
        a = db.query(Application).filter(Application.candidate_id.isnot(None)).first()
        old = (a.status, a.date_submitted)
        a.status, a.date_submitted = "applied", utcnow() - timedelta(days=15)
        db.flush()
        rows = [r for r in co.follow_ups(db) if r["application_id"] == a.id]
        assert rows and rows[0]["stage"] == 2
        assert co.funnel(db)["submitted"] >= 1
        assert "by_channel" in co.patterns(db) and "verdict" in co.calibration(db)
        assert "gaps" in co.skill_gaps(db, a.candidate_id)
        a.status, a.date_submitted = old
        db.rollback()


def test_insights_endpoints(client, login):
    mgr, exe = login("manager@jobagent.demo"), login("aisha@jobagent.demo")
    assert client.get("/api/insights/funnel", headers=mgr).status_code == 200
    assert client.get("/api/insights/funnel", headers=exe).status_code == 403
    assert client.get("/api/insights/patterns", headers=mgr).json()["calibration"]
    assert client.get("/api/insights/follow-ups", headers=exe).status_code == 200
    apps = client.get("/api/applications", headers=exe).json()
    items = apps["items"] if isinstance(apps, dict) else apps
    aid = items[0]["id"]
    r = client.post(f"/api/insights/applications/{aid}/replies", headers=exe, json={"text": "Please attend an interview"})
    assert r.status_code == 200 and r.json()["classification"] == "interview"
    assert len(client.get(f"/api/insights/applications/{aid}/replies", headers=exe).json()) >= 1
