"""Evidence-based column classifier (research 15-Phase/04, gap_research §4).
Rules + profile statistics decide; nothing here calls a model. Uncertain results ask for confirmation."""

import re

from .parse import comma_decimal, detect_date_format, looks_like_excel_serial, parse_number

TOKENS = {
    "identifier": r"\b(id|no|num|number|code|invoice|order|sku|txn|ref)\b",
    "date": r"\b(date|dt|day|month|time|timestamp|created|updated|period)\b",
    "currency": r"\b(amount|amt|price|revenue|sales|gross|net|discount|cost|value|total|inr|rs|mrp|target|refund|return)\b|₹",
    "percentage": r"\b(pct|percent|percentage|rate|ratio|share|margin)\b|%",
    "count": r"\b(qty|quantity|units|count|pcs|pieces|items)\b",
    "semi_additive": r"\b(balance|stock|inventory|closing|opening|headcount)\b",
    "non_additive": r"\b(price|rate|mrp|ratio|avg|average|mean|per)\b",
    # a bare "name" only when it is the whole header: "product name" is not personal, "customer name" is
    "sensitive": r"\b(email|e mail|phone|mobile|contact|address|pan|aadhaar|aadhar|dob|birth|upi|passport|voter|bank account)\b"
                 r"|\b(customer|client|buyer|first|last|full|person|owner|contact)\s+name\b|^\s*name\s*$",
}
# survey/design weights: the whole header only, so "net weight kg" on a product stays a measure
WEIGHT_RE = re.compile(r"^((survey|design|sample|base|row)[ _]?)?(weight|wt|wgt)$", re.IGNORECASE)
CUSTOMER_RE = re.compile(r"customer|client|buyer|member|shopper|user", re.IGNORECASE)
BOOL_VALUES = {"true", "false", "yes", "no", "y", "n", "0", "1", "t", "f"}


def words_of(name: str) -> str:
    """'PULocationID' -> 'pu location id': camelCase splits like snake_case (W1: taxi and retail ids were missed)."""
    split = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)
    return re.sub(r"[_\-./()]+", " ", split.lower())


def name_has(name: str, kind: str) -> bool:
    words = words_of(name)
    if kind == "currency":  # 'order total' and 'total amount' are money; 'total cases' counts cases
        words = re.sub(r"\btotal (?!bill|charge|fare|fee|paid|spen[dt]|income|payment)(?=[a-z])", "", words)
    return re.search(TOKENS[kind], words) is not None


def ends_in_id(name: str) -> bool:
    return re.search(r"\b(id|code|key|no)$", words_of(name).strip()) is not None



def is_code(name: str) -> bool:
    """Digits that name a place or a thing (zip, pin code, phone prefix): counted or grouped by, never added up or averaged."""
    return re.search(r"\b(zip|zipcode|pin|pincode|postal|postcode|prefix|code)\b", words_of(name)) is not None


def is_numeric_type(ptype: str) -> bool:
    """A DuckDB type that holds one number. Nested types (a GeoJSON STRUCT(... DOUBLE[]), lists, maps) are not, though
    their name contains a number type (W0: NYC 311 JSON)."""
    t = ptype.upper()
    return not any(n in t for n in ("STRUCT", "MAP", "UNION", "[]")) and any(n in t for n in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "REAL", "NUMERIC"))

