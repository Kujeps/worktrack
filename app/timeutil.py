from datetime import date, datetime, timedelta, timezone

from app.config import TZ_OFFSET


def tz():
    return timezone(timedelta(hours=TZ_OFFSET))


def now() -> datetime:
    return datetime.now(tz())


def today() -> date:
    return now().date()


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value[:10])


def iso_now() -> str:
    return now().replace(microsecond=0).isoformat()
