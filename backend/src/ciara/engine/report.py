"""Chart spec from a result table, chart = table check, and the HTML report."""

import html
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
            "y": {"column": metric_id, "type": "quantitative", "agg": "none", "label": f"{meta['metric']} (₹)", "unit": "INR"},
        },
        "sort": "value_desc",
        "y_zero": True,
        "format": {"locale": "en-IN", "number_style": "indian", "currency": "INR"},
    }


def build_figure(spec: dict, result: dict) -> tuple[dict, dict]:
    x_col, y_col = spec["encoding"]["x"]["column"], spec["encoding"]["y"]["column"]
    rows = sorted(result["rows"], key=lambda r: r[y_col], reverse=spec["sort"] == "value_desc")
    xs, ys = [r[x_col] for r in rows], [r[y_col] for r in rows]
    spec["alt_text"] = f"Bar chart of {spec['title']}. " + "; ".join(f"{x}: {fmt(y, 'inr')}" for x, y in zip(xs, ys)) + "."
    fig = go.Figure(go.Bar(x=xs, y=ys, text=[fmt(y, "inr") for y in ys], textposition="outside", marker_color="#d4a24c",
                           hovertemplate="%{x}: %{text}<extra></extra>"))
    fig.update_layout(title=spec["title"], yaxis=dict(title=spec["encoding"]["y"]["label"], rangemode="tozero"),
                      xaxis=dict(title=spec["encoding"]["x"]["label"]), margin=dict(t=60, r=20, b=50, l=70),
                      plot_bgcolor="white", template="plotly_white")
    return spec, json.loads(fig.to_json())


def check_chart_matches_table(figure: dict, result: dict) -> list[dict]:
    group, metric_id = result["columns"][0], result["metadata"]["metric_id"]
    trace = figure["data"][0]
    table = {r[group]: r[metric_id] for r in result["rows"]}
    chart = dict(zip(trace["x"], trace["y"]))
    if chart != table:
        return [{"code": "CHART_TABLE_MISMATCH", "message": "Chart values differ from the result table"}]
    return []


def render_html(*, title: str, question: str, sentence: str, result: dict, spec: dict, figure: dict,
                assumptions: list[str], dataset: dict, checks: dict, run_id: str) -> str:
    e = html.escape
    meta = result["metadata"]
    group, metric_id = result["columns"][0], meta["metric_id"]
    fig_html = go.Figure(figure).to_html(full_html=False, include_plotlyjs=True, config={"displaylogo": False})
    rows_html = "".join(
        f"<tr><td>{e(str(r[group]))}</td><td class=n>{e(fmt(r[metric_id], 'inr'))}</td><td class=n>{r['row_count']:,}</td></tr>"
        for r in result["rows"]
    )
    period = meta["period"]["label"] if meta["period"] else "whole file"
    lis = "".join(f"<li>{e(a)}</li>" for a in assumptions)
    check_lis = "".join(f"<li>{e(k)}: {'pass' if v else 'FAIL'}</li>" for k, v in checks.items())
    return f"""<!DOCTYPE html>
<html lang="en-IN"><head><meta charset="utf-8"><title>{e(title)}</title>
<style>
body{{font-family:Inter,system-ui,sans-serif;color:#2b2620;max-width:880px;margin:40px auto;padding:0 20px;line-height:1.5}}
h1{{font-size:24px}} h2{{font-size:17px;margin-top:32px;border-bottom:1px solid #ece4d8;padding-bottom:4px}}
.answer{{font-size:18px;background:#fbf3e4;padding:14px 18px;border-radius:8px}}
table{{border-collapse:collapse;width:100%}} th,td{{text-align:left;padding:6px 10px;border-bottom:1px solid #ece4d8}}
.n{{text-align:right;font-variant-numeric:tabular-nums}} code,pre{{font-size:12px;background:#f6f2ea;padding:2px 4px}}
pre{{padding:10px;overflow:auto}} .muted{{color:#7a7064;font-size:13px}}
</style></head><body>
<h1>{e(title)}</h1>
<p class="muted">Question: “{e(question)}” · Run {e(run_id)}</p>
<h2>Answer</h2><p class="answer">{e(sentence)}</p>
<h2>Scope and data</h2>
<p>File <b>{e(dataset['filename'])}</b> (SHA-256 <code>{e(dataset['sha256'][:16])}…</code>) · period: {e(period)} ·
rows in scope: {meta['rows_in_scope']:,} of {dataset['row_count']:,}.</p>
<h2>Findings</h2>
<table><caption class="muted">{e(spec['title'])}</caption>
<thead><tr><th>{e(group.title())}</th><th class=n>{e(meta['metric'])} (₹)</th><th class=n>Rows</th></tr></thead>
<tbody>{rows_html}</tbody></table>
<figure role="img" aria-label="{e(spec['alt_text'])}">{fig_html}</figure>
<h2>Method and validation</h2>
<p>Definition: <code>{e(meta['definition'])}</code>. Computed by DuckDB from the raw file:</p>
<pre>{e(meta['sql'])}
params: {e(json.dumps(meta['params']))}</pre>
<ul>{check_lis}</ul>
<h2>Limitations and assumptions</h2><ul>{lis}<li>Descriptive only: no cause is implied.</li></ul>
</body></html>"""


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
