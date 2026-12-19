"""X4b: plain words -> CalculateArgs, by rules, with the AI off. Reads a question only when every word in it has a meaning here;
a word left over ('churn', 'without', 'loyal') hands the question on, so nothing is answered as if that word were not there."""

import re
from calendar import month_name
from datetime import date
from difflib import get_close_matches

from ..tools.schemas import CalculateArgs
from .analysis import METRIC_WORDS, AnalysisError, metric_contract, metric_type, numeric_col
from .calculate import filter_sql, label_of, measure_of, time_column_of
from .periods import PeriodError, add_months, parse_period
from .pii import is_personal
from .semantics import ends_in_id, is_code, name_has, words_of

MONTHS = {m.lower(): i for i, m in enumerate(month_name) if m}
MONTHS |= {m[:3]: i for m, i in MONTHS.items()}
AGG = {"average": "avg", "mean": "avg", "avg": "avg", "median": "median", "total": "sum", "sum": "sum", "maximum": "max", "max": "max",
       "minimum": "min", "min": "min", "highest": "max", "lowest": "min"}
PERIOD = re.compile(r"\b(?:(?:last|previous|this) (?:calendar |financial |fiscal )?(?:month|quarter|year)|calendar q[1-4] 20\d\d|"
                    r"q[1-4](?: (?:fy ?)?\d{2,4}(?: \d\d)?)?)\b")
GRAINS = [(re.compile(r"\b(?:which|what|best|busiest|quietest|worst) (?:week ?)?day\b(?: of the week)?|\b(?:by|per|each) weekday\b|\bday of (?:the )?week\b"), "weekday"),
          (re.compile(r"\b(?:by|per|each|every|which|what|best|worst) (day|week|month|quarter|year)\b"), None),
          (re.compile(r"\b(daily|weekly|monthly|quarterly|yearly)\b"), None),
          (re.compile(r"\bover (?:the )?(?:time|months|years)\b|\btrends?\b|\b(?:are|is) (?:we|it|this|business) growing\b|\bgrowing\b"), "month")]
ADVERB = {"daily": "day", "weekly": "week", "monthly": "month", "quarterly": "quarter", "yearly": "year"}
DOWN = re.compile(r"\b(worst|lowest|least|fewest|bottom|smallest|quietest)\b")
UP = re.compile(r"\b(best|highest|most|top|biggest|largest|busiest|max|maximum|popular|common)\b")
CHART = re.compile(r"\b(?:pie|donut|doughnut|bar|line)? ?(?:chart|graph|plot|pie|donut|doughnut)s?\b|\bbars\b")
PIE = re.compile(r"\b(pie|donut|doughnut)s?\b")
FOLLOW = re.compile(r"^\s*(?:now|and|also|for|what about|how about|same|instead|only|just|make|as|by|in|but|then|show (?:it|that|this)|split)\b")
COUNTS = re.compile(r"\b(how many|number of|count of|count)\b")
SOLD = re.compile(r"\b(sold|sell|selling|earn|earned)\b")
ROWS = re.compile(r"\b(rows|records|entries|lines)\b")
ONE = re.compile(r"\b(how many|how much|total|number of|count|what is|what s|what are|what was)\b")
STOP = set("""a an the of in on at to for from with and or is are was were be been do does did have has had i we you me my our us it its this that these
those there here by per each every across among split break down show give tell list see check look get want need would like can could please
what which who whose where when how much many now also then just only instead same make as about chart graph table file data dataset whole all
overall total number count value values amount wise split comes come came go got bring top bottom best worst most least highest lowest fewest
biggest largest smallest busiest quietest popular common s number between""".split()) - {"between", "bring", "who"}
PEOPLE = re.compile(r"\b(user|customer|client|buyer|shopper|person|people|employee|staff|agent|manager|driver|owner|seller|salesperson|rep|member|"
                    r"patient|student|doctor|author|contact)\b.*\bname\b|\b(salesperson|employee|staff|agent|manager|driver|owner|rep|patient|student|doctor|author)\b")


