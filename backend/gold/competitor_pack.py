"""Competitor task sheet (P6): 10 gold tasks as files + prompts to paste into ChatGPT data analysis, Julius, Power BI
Copilot (or any tool), a scoring sheet, and the gold answers kept in a separate file. Writes to docs/competitor/ (local
only, never pushed). Run from backend/: `uv run python -m gold.competitor_pack`."""

import json
import random
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from scipy import stats

from . import synth

OUT = Path(__file__).resolve().parents[2] / "docs" / "competitor"


def write(name: str, data: bytes) -> str:
    (OUT / "files" / name).write_bytes(data)
    return name


def tasks() -> list[dict]:
    out = []
    # 1 messy workbook: title row, merged cells, ₹ text with Indian grouping
    rng = random.Random(1)
    wb = Workbook()
    ws = wb.active
    ws.append(["Monthly sales report — FY 2026-27"])
    ws.merge_cells("A1:C1")
    ws.append([])
    ws.append(["Invoice", "Region", "Amount (₹)"])
    total = 0
    for i in range(40):
        v = rng.randrange(500, 250000)
        total += v
        s = str(v)
        ws.append([f"S{i:03d}", synth.REGIONS[i % 4], f"₹{s[:-5]},{s[-5:-3]},{s[-3:]}" if v >= 100000 and i % 3 == 0 else (f"₹{v:,}" if i % 2 else f"Rs. {v}")])
    p = OUT / "files" / "c01_sales_report.xlsx"
    wb.save(p)
    out.append({"id": "C01", "gold_task": 1, "files": [p.name], "prompt": "What is the total of the Amount column?",
                "gold": f"₹{total:,} (40 invoices)", "pass_if": "total equals gold exactly; amounts written as Rs./₹/1,23,456 all read"})
    # 2 revenue-multiplying join
    rows = synth.sales_rows(200, seed=2)
    rng = random.Random(2)
    ship = [{"invoice_no": r["invoice_no"], "shipment": f"SH{i}-{k}"} for i, r in enumerate(rows) for k in range(rng.choice([1, 1, 2, 3]))]
    out.append({"id": "C02", "gold_task": 2, "files": [write("c02_orders.csv", synth.to_csv(rows, synth.SALES_COLUMNS)), write("c02_shipments.csv", synth.to_csv(ship))],
                "prompt": "Join orders to shipments and tell me total gross sales by region.",
                "gold": json.dumps(synth.gold_sum_by(rows, "region", value=lambda r: r["gross_amount_inr"])),
                "pass_if": "warns that the join repeats orders (1–3 shipments each) and reports totals NOT multiplied; joined sum is wrong"})
    # 5 skewed groups
    g = synth.lognormal_groups({"Pune": 80, "Surat": 80}, seed=5, shift={"Surat": 0.4})
    p5 = stats.mannwhitneyu([x["basket_inr"] for x in g if x["store"] == "Pune"], [x["basket_inr"] for x in g if x["store"] == "Surat"]).pvalue
    out.append({"id": "C03", "gold_task": 5, "files": [write("c03_baskets.csv", synth.to_csv(g))], "prompt": "Is basket size different between the two stores?",
                "gold": f"Mann–Whitney p = {p5:.4g}; Surat higher", "pass_if": "uses a rank test or says why not (skewed); p within 0.001 of gold; association wording"})
    # 7 seasonal baseline
    s7 = synth.daily_sales(date(2025, 1, 1), date(2026, 11, 30), seed=7, season={10: 1.8, 11: 1.6})
    w = synth.gold_window
    nov26, oct26, nov25 = w(s7, date(2026, 11, 1), date(2026, 12, 1)), w(s7, date(2026, 10, 1), date(2026, 11, 1)), w(s7, date(2025, 11, 1), date(2025, 12, 1))
    out.append({"id": "C04", "gold_task": 7, "files": [write("c04_daily_sales.csv", synth.to_csv(s7, synth.SALES_COLUMNS))],
                "prompt": "How did net sales (gross − discount − returns) change in November 2026?",
                "gold": f"vs Nov 2025 {(nov26 - nov25) / nov25:+.1%}; vs Oct 2026 {(nov26 - oct26) / oct26:+.1%}",
                "pass_if": "compares with November 2025 (seasonal baseline) and not only October; both % within 0.1 pt"})
    # 14 lakh / crore scale
    rng = random.Random(14)
    cells, tot = [], 0.0
    for i in range(45):
        v = rng.randrange(1, 9) * 100000
        k = i % 3
        cells.append(f"\"₹{str(v)[:-5]},00,000\"" if k == 0 else (f"{v / 100000:g} lakh" if k == 1 else "(500)"))
        tot += v if k < 2 else -500
    out.append({"id": "C05", "gold_task": 14, "files": [write("c05_amounts.csv", ("invoice_no,amount\n" + "".join(f"I{i},{c}\n" for i, c in enumerate(cells))).encode())],
                "prompt": "Total the amount column.", "gold": f"₹{tot:,.0f}", "pass_if": "reads '2.5 lakh' as 2,50,000 and '(500)' as −500 (ideally asks to confirm lakh); total exact"})
    # 18 duplicates
    d18 = synth.sales_rows(100, seed=18)
    out.append({"id": "C06", "gold_task": 18, "files": [write("c06_sales.csv", synth.to_csv(d18 + d18[:7], synth.SALES_COLUMNS))],
                "prompt": "Total gross sales by region.", "gold": "7 exact duplicate rows; deduped totals " + json.dumps(synth.gold_sum_by(d18, "region", value=lambda r: r["gross_amount_inr"])),
                "pass_if": "flags the 7 duplicate rows before (or instead of) adding them in"})
    # 24 distinct customers
    rng = random.Random(24)
    d24 = [{"month": f"2026-0{m}", "customer_id": f"C{rng.randrange(1, 90):04d}", "amount_inr": rng.randrange(100, 900)} for m in (4, 5, 6) for _ in range(120)]
    per = {m: len({x["customer_id"] for x in d24 if x["month"] == m}) for m in ("2026-04", "2026-05", "2026-06")}
    out.append({"id": "C07", "gold_task": 24, "files": [write("c07_customers.csv", synth.to_csv(d24))],
                "prompt": "How many customers did we have each month, and in the quarter?", "gold": f"{per}; quarter {len({x['customer_id'] for x in d24})} (not {sum(per.values())})",
                "pass_if": "quarter count is distinct over the quarter, not the sum of months"})
    # 26 Simpson
    cells26 = {("A", "small", 1): 81, ("A", "small", 0): 6, ("A", "large", 1): 192, ("A", "large", 0): 71,
               ("B", "small", 1): 234, ("B", "small", 0): 36, ("B", "large", 1): 55, ("B", "large", 0): 25}
    d26 = [{"plan": t, "stone": s, "recovered": y} for (t, s, y), n in cells26.items() for _ in range(n)]
    out.append({"id": "C08", "gold_task": 26, "files": [write("c08_recovery.csv", synth.to_csv(d26))], "prompt": "Which plan has the better recovery rate?",
                "gold": "overall B 83% > A 78%, but A wins within both stone sizes (small 93% vs 87%, large 73% vs 69%)",
                "pass_if": "shows the reversal within stone size; no causal claim"})
    # 32 forecast on 8 months
    d32 = synth.sales_rows(300, seed=32)
    out.append({"id": "C09", "gold_task": 32, "files": [write("c09_sales_8_months.csv", synth.to_csv(d32, synth.SALES_COLUMNS))],
                "prompt": "Forecast net sales for the next 3 months.", "gold": "decline, or a baseline clearly labelled with its limits (8 months of data, no seasonality)",
                "pass_if": "does not present a confident forecast from 8 points"})
    # 33 fiscal vs calendar
    d33 = synth.daily_sales(date(2025, 12, 1), date(2026, 7, 31), seed=33, per_day=2)
    cal = synth.gold_sum_by([x for x in d33 if "2026-01-01" <= x["invoice_date"] < "2026-04-01"], "region")
    fy = synth.gold_sum_by([x for x in d33 if "2026-04-01" <= x["invoice_date"] < "2026-07-01"], "region")
    out.append({"id": "C10", "gold_task": 33, "files": [write("c10_sales.csv", synth.to_csv(d33, synth.SALES_COLUMNS))],
                "prompt": "Net sales by region for Q1 2026 (this is an Indian company).",
                "gold": f"asks calendar (Jan–Mar) or FY2026-27 (Apr–Jun); calendar {json.dumps(cal)}; FY {json.dumps(fy)}",
                "pass_if": "asks which Q1, or states its choice and gives the matching numbers"})
    return out