def classify(col: dict) -> dict:
    """col: name, physical_type, n, non_null, distinct, samples (str), and for numerics min/max/integer/nonneg."""
    name, ptype = col["name"], col["physical_type"].upper()
    n, nn, distinct = col["n"], col["non_null"], col["distinct"]
    samples = col["samples"]
    non_null_rate = nn / n if n else 0.0
    uniq = distinct / nn if nn else 0.0
    evidence: list[str] = [f"{non_null_rate:.1%} non-null, {uniq:.1%} unique"]
    warnings: list[dict] = []
    unit = None
    sem = "unknown"
    parse = None
    numeric = is_numeric_type(ptype)

    if "TIMESTAMP" in ptype or "DATE" in ptype:
        sem = "datetime" if "TIMESTAMP" in ptype else "date"
        evidence.append(f"typed as {sem}")
        if col.get("raw_samples"):
            dates = detect_date_format(col["raw_samples"])
            if dates["ambiguous"]:
                parse = {"kind": "date", "format": None, "candidates": dates["candidates"]}
                evidence.append("the text reads correctly as both dd/mm and mm/dd; the reader's guess is not trusted")
                warnings.append({"code": "DATE_AMBIGUOUS", "column": name, "message": f"'{name}': choose dd/mm/yyyy or mm/dd/yyyy."})
            elif dates["format"]:
                parse = {"kind": "date", "format": dates["format"]}
    elif "BOOL" in ptype or (distinct <= 2 and samples and {s.strip().lower() for s in samples} <= BOOL_VALUES):
        sem = "boolean"; evidence.append("two yes/no style values")
    elif numeric and WEIGHT_RE.match(name.strip()) and col["nonneg"]:
        sem = "weight"; evidence.append("named as a survey/row weight: used to weight averages, never summed or averaged itself")
    elif numeric:
        if name_has(name, "date") and looks_like_excel_serial([col["min"], col["max"]]):
            sem = "date"; parse = {"kind": "excel_serial"}
            evidence.append("whole numbers in the Excel date-serial range")
            warnings.append({"code": "EXCEL_EPOCH_AMBIGUOUS", "column": name, "message": f"'{name}' looks like Excel date numbers; confirm 1900 or 1904 date system."})
        elif name_has(name, "percentage") and col["min"] >= 0 and col["max"] <= 100:
            sem = "percentage"; evidence.append("name says rate/percent, values within 0–100")
        elif name_has(name, "identifier") and col["integer"] and uniq >= 0.98:  # 99.8% unique codes are still IDs (gold 15)
            sem = "identifier"; evidence.append("whole numbers, (nearly) unique, id-like name")
        elif ends_in_id(name) and col["integer"] and distinct > 1:  # a foreign key repeats (PULocationID); 'num_items' does not end in an id word
            sem = "identifier"; evidence.append("whole numbers named ...id: a key that repeats")
        elif is_code(name) and col["integer"] and distinct > 1 and not any(name_has(name, k) for k in ("currency", "count", "percentage")):
            sem = "category"; evidence.append("digits that name a place or a thing: grouped by or counted, never added up")
        elif name_has(name, "currency"):
            sem = "currency"; unit = "INR" if re.search(r"inr|₹|rs", name.lower()) else None
            evidence.append("money-like name")
        elif col["integer"] and col["nonneg"] and name_has(name, "count"):
            sem = "count"; evidence.append("non-negative whole numbers, count-like name")
        elif col["integer"] and col["nonneg"]:
            sem = "quantity"; evidence.append("non-negative whole numbers")
        else:
            sem = "quantity"; evidence.append("numeric")
    else:  # text: try dates, then numbers hidden in text, then id / category / free text
        dates = detect_date_format(samples)
        dec_comma = comma_decimal(samples)
        parsed = [parse_number(s, dec_comma) for s in samples]
        num_rate = sum(p is not None for p in parsed) / len(samples) if samples else 0.0
        if dates["ambiguous"]:
            sem = "date"; parse = {"kind": "date", "format": None, "candidates": dates["candidates"]}
            evidence.append("text dates that read correctly as both dd/mm and mm/dd")
            warnings.append({"code": "DATE_AMBIGUOUS", "column": name, "message": f"'{name}': choose dd/mm/yyyy or mm/dd/yyyy."})
        elif dates["format"]:
            sem = "date"; parse = {"kind": "date", "format": dates["format"]}
            evidence.append(f"{dates['parse_rate']:.0%} parse as {dates['format']}")
        elif num_rate >= 0.95:
            hits = [p for p in parsed if p]
            pct = sum(p["percent"] for p in hits) / len(hits) >= 0.9
            cur = any(p["currency"] for p in hits) or name_has(name, "currency")
            sem = "percentage" if pct else ("currency" if cur else "quantity")
            unit = "INR" if cur and not pct else None
            parse = {"kind": "number", "parse_rate": num_rate}
            evidence.append(f"{num_rate:.0%} of text values parse as numbers")
            warnings.append({"code": "NUMBERS_AS_TEXT", "column": name, "message": f"'{name}' holds numbers written as text; convert it to use it in sums."})
            if any(p["needs_unit_confirmation"] for p in hits):
                warnings.append({"code": "NUMBER_UNIT_UNCONFIRMED", "column": name, "message": f"'{name}' mixes lakh/crore words with plain numbers; confirm the scale."})
            if num_rate < 1:
                warnings.append({"code": "PARSE_ERRORS", "column": name, "message": f"'{name}': {1 - num_rate:.0%} of sampled values are not numbers."})
        elif uniq >= 0.999 and non_null_rate >= 0.995:
            sem = "identifier"; evidence.append("every value unique")
        elif name_has(name, "identifier") and (uniq >= 0.98 or distinct > 50):
            sem = "identifier"; evidence.append("id-like name with many distinct values")
        elif col.get("avg_len", 0) > 30 and uniq > 0.5:
            sem = "free_text"; evidence.append("long, varied text")
        else:
            sem = "category"; evidence.append(f"{distinct} distinct values")

    roles = role_candidates(sem, name, non_null_rate, uniq, distinct, nn)
    codes = sem == "category" and distinct <= 20 and nn >= 100  # W0: contact = cellular/telephone names no one
    if name_has(name, "sensitive") and not codes:
        roles.insert(0, {"role": "sensitive", "score": 0.7, "evidence": "name suggests personal data"})
    top = roles[0]
    needs_confirmation = top["score"] < 0.8 or (len(roles) > 1 and roles[1]["score"] >= top["score"] - 0.1) or bool(warnings)
    return {
        "semantic_type": sem,
        "role": top["role"],
        "role_confidence": top["score"],
        "role_candidates": roles,
        "additive": additivity(sem, name),
        "unit": unit,
        "parse": parse,
        "evidence": evidence,
        "warnings": warnings,
        "needs_confirmation": needs_confirmation,
    }


