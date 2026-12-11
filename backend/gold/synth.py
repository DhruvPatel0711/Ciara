"""Seeded synthetic data for the gold pack. Every dataset is built in memory; gold answers are computed here in
plain Python from the generated rows, never through DuckDB or the engine, so the engine is checked independently."""

import csv
import io
import random
from datetime import date, timedelta

REGIONS = ["North", "South", "East", "West"]
CHANNELS = ["Store", "Online"]
CATEGORIES = ["Grocery", "Apparel", "Electronics", "Home"]
SALES_COLUMNS = ["invoice_no", "invoice_date", "customer_id", "region", "channel", "category", "qty",
                 "gross_amount_inr", "discount_inr", "return_amount_inr"]


def sales_rows(n: int = 600, seed: int = 7, regions: list[str] = REGIONS) -> list[dict]:
    rng = random.Random(seed)
    start = date(2026, 4, 1)
    rows = []
    for i in range(n):
        gross = round(rng.lognormvariate(6.5, 0.8), 2)
        rows.append({
            "invoice_no": f"INV{i + 1:06d}", "invoice_date": (start + timedelta(days=rng.randrange(240))).isoformat(),
            "customer_id": f"C{rng.randrange(1, 150):05d}", "region": rng.choice(regions), "channel": rng.choice(CHANNELS),
            "category": rng.choice(CATEGORIES), "qty": rng.randint(1, 5), "gross_amount_inr": gross,
            "discount_inr": round(gross * rng.choice([0, 0.05, 0.1]), 2),
            "return_amount_inr": gross if rng.random() < 0.03 else 0.0,
        })
    return rows


def net(r: dict) -> float:
    return r["gross_amount_inr"] - r["discount_inr"] - r["return_amount_inr"]


def gold_sum_by(rows: list[dict], key: str, value=net) -> dict[str, float]:
    out: dict[str, float] = {}
    for r in rows:
        out[str(r[key])] = out.get(str(r[key]), 0.0) + value(r)
    return {k: round(v, 2) for k, v in out.items()}


def to_csv(rows: list[dict], columns: list[str] | None = None, delimiter: str = ",", encoding: str = "utf-8") -> bytes:
    columns = columns or list(rows[0])
    buf = io.StringIO(newline="")
    w = csv.writer(buf, delimiter=delimiter, lineterminator="\n")
    w.writerow(columns)
    for r in rows:
        w.writerow([r[c] for c in columns])
    return buf.getvalue().encode(encoding)


def lognormal_groups(sizes: dict[str, int], seed: int, shift: dict[str, float] | None = None) -> list[dict]:
    """Skewed money per group (log-normal), for routing to rank tests."""
    rng = random.Random(seed)
    shift = shift or {}
    return [{"store": g, "basket_inr": round(rng.lognormvariate(6 + shift.get(g, 0), 1.1), 2)} for g, n in sizes.items() for _ in range(n)]


# Verhoeff written out again here (not imported from the engine) so a wrong engine table cannot agree with itself.
VERHOEFF_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
              [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1], [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
              [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
VERHOEFF_P = [list(range(10))]
for _ in range(7):
    VERHOEFF_P.append([[1, 5, 7, 6, 2, 8, 3, 0, 9, 4][d] for d in VERHOEFF_P[-1]])
VERHOEFF_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def aadhaar(rng: random.Random, valid: bool = True) -> str:
    base = str(rng.randint(2, 9)) + "".join(str(rng.randrange(10)) for _ in range(10))
    c = 0
    for i, ch in enumerate(reversed(base)):
        c = VERHOEFF_D[c][VERHOEFF_P[(i + 1) % 8][int(ch)]]
    check = VERHOEFF_INV[c]
    return base + str(check if valid else (check + 1 + rng.randrange(9)) % 10)


def daily_sales(start: date, end: date, seed: int, season: dict[int, float] | None = None, per_day: int = 3) -> list[dict]:
    """Sales rows every day from start to end inclusive; `season` multiplies gross by calendar month (e.g. Diwali in Oct/Nov)."""
    rng = random.Random(seed)
    season = season or {}
    rows, d, i = [], start, 0
    while d <= end:
        for _ in range(per_day):
            i += 1
            gross = round(rng.lognormvariate(6.5, 0.5) * season.get(d.month, 1.0), 2)
            rows.append({"invoice_no": f"INV{i:07d}", "invoice_date": d.isoformat(), "customer_id": f"C{rng.randrange(1, 400):05d}",
                         "region": rng.choice(REGIONS), "channel": rng.choice(CHANNELS), "category": rng.choice(CATEGORIES), "qty": rng.randint(1, 5),
                         "gross_amount_inr": gross, "discount_inr": round(gross * rng.choice([0, 0.05, 0.1]), 2), "return_amount_inr": 0.0})
        d += timedelta(days=1)
    return rows


def gold_window(rows: list[dict], start: date, end: date) -> float:
    """Net sales for start <= invoice_date < end."""
    return round(sum(net(r) for r in rows if start.isoformat() <= r["invoice_date"] < end.isoformat()), 6)