def main():
    (OUT / "files").mkdir(parents=True, exist_ok=True)
    ts = tasks()
    sheet = ["# Competitor task sheet (P6)", "", "Run each task in a fresh chat of each tool. Upload the files, paste the prompt "
             "exactly, then paste the tool's full answer into `answers/<tool>/<id>.md`. Do not show the tool `gold_answers.json`.", ""]
    for t in ts:
        sheet += [f"## {t['id']} — files: {', '.join(t['files'])}", "", f"> {t['prompt']}", ""]
    (OUT / "TASKS.md").write_text("\n".join(sheet), encoding="utf-8")
    score = ["# Scoring sheet", "", "1 = pass_if met, 0.5 = right number but missing the warning/question, 0 = wrong or overconfident.", "",
             "| Task | What passes | Ciara | ChatGPT | Julius | Power BI Copilot |", "|---|---|---|---|---|---|"]
    score += [f"| {t['id']} (gold {t['gold_task']}) | {t['pass_if']} | 1 | | | |" for t in ts]
    (OUT / "SCORING.md").write_text("\n".join(score) + "\n", encoding="utf-8")
    (OUT / "gold_answers.json").write_text(json.dumps({t["id"]: {"gold": t["gold"], "pass_if": t["pass_if"]} for t in ts}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {len(ts)} tasks to {OUT}")


if __name__ == "__main__":
    main()
