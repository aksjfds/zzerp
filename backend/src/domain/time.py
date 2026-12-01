from datetime import UTC, datetime
from zoneinfo import ZoneInfo

BUSINESS_TIMEZONE = ZoneInfo("Asia/Shanghai")


def utc_now() -> datetime:
    return datetime.now(UTC)


def business_now() -> datetime:
    return datetime.now(BUSINESS_TIMEZONE)


def business_iso(value: datetime | None, *, seconds: bool = False) -> str | None:
    if value is None:
        return None
    time_format = "%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M"
    return value.astimezone(BUSINESS_TIMEZONE).strftime(time_format)
