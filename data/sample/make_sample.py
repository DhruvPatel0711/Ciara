"""Generate data/sample/india_sales.csv: synthetic India retail sales, no real people.
Deterministic (seed 7). Run: python data/sample/make_sample.py"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).with_name("india_sales.csv")
START, END = date(2025, 4, 1), date(2026, 11, 30)
REGIONS = {  # region -> (weight, [(state, city)])
    "North": (0.32, [("Delhi", "New Delhi"), ("Punjab", "Ludhiana"), ("Uttar Pradesh", "Lucknow")]),
    "West": (0.28, [("Maharashtra", "Mumbai"), ("Gujarat", "Ahmedabad"), ("Maharashtra", "Pune")]),
    "South": (0.25, [("Karnataka", "Bengaluru"), ("Tamil Nadu", "Chennai"), ("Telangana", "Hyderabad")]),
    "East": (0.15, [("West Bengal", "Kolkata"), ("Odisha", "Bhubaneswar"), ("Bihar", "Patna")]),
}
CATEGORIES = {"Electronics": (2500, 45000), "Apparel": (400, 4000), "Home & Kitchen": (300, 9000),
              "Grocery": (80, 1500), "Beauty": (150, 2500)}
FIELDS = ["invoice_no", "invoice_date", "customer_id", "region", "state", "city", "channel", "category",
          "qty", "unit_price_inr", "gross_amount_inr", "discount_inr", "return_amount_inr"]


def rows(n=3000, seed=7):
    rng = random.Random(seed)
    days = (END - START).days
    regions, weights = list(REGIONS), [w for w, _ in REGIONS.values()]
    for i in range(1, n + 1):
        region = rng.choices(regions, weights)[0]
        state, city = rng.choice(REGIONS[region][1])
        cat = rng.choice(list(CATEGORIES))
        lo, hi = CATEGORIES[cat]
        qty = rng.choices([1, 2, 3, 4, 5], [55, 22, 12, 7, 4])[0]
        price = round(rng.uniform(lo, hi), 2)
        gross = round(qty * price, 2)
        discount = round(gross * rng.choice([0, 0, 0.05, 0.1, 0.15]), 2)
        returned = round(gross - discount, 2) if rng.random() < 0.06 else 0.0
        yield {
            "invoice_no": f"INV{i:06d}",
            "invoice_date": (START + timedelta(days=rng.randrange(days + 1))).isoformat(),
            "customer_id": f"C{rng.randrange(1, 900):05d}",
            "region": region, "state": state, "city": city,
            "channel": rng.choices(["Online", "Store"], [0.6, 0.4])[0],
            "category": cat, "qty": qty, "unit_price_inr": price, "gross_amount_inr": gross,
            "discount_inr": discount, "return_amount_inr": returned,
        }


if __name__ == "__main__":
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows())
    print(f"wrote {OUT}")
