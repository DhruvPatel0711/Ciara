"""Deterministic profiler -> data card. No LLM. Raw files are never modified; transcoded copies live in derived/."""

import codecs
import csv
import threading
import uuid
from pathlib import Path

import duckdb

from .pii import apply_to_card, scan_column
from .semantics import CARD_VERSION, candidate_metrics, candidate_questions, classify, with_questions, fixes_for, is_numeric_type, name_has
from .workbook import discover

PREVIEW_ROWS = 5
SAMPLE_ROWS = 1000
SNIFF_BYTES = 1 << 20


def detect_encoding(path: Path) -> str:
    head = path.open("rb").read(SNIFF_BYTES)
    if head.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    try:
        codecs.getincrementaldecoder("utf-8")().decode(head, final=False)  # tolerate a split char at the cut
        return "utf-8"
    except UnicodeDecodeError:
        return "cp1252"  # shortcut: Windows-1252 fallback; add chardet-style detection if other code pages show up


def readable_csv(path: Path, derived_dir: Path) -> tuple[Path, str]:
    enc = detect_encoding(path)
    if enc == "utf-8":
        return path, enc
    out = derived_dir / f"{path.stem}.utf8.csv"
    if not out.exists():
        derived_dir.mkdir(parents=True, exist_ok=True)
        with path.open("r", encoding=enc, newline="") as src, out.open("w", encoding="utf-8", newline="") as dst:
            while chunk := src.read(1 << 20):
                dst.write(chunk)
    return out, enc


