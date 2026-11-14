from sqlalchemy.orm import Session

from ..models import AuditLog


def audit(db: Session, user_id: int | None, action: str, entity_type: str | None = None,
          entity_id: int | None = None, summary: str | None = None, details: dict | None = None,
          ip: str | None = None) -> None:
    db.add(AuditLog(user_id=user_id, action=action, entity_type=entity_type, entity_id=entity_id,
                    summary=summary, details=details, ip=ip))
