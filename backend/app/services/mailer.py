"""Outgoing email for the job agent.

MAIL_MODE=outbox (default): nothing leaves the server. Emails are stored in `outbound_emails` and shown
on the Agent page, so the whole flow can be tested without reaching real employers.
MAIL_MODE=smtp: sent through the agency's own mailbox (SMTP_HOST etc.). If MAIL_REDIRECT_TO is set, every
email goes to that address instead, for end-to-end tests with a real mailbox.

Only an email actually delivered to the employer's own address (mode "smtp", not redirected) counts as a
submitted application.
"""
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import OutboundEmail

settings = get_settings()


@dataclass
class Attachment:
    filename: str
    data: bytes
    mime: str = "application/pdf"


def mode() -> str:
    if settings.mail_mode == "smtp":
        return "redirect" if settings.mail_redirect_to else "smtp"
    return "outbox"


def configured_problem() -> str | None:
    """Why live sending can't work, or None if it can (outbox mode always works)."""
    if settings.mail_mode != "smtp":
        return None
    missing = [n for n, v in (("SMTP_HOST", settings.smtp_host), ("MAIL_FROM", settings.mail_from)) if not v]
    return f"MAIL_MODE=smtp but {', '.join(missing)} not set" if missing else None


def status() -> dict:
    m = mode()
    return {"mode": m, "from": settings.mail_from, "redirect_to": settings.mail_redirect_to if m == "redirect" else None,
            "problem": configured_problem(),
            "description": {"outbox": "Emails are kept in the outbox and never sent.",
                            "smtp": "Live: emails are sent from the agency mailbox to employers.",
                            "redirect": f"Real emails are sent, but all of them go to {settings.mail_redirect_to}, not to employers."}[m]}


def _from_domain() -> str:
    addr = parseaddr(settings.mail_from or "")[1]
    return addr.split("@", 1)[1] if "@" in addr else "jobagent.local"


def _clean(s: str) -> str:
    """Header values must be a single line (blocks header injection from scraped job titles)."""
    return " ".join((s or "").split())


def send(db: Session, *, kind: str, to: str, subject: str, body: str, attachments: list[Attachment] | None = None,
         reply_to: str | None = None, application_id: int | None = None, recipient_user_id: int | None = None) -> OutboundEmail:
    attachments = attachments or []
    subject, to = _clean(subject), _clean(to)
    reply_to = _clean(reply_to) if reply_to else None
    m = mode()
    actual_to = settings.mail_redirect_to if m == "redirect" else to
    msg_id = make_msgid(domain=_from_domain())
    row = OutboundEmail(kind=kind, to_addr=actual_to, intended_to=to if actual_to != to else None, subject=subject,
                        body=body, attachments=[{"name": a.filename, "size": len(a.data)} for a in attachments],
                        message_id=msg_id, mode=m, status="outbox", application_id=application_id,
                        recipient_user_id=recipient_user_id)
    db.add(row)
    if m == "outbox":
        db.flush()
        return row
    problem = configured_problem()
    if problem:
        row.status, row.error = "failed", problem
        db.flush()
        return row
    msg = EmailMessage()
    msg["From"] = settings.mail_from
    msg["To"] = actual_to
    msg["Subject"] = subject
    msg["Message-ID"] = msg_id
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)
    for a in attachments:
        maintype, subtype = a.mime.split("/", 1)
        msg.add_attachment(a.data, maintype=maintype, subtype=subtype, filename=a.filename)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as s:
            if settings.smtp_starttls:
                s.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                s.login(settings.smtp_user, settings.smtp_password or "")
            refused = s.send_message(msg)
        if refused:
            row.status, row.error = "failed", f"Recipient refused: {refused}"
        else:
            row.status = "sent"
    except Exception as e:  # network, auth, TLS
        row.status, row.error = "failed", f"{type(e).__name__}: {e}"[:500]
    db.flush()
    return row
