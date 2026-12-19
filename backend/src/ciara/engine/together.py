"""X6b: the one statistical finding of a full analysis. Two numbers that move together, or else a number that really differs
between groups. When the data supports neither, nothing is offered."""

import re
from itertools import combinations

import duckdb
from scipy import stats as sp
from statsmodels.stats.multitest import multipletests

from .analysis import numeric_col
from .calculate import label_of
from .pii import is_personal
from .profile import qi
from .semantics import is_code, words_of
from .stats import StatsError, run
from .understand import PLACE, is_id

SAMPLE = 50_000  # rows looked at to choose; the finding itself is then worked out by the usual comparison
MOST = 6  # numbers compared with each other: 15 pairs
WEAK, SAME = 0.3, 0.95  # below: too weak to mention. Above: one column is worked out from the other
BILL = re.compile(r"\b(gross|net|discount|returns?|refund|price|mrp|tax|gst|total|subtotal|amount|amt|value|qty|quantity|units|pcs|pieces|items)\b")  # lines of one bill
GROUP_ROWS = 200_000  # shortcut: no group test above this size, its resampling takes too long; sample the test itself if that is missed


def numbers(card: dict) -> list[dict]:
    """Columns that measure something, money first: no ids, codes, places, switches or personal values."""
    cols = [c for c in card["columns"] if c["role"] == "measure" and numeric_col(c) and not is_personal(c) and not is_id(c) and not is_code(c["name"])
            and not PLACE.search(words_of(c["name"])) and (c.get("distinct") or 0) > 4 and c.get("null_pct", 0) < 50]
    return sorted(cols, key=lambda c: c["semantic_type"] != "currency")[:MOST]


def finding(con: duckdb.DuckDBPyConnection, card: dict, group: str | None) -> tuple[str, str] | None:
    """(outcome, the column it goes with). `con` holds the file as view t."""
    cols = [c["name"] for c in numbers(card)]
    if not cols:
        return None
    by = [qi(group) + "::VARCHAR AS g"] if group else []
    df = con.execute(f"SELECT {', '.join([f'{qi(c)} AS c{i}' for i, c in enumerate(cols)] + by)} FROM t USING SAMPLE reservoir({SAMPLE} ROWS) REPEATABLE (42)").df()
    tried = []
    for a, b in combinations(range(len(cols)), 2):
        if BILL.search(words_of(cols[a])) and BILL.search(words_of(cols[b])):  # an amount always goes with its own price and quantity: that is arithmetic, not a finding
            continue
        pair = df[[f"c{a}", f"c{b}"]].dropna().astype(float)
        if len(pair) >= 30 and pair[f"c{a}"].nunique() > 1 and pair[f"c{b}"].nunique() > 1:
            r = sp.spearmanr(pair[f"c{a}"], pair[f"c{b}"])
            tried.append((abs(float(r.statistic)), float(r.pvalue), cols[a], cols[b]))
    if tried:
        sure = multipletests([p for _, p, _, _ in tried], alpha=0.01, method="holm")[0]
        good = [t for t, ok in zip(tried, sure) if ok and WEAK <= t[0] < SAME]
        if good:
            _, _, outcome, other = max(good)
            return outcome, other
    if not group or (card.get("row_count") or 0) > GROUP_ROWS:
        return None
    try:
        res = run(df[["c0", "g"]].rename(columns={"c0": "y"}), "y", "g", {"y": "numeric", "g": "category"})
    except StatsError:
        return None
    e = res["effect"]
    size = abs((e.get("standardized") or {}).get("value") or 0) >= 0.3 if "standardized" in e else (e.get("value") or 0) >= 0.06  # medium or larger
    return (cols[0], group) if size and res["test"]["p"] < 0.01 else None


def plain_words(res: dict, outcome: str, group: str) -> str:
    """The result without a single number, for someone who does not read statistics."""
    y, x = label_of(outcome).lower(), label_of(group).lower()
    if res["method"] == "correlation":
        sp_ = res["effect"]["spearman"]
        said = (f"when {x} is higher, {y} is usually higher too" if sp_["ci_low"] > 0 else f"when {x} is higher, {y} is usually lower" if sp_["ci_high"] < 0
                else f"knowing {x} tells you little about {y}")
    elif res["test"]["p"] < 0.05:
        said = f"{y} really differs by {x}; chance alone would rarely give a gap like this"
    else:
        said = f"the differences in {y} by {x} could be chance"
    return f"In plain words: {said}. It does not show why."
