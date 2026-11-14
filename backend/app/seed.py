"""Seed realistic demo data. Run: python -m app.seed  (add --reset to wipe first).
All people and companies are fictional."""
import random
import sys
from datetime import date, datetime, timedelta

from sqlalchemy import update

from .db import Base, SessionLocal, engine
from .models import (Application, AppSetting, AuditLog, BulkBatch, BulkItem, Candidate, DEFAULT_SETTINGS, Job, User)
from .security import hash_password
from .services.workflow import create_application, generate_cover_letter, generate_resume
from .utils import utcnow

random.seed(42)

USERS = [
    ("admin@jobagent.demo", "Priya Shah", "super_admin", "Admin123!"),
    ("manager@jobagent.demo", "Daniel Hughes", "manager", "Manager123!"),
    ("aisha@jobagent.demo", "Aisha Rahman", "executive", "Exec123!"),
    ("tom@jobagent.demo", "Tom Fletcher", "executive", "Exec123!"),
    ("megan@jobagent.demo", "Megan O'Neill", "executive", "Exec123!"),
]

CANDIDATES = [
    dict(full_name="Oliver Bennett", email="oliver.bennett@example.com", phone="07700 900101", location="Leeds",
         headline="Data Analyst", employment_type="full_time", desired_salary="£32,000 – £38,000", notice_period="1 month",
         work_authorisation="British citizen – full right to work in the UK, no sponsorship required",
         profile_summary="Data analyst with a background in insurance reporting.",
         skills=["SQL", "Excel", "Power BI", "Python", "Data Analysis", "Data Visualisation", "Stakeholder Management", "Communication"],
         preferred_titles=["Data Analyst", "BI Analyst", "Reporting Analyst"], preferred_locations=["Leeds", "Remote"],
         experience=[
             dict(title="Data Analyst", company="Pennine Mutual Insurance", location="Leeds", start="Mar 2022", end="Present",
                  bullets=["Built 14 Power BI dashboards used by claims and underwriting teams",
                           "Wrote SQL queries against a SQL Server warehouse to automate weekly reporting, saving 6 hours per week",
                           "Cleaned and analysed policy data in Python (pandas) to identify fraud indicators",
                           "Presented monthly KPI reporting to senior stakeholders"]),
             dict(title="Reporting Assistant", company="Aire Valley Logistics", location="Bradford", start="Sep 2020", end="Feb 2022",
                  bullets=["Maintained Excel reporting packs for fleet performance", "Produced daily delivery KPI reporting for operations managers",
                           "Supported data entry and reconciliation of driver timesheets"]),
         ],
         education=[dict(qualification="BSc (Hons) Mathematics", institution="University of Leeds", start="2017", end="2020", grade="2:1")],
         certifications=[dict(name="Microsoft Certified: Power BI Data Analyst Associate", issuer="Microsoft", year="2023")]),
    dict(full_name="Fatima Begum", email="fatima.begum@example.com", phone="07700 900102", location="Bristol",
         headline="Senior Care Assistant", employment_type="part_time", desired_salary="£12.50+ per hour", notice_period="2 weeks",
         work_authorisation="Indefinite leave to remain – full right to work in the UK, no sponsorship required",
         skills=["Personal Care", "Medication Administration", "Care Planning", "Safeguarding", "Dementia Care", "Manual Handling", "Infection Control", "First Aid"],
         preferred_titles=["Care Assistant", "Senior Care Assistant", "Support Worker"], preferred_locations=["Bristol", "Bath"],
         experience=[
             dict(title="Senior Care Assistant", company="Clifton Grange Care Home", location="Bristol", start="Jan 2021", end="Present",
                  bullets=["Lead a team of 5 care assistants on day shifts in a 40-bed residential home",
                           "Administer medication using an eMAR system and complete MAR audits",
                           "Write and review person-centred care plans with residents and families",
                           "Support residents living with dementia using reminiscence techniques"]),
             dict(title="Care Assistant", company="Avon Home Care Services", location="Bristol", start="Jun 2018", end="Dec 2020",
                  bullets=["Delivered personal care to clients in their own homes", "Followed safeguarding procedures and reported concerns promptly",
                           "Supported clients with meal preparation and mobility using manual handling equipment"]),
         ],
         education=[dict(qualification="Level 3 Diploma in Health and Social Care", institution="City of Bristol College", start="2019", end="2020", grade="")],
         certifications=[dict(name="Care Certificate", issuer="Skills for Care", year="2018"), dict(name="Enhanced DBS (Update Service)", issuer="DBS", year="2024"),
                         dict(name="First Aid at Work", issuer="St John Ambulance", year="2023")]),
    dict(full_name="James Whitaker", email="james.whitaker@example.com", phone="07700 900103", location="London",
         headline="Python Backend Developer", employment_type="full_time", desired_salary="£60,000 – £70,000", notice_period="1 month",
         work_authorisation="British citizen – full right to work in the UK, no sponsorship required",
         skills=["Python", "FastAPI", "Django", "PostgreSQL", "REST APIs", "Docker", "Git", "CI/CD", "AWS", "Redis", "Unit Testing", "Agile"],
         preferred_titles=["Backend Developer", "Python Developer", "Software Engineer"], preferred_locations=["London", "Remote"],
         experience=[
             dict(title="Backend Developer", company="Thameslink Payments Ltd", location="London", start="Apr 2021", end="Present",
                  bullets=["Design and maintain FastAPI microservices handling 2 million card transactions per day",
                           "Migrated a legacy Django monolith to containerised services on AWS ECS using Docker",
                           "Introduced GitHub Actions CI/CD pipelines, cutting release time from 2 days to 3 hours",
                           "Optimised PostgreSQL queries and added Redis caching to reduce API latency by 40%"]),
             dict(title="Junior Python Developer", company="Brightwave Digital", location="London", start="Aug 2019", end="Mar 2021",
                  bullets=["Built REST APIs in Django REST Framework for client e-commerce platforms", "Wrote unit tests with pytest to raise coverage to 85%",
                           "Worked in two-week Agile sprints with designers and QA"]),
         ],
         education=[dict(qualification="BSc (Hons) Computer Science", institution="University of Kent", start="2016", end="2019", grade="First Class")],
         certifications=[dict(name="AWS Certified Developer – Associate", issuer="Amazon Web Services", year="2022")]),
    dict(full_name="Sophie Clarke", email="sophie.clarke@example.com", phone="07700 900104", location="Manchester",
         headline="Assistant Accountant", employment_type="full_time", desired_salary="£32,000", notice_period="1 month",
         work_authorisation="British citizen – full right to work in the UK, no sponsorship required",
         skills=["Management Accounts", "Month-End Close", "Reconciliations", "VAT Returns", "Xero", "Sage", "Advanced Excel", "Accounts Payable"],
         preferred_titles=["Assistant Accountant", "Management Accountant"], preferred_locations=["Manchester", "Salford", "Stockport"],
         experience=[
             dict(title="Assistant Accountant", company="Northern Quarter Hospitality Group", location="Manchester", start="Feb 2022", end="Present",
                  bullets=["Prepare monthly management accounts for 9 restaurant sites", "Complete month-end close, accruals and prepayments",
                           "Reconcile bank, credit card and intercompany accounts in Xero", "Prepare quarterly VAT returns under Making Tax Digital"]),
             dict(title="Accounts Assistant", company="Salford Building Supplies", location="Salford", start="Jul 2019", end="Jan 2022",
                  bullets=["Processed 400+ supplier invoices per month in Sage 50", "Ran weekly supplier payment runs", "Supported the year-end audit with schedules"]),
         ],
         education=[dict(qualification="AAT Level 4 Diploma in Professional Accounting", institution="Manchester College", start="2019", end="2021", grade="")],
         certifications=[dict(name="AAT Full Member (MAAT)", issuer="AAT", year="2021")]),
    dict(full_name="Daniel Kowalski", email="daniel.kowalski@example.com", phone="07700 900105", location="Coventry",
         headline="Warehouse Team Leader", employment_type="full_time", desired_salary="£26,000", notice_period="1 week",
         work_authorisation="EU Settlement Scheme – settled status, full right to work in the UK",
         skills=["Warehouse Operations", "Picking and Packing", "Stock Control", "Counterbalance Forklift", "Reach Truck", "Health and Safety", "Team Leadership", "KPI Reporting"],
         preferred_titles=["Warehouse Operative", "Warehouse Team Leader", "Forklift Driver"], preferred_locations=["Coventry", "Rugby", "Birmingham"],
         experience=[
             dict(title="Warehouse Team Leader", company="Arden Fulfilment Centre", location="Coventry", start="May 2021", end="Present",
                  bullets=["Supervise a team of 12 operatives across picking, packing and dispatch", "Hit 99.2% pick accuracy against a 98% target",
                           "Run daily health and safety briefings and toolbox talks", "Coordinate stock counts and investigate inventory discrepancies"]),
             dict(title="Warehouse Operative", company="M6 Parcel Hub", location="Rugby", start="Mar 2018", end="Apr 2021",
                  bullets=["Operated counterbalance and reach trucks to load and unload trailers", "Picked and packed customer orders using RF scanners"]),
         ],
         education=[dict(qualification="Technical Secondary School Diploma", institution="Zespół Szkół Technicznych, Kraków", start="2010", end="2014", grade="")],
         certifications=[dict(name="Counterbalance Forklift Licence (RTITB)", issuer="RTITB", year="2018"), dict(name="Reach Truck Licence (RTITB)", issuer="RTITB", year="2019")]),
    dict(full_name="Grace Okafor", email="grace.okafor@example.com", phone="07700 900106", location="Birmingham",
         headline="Registered Nurse (Adult)", employment_type="full_time", desired_salary="Band 5/6", notice_period="4 weeks",
         work_authorisation="Health and Care Worker visa – current sponsorship transferable; sponsorship required for new employer",
         skills=["Patient Care", "Clinical Assessment", "Medication Administration", "Wound Care", "Phlebotomy", "Infection Control", "Safeguarding", "Care Planning"],
         preferred_titles=["Staff Nurse", "Registered Nurse"], preferred_locations=["Birmingham", "Wolverhampton"],
         experience=[
             dict(title="Staff Nurse – Acute Medical Unit", company="Midlands Community Hospital Trust", location="Birmingham", start="Oct 2022", end="Present",
                  bullets=["Deliver nursing care to up to 8 acutely unwell adult patients per shift", "Carry out clinical assessments, NEWS2 observations and escalation",
                           "Administer IV medication and manage wound care plans", "Mentor newly qualified nurses and student nurses"]),
         ],
         education=[dict(qualification="BSc (Hons) Adult Nursing", institution="University of Lagos", start="2014", end="2018", grade="")],
         certifications=[dict(name="NMC Registration (Adult Nursing)", issuer="Nursing and Midwifery Council", year="2022"),
                         dict(name="Immediate Life Support (ILS)", issuer="Resuscitation Council UK", year="2024")]),
    dict(full_name="Harry Patel", email="harry.patel@example.com", phone="07700 900107", location="Nottingham",
         headline="Graduate – Business Management", employment_type="full_time", desired_salary="£25,000+", notice_period="Immediately available",
         work_authorisation="British citizen – full right to work in the UK, no sponsorship required",
         skills=["Microsoft Office", "Excel", "Customer Service", "Market Research", "Presentation Skills", "Teamwork", "Social Media"],
         preferred_titles=["Graduate Scheme", "Business Analyst", "Marketing Assistant"], preferred_locations=["Nottingham", "Leicester", "Derby"],
         experience=[
             dict(title="Sales Assistant (part-time)", company="Broadmarsh Sports", location="Nottingham", start="Sep 2021", end="Jun 2024",
                  bullets=["Served customers and handled cash and card payments", "Supported visual merchandising for seasonal promotions"]),
         ],
         education=[dict(qualification="BA (Hons) Business Management", institution="Nottingham Trent University", start="2021", end="2024", grade="2:1"),
                    dict(qualification="A-levels: Business (A), Economics (B), Maths (B)", institution="Bilborough College", start="2019", end="2021", grade="")],
         certifications=[]),
    dict(full_name="Emily Robertson", email="emily.robertson@example.com", phone="07700 900108", location="Glasgow",
         headline="Digital Marketing Executive", employment_type="full_time", desired_salary="£30,000 – £34,000", notice_period="1 month",
         work_authorisation="British citizen – full right to work in the UK, no sponsorship required",
         skills=["Digital Marketing", "SEO", "PPC", "Google Ads", "Google Analytics", "Social Media", "Email Marketing", "Mailchimp", "Content Writing"],
         preferred_titles=["Digital Marketing Executive", "Marketing Manager"], preferred_locations=["Glasgow", "Edinburgh", "Remote"],
         experience=[
             dict(title="Digital Marketing Executive", company="Clydeside Outdoor Gear", location="Glasgow", start="Jan 2022", end="Present",
                  bullets=["Manage a £15,000 monthly Google Ads budget across search and shopping", "Grew organic traffic by 65% in 12 months through SEO content",
                           "Run weekly Mailchimp email campaigns to 40,000 subscribers", "Report campaign performance in Google Analytics 4"]),
             dict(title="Marketing Assistant", company="Merchant City Events", location="Glasgow", start="Jun 2020", end="Dec 2021",
                  bullets=["Scheduled social media content across Instagram, Facebook and LinkedIn", "Wrote copy for event listings and newsletters"]),
         ],
         education=[dict(qualification="MA (Hons) English Literature", institution="University of Glasgow", start="2016", end="2020", grade="2:1")],
         certifications=[dict(name="Google Ads Search Certification", issuer="Google", year="2024")]),
    dict(full_name="Mohammed Ali", email="mohammed.ali@example.com", phone="07700 900109", location="Birmingham",
         headline="IT Support Analyst", employment_type="full_time", desired_salary="£28,000 – £32,000", notice_period="1 month",
         work_authorisation="British citizen – full right to work in the UK, no sponsorship required",
         skills=["IT Support", "Active Directory", "Office 365", "Networking", "ITIL", "ServiceNow", "Windows", "Customer Service"],
         preferred_titles=["IT Support Analyst", "2nd Line Support", "Service Desk Analyst"], preferred_locations=["Birmingham", "Solihull"],
         experience=[
             dict(title="IT Support Analyst (2nd Line)", company="Brindleyplace Legal LLP", location="Birmingham", start="Jul 2021", end="Present",
                  bullets=["Resolve an average of 25 tickets per day in ServiceNow within SLA", "Administer Active Directory users, groups and Office 365 licences",
                           "Configure laptops and mobile devices via Intune for 300 staff", "Troubleshoot LAN, Wi-Fi and VPN connectivity issues"]),
             dict(title="Service Desk Analyst", company="Digbeth Managed IT", location="Birmingham", start="Sep 2019", end="Jun 2021",
                  bullets=["Provided 1st line telephone and remote support to SME clients", "Logged and escalated incidents following ITIL processes"]),
         ],
         education=[dict(qualification="BTEC Level 3 Extended Diploma in IT", institution="South & City College Birmingham", start="2017", end="2019", grade="DDM")],
         certifications=[dict(name="CompTIA A+", issuer="CompTIA", year="2020"), dict(name="ITIL 4 Foundation", issuer="Axelos", year="2022")]),
    dict(full_name="Chloe Evans", email="chloe.evans@example.com", phone="07700 900110", location="Cardiff",
         headline="Teaching Assistant", employment_type="part_time", desired_salary="Pro rata TA2 scale", notice_period="Half a term",
         work_authorisation="British citizen – full right to work in the UK, no sponsorship required",
         skills=["Classroom Support", "SEND", "Phonics", "Behaviour Management", "Safeguarding", "First Aid", "Communication"],
         preferred_titles=["Teaching Assistant", "Learning Support Assistant"], preferred_locations=["Cardiff", "Newport"],
         experience=[
             dict(title="Teaching Assistant", company="Llandaff Primary School", location="Cardiff", start="Sep 2020", end="Present",
                  bullets=["Support a Year 2 class of 30 pupils, including 4 with SEND", "Deliver small-group phonics interventions",
                           "Implement behaviour management plans with the class teacher", "Act as a designated paediatric first aider"]),
         ],
         education=[dict(qualification="Level 3 Certificate in Supporting Teaching and Learning", institution="Cardiff and Vale College", start="2019", end="2020", grade="")],
         certifications=[dict(name="Paediatric First Aid", issuer="St John Ambulance Cymru", year="2023"), dict(name="Enhanced DBS", issuer="DBS", year="2023")]),
    dict(full_name="Ben Thompson", email="ben.thompson@example.com", phone="07700 900111", location="Sheffield",
         headline="Project Manager", employment_type="full_time", desired_salary="£50,000 – £58,000", notice_period="3 months",
         work_authorisation="British citizen – full right to work in the UK, no sponsorship required",
         skills=["Project Management", "PRINCE2", "Agile", "Stakeholder Management", "Risk Management", "Budgeting", "Jira", "Supply Chain"],
         preferred_titles=["Project Manager", "Programme Manager"], preferred_locations=["Sheffield", "Leeds", "Remote"],
         experience=[
             dict(title="Project Manager", company="Steel City Engineering plc", location="Sheffield", start="Jan 2019", end="Present",
                  bullets=["Deliver capital and process-improvement projects worth up to £4m", "Manage stakeholders across operations, finance and suppliers",
                           "Maintain RAID logs and lead monthly risk management reviews", "Introduced Jira for project tracking across a 25-person PMO"]),
             dict(title="Project Coordinator", company="Don Valley Logistics", location="Rotherham", start="Jun 2015", end="Dec 2018",
                  bullets=["Coordinated warehouse automation projects and supplier schedules", "Tracked project budgets and produced weekly status reports"]),
         ],
         education=[dict(qualification="BEng (Hons) Mechanical Engineering", institution="University of Sheffield", start="2011", end="2015", grade="2:1")],
         certifications=[dict(name="PRINCE2 Practitioner", issuer="Axelos", year="2019"), dict(name="APM Project Fundamentals Qualification", issuer="APM", year="2017")]),
    dict(full_name="Aaliyah Mensah", email="aaliyah.mensah@example.com", phone="07700 900112", location="London",
         headline="Customer Service Advisor", employment_type="either", desired_salary="£24,000+", notice_period="2 weeks",
         work_authorisation="British citizen – full right to work in the UK, no sponsorship required",
         skills=["Customer Service", "Complaint Handling", "CRM", "Salesforce", "Data Entry", "Cash Handling", "Communication", "Multitasking"],
         preferred_titles=["Customer Service Advisor", "Customer Success", "Receptionist"], preferred_locations=["London"],
         experience=[
             dict(title="Customer Service Advisor", company="Canary Wharf Energy Co", location="London", start="Mar 2022", end="Present",
                  bullets=["Handle 60+ inbound customer calls and emails per day", "Resolve billing complaints and log cases in Salesforce",
                           "Achieved a 92% customer satisfaction score in 2024"]),
             dict(title="Retail Assistant", company="Stratford Fashion Outlet", location="London", start="Jan 2020", end="Feb 2022",
                  bullets=["Operated tills and handled cash reconciliation", "Assisted customers with returns and exchanges"]),
         ],
         education=[dict(qualification="BTEC Level 3 Business", institution="Newham College", start="2018", end="2020", grade="DMM")],
         certifications=[]),
]

