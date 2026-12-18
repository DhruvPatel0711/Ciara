"""Use approved relationships in questions (research 15-Phase/07). Only links that cannot multiply the fact
table's rows (many-to-one, one-to-one) are joined; the row count is re-checked every time the join runs."""

from pathlib import Path

from .analysis import AnalysisError
from .profile import open_table, qi
from .relationships import norm

SAFE = ("many_to_one", "one_to_one")


def related_columns(fact_id: str, fact_card: dict, rels: list[dict], cards: dict[str, dict]) -> dict[str, dict]:
    """Columns other files add to fact_id through approved links: {column: {"rel": rel, "safe": bool}}."""
    own = {c["name"] for c in fact_card["columns"]}
    out: dict[str, dict] = {}
    for r in rels:
        if r["left_dataset_id"] != fact_id or not r["approved"] or r["right_dataset_id"] not in cards:
            continue
        for c in cards[r["right_dataset_id"]]["columns"]:
            name = c["name"]
            if name == r["right_column"] or name in own or name in out:
                continue  # the key itself, or a name the fact table already has
            out[name] = {"rel": r, "safe": r["cardinality"] in SAFE}
    return out


def open_joined(con, fact_card: dict, dim_card: dict, rel: dict, column: str, derived: Path) -> dict:
    """View t = fact rows plus one column from the related file; unmatched keys get '(not matched)'."""
    for name, card in (("f", fact_card), ("d", dim_card)):
        r = card["reader"]
        open_table(con, Path(r["read_path"]), r["kind"], derived, check_rows=False, name=name, whole_rows=bool(r.get("rejected_rows")))
    on = f"{norm('f', rel['left_column'])} = {norm('d', rel['right_column'])}"
    con.execute(f"CREATE VIEW t AS SELECT f.*, coalesce(d.{qi(column)}::VARCHAR, '(not matched)') AS {qi(column)} "
                f"FROM f LEFT JOIN d ON {on}")
    before, after = con.execute("SELECT (SELECT count(*) FROM f), (SELECT count(*) FROM t)").fetchone()
    if after != before:  # the related file changed since approval: its key repeats now
        raise AnalysisError("JOIN_MULTIPLIES_MEASURE", f"Joining {rel['right_filename']} now turns {before:,} rows into {after:,}; re-check the relationship.")
    unmatched = con.execute(f"SELECT count(*) FROM t WHERE {qi(column)} = '(not matched)'").fetchone()[0]
    return {"rows": before, "unmatched": unmatched}


def blocked_message(column: str, rel: dict) -> str:
    return (f"'{column}' comes from {rel['right_filename']}, where {rel['left_column']} repeats ({rel['cardinality'].replace('_', '-')}). "
            "Grouping by it would count the same sales more than once. Aggregate that file to one row per key first.")
