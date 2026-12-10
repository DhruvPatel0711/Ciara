"""XLSX discovery (research 15-Phase/05): every sheet, hidden state, merged cells, and each rectangular
table region with its header depth. Values only: formulas are read as cached values, macros never run."""

from collections import deque
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

MAX_HEADER_ROWS = 3


def cell_kind(v) -> str:
    if v is None or (isinstance(v, str) and not v.strip()):
        return "empty"
    if isinstance(v, (datetime, date)):
        return "date"
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return "number"
    return "text"


def regions(grid: dict[tuple[int, int], object]) -> list[tuple[int, int, int, int]]:
    """Connected blocks of non-empty cells (8-neighbour); blank rows/columns separate tables."""
    seen, out = set(), []
    for start in grid:
        if start in seen:
            continue
        seen.add(start)
        q, cells = deque([start]), []
        while q:
            r, c = q.popleft()
            cells.append((r, c))
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    nb = (r + dr, c + dc)
                    if nb in grid and nb not in seen:
                        seen.add(nb)
                        q.append(nb)
        rows, cols = [r for r, _ in cells], [c for _, c in cells]
        out.append((min(rows), min(cols), max(rows), max(cols)))
    return sorted(out)


def header_depth(rows: list[list]) -> int:
    """Leading rows that are mostly text, stopping before the first row that looks like data."""
    depth = 0
    for row in rows[:MAX_HEADER_ROWS]:
        kinds = [cell_kind(v) for v in row if cell_kind(v) != "empty"]
        if kinds and sum(k == "text" for k in kinds) / len(kinds) >= 0.8:
            depth += 1
        else:
            break
    return max(1, min(depth, len(rows) - 1))


def header_names(rows: list[list], depth: int) -> list[str]:
    names, used = [], set()
    for j in range(len(rows[0])):
        parts = []
        for i in range(depth):
            v = rows[i][j]
            if cell_kind(v) != "empty" and str(v).strip() not in parts:
                parts.append(str(v).strip())
        name = " / ".join(parts) or f"column_{j + 1}"
        base, k = name, 2
        while name in used:
            name, k = f"{base} ({k})", k + 1
        used.add(name)
        names.append(name)
    return names


def to_frame(rows: list[list], depth: int) -> pd.DataFrame:
    df = pd.DataFrame(rows[depth:], columns=header_names(rows, depth))
    for col in df.columns:  # a column of mixed Python types becomes text so it can be stored and profiled
        kinds = {cell_kind(v) for v in df[col] if cell_kind(v) != "empty"}
        if len(kinds) > 1:
            df[col] = df[col].map(lambda v: None if cell_kind(v) == "empty" else str(v))
    return df


def discover(path: Path) -> dict:
    # shortcut: full (non read-only) load to see merged cells and sheet state; stream large files in P8 scale work.
    wb = load_workbook(path, data_only=True)
    sheets, tables, warnings = [], [], []
    for ws in wb.worksheets:
        merged = [str(m) for m in ws.merged_cells.ranges]
        sheets.append({"name": ws.title, "state": ws.sheet_state, "dimensions": ws.dimensions, "merged": merged})
        if ws.sheet_state != "visible":
            warnings.append({"code": "HIDDEN_SHEET", "message": f"Sheet '{ws.title}' is {ws.sheet_state}; it is listed but not selected by default."})
        grid = {(c.row, c.column): c.value for row in ws.iter_rows() for c in row if cell_kind(c.value) != "empty"}
        for r0, c0, r1, c1 in regions(grid):
            if r1 - r0 < 1 or c1 - c0 < 1:
                continue  # one row or one column: a title or a note, not a table
            rows = [[grid.get((r, c)) for c in range(c0, c1 + 1)] for r in range(r0, r1 + 1)]
            depth = header_depth(rows)
            tables.append({
                "id": f"{ws.title}!{get_column_letter(c0)}{r0}:{get_column_letter(c1)}{r1}",
                "sheet": ws.title, "hidden": ws.sheet_state != "visible",
                "range": f"{get_column_letter(c0)}{r0}:{get_column_letter(c1)}{r1}",
                "header_rows": depth, "data_rows": len(rows) - depth, "columns": header_names(rows, depth),
                "frame": to_frame(rows, depth), "rows": rows,
            })
    visible = [t for t in tables if not t["hidden"]]
    if len(visible) > 1:
        warnings.append({"code": "TABLE_REGION_AMBIGUOUS", "message": f"{len(visible)} tables found; the largest is selected. Pick another if needed."})
    if any(t["header_rows"] > 1 for t in visible):
        warnings.append({"code": "HEADER_DEPTH_AMBIGUOUS", "message": "A table has a multi-row header; columns were named 'top / bottom'. Check the names."})
    selected = max(visible or tables, key=lambda t: t["data_rows"] * len(t["columns"]), default=None)
    return {"sheets": sheets, "tables": tables, "selected": selected["id"] if selected else None,
            "epoch_1904": bool(wb.epoch.year == 1904), "warnings": warnings}