def singular(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and re.search(r"(ss|sh|ch|x)es$", w):
        return w[:-2]
    return w[:-1] if len(w) > 3 and w.endswith("s") and not re.search(r"(ss|us|is)$", w) else w


PLACE = re.compile(r"\b(lat|lng|lon|latitude|longitude|coordinate|bbl)\b")  # a spot on a map: its average says nothing


PLAIN = STOP | {singular(w) for w in STOP}


def tokens(text: str) -> list[str]:
    return [singular(w) for w in re.findall(r"[a-z0-9]+", words_of(text))]


def is_id(c: dict) -> bool:
    return c["semantic_type"] == "identifier" or (ends_in_id(c["name"]) and not is_code(c["name"]))


def groupable(c: dict) -> bool:
    return c["semantic_type"] not in ("free_text", "date", "datetime", "currency", "percentage", "weight") and c["role"] != "timestamp" and not is_id(c)


TAIL = {"amount", "amt", "inr", "usd", "eur", "r", "total", "value", "count", "number", "id", "no", "name"}


def thing(name: str) -> list[str]:
    """What a column holds, without its unit: fare_amount -> fare, CustomerID -> customer."""
    t = tokens(name)
    while len(t) > 1 and t[-1] in TAIL:
        t = t[:-1]
    return t


def find_column(phrase: str, cols: list[dict], use: str = "any") -> dict | None:
    """The one column a phrase names: its whole name first, then what it holds ('state' -> customer_state, 'fare' -> fare_amount).
    A trip is not a trip_distance, so only a split may go by any word of the name. Two that fit equally well is not an answer."""
    p = tokens(phrase)
    if not p:
        return None
    fits = {"group": groupable, "number": lambda c: numeric_col(c) and not is_personal(c) and not is_id(c) and not is_code(c["name"]), "any": lambda c: True}[use]
    pool = [c for c in cols if fits(c)]
    steps = [[c for c in pool if tokens(c["name"]) == p], [c for c in pool if p in (thing(c["name"])[-len(p):], tokens(c["name"])[-len(p):])]]
    if use == "group":
        steps.append([c for c in pool if set(p) <= set(tokens(c["name"]))])
    for hits in steps:
        if len(hits) > 1:
            hits = [c for c in hits if c["role"] == "dimension"] or hits
        if hits:
            return hits[0] if len(hits) == 1 else None
    return None


def metric_phrases(card: dict) -> list[tuple[str, str]]:
    """(phrase, metric id) for the card's own words and the everyday words that fit exactly one metric; longest first."""
    metrics = card.get("candidate_metrics", [])
    out = [(p, m["id"]) for m in metrics for p in m.get("say") or []]
    for kind, words in METRIC_WORDS.items():
        fits = [m["id"] for m in metrics if metric_type(m) == kind]
        out += [(w, fits[0]) for w in words if len(fits) == 1]
    return sorted(((" ".join(tokens(p)), m) for p, m in out), key=lambda x: -len(x[0]))


def group_names(c: dict, most: int = 20) -> list[dict]:
    return [] if is_personal(c) else [v for v in (c.get("top_values") or [])[:most] if v["value"] and str(v["value"]).strip()]


def fix_spelling(q: str, card: dict) -> tuple[str, list[str]]:
    """Near words of this file and of the question words below, said in a note. 'custmer by stat' -> 'customer by state'."""
    known = {w for c in card["columns"] for w in tokens(c["name"])} | {w for p, _ in metric_phrases(card) for w in p.split()}
    known |= {w for c in card["columns"] for v in group_names(c) for w in tokens(str(v["value"])) if len(w) > 4}
    plain = known | {singular(w) for w in STOP} | STOP | set(AGG) | set(MONTHS) | {"month", "week", "quarter", "year", "trend", "growing", "share", "percent"}
    notes = []

    def near(m: re.Match) -> str:
        w = singular(m.group())
        if len(w) < 4 or w in plain:
            return m.group()
        hit = [k for k in get_close_matches(w, sorted(k for k in known if len(k) > 3), n=3, cutoff=0.84) if k[0] == w[0]]
        if not hit:
            return m.group()
        notes.append(f"'{m.group()}' read as '{hit[0]}'.")
        return hit[0]
    return re.sub(r"[a-z]+", near, q), notes


def default_measure(card: dict, count: bool = False, group: str | None = None) -> dict:
    """What to measure when the question does not say: the main money total, else orders, else customers, else rows.
    Never recipes by recipe name: with no more of them than groups, each group has about one."""
    metrics, distinct = card.get("candidate_metrics", []), {c["name"]: c.get("distinct") or 0 for c in card["columns"]}
    if group:
        metrics = [m for m in metrics if m.get("kind") != "count_distinct" or distinct.get(m["columns"][0], 0) > distinct.get(group, 0)]
    metrics = [m for m in metrics if m.get("kind") != "count_distinct" or not 0 < distinct.get(m["columns"][0], 0) <= 12 or card.get("row_count", 0) < 1000]  # 2 vendors on 3 million trips measure nothing
    order = [m["id"] for m in metrics if m.get("kind", "sum") == "sum" and not count] + ["order_count", "customers"]
    for mid in order:
        if any(m["id"] == mid for m in metrics):
            try:
                metric_contract(mid, card)
                return {"metric": mid}
            except AnalysisError:  # its columns are still text
                continue
    return {"how": "count"}


def default_split(card: dict) -> dict:
    """A group a person can read: a category with up to 50 values (3 or more first, mostly filled), else a month, else any category."""
    cols = [c for c in card["columns"] if groupable(c) and not is_personal(c) and not PEOPLE.search(words_of(c["name"])) and not is_code(c["name"])
            and (c["role"] == "dimension" or 2 <= (c.get("distinct") or 0) <= 12) and (c.get("distinct") or 0) >= 2]
    cols.sort(key=lambda c: (c["role"] != "dimension", c["distinct"] > 50, c.get("null_pct", 0) > 50, c["distinct"] < 3))
    if cols and cols[0]["distinct"] <= 50:
        return {"group_by": cols[0]["name"]}
    try:
        time_column_of(CalculateArgs(how="count", grain="month"), card)
        return {"grain": "month"}
    except AnalysisError:
        return {"group_by": cols[0]["name"]} if cols else {}


def default_calculation(card: dict) -> CalculateArgs:
    """The answer to a question that names nothing: any file has rows to count."""
    split = default_split(card)
    measure = default_measure(card, group=split.get("group_by"))
    if measure == {"how": "count"} and "grain" in split:  # rows a month says little about a file of readings
        num = next((c for c in card["columns"] if c["role"] == "measure" and not is_id(c) and not is_code(c["name"]) and not PLACE.search(words_of(c["name"])) and numeric_col(c)), None)
        measure = {"how": "avg", "column": num["name"]} if num else measure
    return CalculateArgs(**measure, **split)


def title_of(args: CalculateArgs, card: dict) -> str:
    split = args.group_by or args.grain
    return measure_of(args, card)["name"] + (f" by {label_of(split)}" if split else "")


def first_look(card: dict) -> list[CalculateArgs]:
    """What a first look at any file works out: the main figure by its best group, along time, by a second group, by weekday, and the
    average of a number. At most five, each different."""
    main = default_calculation(card)
    measure = {k: v for k, v in main.model_dump().items() if k in ("metric", "how", "column") and v}
    groups = [c for c in card["columns"] if groupable(c) and not is_personal(c) and not is_code(c["name"]) and not PEOPLE.search(words_of(c["name"]))
              and c["role"] == "dimension" and 2 <= (c.get("distinct") or 0) <= 50 and c.get("null_pct", 0) < 50 and c["name"] != main.group_by]
    number = next((c for c in card["columns"] if c["role"] == "measure" and numeric_col(c) and not is_id(c) and not is_code(c["name"]) and (c.get("distinct") or 0) > 2
                   and not re.fullmatch(r"column\d+", c["name"]) and not PLACE.search(words_of(c["name"])) and c["name"] not in str(measure)), None)
    out = [main]
    try:
        time_column_of(CalculateArgs(how="count", grain="month"), card)
        out += [CalculateArgs(**measure, grain="month"), CalculateArgs(**measure, grain="weekday")]
    except AnalysisError:
        pass
    out += [CalculateArgs(**measure, group_by=c["name"]) for c in groups[:1]]
    if number:
        out.append(CalculateArgs(how="avg", column=number["name"], **({"group_by": main.group_by} if main.group_by else {})))
    return [a for i, a in enumerate(out) if a not in out[:i]][:5]


def full_look(card: dict) -> list[tuple[str | None, CalculateArgs]]:
    """A full analysis: each figure answers its own question, so no two are drawn alike. A ranking, then a trend, then parts of a whole."""
    main, *rest = first_look(card)
    trend = next((a for a in rest if a.grain == "month"), None)
    part = next((a for a in rest if a.group_by and a.group_by != main.group_by), None)
    kind = next((m.get("kind", "sum") for m in card.get("candidate_metrics", []) if m["id"] == main.metric), None)
    whole = kind != "ratio" if main.metric else main.how in ("count", "sum")  # an average has no parts
    return [(None, main), *([("How it changes over time", trend)] if trend else []),
            *([("How the whole is split", part.model_copy(update={"chart": "pie"}))] if part and whole else [])]


def said(args: CalculateArgs, card: dict) -> str | None:
    """A calculation as a question in words, or None when the rules would read those words as something else."""
    metric = next((m for m in card.get("candidate_metrics", []) if m["id"] == args.metric), None)
    what = metric["say"][0] if metric else "rows" if args.how == "count" else f"average {label_of(args.column).lower()}"
    split = args.group_by or args.grain
    q = what + (f" by {label_of(split).lower()}" if split else "")
    try:
        return q if read_question(q, card, date.today())["args"] == args else None
    except AnalysisError:
        return None


def ready_questions(card: dict) -> list[str]:
    """Up to three questions to press, in words. Only ones the rules read back as the calculation they came from."""
    return [q for args in first_look(card) if (q := said(args, card))][:3]


def offered(card: dict, as_of: date) -> list[str]:
    """The card's questions to press. 'last quarter' is dropped when the file holds no rows there: it could only fail."""
    qs, span = card.get("ready_questions") or card.get("candidate_questions") or ready_questions(card), parse_period("last quarter", as_of)
    col = next((c for c in card["columns"] if c["role"] == "timestamp"), None)
    held = col and col.get("max") and str(col["max"])[:10] >= span.start and str(col["min"])[:10] < span.end
    return qs if held else [q.removesuffix(" last quarter") for q in qs]


def asks_time_without_dates(question: str, card: dict) -> bool:
    """'Are we growing?' on a file with no date column. A column called 'month' or 'day' can still be split by."""
    if any(c["role"] == "timestamp" for c in card["columns"]):
        return False
    q, known = " ".join(re.findall(r"[a-z0-9]+", question.lower())), {t for c in card["columns"] for t in tokens(c["name"])}
    hits = [m for rx in (PERIOD, *(rx for rx, _ in GRAINS), re.compile(r"\b(?:19|20)\d\d\b")) if (m := rx.search(q))]
    return bool(hits) and not any(set(tokens(m.group())) & known for m in hits)


def versus(question: str, card: dict) -> tuple[str, dict] | None:
    """'average order value online vs store' -> ('average order value by channel', channel is Online or Store): two groups, not two periods."""
    q = " ".join(re.findall(r"[a-z0-9]+", question.lower()))
    if not re.search(r"\b(vs|versus|against|or)\b", q):
        return None
    for c in card["columns"]:
        hits = []
        for v in group_names(c) if groupable(c) else []:
            text = " ".join(re.findall(r"[a-z0-9]+", str(v["value"]).lower()))
            if len(text) > 3 and re.search(rf"\b{re.escape(text)}\b", q) or text and re.search(rf"\b{re.escape(text.upper())}\b", question):
                hits.append((text, str(v["value"])))
        if len(hits) > 1:
            for text, _ in hits:
                q = re.sub(rf"\b{re.escape(text)}\b", " ", q)
            q = re.sub(r"\b(vs|versus|against|or|compare|compared|between)\b", " ", q)
            return f"{' '.join(q.split())} by {label_of(c['name'])}".strip(), {"column": c["name"], "op": "is", "values": [v for _, v in hits]}
    return None


def time_filters(q: str, card: dict) -> tuple[str, list[dict], list[str]]:
    """A year ('only 2026') or a month ('in March') as a date range, with what was assumed. Returns the question without it."""
    m = re.search(r"\b(" + "|".join(MONTHS) + r")(?: (20\d\d|19\d\d))?\b", q)
    if m and not (m.group(2) or re.search(rf"\b(in|for|during|only|just|of) {m.group(1)}\b", q)):
        m = None  # 'may' is also a verb
    y = None if m else re.search(r"\b(20\d\d|19\d\d)\b", q)
    if not (m or y):
        return q, [], []
    col = time_column_of(CalculateArgs(how="count", grain="month"), card)
    if m:
        top = date.fromisoformat(str(next(c for c in card["columns"] if c["name"] == col)["max"])[:10])
        n = MONTHS[m.group(1)]
        year = int(m.group(2)) if m.group(2) else top.year - (n > top.month)
        start, end, note = date(year, n, 1), add_months(date(year, n, 1), 1), f"{month_name[n]} read as {month_name[n]} {year}."
    else:
        year = int(y.group(1))
        start, end, note = date(year, 1, 1), date(year + 1, 1, 1), f"{year} read as the calendar year, January to December."
    span = [{"column": col, "op": "ge", "values": [start.isoformat()]}, {"column": col, "op": "lt", "values": [end.isoformat()]}]
    hit = m or y
    return q[: hit.start()] + " " + q[hit.end():], span, [note]


def value_filters(q: str, original: str, card: dict) -> tuple[str, list[dict]]:
    """'in North', 'only SP': a group name of one column, after a word that picks rows."""
    found = {}
    for c in card["columns"]:
        for v in group_names(c):
            text = " ".join(re.findall(r"[a-z0-9]+", str(v["value"]).lower()))
            if len(text) >= 2:
                found.setdefault(text, {})[c["name"]] = str(v["value"])
    filters = []
    for text, where in sorted(found.items(), key=lambda kv: -len(kv[0])):
        m = re.search(rf"\b(?:in|for|from|only|just|at|of|about)(?: the)? {re.escape(text)}\b", q)
        if not m or len(where) != 1 or (len(text) <= 3 and not re.search(rf"\b{re.escape(text.upper())}\b", original)):
            continue  # 'to' and 'or' are also state codes: short names count only in capitals
        (col, value), = where.items()
        if any(f["column"] == col for f in filters):
            continue
        filters.append({"column": col, "op": "is", "values": [value]})
        q = q[: m.start()] + " " + q[m.end():]
    return q, filters


def take_column(q: str, lead: str, cols: list[dict], use: str) -> tuple[str, dict | None, str]:
    """The column named by the 1 to 4 words after `lead`, longest first. Returns (question without it, column, the words)."""
    for m in re.finditer(rf"\b(?:{lead})\s+(?=((?:[a-z0-9]+\s*){{1,4}}))", q):
        ws = m.group(1).split()
        while ws and ws[0] in ("the", "a", "our", "my", "of"):
            ws = ws[1:]
        for n in range(len(ws), 0, -1):
            phrase = " ".join(ws[:n])
            if c := find_column(phrase, cols, use):
                at = q.index(phrase, m.start(1))
                return q[: m.start()] + " " + q[at + len(phrase):], c, phrase
    return q, None, ""


def read_question(question: str, card: dict, as_of: date, last: CalculateArgs | None = None, filename: str = "") -> dict:
    """{'args': CalculateArgs | None, 'notes': what was assumed, 'unread': words with no meaning here, 'follow': used `last`}.
    `card` may hold a related file's columns too. args is None when the question is not fully read."""
    cols = card["columns"]
    q = " ".join(re.findall(r"[a-z0-9]+", question.lower()))
    q, notes = fix_spelling(q, card)
    follow_word = bool(last and FOLLOW.match(q))
    chart = bool(CHART.search(q))
    out: dict = {"chart": "pie" if PIE.search(q) else None} if chart else {}  # 'make it bars' undoes 'as a pie'
    q = CHART.sub(" ", q)
    has_time = any(c["role"] == "timestamp" for c in cols)

    if has_time:
        if m := PERIOD.search(q):
            try:
                if parse_period(m.group(), as_of) not in (None, "unsupported"):
                    out["period"], q = m.group(), q[: m.start()] + " " + q[m.end():]
            except PeriodError as e:
                raise AnalysisError(e.code, e.message)
    busy = re.search(r"\b(busiest|quietest)\b", q)
    down, up = DOWN.search(q), UP.search(q)
    if has_time:
        for rx, grain in GRAINS:
            if m := rx.search(q):
                out["grain"] = grain or ADVERB.get(m.group(1), m.group(1))
                q = q[: m.start()] + " " + q[m.end():]
                break
        q, filters, said = time_filters(q, card)
        notes += said
    else:
        filters = []
    q, picked = value_filters(q, question, card)
    filters += picked

    group = None
    if not out.get("grain"):
        if m := re.search(r"\b(top|bottom|best|worst|which|what)\s+(\d{1,3})\b", q):
            out.update(top=min(max(int(m.group(2)), 1), 100), rest="drop")
            q = q[: m.start(2)] + q[m.end(2) + 1:]
        for m in re.finditer(r"\b(?:which|what|by|per|each) ((product|item|sales|business|store|shop) )(\w+)", q):  # 'which product category': the category
            if not find_column(m[2], cols, "group") and not find_column(f"{m[2]} {m[3]}", cols, "group") and find_column(m[3], cols, "group"):
                q = q[: m.start(1)] + q[m.end(1):]
                break
        q, group, said = take_column(q, "by|per|for each|in each|from each|of each|each|every|across|among|which|what", cols, "group")
        if not group:
            q2, group, said = take_column(q, "top|bottom|best|worst|biggest|largest|smallest|popular|common", cols, "group")
            if not group and (hit := take_column(q, "top|bottom|best|worst", cols, "any")) and hit[1] and is_id(hit[1]):
                q2, group, said = hit  # 'top customers' ranks the ids
            q = q2
        if group:
            out["group_by"] = group["name"]
            if tokens(said) != tokens(group["name"]):
                notes.append(f"'{said}' read as the column {group['name']}.")
    if down or up:
        out["sort"] = "asc" if down else "desc"

    measure, q = read_measure(q, card, notes, bool(group or out.get("grain")), filename)
    share = re.search(r"\b(share|percent|percentage|proportion)\b", q)
    if share:
        q = q.replace(share.group(), " ")
    unread = [w for w in q.split() if w not in PLAIN]
    said_any = bool(measure or out or filters or chart or share)
    if unread or not said_any:
        return {"args": None, "notes": notes, "unread": unread, "follow": False}

    if last and (follow_word or not measure) and not (out.get("top") and not measure and group):
        base = last.model_dump(exclude_none=True)
        if measure:
            base = {k: v for k, v in base.items() if k not in ("metric", "how", "column")} | measure
        if "group_by" in out or "grain" in out:
            base = {k: v for k, v in base.items() if k not in ("group_by", "grain")}
        if out.get("period") or any(f["op"] == "ge" for f in filters):  # a new time replaces the old one
            times = {c["name"] for c in cols if c["role"] == "timestamp"}
            base["filters"] = [f for f in base["filters"] if f["column"] not in times]
            base.pop("period", None)
        base["filters"] = [f for f in base["filters"] if f["column"] not in {x["column"] for x in filters}] + filters
        return {"args": CalculateArgs.model_validate({**base, **out}), "notes": notes, "unread": [], "follow": True}

    one = measure and not group and not out.get("grain") and (ONE.search(question.lower()) or not (chart or share or down or up))
    if not group and not out.get("grain") and not one:
        out.update(default_split(card))
        if what := out.get("group_by") or out.get("grain"):
            notes.append(f"You did not say how to split it, so this is by {label_of(what)}.")
    if not measure:
        measure = default_measure(card, count=bool(busy), group=out.get("group_by"))
        if share and measure_of(CalculateArgs(**measure), card)["kind"] not in ("sum", "count"):
            measure = {"how": "count"}  # only what adds up has shares
        notes.append(f"You did not say what to measure, so this is {measure_of(CalculateArgs(**measure), card)['name'].lower()}.")
    return {"args": CalculateArgs.model_validate({**measure, **out, "filters": filters}), "notes": notes, "unread": [], "follow": False}


def read_measure(q: str, card: dict, notes: list[str], split: bool, filename: str = "") -> tuple[dict, str]:
    """({metric} or {how, column}, the question without its words). Empty when the question names no measure."""
    cols, counted = card["columns"], COUNTS.search(q)
    flat = " ".join(singular(w) for w in q.split())
    metrics = {m["id"]: m for m in card.get("candidate_metrics", [])}
    agg = re.search(r"\b(" + "|".join(AGG) + r")\b", flat)
    if agg and not (split and agg.group() in ("highest", "lowest", "max", "min", "maximum", "minimum")):
        for phrase, mid in metric_phrases(card):  # 'average order value' is a metric of its own
            if phrase.startswith(agg.group()) and re.search(rf"\b{re.escape(phrase)}\b", flat):
                return {"metric": mid}, re.sub(rf"\b{re.escape(phrase)}\b", " ", flat)
        rest, c, said = take_column(flat, agg.group(), cols, "number")
        if c:
            if tokens(said) != tokens(c["name"]):
                notes.append(f"'{said}' read as the column {c['name']}.")
            return {"how": AGG[agg.group()], "column": c["name"]}, rest
        if agg.group() not in ("total", "sum"):
            return {}, flat.replace(agg.group(), f"{agg.group()}?")  # 'median sales': not a plain total, so left unread
    for phrase, mid in metric_phrases(card):
        if re.search(rf"\b{re.escape(phrase)}\b", flat):
            rest = re.sub(rf"\b{re.escape(phrase)}\b", " ", flat)
            if counted and metrics[mid].get("kind") != "count_distinct":
                return {}, "count?"  # 'how many sales' is not the money total
            return {"metric": mid}, rest.replace("how many", " ")
    sold = next((m["id"] for m in metrics.values() if metric_type(m) == "money"), None)
    if sold and not counted and (m := SOLD.search(flat)):
        notes.append(f"'{m.group()}' read as {metrics[sold]['name'].lower()}.")
        return {"metric": sold}, flat.replace(m.group(), " ")
    if not counted and (hit := bare_number(flat, cols, notes, (3, 2))):  # 'trip distance' before 'trip'
        return hit
    if not ROWS.search(q):  # in Recipe Reviews.csv every row is a review
        files = tokens(filename.rsplit(".", 1)[0])
        for w in flat.split():
            if len(w) >= 4 and w not in PLAIN and any(f.startswith(w) for f in files) and not re.search(rf"\b(for|about|of|in|during) {w}\b", flat):
                notes.append(f"Each row of this file is read as one {w}.")
                return {"how": "count"}, re.sub(rf"\b{w}\b", " ", flat)
    if counted:
        if m := ROWS.search(q):
            return {"how": "count"}, q[: m.start()] + q[m.end():]
        rest, c, said = take_column(flat, "how many|number of|count of|count|different|distinct|unique", cols, "any")
        if c:
            notes.append(f"'{said}' counted as different values of {c['name']}.")
            return {"how": "count_distinct", "column": c["name"]}, rest
        return {}, q
    if m := ROWS.search(q):
        return {"how": "count"}, q[: m.start()] + q[m.end():]
    return bare_number(flat, cols, notes, (1,)) or ({}, q)


def bare_number(flat: str, cols: list[dict], notes: list[str], sizes: tuple[int, ...]) -> tuple[dict, str] | None:
    """A number column named on its own: added up when it is money or a count, averaged otherwise, and said so."""
    words = flat.split()
    for n in sizes:
        for i in range(len(words) - n + 1):
            phrase = " ".join(words[i: i + n])
            if all(w in PLAIN for w in words[i: i + n]):
                continue
            if c := find_column(phrase, cols, "number"):
                how = "sum" if c.get("additive") == "additive" and (c["semantic_type"] in ("currency", "count") or name_has(c["name"], "count")) else "avg"
                notes.append(f"'{phrase}' read as the {'total' if how == 'sum' else 'average'} of {c['name']}.")
                return {"how": how, "column": c["name"]}, " ".join(words[:i] + words[i + n:])
    return None


def in_words(args: CalculateArgs, card: dict, columns: set[str], as_of: date) -> str:
    """The calculation as a plan step, and every check that can be made before the run."""
    m = measure_of(args, card)
    if args.grain or args.period:
        time_column_of(args, card)
    split = args.group_by or args.grain
    if args.group_by and args.group_by not in columns:
        raise AnalysisError("COLUMN_NOT_FOUND", f"There is no column called '{args.group_by}' in this file.")
    where = [filter_sql(f, card, columns)[2] for f in args.filters]
    if args.period:
        try:
            p = parse_period(args.period.lower(), as_of)
        except PeriodError as e:
            raise AnalysisError(e.code, e.message)
        if p in (None, "unsupported"):
            raise AnalysisError("NEEDS_CLARIFICATION", f"'{args.period}' is not a period Ciara can read yet")
        where.insert(0, p.label)
    text = f"{m['name']} ({m['definition']})" + (f" by {label_of(split)}" if split else "") + (f", where {' and '.join(where)}" if where else " over the whole file")
    if args.group_by:
        order = "lowest" if args.sort == "asc" else "highest"
        text += f"; the {args.top} {order} groups" + (", the rest together as one" if args.rest == "other" else " only")
    return text