JD_TEMPLATES = [
    ("Data Analyst", ["Leeds", "Manchester", "Remote"], "Data Analyst – {company}\n\nWhat you'll do:\n- Build dashboards in Power BI or Tableau\n- Write SQL to extract and transform data\n- Present insights to stakeholders\n\nEssential:\n- SQL\n- Excel\n- Data visualisation\n- 2+ years' experience in a data role\n\nDesirable:\n- Python\n- Degree in a numerate subject\n\nYou must have the right to work in the UK."),
    ("BI Analyst", ["Leeds", "York"], "BI Analyst\n\nResponsibilities:\n- Own our Power BI estate\n- Data modelling and ETL\n\nRequirements:\n- Power BI\n- SQL\n- Data modelling\n- Stakeholder management\n\nNice to have:\n- Azure\n- dbt\n\nPlease include a cover letter."),
    ("Care Assistant", ["Bristol", "Bath"], "Care Assistant – {company}\n\nResponsibilities:\n- Personal care and support\n- Medication administration\n- Care planning records\n\nEssential:\n- Safeguarding knowledge\n- Manual handling\n- Enhanced DBS\n\nDesirable:\n- Care Certificate\n- Dementia care\n\nPart-time and full-time hours available."),
    ("Python Developer", ["London", "Remote"], "Python Developer\n\nRequirements:\n- Python\n- Django or FastAPI\n- PostgreSQL\n- REST APIs\n- Docker\n- 3+ years' experience\n\nNice to have:\n- Kubernetes\n- AWS\n- Terraform\n\nPlease include a cover letter."),
    ("Software Engineer", ["London", "Cambridge"], "Software Engineer\n\nWhat you'll need:\n- Python or Java\n- Microservices\n- CI/CD\n- Unit testing\n- Agile\n\nDesirable:\n- GCP\n- Kubernetes\n- Degree in Computer Science"),
    ("Assistant Accountant", ["Manchester", "Stockport"], "Assistant Accountant\n\nResponsibilities:\n- Month-end close\n- Reconciliations\n- Management accounts\n\nRequirements:\n- AAT qualified\n- Sage or Xero\n- Advanced Excel\n\nDesirable:\n- ACCA\n- Payroll"),
    ("Warehouse Operative", ["Coventry", "Birmingham"], "Warehouse Operative\n\nDuties:\n- Picking and packing\n- Stock control\n- Health and safety\n\nEssential:\n- Warehouse operations experience\n\nDesirable:\n- Counterbalance forklift licence\n- Reach truck"),
    ("Staff Nurse", ["Birmingham", "Wolverhampton"], "Staff Nurse (Band 5)\n\nEssential:\n- NMC registration\n- Patient care\n- Clinical assessment\n- Medication administration\n\nDesirable:\n- Phlebotomy\n- Wound care\n\nSponsorship is available for suitably qualified candidates."),
    ("Graduate Business Analyst", ["Nottingham", "Leicester", "Derby"], "Graduate Business Analyst Scheme\n\nAbout you:\n- 2:1 degree in any discipline\n- Excel\n- Presentation skills\n- Teamwork\n\nDesirable:\n- SQL\n- Power BI"),
    ("Digital Marketing Executive", ["Glasgow", "Edinburgh"], "Digital Marketing Executive\n\nRequirements:\n- SEO\n- PPC / Google Ads\n- Google Analytics\n- Email marketing\n- 2+ years' experience\n\nNice to have:\n- HubSpot\n- Copywriting"),
    ("IT Support Analyst", ["Birmingham", "Solihull"], "2nd Line IT Support Analyst\n\nEssential:\n- Active Directory\n- Office 365\n- Networking\n- ITIL\n\nDesirable:\n- Azure\n- CompTIA certification"),
    ("Teaching Assistant", ["Cardiff", "Newport"], "Teaching Assistant (Part-Time)\n\nEssential:\n- Classroom support experience\n- Safeguarding\n- Enhanced DBS\n\nDesirable:\n- SEND experience\n- Phonics\n- First aid"),
    ("Project Manager", ["Sheffield", "Leeds"], "Project Manager\n\nRequirements:\n- PRINCE2\n- Stakeholder management\n- Risk management\n- Budgeting\n- 5+ years' experience\n\nDesirable:\n- Agile\n- PMP"),
    ("Customer Service Advisor", ["London"], "Customer Service Advisor\n\nResponsibilities:\n- Handle inbound calls and emails\n- Complaint handling\n\nEssential:\n- Customer service\n- CRM systems\n- Communication\n\nDesirable:\n- Salesforce"),
]
COMPANIES = ["Harbourline Insurance", "Kestrel Analytics", "Northbridge Fintech", "Willowmead Care Homes", "Severn Health Partners",
             "Oakfield Digital", "Granite Software", "Fenwick & Rowe LLP", "Pennine Accountancy", "Midlands Distribution Co",
             "Trent Valley Logistics", "Riverside NHS Partnership", "Castlegate Consulting", "Highland Retail Group",
             "Brightside Energy", "Lumen Legal", "Arrowpoint Schools Trust", "Ironbridge Projects", "Blue Harbour Telecom", "Saltire Media"]

