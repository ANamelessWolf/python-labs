"""Convierte los textos de fecha de Facebook (español e inglés) a ISO."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, time, timedelta

_MONTHS_ES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
_MONTHS_EN = "january february march april may june july august september october november december".split()
MONTHS = {key: number
          for names in (_MONTHS_ES, _MONTHS_EN)
          for number, name in enumerate(names, 1)
          for key in (name, name[:3])}
MONTHS |= {"sept": 9, "setiembre": 9, "set": 9}

_DAYS_ES = "lunes martes miercoles jueves viernes sabado domingo".split()
_DAYS_EN = "monday tuesday wednesday thursday friday saturday sunday".split()
WEEKDAYS = {key: number
            for names in (_DAYS_ES, _DAYS_EN)
            for number, name in enumerate(names)
            for key in (name, name[:3])}

_WEEKDAY = "(?:" + "|".join(sorted(WEEKDAYS, key=len, reverse=True)) + ")"
_TIME = (r"(?:(?:,|\s+a las?|\s+a la\(s\)|\s+at)?\s+"
         r"(?P<hour>\d{1,2}):(?P<minute>\d{2})(?::\d{2})?\s*(?P<ampm>am|pm)?(?:\s*h(?:rs?)?)?)?")

_DAY_FIRST = re.compile(rf"(?:{_WEEKDAY}\.?,?\s+)?(?P<day>\d{{1,2}})(?:\s+de)?\s+(?P<month>[a-z]+)\.?"
                        rf"(?:,?\s+(?:del?\s+)?(?P<year>\d{{4}}))?{_TIME}")
_MONTH_FIRST = re.compile(rf"(?:{_WEEKDAY}\.?,?\s+)?(?P<month>[a-z]+)\.?\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?"
                          rf"(?:,?\s+(?P<year>\d{{4}}))?{_TIME}")
_RELATIVE_DAY = re.compile(rf"(?P<word>hoy|today|ayer|yesterday){_TIME}")
_ONLY_WEEKDAY = re.compile(rf"(?:el\s+)?(?P<weekday>{_WEEKDAY}){_TIME}")
_AGO = re.compile(r"(?:hace\s+)?(?P<n>\d{1,3})\s*"
                  r"(?:(?P<min>m|mins?|minutos?|minutes?)|(?:h|hrs?|horas?|hours?))\.?(?:\s+ago)?")
_NOW = {"ahora", "ahora mismo", "justo ahora", "hace un momento", "just now", "now"}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)  # tambien convierte los espacios duros en espacios
    text = "".join(c for c in text if not unicodedata.combining(c) and unicodedata.category(c) != "Cf")
    text = re.sub(r"\s+", " ", text).strip().lower()
    return re.sub(r"\b([ap])\.? ?m\b\.?", r"\1m", text)  # "p. m." -> "pm"


def _iso(day: date, match: re.Match) -> str | None:
    if match["hour"] is None:
        return day.isoformat()
    hour, minute = int(match["hour"]), int(match["minute"])
    if match["ampm"]:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if match["ampm"] == "pm" else 0)
    try:
        return datetime.combine(day, time(hour, minute)).isoformat()
    except ValueError:
        return None


def _resolve_day(match: re.Match, today: date) -> date | None:
    month = MONTHS.get(match["month"])
    if month is None:
        return None
    # Sin año, Facebook se refiere a la ocurrencia mas reciente (8 años cubren el 29 de febrero)
    years = [int(match["year"])] if match["year"] else range(today.year, today.year - 9, -1)
    for year in years:
        try:
            day = date(year, month, int(match["day"]))
        except ValueError:
            continue
        if match["year"] or day <= today:
            return day
    return None


def parse_fb_date(text: str | None, now: datetime | None = None) -> str | None:
    """ISO "YYYY-MM-DD" o, si el texto trae hora, "YYYY-MM-DDTHH:MM:SS". None si no es una fecha.

    "3 d", "2 sem" o "1 año" devuelven None: Facebook los redondea y darian un dia equivocado.
    """
    if not text:
        return None
    now = now or datetime.now()
    today = now.date()
    text = _normalize(text)

    if text in _NOW:
        return today.isoformat()
    if match := _RELATIVE_DAY.fullmatch(text):
        return _iso(today - timedelta(days=match["word"] in ("ayer", "yesterday")), match)
    if match := _AGO.fullmatch(text):
        n = int(match["n"])
        return (now - (timedelta(minutes=n) if match["min"] else timedelta(hours=n))).date().isoformat()
    if match := _ONLY_WEEKDAY.fullmatch(text):
        back = (today.weekday() - WEEKDAYS[match["weekday"]]) % 7 or 7
        return _iso(today - timedelta(days=back), match)
    for pattern in (_DAY_FIRST, _MONTH_FIRST):
        if match := pattern.fullmatch(text):
            day = _resolve_day(match, today)
            return _iso(day, match) if day else None
    return None