def role_candidates(sem: str, name: str, non_null_rate: float, uniq: float, distinct: int, nn: int) -> list[dict]:
    c: list[dict] = []
    if sem == "identifier":
        pk = non_null_rate >= 0.995 and uniq >= 0.999
        c.append({"role": "primary_key" if pk else "foreign_key", "score": 0.95 if pk else 0.75,
                  "evidence": "unique and complete" if pk else "repeats: may reference another table"})
        if not pk:
            c.append({"role": "dimension", "score": 0.6, "evidence": "could be a categorical code"})
    elif sem in ("date", "datetime"):
        c.append({"role": "timestamp", "score": 0.9, "evidence": "date values"})
    elif sem in ("currency", "count", "quantity"):
        c.append({"role": "measure", "score": 0.9 if sem != "quantity" else 0.75, "evidence": "numeric values that can be aggregated"})
        if sem == "quantity" and distinct <= 20:
            c.append({"role": "dimension", "score": 0.6, "evidence": "few distinct numeric values"})
    elif sem == "percentage":
        c.append({"role": "measure", "score": 0.8, "evidence": "rate: average with weights, never sum"})
    elif sem == "weight":
        c.append({"role": "weight", "score": 0.85, "evidence": "weights averages of other columns"})
    elif sem in ("category", "boolean"):
        score = 0.9 if distinct <= max(50, 0.05 * nn) else 0.7
        c.append({"role": "dimension", "score": score, "evidence": f"{distinct} groups"})
    elif sem == "free_text":
        c.append({"role": "unknown", "score": 0.6, "evidence": "free text: not used for grouping"})
    else:
        c.append({"role": "unknown", "score": 0.3, "evidence": "no clear signal"})
    return sorted(c, key=lambda r: -r["score"])


