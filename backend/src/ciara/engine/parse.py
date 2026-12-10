"""Value parsers for messy India data (research 15-Phase/05). Raw text is kept; parsing never guesses silently."""

import re
from datetime import date, datetime, timedelta

CURRENCY_RE = re.compile(r"₹|\brs\.?|\binr\b", re.IGNORECASE)
SCALE = {"k": 1e3, "thousand": 1e3, "lakh": 1e5, "lac": 1e5, "lakhs": 1e5, "lacs": 1e5,
         "m": 1e6, "mn": 1e6, "million": 1e6, "crore": 1e7, "cr": 1e7, "crores": 1e7, "b": 1e9, "bn": 1e9}
CONFIRM_SCALES = {"lakh", "lac", "lakhs", "lacs", "crore", "cr", "crores"}  # unit must be confirmed by the user
NUM_RE = re.compile(r"^(?P<neg>-)?(?P<num>\d{1,3}(?:,\d{2,3})*(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?P<trail>-)?\s*(?P<scale>[a-z]+)?$")


def parse_number(raw: str) -> dict | None:
    """'Rs. 1,00,000' -> 100000; '(500)' -> -500; '12.5%' -> 0.125; '2.5 lakh' -> 250000 (needs confirmation)."""
    s = str(raw).strip()
    if not s:
        return None
    currency = bool(CURRENCY_RE.search(s))
    s = CURRENCY_RE.sub("", s).strip()
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1].strip()
        s = CURRENCY_RE.sub("", s).strip()
    pct = s.endswith("%")
    if pct:
        s = s[:-1].strip()
    m = NUM_RE.match(s.lower())
    if not m:
        return None
    scale = m.group("scale")
    if scale and scale not in SCALE:
        return None
    value = float(m.group("num").replace(",", "")) * SCALE.get(scale, 1)
    if neg or m.group("neg") or m.group("trail"):
        value = -value
    if pct:
        value /= 100
    return {"value": value, "currency": currency, "percent": pct, "scale": scale,
            "needs_unit_confirmation": scale in CONFIRM_SCALES}


DATE_FORMATS = {
    "iso": "%Y-%m-%d", "dmy_slash": "%d/%m/%Y", "mdy_slash": "%m/%d/%Y", "dmy_dash": "%d-%m-%Y",
    "dmy_dot": "%d.%m.%Y", "d_mon_y": "%d-%b-%Y", "d_mon_y_space": "%d %b %Y", "ymd_slash": "%Y/%m/%d",
}


DATE_SHAPE = re.compile(r"^\d{1,4}[/\-. ](\d{1,2}|[a-z]{3})[/\-. ]\d{2,4}$", re.IGNORECASE)


def date_format_rates(values: list[str]) -> dict[str, float]:
    vals = [v.strip() for v in values if v and v.strip()]
    if not vals or sum(bool(DATE_SHAPE.match(v)) for v in vals[:50]) < 0.5 * min(len(vals), 50):
        return {}  # cheap shape check first: strptime over every format is slow
    rates = {}
    for name, fmt in DATE_FORMATS.items():
        ok = 0
        for v in vals:
            try:
                datetime.strptime(v, fmt)
                ok += 1
            except ValueError:
                pass
        rates[name] = ok / len(vals)
    return rates


def detect_date_format(values: list[str], threshold: float = 0.98) -> dict:
    """Returns {'format': name|None, 'parse_rate', 'ambiguous': bool, 'candidates': [...]}."""
    rates = date_format_rates(values)
    good = sorted((n for n, r in rates.items() if r >= threshold), key=lambda n: -rates[n])
    if not good:
        best = max(rates, key=rates.get) if rates else None
        return {"format": None, "parse_rate": rates.get(best, 0.0) if best else 0.0, "ambiguous": False, "candidates": []}
    ambiguous = "dmy_slash" in good and "mdy_slash" in good
    return {"format": None if ambiguous else good[0], "parse_rate": rates[good[0]], "ambiguous": ambiguous, "candidates": good}


EXCEL_1900 = date(1899, 12, 30)  # accounts for Excel's fake 1900-02-29
EXCEL_1904 = date(1904, 1, 1)


def excel_serial_to_date(n: float, epoch_1904: bool = False) -> date:
    return (EXCEL_1904 if epoch_1904 else EXCEL_1900) + timedelta(days=int(n))


def looks_like_excel_serial(nums: list[float]) -> bool:
    """Whole numbers between 1982 and 2064 under the 1900 system (serial 30000–60000)."""
    return bool(nums) and all(float(x).is_integer() and 30000 <= x <= 60000 for x in nums)
