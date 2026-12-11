"""Chart specs from result tables and the chart = table checks. Reports render in export.py."""

import json

import plotly.graph_objects as go

from .evidence import fmt


def chart_spec(result: dict) -> dict:
    group, metric_id = result["columns"][0], result["metadata"]["metric_id"]
    meta = result["metadata"]
    period = meta["period"]["label"] if meta["period"] else "all rows"
    return {
        "data_artifact_id": "s1",
        "mark": "bar",
        "title": f"{meta['metric']} by {group}, {period}",
        "alt_text": "",  # filled by build_figure from the same values
        "encoding": {
            "x": {"column": group, "type": "nominal", "label": group.replace("_", " ").title()},
            "y": {"column": metric_id, "type": "quantitative", "agg": "none", "label": meta["metric"] + (" (₹)" if meta.get("unit") == "INR" else ""),
                  "unit": meta.get("unit"), "style": meta.get("format", "inr")},
        },
        "sort": "value_desc",
        "y_zero": True,
        "format": {"locale": "en-IN", "number_style": "indian", "currency": "INR"},
    }


def build_figure(spec: dict, result: dict) -> tuple[dict, dict]:
    x_col, y_col = spec["encoding"]["x"]["column"], spec["encoding"]["y"]["column"]
    rows = result["rows"] if spec["sort"] == "natural" else sorted(result["rows"], key=lambda r: r[y_col] or 0, reverse=spec["sort"] == "value_desc")
    rows = [r for r in rows if r[y_col] is not None]
    xs, ys = [r[x_col] for r in rows], [r[y_col] for r in rows]
    style = spec["encoding"]["y"].get("style", "inr")
    spec["alt_text"] = f"Bar chart of {spec['title']}. " + "; ".join(f"{x}: {fmt(y, style)}" for x, y in zip(xs, ys)) + "."
    fig = go.Figure(go.Bar(x=xs, y=ys, text=[fmt(y, style) for y in ys], textposition="outside", marker_color="#d4a24c",
                           hovertemplate="%{x}: %{text}<extra></extra>"))
    fig.update_layout(title=spec["title"], yaxis=dict(title=spec["encoding"]["y"]["label"], rangemode="tozero"),
                      xaxis=dict(title=spec["encoding"]["x"]["label"]), margin=dict(t=60, r=20, b=50, l=70),
                      plot_bgcolor="white", template="plotly_white")
    return spec, json.loads(fig.to_json())


def check_chart_matches_table(figure: dict, result: dict) -> list[dict]:
    group, metric_id = result["columns"][0], result["metadata"]["metric_id"]
    trace = figure["data"][0]
    table = {r[group]: r[metric_id] for r in result["rows"] if r[metric_id] is not None}
    chart = dict(zip(trace["x"], trace["y"]))
    if chart != table:
        return [{"code": "CHART_TABLE_MISMATCH", "message": "Chart values differ from the result table"}]
    return []


def box_figure(res: dict, group: str, outcome: str, unit: str | None) -> tuple[dict, dict]:
    """Box plot drawn from the engine's group summary (quartiles), so the chart can be checked against that table."""
    rows = sorted(res["describe"], key=lambda r: -r["median"])
    label = outcome.replace("_", " ") + (" (₹)" if unit == "INR" else "")
    spec = {"mark": "boxplot", "title": f"{label} by {group.replace('_', ' ')}", "y_zero": False,
            "encoding": {"x": {"column": group, "type": "nominal"}, "y": {"column": outcome, "type": "quantitative", "unit": unit}},
            "alt_text": "Box plot of " + label + " by " + group + ". " + "; ".join(
                f"{r[group]}: median {fmt(r['median'], 'inr' if unit == 'INR' else 'num')}, n {r['n']}" for r in rows) + "."}
    fig = go.Figure(go.Box(x=[str(r[group]) for r in rows], q1=[r["q1"] for r in rows], median=[r["median"] for r in rows],
                           q3=[r["q3"] for r in rows], lowerfence=[r["q1"] for r in rows], upperfence=[r["q3"] for r in rows],
                           mean=[r["mean"] for r in rows], marker_color="#d4a24c", boxmean=True))
    fig.update_layout(title=spec["title"], yaxis_title=label, template="plotly_white", margin=dict(t=60, r=20, b=50, l=70))
    return spec, json.loads(fig.to_json())


def check_box_matches_table(figure: dict, res: dict, group: str) -> list[dict]:
    t = figure["data"][0]
    table = {str(r[group]): (r["q1"], r["median"], r["q3"]) for r in res["describe"]}
    chart = {x: (a, b, c) for x, a, b, c in zip(t["x"], t["q1"], t["median"], t["q3"])}
    return [] if chart == table else [{"code": "CHART_TABLE_MISMATCH", "message": "Box plot values differ from the group summary"}]