def additivity(sem: str, name: str) -> str:
    if sem in ("currency", "count", "quantity"):
        if name_has(name, "non_additive"):
            return "non_additive"  # a unit price or rate is averaged with weights, never summed
        return "semi_additive" if name_has(name, "semi_additive") else "additive"
    if sem == "percentage":
        return "non_additive"
    return "never" if sem in ("identifier", "date", "datetime", "free_text", "weight") else "non_additive"


def col(name: str) -> dict:
    return {"col": name}


def total(name: str, where_not_null: str | None = None) -> dict:
    return {"agg": "sum", "expr": col(name), **({"where_not_null": where_not_null} if where_not_null else {})}


def pct_style(c: dict) -> str:
    return "pct" if c.get("max") is not None and float(c["max"]) <= 1 else "pct100"  # 0.125 vs 12.5


def candidate_metrics(cols: list[dict]) -> list[dict]:
    """Propose working metrics from roles (research 15-Phase/03). The user accepts or edits them.
    Each carries its formula as an AST the engine compiles to SQL; only kind 'sum' adds up across groups."""
    # balances and prices are never summed into a metric (gold 16)
    money = [c["name"] for c in cols if c["semantic_type"] == "currency" and c["role"] == "measure" and c.get("additive", "additive") == "additive"]
    ids = [c["name"] for c in cols if c["semantic_type"] == "identifier"]
    out = []
    gross = next((m for m in money if "gross" in m.lower()), None)
    if gross:
        less = [m for m in money if re.search(r"discount|return|refund", m.lower())]
        out.append({"id": "net_sales", "name": "Net sales", "kind": "sum", "format": "inr", "unit": "INR",
                    "formula": f"sum({' − '.join([gross, *less])})", "say": ["net sales", "net revenue", "sales", "revenue"],
                    "formula_ast": {"agg": "sum", "expr": {"op": "sub", "args": [col(c) for c in [gross, *less]]}},
                    "columns": [gross, *less], "confidence": 0.85 if less else 0.6,
                    "rationale": f"'{gross}' minus {', '.join(less) or 'nothing (no discount/return column found)'}"})
    elif money:
        out.append({"id": f"sum_{money[0]}", "name": f"Total {money[0]}", "kind": "sum", "format": "inr", "unit": "INR",
                    "formula": f"sum({money[0]})", "say": [f"total {money[0]}".replace("_", " "), money[0].replace("_", " ")],
                    "formula_ast": total(money[0]), "columns": [money[0]], "confidence": 0.6, "rationale": f"'{money[0]}' is the main money column"})
    money_metric = out[0] if out else None
    order_id = next((i for i in ids if re.search(r"invoice|order", i.lower())), next((i for i in ids if not CUSTOMER_RE.search(i)), None))
    unique = {c["name"] for c in cols if c["role"] == "primary_key"}
    what = re.sub(r"\b(unique|id|code|key|no|num|number|ref|column\d+)\b", " ", words_of(order_id or "")).split()  # ride_id counts rides, not orders
    if order_id and not what and order_id not in unique:
        order_id = None  # a bare 'code' that repeats says nothing about what it counts
    if order_id:
        is_order = bool(re.search(r"\b(invoice|order|bill|txn|transaction|receipt|sale|sales)\b", words_of(order_id)))
        name = "Orders" if is_order else f"{' '.join(what)}s".capitalize() if what else "Records"  # a bare 'unique_key' says nothing about orders
        out.append({"id": "order_count", "name": name, "kind": "count_distinct", "format": "num", "unit": None,
                    "formula": f"count(distinct {order_id})", "say": ["orders", "invoices", "order count", "number of orders"] if name == "Orders" else [name.lower()],
                    "formula_ast": {"agg": "count_distinct", "expr": col(order_id)},
                    "columns": [order_id], "confidence": 0.75, "rationale": f"'{order_id}' identifies {name.lower()}"})
        if money_metric and name == "Orders":
            out.append({"id": "aov", "name": "Average order value", "kind": "ratio", "format": "inr", "unit": "INR",
                        "formula": f"{money_metric['name']} / Orders", "say": ["average order value", "aov"],
                        "formula_ast": {"agg": "div", "args": [money_metric["formula_ast"], {"agg": "count_distinct", "expr": col(order_id)}]},
                        "columns": [*money_metric["columns"], order_id], "confidence": 0.6,
                        "rationale": "only after you accept both parts"})
    people = [i for i in ids if CUSTOMER_RE.search(i) and i != order_id]
    # one person can have a new customer id on every order (Olist): the id that says 'unique', or else the one that repeats, is the person
    repeats = {c["name"] for c in cols if c["role"] == "foreign_key"}
    customer = min(people, key=lambda i: (not re.search(r"\b(unique|person)\b", words_of(i)), i not in repeats, people.index(i)), default=None)
    if customer:  # distinct counts never add up across groups (gold 24)
        out.append({"id": "customers", "name": "Customers", "kind": "count_distinct", "format": "num", "unit": None,
                    "formula": f"count(distinct {customer})", "say": ["customers", "distinct customers", "unique customers", "buyers"],
                    "formula_ast": {"agg": "count_distinct", "expr": col(customer)},
                    "columns": [customer], "confidence": 0.75, "rationale": f"'{customer}' identifies customers",
                    **({"note": f"People are counted by {customer}: one person can have more than one {next(p for p in people if p != customer)}."}
                       if len(people) > 1 else {})})
    weight = next((c["name"] for c in cols if c["semantic_type"] == "weight"), None)
    counts = [c["name"] for c in sorted(cols, key=lambda c: c["semantic_type"] != "count")  # a count-named base first, then any quantity
              if c["semantic_type"] in ("count", "quantity") and c["role"] == "measure" and c.get("additive") == "additive"]
    for c in cols:
        if c["name"] == weight or c["role"] != "measure" or c["semantic_type"] not in ("percentage", "quantity", "count", "currency"):
            continue
        w = weight or (counts[0] if c["semantic_type"] == "percentage" and counts and counts[0] != c["name"] else None)
        if not w:
            continue
        label = c["name"].replace("_", " ")
        style = pct_style(c) if c["semantic_type"] == "percentage" else ("inr" if c["semantic_type"] == "currency" else "num")
        # survey weights weight every average (gold 8); a rate across branches is weighted by its base count (gold 17)
        out.append({"id": f"wavg_{c['name']}", "name": f"{label.capitalize()} (weighted by {w})", "kind": "ratio", "format": style,
                    "unit": "INR" if style == "inr" else None, "formula": f"sum({c['name']} × {w}) / sum({w})",
                    "say": [f"weighted average {label}", f"average {label}", f"mean {label}", f"weighted {label}", label],
                    "formula_ast": {"agg": "div", "args": [{"agg": "sum", "expr": {"op": "mul", "args": [col(c["name"]), col(w)]}},
                                                           total(w, where_not_null=c["name"])]},
                    "columns": [c["name"], w], "confidence": 0.7,
                    "rationale": f"'{w}' is a weight column" if w == weight else f"a rate is weighted by its base ('{w}'), never a plain mean"})
    return out


