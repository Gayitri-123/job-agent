# Job Agent – Agency Edition

An internal operations platform for a UK recruitment agency, with a **Job Agent** that finds jobs for candidates every day and applies where the employer allows it. Executives take candidate CVs, analyse job descriptions, generate tailored UK CVs and cover letters, prepare applications, and track them through to an offer. Managers and admins assign work and monitor output.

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
make test           # 29 end-to-end API tests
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

## Job Agent

The agent runs once a day (at `agent_run_hour`, UK time) and on demand (**Run now** on the Job Agent page or on a candidate's Job Agent tab). For every enrolled candidate it:

1. searches the selected UK job sources with the candidate's target titles and locations (part-time jobs only for candidates who want part-time work)
2. skips jobs it has already considered or already applied to, and scores the rest against the candidate's record
3. for matches at or above the minimum score, writes a tailored CV and cover letter (the fabrication guard applies)
4. picks a route and records the decision:

| Route | When | What happens |
|---|---|---|
| Email | The advert asks for applications by email | Sent from the agency mailbox with the CV and cover letter as PDFs |
| Employer ATS | The advert is on a channel registered in `services/integrations.py` and controlled automation is on | Submitted through the channel; marked Applied only with its confirmation ID |
| Apply by hand | Anything else (job boards, sites with logins or CAPTCHAs) | Queued for the executive with documents ready; never automated |

**Job sources (UK jobs only — all 100% free, no paid subscriptions required).**

| Source | How | Needs |
|---|---|---|
| GOV.UK Find a Job | Official DWP UK public job service (`findajob.dwp.gov.uk`) | Nothing (no key needed) |
| NHS Jobs | Official NHS England & Wales job service (`jobs.nhs.uk`) | Nothing (no key needed) |
| Employers' careers pages | Public job-board APIs of Greenhouse, Lever, Ashby, Workable, SmartRecruiters and Recruitee (`services/company_boards.py`). Pre-configured with UK employers (Monzo, Deliveroo, Starling Bank, GoCardless, Skyscanner, Checkout.com, Octopus Energy, ClearBank, Wayve, Synthesia, Multiverse, Bosch, Wise) and customizable in Settings → Job Agent; non-UK roles are filtered out | Nothing (no key needed) |
| Reed.co.uk | Official Jobseeker API (fetches full job descriptions via `/jobs/{id}`) | `REED_API_KEY` (free developer key) |
| Adzuna UK | Official UK API (aggregates hundreds of thousands of UK jobs across boards including Totaljobs & CV-Library syndicated listings) | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` (free tier) |
| Jooble UK | Official UK Aggregator API (`gb.jooble.org`) | `JOOBLE_API_KEY` (free key) |
| Careerjet UK | Official UK Aggregator API (`en_GB`) | `CAREERJET_AFFID` (free affiliate ID) |
| LinkedIn, Indeed, Totaljobs, CV-Library, Indeed Flex, Job Today, Adia, Stint, Coople | Closed platforms / shift apps without an open public search API (their terms forbid scraping). Many of their listings are picked up via Adzuna/Jooble/Careerjet; for direct posts, executives use **Add a job** on the Job Agent page (or **Bulk upload**): paste the link and advert, pick candidates, and the agent automatically detects the source and prepares everything | — |
| Demo feed | 10 fictional jobs for demos; untick it for real use | — |

**Approval vs auto.** In `approve` mode (default) an executive approves each email/ATS application on the Job Agent page. In `auto` mode the agent sends by itself, except when the CV has gaps against the job's required skills or the candidate must approve their CV first; those still wait for approval.

**Guard rails.** Master switch (`agent_enabled`, off by default); separate per-candidate consent to automatic applying (staff record it on the candidate's Job Agent tab, or the candidate gives it in the portal; withdrawing it stops the agent for them); daily caps per candidate and for the whole agency; minimum match score; duplicate detection; every decision and email is in the audit log, the candidate's SAR export, and is removed on erasure.

**Email modes** (`MAIL_MODE` in `backend/.env`):
- `outbox` (default): nothing leaves the server. Emails are stored and shown in the **Outbox** tab. Emailed applications show as "Sent (test mode)" and don't count as applied.
- `smtp`: sent through the agency's own mailbox (`SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`). Only an email accepted by the mail server for the employer's own address marks the application Applied.
- `smtp` with `MAIL_REDIRECT_TO`: real emails, but all of them go to that test address instead of employers. Never counted as applied.

Executives get a daily summary email after the scheduled run (`agent_daily_summary`). The scheduler runs inside the API process (`RUN_AGENT_SCHEDULER=true`); run only one API process with it on.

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
| Email | `services/mailer.py`: outbox (test) or the agency's SMTP mailbox. Used by the Job Agent for applications and daily summaries. |
| Stripe | Phase 3, not built yet. |

## Production notes

- Use Alembic migrations instead of `create_all` (called on startup for the demo).
- Put the API behind HTTPS, store secrets in a secrets manager, and back up the database and storage.
- Store the JWT in an httpOnly cookie instead of `localStorage` before going live.
- Get a DPIA and a lawful-basis review signed off before processing real candidate data.
