"""Relationship discovery across uploaded files and the safe-join check (research 15-Phase/07).
Evidence comes from the data (value overlap, uniqueness); names only add weight. Nothing is joined automatically."""

import re
from itertools import combinations
from pathlib import Path

import duckdb

from .profile import open_table, qi

KEY_TYPES = ("identifier", "category")
MAX_UNMATCHED = 5


def tokens(name: str) -> set[str]:
    return set(re.sub(r"[^a-z0-9]+", " ", name.lower()).split()) - {"id", "no", "code", "the"}


def name_score(a: str, b: str) -> float:
    na, nb = re.sub(r"[^a-z0-9]", "", a.lower()), re.sub(r"[^a-z0-9]", "", b.lower())
    if na == nb:
        return 1.0
    return 0.6 if tokens(a) & tokens(b) else 0.0


def key_columns(card: dict) -> list[dict]:
    return [c for c in card["columns"] if c["semantic_type"] in KEY_TYPES and c["distinct"] >= 2]


def compatible(a: dict, b: dict) -> bool:
    text = lambda c: "VARCHAR" in c["physical_type"].upper()  # noqa: E731
    return text(a) == text(b)


def norm(view: str, col: str) -> str:
    return f"upper(trim({view}.{qi(col)}::VARCHAR))"


def has_measures(card: dict) -> bool:
    return any(c["role"] == "measure" and c["additive"] == "additive" for c in card["columns"])


def wants_flip(left: dict, right: dict, cardinality: str) -> bool:
    """Left = the table whose measures would be summed (the fact); otherwise the many side."""
    lm, rm = has_measures(left), has_measures(right)
    if lm != rm:
        return rm
    return cardinality == "one_to_many"


class KeyCache:
    """Each candidate key column is reduced once to its distinct normalised values (a small table) plus uniqueness."""

    def __init__(self, con):
        self.con, self.meta = con, {}

    def get(self, view: str, col: str) -> tuple[str, int, bool]:
        k = (view, col)
        if k not in self.meta:
            name = f"k{len(self.meta)}"
            key = norm(view, col)
            self.con.execute(f"CREATE TEMP TABLE {name} AS SELECT DISTINCT {key} AS k FROM {view} WHERE {key} IS NOT NULL")
            distinct, non_null = self.con.execute(f"SELECT (SELECT count(*) FROM {name}), count({key}) FROM {view}").fetchone()
            self.meta[k] = (name, distinct, distinct == non_null)
        return self.meta[k]


def pair_stats(keys: KeyCache, av: str, a_col: str, bv: str, b_col: str) -> dict:
    """Stats for joining view av.a_col (left) to view bv.b_col (right)."""
    ta, da, ua = keys.get(av, a_col)
    tb, db_, ub = keys.get(bv, b_col)
    overlap = keys.con.execute(f"SELECT count(*) FROM {ta} JOIN {tb} USING (k)").fetchone()[0]
    unmatched = [r[0] for r in keys.con.execute(f"SELECT k FROM {ta} ANTI JOIN {tb} USING (k) ORDER BY k LIMIT {MAX_UNMATCHED}").fetchall()]
    card = {(True, True): "one_to_one", (False, True): "many_to_one", (True, False): "one_to_many", (False, False): "many_to_many"}[(ua, ub)]
    return {"distinct_left": da, "distinct_right": db_, "overlap": overlap,
            "left_in_right": overlap / da if da else 0.0, "right_in_left": overlap / db_ if db_ else 0.0,
            "cardinality": card, "unmatched_left_examples": unmatched}


def score(stats: dict, ns: float) -> float:
    inclusion = max(stats["left_in_right"], stats["right_in_left"])
    return round(0.55 * inclusion + 0.3 * ns + 0.15 * (stats["cardinality"] != "many_to_many"), 3)


