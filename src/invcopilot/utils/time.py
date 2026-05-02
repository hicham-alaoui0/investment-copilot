"""Time utilities."""
from datetime import datetime, timezone

def now_utc() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)