TITLE_FOR = {0: [0, 1, 8], 1: [2], 2: [3, 4], 3: [5], 4: [6], 5: [7], 6: [8, 0], 7: [9], 8: [10], 9: [11], 10: [12], 11: [13]}


def reset():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def seed():
    Base.metadata.create_all(engine)
    db = SessionLocal()
    if db.query(User).count():
        print("Database already seeded (use --reset to rebuild).")
        return
    users = {}
    for email, name, role, pw in USERS:
        u = User(email=email, full_name=name, role=role, password_hash=hash_password(pw), last_login_at=utcnow() - timedelta(hours=random.randint(1, 30)))
        db.add(u)
        users[email] = u
    for k, v in DEFAULT_SETTINGS.items():
        db.add(AppSetting(key=k, value=v))
    db.flush()
    execs = [users["aisha@jobagent.demo"], users["tom@jobagent.demo"], users["megan@jobagent.demo"]]

    cands = []
    for i, data in enumerate(CANDIDATES):
        c = Candidate(**data, assigned_executive_id=execs[i % 3].id, consent_processing=True, consent_applications=True,
                      consent_recorded_at=utcnow() - timedelta(days=40), approval_required=(i == 2))
        db.add(c)
        cands.append(c)
    db.flush()
    portal_user = User(email="oliver.bennett@example.com", full_name="Oliver Bennett", role="candidate", password_hash=hash_password("Candidate123!"))
    db.add(portal_user)
    db.flush()
    cands[0].user_id = portal_user.id
    # one candidate without consent to show the guard rail, one unassigned
    extra = Candidate(full_name="Lewis Grant", email="lewis.grant@example.com", location="Edinburgh", headline="Retail Supervisor",
                      skills=["Retail Sales", "Team Leadership", "Stock Control", "Cash Handling", "Visual Merchandising"],
                      experience=[dict(title="Retail Supervisor", company="Princes Street Books", location="Edinburgh", start="Feb 2020", end="Present",
                                       bullets=["Supervise 8 staff across weekday shifts", "Manage stock control and weekly deliveries"])],
                      education=[], certifications=[], employment_type="full_time", consent_processing=False, consent_applications=False)
    db.add(extra)
    db.flush()

    # jobs + applications across the last 14 days
    today = date.today()
    statuses_old = ["applied"] * 5 + ["pending"] * 4 + ["interview"] * 2 + ["rejected"] * 3 + ["offer"] + ["failed"]
    job_counter = 1000
    for day_offset in range(13, -1, -1):
        d = today - timedelta(days=day_offset)
        if d.weekday() >= 5 and day_offset != 0:
            continue
        for ex in execs:
            mine = [c for c in cands if c.assigned_executive_id == ex.id]
            n = random.randint(9, 16) if day_offset else random.randint(5, 8)
            for _ in range(n):
                c = random.choice(mine)
                ci = cands.index(c)
                tpl_i = random.choice(TITLE_FOR[ci])
                title, locs, jd = JD_TEMPLATES[tpl_i]
                company = random.choice(COMPANIES)
                job_counter += 1
                seniority = random.choice(["", "", "Senior ", "Junior "]) if tpl_i not in (8,) else ""
                job = Job(title=f"{seniority}{title}", company=company, location=random.choice(locs), job_reference=f"REF-{job_counter}",
                          url=f"https://careers.example.org/{company.lower().replace(' ', '-').replace('&', 'and')}/{job_counter}",
                          description=jd.format(company=company), source=random.choice(["manual", "csv", "demo_feed"]), created_by=ex.id)
                db.add(job)
                db.flush()
                rv = generate_resume(db, ex, c, job, random.choice(["modern", "ats", "technical", "experienced"]))
                cl = generate_cover_letter(db, ex, c, job)[0] if random.random() < 0.7 else None
                app, dup = create_application(db, ex, c, job, rv, cl, status="ready_for_review")
                if dup:
                    continue
                ts = datetime(d.year, d.month, d.day, random.randint(8, 16), random.randint(0, 59))
                if ts > utcnow():  # today's demo rows must not be in the future
                    ts = utcnow() - timedelta(minutes=random.randint(10, 240))
                for obj in (job, rv, app) + ((cl,) if cl else ()):
                    obj.created_at = ts
                app.date_prepared = ts
                for etype, eid in (("resume_version", rv.id), ("application", app.id)) + ((("cover_letter", cl.id),) if cl else ()):
                    db.execute(update(AuditLog).where(AuditLog.entity_type == etype, AuditLog.entity_id == eid).values(created_at=ts))
                if day_offset == 0:
                    st = random.choice(["applied", "applied", "applied", "ready_for_review", "resume_generated", "failed"])
                elif day_offset < 3:
                    st = random.choice(statuses_old[:9] + ["ready_for_review"])
                else:
                    st = random.choice(statuses_old)
                app.status = st
                if st in ("applied", "pending", "interview", "rejected", "offer"):
                    app.date_submitted = ts + timedelta(minutes=random.randint(5, 50))
                    app.submission_method = "manual_portal"
                    app.submission_evidence = f"Confirmation email received – reference APP-{random.randint(100000, 999999)}"
                    app.checklist = {k: {**v, "ok": True} for k, v in (app.checklist or {}).items()}
                elif st == "failed":
                    app.failure_reason = random.choice(["Employer portal closed the vacancy before submission",
                                                        "Portal requires candidate to create an account (OTP sent to candidate)",
                                                        "Duplicate application detected on employer side"])
                app.updated_at = app.date_submitted or ts
                db.add(AuditLog(user_id=ex.id, action="application.submitted" if app.date_submitted else "application.created",
                                entity_type="application", entity_id=app.id, summary=f"{c.full_name} → {job.title} @ {job.company}",
                                created_at=app.updated_at))
        db.flush()

    # a sample bulk batch awaiting processing for Aisha
    aisha = execs[0]
    b = BulkBatch(name="Monday Leeds data roles", executive_id=aisha.id, template="ats", generate_cover_letters=True)
    db.add(b)
    db.flush()
    for k, (title, comp) in enumerate([("Reporting Analyst", "Kestrel Analytics"), ("Junior BI Developer", "Harbourline Insurance"),
                                       ("Insight Analyst", "Brightside Energy")]):
        j = Job(title=title, company=comp, location="Leeds", job_reference=f"BULK-{k + 1}", url=f"https://careers.example.org/bulk/{k + 1}",
                description=JD_TEMPLATES[0][2].format(company=comp), source="bulk", created_by=aisha.id)
        db.add(j)
        db.flush()
        db.add(BulkItem(batch_id=b.id, job_id=j.id, candidate_id=cands[0].id if k < 2 else None))
    # a sandbox-ATS job to demo controlled automation
    j = Job(title="Data Analyst (Sandbox ATS demo)", company="Sandbox Employer Ltd", location="Leeds", job_reference="SBX-001",
            url="https://sandbox-ats.example.org/jobs/SBX-001", description=JD_TEMPLATES[0][2].format(company="Sandbox Employer Ltd"),
            source="manual", created_by=aisha.id)
    db.add(j)
    db.commit()
    print(f"Seeded {db.query(User).count()} users, {db.query(Candidate).count()} candidates, {db.query(Job).count()} jobs, "
          f"{db.query(Application).count()} applications.")


if __name__ == "__main__":
    if "--reset" in sys.argv:
        reset()
    seed()
