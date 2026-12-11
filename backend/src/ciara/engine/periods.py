"""Period words -> exact date windows (end exclusive). India FY runs Apr–Mar, so a bare 'Q1 2026' or 'last year' can mean
two different windows: those are asked, never guessed (gold 33). 'Last quarter' is the same months either way."""

import re
from calendar import month_abbr
from datetime import date, timedelta

from ..tools.schemas import Period

FORECAST_RE = re.compile(r"\b(forecast\w*|predict\w*|projection\w*|project(ed)? (sales|revenue)|next (week|month|quarter|year)|"
                         r"coming (weeks?|months?|quarters?)|will (be|reach|sell)|expected (sales|revenue))\b")
CHANGE_RE = re.compile(r"\b(change[ds]?|growth|grow|grew|vs\.?|versus|compared (to|with)|up or down|increase[ds]?|decrease[ds]?|drop(ped)?)\b")
TIME_RE = re.compile(r"\b(quarter|month|year|week|day|today|yesterday|since|between|ytd|mtd|q[1-4]|fy\s?\d*|\d{4}|"
                     r"jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|"
                     r"july|august|september|october|november|december)\b")


class PeriodError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def month(y: int, m: int) -> Period:
    s = date(y, m, 1)
    return Period(start=s.isoformat(), end=add_months(s, 1).isoformat(), label=f"{month_abbr[m]} {y}")


def quarter(y: int, q: int) -> Period:
    s = date(y, 3 * (q - 1) + 1, 1)
    fy = y if q > 1 else y - 1
    label = f"Q{q} {y} ({month_abbr[s.month]}–{month_abbr[s.month + 2]} {y}; FY{fy}-{str(fy + 1)[2:]} Q{(q - 2) % 4 + 1})"
    return Period(start=s.isoformat(), end=add_months(s, 3).isoformat(), label=label)


def fiscal_quarter(fy_start: int, fq: int) -> Period:
    """FY2026-27 Q1 = Apr–Jun 2026."""
    s = add_months(date(fy_start, 4, 1), 3 * (fq - 1))
    return quarter(s.year, (s.month - 1) // 3 + 1)


def kind_of(p: Period) -> str:
    s, e = date.fromisoformat(p.start), date.fromisoformat(p.end)
    return {1: "month", 3: "quarter", 12: "year"}[(e.year - s.year) * 12 + e.month - s.month]


def shift(p: Period, months: int) -> Period:
    s = add_months(date.fromisoformat(p.start), months)
    k = kind_of(p)
    if k == "month":
        return month(s.year, s.month)
    if k == "quarter":
        return quarter(s.year, (s.month - 1) // 3 + 1)
    e = add_months(s, 12)
    return Period(start=s.isoformat(), end=e.isoformat(), label=f"{month_abbr[s.month]} {s.year}–{month_abbr[add_months(s, 11).month]} {add_months(s, 11).year}")


def fy_year(text: str) -> int | None:
    """'fy2026-27' / 'fy 2026-27' / 'fy27' -> 2026 (the April the year starts)."""
    m = re.search(r"\bfy\s?(\d{4})(?:\s?[-/]\s?\d{2,4})?\b|\bfy\s?(\d{2})\b", text)
    if not m:
        return None
    return int(m.group(1)) if m.group(1) else 2000 + int(m.group(2)) - 1


def parse_period(q: str, as_of: date) -> Period | None | str:
    """Returns a Period, None (whole file), or 'unsupported'. Raises PERIOD_AMBIGUOUS when fiscal vs calendar matters."""
    cur_q = (as_of.month - 1) // 3 + 1
    if re.search(r"\b(last|previous) quarter\b", q):
        return shift(quarter(as_of.year, cur_q), -3)
    if re.search(r"\bthis quarter\b", q):
        return quarter(as_of.year, cur_q)
    if re.search(r"\b(last|previous) month\b", q):
        return shift(month(as_of.year, as_of.month), -1)
    if re.search(r"\bthis month\b", q):
        return month(as_of.year, as_of.month)
    qm = re.search(r"\bq([1-4])\b", q)
    if qm:
        n = int(qm.group(1))
        fy = fy_year(q)
        if fy:
            return fiscal_quarter(fy, n)
        ym = re.search(r"\b(20\d{2})\b", q)
        if ym and re.search(r"\bcalendar\b", q):
            return quarter(int(ym.group(1)), n)
        if ym:
            y = int(ym.group(1))
            cal, fis = quarter(y, n), fiscal_quarter(y, n)
            raise PeriodError("PERIOD_AMBIGUOUS", f"Q{n} {y} could be calendar ({cal.label.split(' (')[1].split(';')[0]}) or the financial year "
                              f"FY{y}-{str(y + 1)[2:]} ({month_abbr[date.fromisoformat(fis.start).month]}–"
                              f"{month_abbr[add_months(date.fromisoformat(fis.end), -1).month]} {date.fromisoformat(fis.start).year}). "
                              f"Say 'calendar Q{n} {y}' or 'Q{n} FY{y}-{str(y + 1)[2:]}'.")
    if re.search(r"\b(last|previous|this) (fiscal|financial) year\b", q):
        start = as_of.year if as_of.month >= 4 else as_of.year - 1
        if re.search(r"\b(last|previous)\b", q):
            start -= 1
        return shift(Period(start=date(start, 4, 1).isoformat(), end=date(start + 1, 4, 1).isoformat(), label=""), 0)
    if re.search(r"\b(last|previous|this) year\b", q):
        raise PeriodError("PERIOD_AMBIGUOUS", "'Year' could be the calendar year (Jan–Dec) or the financial year (Apr–Mar). "
                          "Say 'last calendar year' or 'last financial year'.")
    if re.search(r"\b(last|previous|this) calendar year\b", q):
        y = as_of.year - (1 if re.search(r"\b(last|previous)\b", q) else 0)
        return shift(Period(start=date(y, 1, 1).isoformat(), end=date(y + 1, 1, 1).isoformat(), label=""), 0)
    if TIME_RE.search(q):
        return "unsupported"
    return None


def months_between(lo: date, hi: date) -> int:
    return (hi.year - lo.year) * 12 + hi.month - lo.month + 1


def window(p: Period, days: int | None) -> Period:
    """The first `days` days of a period (like-for-like with a partial current period)."""
    if days is None:
        return p
    s = date.fromisoformat(p.start)
    e = min(s + timedelta(days=days), date.fromisoformat(p.end))
    return Period(start=p.start, end=e.isoformat(), label=f"{p.label} (first {days} days)")