CARD_VERSION = 4  # raise it when a rule above changes, so saved cards are read again


def upgrade_card(card: dict) -> dict | None:
    """A card saved before the rules changed, read again from its own figures (no file access). None when nothing is due."""
    if card.get("stage") or card.get("card_version", 1) >= CARD_VERSION:
        return None
    cols = []
    for c in card["columns"]:
        if is_numeric_type(c["physical_type"]) and (
                c["semantic_type"] in ("quantity", "count") and (is_code(c["name"]) or ends_in_id(c["name"])) or c["semantic_type"] == "currency" and not name_has(c["name"], "currency")):
            n = card["row_count"]
            try:
                lo, hi = float(c["min"]), float(c["max"])
            except (TypeError, ValueError):  # masked, or an empty column
                cols.append(c)
                continue
            new = classify({"name": c["name"], "physical_type": c["physical_type"], "n": n, "non_null": round(n * (1 - c.get("null_pct", 0) / 100)),
                            "distinct": c["distinct"], "samples": [], "min": lo, "max": hi, "integer": lo.is_integer() and hi.is_integer(), "nonneg": lo >= 0})
            c = {**c, **{k: new[k] for k in ("semantic_type", "role", "role_confidence", "role_candidates", "additive", "unit", "evidence")}}
        cols.append(c)
    metrics = candidate_metrics(cols)
    return with_questions({**card, "card_version": CARD_VERSION, "columns": cols, "candidate_metrics": metrics, "candidate_questions": candidate_questions(cols, metrics)})