def infer(datasets: list[dict], derived: Path) -> list[dict]:
    """datasets: [{id, filename, card}]. Returns candidate relationships, best first, fact table on the left."""
    found = []
    con = duckdb.connect()
    try:
        views = {}
        for i, d in enumerate(datasets):  # every file opened once
            r = d["card"]["reader"]
            open_table(con, Path(r["read_path"]), r["kind"], derived, check_rows=False, name=f"d{i}")
            if {c["name"] for c in key_columns(d["card"])} <= {x[0] for x in con.execute(f"DESCRIBE d{i}").fetchall()}:
                views[d["id"]] = f"d{i}"
        datasets = [d for d in datasets if d["id"] in views]  # a card that no longer matches its file says so when opened; it must not stop the others
        keys = KeyCache(con)
        for left, right in combinations(datasets, 2):
            av, bv = views[left["id"]], views[right["id"]]
            for ca in key_columns(left["card"]):
                for cb in key_columns(right["card"]):
                    if not compatible(ca, cb):
                        continue
                    ns = name_score(ca["name"], cb["name"])
                    if ns == 0 and (ca["semantic_type"] == "category" or cb["semantic_type"] == "category"):
                        continue  # two unrelated category columns overlapping by chance (e.g. 'North') is noise
                    st = pair_stats(keys, av, ca["name"], bv, cb["name"])
                    if max(st["left_in_right"], st["right_in_left"]) < (0.2 if ns else 0.5):
                        continue
                    if st["cardinality"] == "many_to_many" and "identifier" not in (ca["semantic_type"], cb["semantic_type"]):
                        continue  # two fact tables sharing a dimension (e.g. region) is not a join key
                    rel = {"left": left, "right": right, "left_col": ca["name"], "right_col": cb["name"], **st}
                    if wants_flip(left["card"], right["card"], st["cardinality"]):
                        rel = {"left": right, "right": left, "left_col": cb["name"], "right_col": ca["name"],
                               **pair_stats(keys, bv, cb["name"], av, ca["name"])}
                    rel["name_score"] = ns
                    rel["confidence"] = score(rel, ns)
                    found.append(rel)
    finally:
        con.close()
    out = []
    for r in sorted(found, key=lambda r: -r["confidence"]):
        out.append({
            "left_dataset_id": r["left"]["id"], "left_filename": r["left"]["filename"], "left_column": r["left_col"],
            "right_dataset_id": r["right"]["id"], "right_filename": r["right"]["filename"], "right_column": r["right_col"],
            "cardinality": r["cardinality"], "confidence": r["confidence"], "normalization": "trim_upper",
            "evidence": {k: r[k] for k in ("distinct_left", "distinct_right", "overlap", "left_in_right", "right_in_left", "name_score", "unmatched_left_examples")},
        })
    return out


def join_preview(rel: dict, left_card: dict, right_card: dict, derived: Path) -> dict:
    """Safe-join gate: compare rows and every additive measure before and after a LEFT JOIN."""
    con = duckdb.connect()
    try:
        for name, card in (("a", left_card), ("b", right_card)):
            r = card["reader"]
            open_table(con, Path(r["read_path"]), r["kind"], derived, check_rows=False, name=name)
        measures = [c["name"] for c in left_card["columns"] if c["role"] == "measure" and c["additive"] == "additive"
                    and not any(t in c["physical_type"].upper() for t in ("VARCHAR",))]
        on = f"{norm('a', rel['left_column'])} = {norm('b', rel['right_column'])}"
        sums = ", ".join(f"sum(a.{qi(m)})::DOUBLE" for m in measures)
        pre = con.execute(f"SELECT count(*){', ' + sums if sums else ''} FROM a").fetchone()
        post = con.execute(f"SELECT count(*){', ' + sums if sums else ''} FROM a LEFT JOIN b ON {on}").fetchone()
        unmatched = con.execute(f"SELECT count(*) FROM a WHERE NOT EXISTS (SELECT 1 FROM b WHERE {on})").fetchone()[0]
    finally:
        con.close()
    totals = [{"measure": m, "before": pre[i + 1], "after": post[i + 1]} for i, m in enumerate(measures)]
    guards = []
    if post[0] > pre[0]:
        worst = max(totals, key=lambda t: (t["after"] or 0) - (t["before"] or 0), default=None)
        guards.append({"code": "JOIN_MULTIPLIES_MEASURE",
                       "message": f"Rows grow from {pre[0]:,} to {post[0]:,}" + (f"; {worst['measure']} would be counted more than once." if worst else "."),
                       "options": ["aggregate the right table to one row per key first", "use it only to filter (semi-join)",
                                   "calculate metrics before joining"]})
    if rel["cardinality"] == "many_to_many":
        guards.append({"code": "JOIN_MANY_TO_MANY", "message": "Both sides repeat the key; this needs a bridge or allocation rule."})
    if rel["confidence"] < 0.85:
        guards.append({"code": "JOIN_LOW_CONFIDENCE", "message": f"Confidence {rel['confidence']:.2f}; check the matched and unmatched values."})
    return {"rows_before": pre[0], "rows_after": post[0], "unmatched_left_rows": unmatched, "totals": totals, "guards": guards}
