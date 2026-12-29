"""UTC for existing timezone-naive SQL DateTime columns."""
from datetime import UTC, datetime


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)
