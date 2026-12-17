"""India-first personal-data detection (gap_research §10), without Presidio (user decision 2026-12-10:
no spaCy model; regex + checksums). A column is tagged when >=30% of its sampled non-null values match one kind.
Names have no value pattern, so they are caught by the column name only (semantics.TOKENS); street addresses and UK
postcodes have one."""

import re

# Verhoeff tables (dihedral group D5): multiplication, permutation, inverse.
_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
      [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
      [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
      [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
      [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
      [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff_ok(digits: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_digit(digits: str) -> str:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return str(_INV[c])


_B36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_digit(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        p = _B36.index(ch) * (2 if i % 2 else 1)
        total += p // 36 + p % 36
    return _B36[(36 - total % 36) % 36]


# kind -> (pattern over the stripped value, data class). Order matters: email before UPI, GSTIN before PAN.
KINDS = {
    "aadhaar": (r"[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}", "sensitive"),
    "gstin": (r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", "internal"),  # business tax ID: tagged, not personal
    "pan": (r"[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]", "sensitive"),  # 4th char = holder type
    "passport": (r"[A-PR-WY][1-9]\d\s?\d{4}[1-9]", "sensitive"),
    "voter_id": (r"[A-Z]{3}\d{7}", "sensitive"),
    "email": (r"[\w.+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+", "personal"),
    "upi": (r"[\w.\-]{2,}@[a-z]{2,}", "personal"),
    "mobile": (r"(\+91[\-\s]?|0)?[6-9]\d{4}[\-\s]?\d{5}", "personal"),
    "ifsc": (r"[A-Z]{4}0[A-Z0-9]{6}", "internal"),  # bank branch code, not a person
    # W0 (pp-2024.csv): a headerless file has no column name to give addresses away, so they need a value pattern
    "postcode": (r"[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}", "personal"),  # UK postcode
    "street_address": (r"(?i:(\d+[A-Z]?,? )?[\w'. -]+ (road|rd|street|st|lane|ln|drive|dr|avenue|ave|close|way|court|ct|place|pl|"
                       r"crescent|gardens|terrace|boulevard|blvd|marg|nagar|salai)\.?)", "personal"),
}
_RX = {k: re.compile(p) for k, (p, _) in KINDS.items()}
NAME_GATED = {"voter_id": re.compile(r"voter|epic", re.I), "passport": re.compile(r"passport", re.I)}  # patterns too generic alone
COLUMN_THRESHOLD = 0.30
RANK = {"internal": 0, "personal": 1, "sensitive": 2}


def value_kind(v: str, column: str = "") -> str | None:
    s = v.strip()
    for kind, rx in _RX.items():
        if kind in NAME_GATED and not NAME_GATED[kind].search(column):
            continue
        if not rx.fullmatch(s):
            continue
        if kind == "aadhaar" and not verhoeff_ok(re.sub(r"\D", "", s)):
            continue  # 12 digits that fail Verhoeff are not Aadhaar
        if kind == "gstin" and gstin_digit(s[:14]) != s[14]:
            continue
        return kind
    return None


def scan_column(samples: list[str], column: str = "") -> dict | None:
    """Returns {kind, data_class, match_pct, confidence} when >=30% of sampled values are one kind."""
    vals = [s for s in samples if s is not None and str(s).strip()]
    if not vals:
        return None
    counts: dict[str, int] = {}
    for v in vals:
        if k := value_kind(str(v), column):
            counts[k] = counts.get(k, 0) + 1
    if not counts:
        return None
    kind, hits = max(counts.items(), key=lambda kv: kv[1])
    pct = hits / len(vals)
    if pct < COLUMN_THRESHOLD:
        return None
    return {"kind": kind, "data_class": KINDS[kind][1], "match_pct": round(pct * 100, 1),
            "confidence": "high" if pct >= 0.9 else "medium" if pct >= 0.6 else "low", "sampled": len(vals)}


def mask(v):
    """Previews and logs show only the last 2 characters of a personal value."""
    if v is None:
        return None
    s = str(v)
    return "•" * len(s) if len(s) <= 4 else "•" * (len(s) - 2) + s[-2:]


_IN_TEXT = re.compile("|".join(f"(?:{p})" for k, (p, _) in KINDS.items() if k not in NAME_GATED and k not in ("gstin", "ifsc", "street_address")))  # street: too greedy inside prose
_DIGITS = re.compile(r"\d{6,}")  # account numbers, card numbers and the like have no pattern of their own


def redact_text(s: str) -> str:
    """Free text sent to a model or shown as a quote: mask every personal value inside it, and any long digit run."""
    return _DIGITS.sub(lambda m: mask(m.group()), _IN_TEXT.sub(lambda m: mask(m.group()), s))


def is_personal(col: dict) -> bool:
    return col.get("data_class") in ("personal", "sensitive")


def card_data_class(columns: list[dict]) -> str:
    classes = [c.get("data_class", "internal") for c in columns]
    return max(classes, key=lambda c: RANK.get(c, 0)) if classes else "internal"


def apply_to_card(card: dict) -> dict:
    """Mask every cell value a personal column puts in the card (preview, top values, text min/max)."""
    personal = {c["name"] for c in card["columns"] if is_personal(c)}
    for c in card["columns"]:
        if c["name"] in personal:
            c["top_values"] = None
            for k in ("min", "max", "mean", "q50"):  # a phone stored as a number still prints as one
                c[k] = mask(c.get(k))
    card["preview"] = [{k: mask(v) if k in personal else v for k, v in row.items()} for row in card.get("preview", [])]
    card["data_class"] = card_data_class(card["columns"])
    card["masked_columns"] = sorted(personal)
    return card
