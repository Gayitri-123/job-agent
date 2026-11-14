# Job Agent – Agency Edition

An internal operations platform for a UK recruitment agency. Executives take candidate CVs, analyse job descriptions, generate tailored UK CVs and cover letters, prepare applications, and track them through to an offer. Managers and admins assign work and monitor output.

- **Frontend:** Next.js 14 (App Router), Tailwind CSS. `frontend/`, port 3010.
- **Backend:** FastAPI, SQLAlchemy 2. `backend/`, port 8010. OpenAPI docs at `/docs`.
- **Database:** SQLite for a zero-setup demo, PostgreSQL in production (`docker-compose.yml`). The test suite passes on both.
- **AI:** OpenAI, OpenRouter, Ollama or any other OpenAI-compatible API (`OPENAI_BASE_URL`), when `OPENAI_API_KEY` is set. Without a key it uses a deterministic local engine, so the demo runs with no cost. If the AI fails, the built-in engine takes over and warnings appear in the resume builder and on the admin dashboard.
- **Documents:** PDF (ReportLab) and DOCX (python-docx), with 6 UK CV templates.
- **Queue:** a DB-backed worker for bulk AI work. It runs in-process, or as separate `python -m app.worker` processes.

## Quick start

```bash
make install        # venv + pip + npm
make seed           # demo data (fictional people and companies)
make api            # terminal 1 → http://localhost:8010/docs
make web            # terminal 2 → http://localhost:3010
make test           # 16 end-to-end API tests
```

PostgreSQL: run `make db`, then set `DATABASE_URL=postgresql+psycopg://jobagent:jobagent@127.0.0.1:5441/jobagent` in `backend/.env` (start from `backend/.env.example`).

### Demo logins

| Role | Email | Password |
|---|---|---|
| Super Admin | admin@jobagent.demo | Admin123! |
| Agency Manager | manager@jobagent.demo | Manager123! |
| Executive | aisha@jobagent.demo (also tom@, megan@) | Exec123! |
| Candidate portal | oliver.bennett@example.com | Candidate123! |

## What's built

| Area | Where |
|---|---|
| Login, JWT, 4 roles; executives only see assigned candidates | `routers/auth.py`, `deps.py` |
| Candidate CRM: search, skill filter, assignment, multi-CV upload + parsing, history | `routers/candidates.py`, `/candidates` |
| JD upload/paste → analysis (skills, qualifications, experience, keywords, required docs) | `routers/jobs.py` |
| **AI resume builder**: tailored ATS CV, original-vs-tailored comparison, editable sections, version history, PDF/DOCX, candidate approval | `services/workflow.py`, `/builder` |
| Cover letters, plus drafted application answers from verified facts | `routers/documents.py`, `routers/applications.py` |
| Bulk workspace: paste many JDs or a CSV, auto-match candidates, queue processing with the 8 spec statuses | `routers/bulk.py`, `services/worker.py`, `/bulk` |
| Application tracker: 10 statuses, pre-submission checklist, evidence capture, duplicate detection, CSV export | `/applications` |
| Executive dashboard (daily target progress, weekly chart, activity) and Admin analytics (per-exec tables, AI cost, failures, exports) | `routers/dashboard.py` |
| Candidate portal: profile, CV upload, consent, generated CVs (if enabled), progress, data export, erasure request | `routers/portal.py`, `/portal` |
| Settings: daily target (agency default and per executive), human-review gate, automation switch and rate limit, retention, AI budget | `/admin/settings` |
| Audit log of every login, generation, status change, export and erasure | `/admin/audit` |

## Guard rails (how the hard requirements are enforced)

- **No fabrication.** Whichever engine runs, every generated CV goes through `services/guard.py`. Skills, employers, job titles, dates, qualifications and certifications must already exist in the candidate's record, and anything else is removed and reported. Bullets are matched back to source bullets, and new numbers or metrics are flagged. JD requirements the candidate doesn't meet become **gaps** for the executive to review, never CV content.
- **No unconfirmed "Applied".** You can't set `Applied` by editing the status. The submit actions need a completed checklist (consent, CV attached, gaps reviewed, documents reviewed, answers verified, no duplicate, candidate approval where required) **plus** evidence (a confirmation reference, email text or a screenshot/PDF). The post-submission statuses (Interview, Offer…) need a confirmed submission.
- **Automation only where permitted.** Automated submission is off by default. When enabled, it works only through channels registered in `services/integrations.py`. The registry holds one demo channel, a sandbox ATS at `sandbox-ats.example.org`. Each channel is rate-limited and audited, and it needs a confirmation ID back from the employer system. Everything else goes through the employer's official portal by hand. The code never touches CAPTCHA, OTP or anti-bot systems.
- **Consent.** Without processing consent, no documents can be generated. Without application consent, no submission is possible.
- **Daily target.** 100 per executive by default and configurable. It's a productivity goal, and only confirmed submissions count toward it.

## UK GDPR / DPA 2018

- Phone and work-authorisation fields are encrypted in the database (Fernet). Uploaded CVs and evidence files are encrypted on disk.
- Subject access export (Art. 15/20): managers use *Export data (SAR)* on a candidate, and candidates use *Download my data* in the portal.
- Erasure (Art. 17): the candidate requests it in the portal and it's flagged on the admin dashboard. Only a Super Admin can carry it out. Erasure removes files, CV versions, letters, applications and bulk items, and deactivates the portal login. Only an anonymised audit entry is kept.
- Retention: records not updated within `retention_days` are flagged on the admin dashboard for review.
- With `ENVIRONMENT=production`, the API refuses to start with a weak `SECRET_KEY`, a missing `ENCRYPTION_KEY`, or SQLite.

## Integration points

| Integration | Status |
|---|---|
| AI provider | `services/ai.py`. Provider, model and per-token prices come from env (see `.env.example` for OpenAI, OpenRouter and Ollama), and usage/cost goes into `ai_usage`. The admin's **Monthly AI budget** is a hard cap on that recorded cost (0 = no cap). Set provider-side limits too, since recorded cost is an estimate. |
| Job feeds | Reed and Adzuna clients in `services/integrations.py` (set API keys). The demo feed works without keys. |
| Employer ATS | Subclass `Channel` and register it in `CHANNELS`/`CHANNEL_HOSTS`, only for an employer or ATS whose terms allow automated submission. |
| Storage | `services/storage.py` (`save`/`load`/`delete`). Swap in S3 or Supabase Storage. |
| Queue | `services/worker.py` claims rows atomically. Run more `make worker` processes to scale, or replace it with Celery/RQ. |
| Stripe / email notifications | Phase 3, not built yet. |

## Production notes

- Use Alembic migrations instead of `create_all` (called on startup for the demo).
- Put the API behind HTTPS, store secrets in a secrets manager, and back up the database and storage.
- Store the JWT in an httpOnly cookie instead of `localStorage` before going live.
- Get a DPIA and a lawful-basis review signed off before processing real candidate data.
