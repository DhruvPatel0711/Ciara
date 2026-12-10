"""Generate synthetic India retail data, no real people. Deterministic. Run: python data/sample/make_sample.py
- india_sales.csv  3,000 invoice lines (seed 7)
- customers.csv    one row per customer_id used in sales (many-to-one target), 20 sales IDs left out on purpose
- promotions.csv   promo codes per invoice; some invoices have 2–3 promos (a join here multiplies revenue)"""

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


def write(name: str, fields: list[str], data) -> None:
    with OUT.with_name(name).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows(data)


def customers(sales: list[dict]) -> list[dict]:
    rng = random.Random(8)
    ids = sorted({r["customer_id"] for r in sales})[20:]  # first 20 IDs missing: unmatched rows for the join check
    return [{"customer_id": c, "segment": rng.choice(["Retail", "Wholesale", "Corporate"]),
             "city_tier": rng.choice(["Tier 1", "Tier 2", "Tier 3"]), "joined_on": f"20{rng.randrange(19, 26)}-0{rng.randrange(1, 10)}-15"}
            for c in ids]


def promotions(sales: list[dict]) -> list[dict]:
    rng = random.Random(9)
    out = []
    for r in sales:
        if rng.random() < 0.3:
            for code in rng.sample(["DIWALI10", "UPI5", "NEWUSER", "BULK7"], rng.choice([1, 1, 2, 3])):
                out.append({"invoice_no": r["invoice_no"], "promo_code": code})
    return out


if __name__ == "__main__":
    sales = list(rows())
    write("india_sales.csv", FIELDS, sales)
    write("customers.csv", ["customer_id", "segment", "city_tier", "joined_on"], customers(sales))
    write("promotions.csv", ["invoice_no", "promo_code"], promotions(sales))
    print("wrote india_sales.csv, customers.csv, promotions.csv")
