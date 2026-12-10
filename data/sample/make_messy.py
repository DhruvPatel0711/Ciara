"""Generate messy test inputs (synthetic, no real people). Needs openpyxl:
    uv run --directory backend python ../data/sample/make_messy.py
- messy_sales.csv          cp1252, ';' delimiter, dd/mm/yyyy dates, 'Rs. 1,00,000', '(500)' negatives, '2.5 lakh', a broken row
- ambiguous_dates.csv      every date has day <= 12, so dd/mm vs mm/dd cannot be decided
- messy_workbook.xlsx      2 tables on one sheet, 2-row header, merged title, hidden sheet, Excel dates
"""

import random
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook

HERE = Path(__file__).parent
rng = random.Random(11)
REGIONS = ["North", "South", "East", "West"]


def inr(v: float) -> str:
    s = f"{abs(round(v)):d}"
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        tail, head = head[-2:] + "," + tail, head[:-2]
    g = (head + "," + tail) if head else tail
    return f"(Rs. {g})" if v < 0 else f"Rs. {g}"


def messy_csv() -> None:
    lines = ["Invoice No.;Invoice Date;Region;Amount (Rs.);Discount %;Remarks"]
    d0 = date(2026, 4, 1)
    for i in range(1, 241):
        d = d0 + timedelta(days=rng.randrange(180))
        amt = rng.uniform(500, 250000)
        if i % 40 == 0:
            amount = f"{amt / 100000:.1f} lakh"
        elif i % 25 == 0:
            amount = inr(-rng.uniform(100, 5000))  # refund shown in parentheses
        else:
            amount = inr(amt)
        remark = rng.choice(["", "", "Café order", "Paid by UPI", "Bulk — corporate"])
        lines.append(f"INV-{i:05d};{d:%d/%m/%Y};{rng.choice(REGIONS)};{amount};{rng.choice([0, 5, 10, 12.5])}%;{remark}")
    lines.insert(120, "INV-BROKEN;31/13/2026;North")  # short row + impossible date
    (HERE / "messy_sales.csv").write_bytes(("\r\n".join(lines) + "\r\n").encode("cp1252"))


def ambiguous_csv() -> None:
    rows = ["order_id,order_date,amount_inr"]
    for i in range(1, 61):
        d = date(2026, rng.randrange(1, 13), rng.randrange(1, 13))
        rows.append(f"O{i:04d},{d:%d/%m/%Y},{rng.randrange(100, 9000)}")
    (HERE / "ambiguous_dates.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")


def messy_xlsx() -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Report"
    ws["A1"] = "Quarterly sales — internal"
    ws.merge_cells("A1:E1")
    # Table 1: two-row header at rows 3–4, data rows 5–34
    ws.append([])
    ws.append(["Invoice", "Invoice", "Sales", "Sales", "Region"])
    ws.append(["No.", "Date", "Gross (₹)", "Discount (₹)", ""])
    for i in range(1, 31):
        ws.append([f"X{i:04d}", date(2026, 7, 1) + timedelta(days=rng.randrange(90)),
                   round(rng.uniform(1000, 90000), 2), round(rng.uniform(0, 900), 2), rng.choice(REGIONS)])
    # Table 2 after a blank row and offset columns: region targets
    ws.cell(37, 2, "Region")
    ws.cell(37, 3, "Target (₹)")
    for r, reg in enumerate(REGIONS, start=38):
        ws.cell(r, 2, reg)
        ws.cell(r, 3, rng.randrange(5, 20) * 100000)
    hidden = wb.create_sheet("old_data")
    hidden.append(["a", "b"])
    hidden.append([1, 2])
    hidden.sheet_state = "hidden"
    wb.save(HERE / "messy_workbook.xlsx")


if __name__ == "__main__":
    messy_csv()
    ambiguous_csv()
    messy_xlsx()
    print("wrote messy_sales.csv, ambiguous_dates.csv, messy_workbook.xlsx")
