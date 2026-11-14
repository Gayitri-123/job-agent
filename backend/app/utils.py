from datetime import datetime, timezone


def utcnow() -> datetime:
    """Naive UTC timestamp (DB columns are stored as naive UTC)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
