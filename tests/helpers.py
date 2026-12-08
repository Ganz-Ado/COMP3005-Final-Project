"""Date helpers shared by the tests (same rule the seed script uses)."""
from datetime import date, datetime, time

from app.seed import next_weekday

MON, TUE, WED, THU, FRI, SAT, SUN = range(1, 8)


def upcoming(iso_dow: int, hh: int, mm: int = 0) -> datetime:
    """Next date (strictly after today) on the given ISO weekday, at hh:mm."""
    return datetime.combine(next_weekday(date.today(), iso_dow), time(hh, mm))