def sql_lit(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


def sql_str(p: Path) -> str:
    return sql_lit(str(p))  # server-generated path, quoted as a literal


def rejected_rows(con: duckdb.DuckDBPyConnection) -> tuple[int, list[dict]]:
    """Rows DuckDB skipped while loading with store_rejects (one pass, no Python scan)."""
    n = con.execute("SELECT count(DISTINCT line) FROM reject_errors").fetchone()[0]
    ex = con.execute("SELECT line, min(error_type), min(csv_line) FROM reject_errors GROUP BY line ORDER BY line LIMIT 5").fetchall()
    return n, [{"line": int(line), "error": err.lower(), "detail": text[:200]} for line, err, text in ex]


def sniff_delimiter(path: Path) -> str:
    head = path.open(encoding="utf-8", newline="").read(64 * 1024)
    try:
        return csv.Sniffer().sniff(head, delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def has_header(path: Path, delim: str) -> bool:
    """DuckDB's sniffer decides whether row 1 is a header (types of row 1 against the rest). A headerless file read with
    header = true turns its first data row into column names, which reach the planner (W0: pp-2024.csv)."""
    try:
        with duckdb.connect() as con:
            return bool(con.execute(f"SELECT HasHeader FROM sniff_csv({sql_str(path)}, delim = {sql_lit(delim)}, sample_size = 20480)").fetchone()[0])
    except duckdb.Error:
        return True  # the sniffer gave up (ragged rows): keep the old reading; read_csv reports the bad rows itself


def open_table(con: duckdb.DuckDBPyConnection, path: Path, kind: str, derived_dir: Path, check_rows: bool = True, name: str = "t", whole_rows: bool = False) -> dict:
    """Create view `name` (and `name`_raw for CSV text) over the file and return how it was read.
    `whole_rows`: the card left out unreadable rows. DuckDB drops such a row only when a query reads the column that breaks,
    so a bare count(*) would include it; reading every column of each row keeps all answers on the rows the card counted."""
    if kind == "csv":
        read_path, enc = readable_csv(path, derived_dir)
        delim = sniff_delimiter(read_path)
        header = has_header(read_path, delim)
        opts = f"delim = {sql_lit(delim)}, header = {str(header).lower()}, sample_size = 20480"
        src = f"read_csv({sql_str(read_path)}, {opts}, {'store_rejects = true' if check_rows else 'ignore_errors = true'})"
        # check_rows (profiling): parse the file once into a table and keep DuckDB's reject log; queries read a view.
        where = ""
        if whole_rows:
            names = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()]
            where = f" WHERE hash({', '.join(qi(n) for n in names)}) IS NOT NULL"
        con.execute(f"CREATE {'TABLE' if check_rows else 'VIEW'} {name} AS SELECT * FROM {src}{where}")
        # Raw text view: lets us re-check values DuckDB auto-typed (e.g. dates it parsed with a guessed format).
        con.execute(f"CREATE VIEW {name}_raw AS SELECT * FROM read_csv({sql_str(read_path)}, delim = {sql_lit(delim)}, header = {str(header).lower()}, all_varchar = true, ignore_errors = true)")
        n_bad, bad = rejected_rows(con) if check_rows else (0, [])
        return {"kind": "csv", "read_path": str(read_path), "encoding": enc, "transcoded": read_path != path, "delimiter": delim, "header": header,
                "rejected_rows": n_bad, "rejected_examples": bad}
    if kind == "parquet":
        con.read_parquet(str(path)).create_view(name)
    elif kind == "json":
        con.read_json(str(path)).create_view(name)
    else:
        raise ValueError(f"open_table does not read {kind}; xlsx tables are profiled through Parquet")
    return {"kind": kind, "read_path": str(path), "encoding": None, "transcoded": False}


def qi(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def column_stats(con: duckdb.DuckDBPyConnection, name: str, ptype: str, has_raw: bool = False) -> dict:
    q = qi(name)
    numeric = is_numeric_type(ptype)
    extra = (f", min({q})::DOUBLE, max({q})::DOUBLE, coalesce(bool_and({q} = floor({q})), true), coalesce(bool_and({q} >= 0), true)"
             if numeric else f", avg(length({q}::VARCHAR))")
    row = con.execute(f"SELECT count(*), count({q}), count(DISTINCT {q}){extra} FROM t").fetchone()
    stats = {"name": name, "physical_type": ptype, "n": row[0], "non_null": row[1], "distinct": row[2]}
    if numeric:
        stats.update(min=row[3] or 0.0, max=row[4] or 0.0, integer=bool(row[5]), nonneg=bool(row[6]))
    else:
        stats["avg_len"] = float(row[3] or 0)
    stats["samples"] = sample(con, "t", q)
    if has_raw and ("DATE" in ptype.upper() or "TIMESTAMP" in ptype.upper()):
        stats["raw_samples"] = sample(con, "t_raw", q)  # the text DuckDB saw before it picked a date format
    return stats


def sample(con: duckdb.DuckDBPyConnection, view: str, q: str) -> list[str]:
    return [r[0] for r in con.execute(
        f"SELECT {q}::VARCHAR FROM {view} WHERE {q} IS NOT NULL USING SAMPLE reservoir({SAMPLE_ROWS} ROWS) REPEATABLE (42)").fetchall()]


def profile_file(path: Path, kind: str, derived_dir: Path | None = None, timeout_s: float | None = None, progress=None) -> dict:
    """progress(pct) is called as stages finish: file read 10, counts 20, then each column up to 100."""
    progress = progress or (lambda pct: None)
    derived_dir = derived_dir or path.parent.parent / "derived"
    if kind == "xlsx":
        return profile_workbook(path, derived_dir)
    derived_dir.mkdir(parents=True, exist_ok=True)
    scratch = derived_dir / f"{path.stem}.{uuid.uuid4().hex[:8]}.profile.duckdb"  # on disk: big loads spill instead of filling RAM
    con = duckdb.connect(str(scratch))
    con.execute("SET memory_limit = '2GB'")  # Scale budget: interactive work stays under 2 GB RAM, the rest spills to disk
    timer = threading.Timer(timeout_s, con.interrupt) if timeout_s else None  # cancel: the running query raises InterruptException
    if timer:
        timer.start()
    try:
        reader = open_table(con, path, kind, derived_dir)
        progress(10)
        rows, dupes = con.execute("SELECT count(*), count(*) - count(DISTINCT t) FROM t").fetchone()  # exact copies of a whole row
        summary = con.execute("SUMMARIZE t").df()
        progress(20)
        columns = []
        for i, r in enumerate(summary.itertuples(), 1):
            stats = column_stats(con, r.column_name, r.column_type, has_raw=kind == "csv")
            card = classify(stats)
            card.update(personal_data(r.column_name, stats["samples"], card))
            top = None
            if card["semantic_type"] in ("category", "boolean"):
                top = [{"value": v, "count": c} for v, c in con.execute(
                    f"SELECT {qi(r.column_name)}::VARCHAR, count(*) c FROM t GROUP BY 1 ORDER BY c DESC LIMIT 20").fetchall()]
            columns.append({
                "name": r.column_name, "physical_type": r.column_type,
                "null_pct": float(r.null_percentage), "distinct": stats["distinct"],
                "min": tidy(r.min), "max": tidy(r.max), "mean": tidy(r.avg), "q50": tidy(r.q50),
                "top_values": top, **{k: v for k, v in card.items()},
            })
            progress(20 + 80 * i // len(summary))
        cur = con.execute(f"SELECT * FROM t LIMIT {PREVIEW_ROWS}")
        names = [d[0] for d in cur.description]
        preview = [{n: None if v is None else str(v) for n, v in zip(names, row)} for row in cur.fetchall()]
    finally:
        if timer:
            timer.cancel()
        con.close()
        for f in (scratch, scratch.with_name(scratch.name + ".wal")):
            f.unlink(missing_ok=True)

    warnings = [w for c in columns for w in c["warnings"]]
    if reader.get("rejected_rows"):
        warnings.insert(0, {"code": "ROWS_REJECTED", "message": f"{reader['rejected_rows']} row(s) could not be read and were left out.",
                            "examples": reader["rejected_examples"]})
    if reader.get("transcoded"):
        warnings.insert(0, {"code": "ENCODING_CONVERTED", "message": f"File was {reader['encoding']}; read through a UTF-8 copy. The original is unchanged."})
    if dupes:  # gold 18: flagged only; rows are removed after the user picks the rule
        warnings.append({"code": "DUPLICATE_ROWS", "message": f"{dupes:,} row(s) are exact copies of an earlier row; they may be double-counted."})
    metrics = candidate_metrics(columns)
    return with_fixes(with_questions(apply_to_card({
        "card_version": CARD_VERSION,
        "row_count": int(rows),
        "reader": reader,
        "columns": columns,
        "warnings": warnings,
        "candidate_metrics": metrics,
        "candidate_questions": candidate_questions(columns, metrics),
        "preview": preview,  # personal columns are masked by apply_to_card
    })))


def preview_file(path: Path, derived_dir: Path) -> dict:
    """First stage for a big CSV: types, 5 rows and an estimated row count from a few chunks of the file (no full scan)."""
    read_path, enc = readable_csv(path, derived_dir)  # shortcut: a non-UTF-8 file is transcoded in full first; stream it if big cp1252 files show up
    delim = sniff_delimiter(read_path)
    header = has_header(read_path, delim)
    size = read_path.stat().st_size
    with read_path.open("rb") as f:
        hdr = f.read(SNIFF_BYTES).find(b"\n") + 1 if header else 0  # bytes of the header line
        nl = got = 0
        for i in range(8):  # line length drifts through a file (ids get longer), so sample it at spread-out offsets
            f.seek(hdr + (size - hdr) * i // 8)
            chunk = f.read(SNIFF_BYTES // 4)
            nl, got = nl + chunk.count(b"\n"), got + len(chunk)
    est = round((size - hdr) * nl / got) if nl else 0  # shortcut: quoted newlines inside cells overcount; the full card has the exact count
    with duckdb.connect() as con:
        rel = con.sql(f"SELECT * FROM read_csv({sql_str(read_path)}, delim = {sql_lit(delim)}, header = {str(header).lower()}, sample_size = 20480, ignore_errors = true) LIMIT {SAMPLE_ROWS}")
        names, types = rel.columns, [str(t) for t in rel.types]
        rows = [[None if v is None else str(v) for v in r] for r in rel.fetchall()]
    return head_card(names, types, rows, est, {"kind": "csv", "read_path": str(read_path), "encoding": enc, "transcoded": read_path != path,
                                               "delimiter": delim, "header": header})


def head_card(names: list[str], types: list[str], rows: list[list], est: int | None, reader: dict) -> dict:
    """Stage-1 card from the first rows: names, types, masked preview. Personal columns are found here too."""
    columns = []
    for i, (n, t) in enumerate(zip(names, types)):
        tag = scan_column([r[i] for r in rows], n)
        dc = tag["data_class"] if tag else ("personal" if name_has(n, "sensitive") else "internal")
        columns.append({"name": n, "physical_type": t, "data_class": dc, "pii": tag})
    return apply_to_card({
        "stage": "preview", "row_count": est or 0, "row_count_estimated": True, "reader": reader,
        "columns": columns, "warnings": [], "candidate_metrics": [], "candidate_questions": [],
        "preview": [dict(zip(names, r)) for r in rows[:PREVIEW_ROWS]],
    })


def preview_head(path: Path, kind: str) -> dict:
    """First stage for a slow format (W0: a 44 MB workbook took 5 minutes in the upload request): the first rows only.
    xlsx streams the first sheet read-only; the full card picks the table region in the background."""
    if kind == "json":
        with duckdb.connect() as con:
            rel = con.sql(f"SELECT * FROM read_json({sql_str(path)}) LIMIT {SAMPLE_ROWS}")
            names, types = rel.columns, [str(t) for t in rel.types]
            rows = [[None if v is None else str(v) for v in r] for r in rel.fetchall()]
        return head_card(names, types, rows, None, {"kind": "json", "read_path": str(path)})
    from itertools import islice

    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = next((w for w in wb.worksheets if w.sheet_state == "visible"), wb.worksheets[0])
        got = [list(r) for r in islice(ws.iter_rows(values_only=True), SAMPLE_ROWS + 1)]
        est = (ws.max_row or 1) - 1
    finally:
        wb.close()
    head = got[0] if got else []
    names = [str(v) if v not in (None, "") else f"column{i:02d}" for i, v in enumerate(head)]
    rows = [[None if v is None else str(v) for v in r] + [None] * (len(names) - len(r)) for r in got[1:]]
    return head_card(names, ["VARCHAR"] * len(names), rows, est, {"kind": "xlsx", "sheet": ws.title})


def personal_data(name: str, samples: list[str], card: dict) -> dict:
    """data_class per column: value patterns (pii.scan_column) first, then a personal-looking name."""
    tag = scan_column(samples, name)
    out = {"pii": tag, "data_class": tag["data_class"] if tag else "internal"}
    if tag and tag["data_class"] != "internal":
        out["warnings"] = card["warnings"] + [{"code": "PII", "column": name, "message":
                          f"'{name}' looks like {tag['kind'].replace('_', ' ')} ({tag['match_pct']}% of sampled values). "
                          "Values are masked here and never sent to a cloud model."}]
        out["role"] = "sensitive"
    elif card["role"] == "sensitive":
        out["data_class"] = "personal"
        out["warnings"] = card["warnings"] + [{"code": "PII", "column": name, "message":
                          f"'{name}' sounds like personal data. Values are masked here and never sent to a cloud model."}]
    return out


def with_fixes(card: dict) -> dict:
    for w in card["warnings"]:
        w["fixes"] = fixes_for(w, card)
    return card


def tidy(v):
    if v is None or (isinstance(v, float) and v != v):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)  # dates and text stay as DuckDB prints them
    return str(int(f)) if f.is_integer() else f"{f:.2f}"


def profile_workbook(path: Path, derived_dir: Path) -> dict:
    """Profile every table region as Parquet; the data card describes the selected one and lists the rest."""
    wb = discover(path)
    derived_dir.mkdir(parents=True, exist_ok=True)
    tables = []
    for i, t in enumerate(wb["tables"]):
        pq = derived_dir / f"{path.stem}.t{i}.parquet"
        with duckdb.connect() as con:  # DuckDB writes Parquet itself: no pyarrow dependency
            con.register("frame", t["frame"])
            con.execute(f"COPY frame TO {sql_str(pq)} (FORMAT parquet)")
        tables.append({k: v for k, v in t.items() if k not in ("frame", "rows")} | {"parquet": str(pq)})
    if not wb["selected"]:
        raise ValueError("No table with at least 2 rows and 2 columns was found in the workbook")
    selected = next(t for t in tables if t["id"] == wb["selected"])
    card = profile_file(Path(selected["parquet"]), "parquet", derived_dir)
    card["table_id"] = selected["id"]
    card["reader"] = {"kind": "parquet", "read_path": selected["parquet"], "sheet": selected["sheet"], "range": selected["range"],
                      "header_rows": selected["header_rows"], "epoch_1904": wb["epoch_1904"]}
    card["workbook"] = {"path": str(path), "sheets": wb["sheets"], "tables": tables, "selected": wb["selected"]}
    card["warnings"] = wb["warnings"] + card["warnings"]
    return with_fixes(card)