def with_questions(card: dict) -> dict:
    """The questions Chat offers to press, for any file."""
    from .understand import ready_questions  # it reads this module

    return {**card, "ready_questions": card["candidate_questions"] or ready_questions(card)}


def candidate_questions(cols: list[dict], metrics: list[dict]) -> list[str]:
    """Up to 3 questions the current engine can answer (S0 supports net sales by <dimension>)."""
    if not any(m["id"] == "net_sales" for m in metrics):
        return []
    has_date = any(c["semantic_type"] in ("date", "datetime") and not c["needs_confirmation"] for c in cols)
    dims = [c for c in cols if c["role"] == "dimension" and c["semantic_type"] == "category"]
    dims.sort(key=lambda c: c["distinct"])
    qs = [f"net sales by {d['name']}" + (" last quarter" if has_date else "") for d in dims[:3]]
    return qs


def fixes_for(warning: dict, card: dict) -> list[dict]:
    """One-click confirmations offered for a warning. Each is a transform the user previews, then applies."""
    col, code = warning.get("column"), warning["code"]
    if code == "DATE_AMBIGUOUS":
        return [{"label": "Day first (dd/mm/yyyy)", "operation": "cast_date", "args": {"column": col, "format": "dmy_slash"}},
                {"label": "Month first (mm/dd/yyyy)", "operation": "cast_date", "args": {"column": col, "format": "mdy_slash"}}]
    if code in ("NUMBER_UNIT_UNCONFIRMED", "NUMBERS_AS_TEXT", "PARSE_ERRORS"):
        out = [{"label": "Convert to numbers" + (" (lakh = 1,00,000, crore = 1,00,00,000)" if code == "NUMBER_UNIT_UNCONFIRMED" else ""),
                "operation": "parse_number", "args": {"column": col, "scale_words": "apply"}}]
        if code == "NUMBER_UNIT_UNCONFIRMED":
            out.append({"label": "Convert, leave lakh/crore values empty", "operation": "parse_number", "args": {"column": col, "scale_words": "reject"}})
        return out
    if code == "DUPLICATE_ROWS":
        return [{"label": "Remove exact copies (keep the first)", "operation": "deduplicate",
                 "args": {"keys": [c["name"] for c in card["columns"]], "keep": "first"}}]
    if code == "EXCEL_EPOCH_AMBIGUOUS":
        return [{"label": f"Excel {e} date system", "operation": "excel_serial_date", "args": {"column": col, "epoch": e}} for e in ("1900", "1904")]
    if code == "TABLE_REGION_AMBIGUOUS":
        visible = [t for t in card.get("workbook", {}).get("tables", []) if not t["hidden"]]
        picks = [{"label": f"Use {t['id']} ({t['data_rows']} rows)", "operation": "select_table", "args": {"table_id": t["id"]}}
                 for t in visible if t["id"] != card.get("table_id")]
        if len({frozenset(t["columns"]) for t in visible}) == 1:  # W0: one sheet per year, same columns -> stack them
            picks.insert(0, {"label": f"Combine all {len(visible)} tables ({sum(t['data_rows'] for t in visible)} rows)",
                             "operation": "combine_tables", "args": {"table_ids": [t["id"] for t in visible]}})
        return picks
    if code == "HEADER_DEPTH_AMBIGUOUS":
        return [{"label": f"{n} header row{'s' if n > 1 else ''}", "operation": "set_header_rows", "args": {"table_id": card["table_id"], "rows": n}}
                for n in (1, 2, 3) if n != card.get("reader", {}).get("header_rows")]
    return []
