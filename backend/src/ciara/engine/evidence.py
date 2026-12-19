"""Derived values, number formatting and claim binding (gap_research.md §7).
Every number shown in a sentence must come from a bound token; anything else is CLAIM_EVIDENCE_MISMATCH."""

import re

NUMBER_WORDS = (
    "zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
    "seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|hundred|thousand|lakh|lakhs|crore|crores|million|"
    "billion|half|third|quarter|double|twice|triple|dozen|majority"
)
NUMBER_RE = re.compile(rf"\d+(?:,\d+)*(?:\.\d+)?|\b(?:{NUMBER_WORDS})\b", re.IGNORECASE)


def indian_group(n: int) -> str:
    s = str(abs(n))
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        tail = head[-2:] + "," + tail
        head = head[:-2]
    return ("-" if n < 0 else "") + (head + "," + tail if head else tail)


def fmt(value, style: str) -> str:
    if style == "inr":
        return ("-₹" if value < 0 else "₹") + indian_group(abs(round(value)))
    if style == "pct":
        return f"{value * 100:.1f}%"
    if style == "pct100":  # a rate already in 0–100 units
        return f"{value:.1f}%"
    if style == "pct0":
        return f"{value * 100:.0f}%"
    if style == "num":
        value = round(value, 2)  # before it is split: 1.999 was shown as 1.00
        whole = indian_group(int(abs(value)))
        frac = f"{abs(value):.2f}".split(".")[1]
        return ("-" if value < 0 else "") + (whole if float(value).is_integer() else f"{whole}.{frac}")
    if style == "r":
        return f"{value:.2f}"
    if style == "p":
        return "< 0.001" if value < 0.001 else f"= {value:.3f}"
    return str(value)


def derive(result: dict) -> dict:
    """Engine-computed values that the sentence may cite (never computed by a model)."""
    metric_id = result["metadata"]["metric_id"]
    group = result["columns"][0]
    rows = result["rows"]
    top = max((r for r in rows if r[metric_id] is not None), key=lambda r: r[metric_id])
    total = result["metadata"]["total"]
    additive = result["metadata"].get("additive", True)
    return {
        "total": total,
        "top_group": top[group],
        "top_value": top[metric_id],
        "top_share": top[metric_id] / total if total and additive else None,
        "group_count": len(rows),
        "sum_of_groups": result["metadata"].get("sum_of_groups"),
    }


def build_claim(result: dict, derived: dict) -> dict:
    meta = result["metadata"]
    period = meta["period"]["label"] if meta["period"] else "the whole file"
    style = meta.get("format", "inr")
    bindings = [
        {"token": "metric", "pointer": "/metadata/metric", "format": "text"},
        {"token": "period", "pointer": "/metadata/period/label" if meta["period"] else None, "format": "text", "literal": period},
        {"token": "total", "pointer": "/derived/total", "format": style},
        {"token": "top_group", "pointer": "/derived/top_group", "format": "text"},
        {"token": "top_value", "pointer": "/derived/top_value", "format": style},
        {"token": "top_share", "pointer": "/derived/top_share", "format": "pct"},
    ]
    if meta.get("additive", True):
        template = "{{metric}} in {{period}} was {{total}}. {{top_group}} led with {{top_value}}, {{top_share}} of the total."
    elif meta.get("kind") == "count_distinct":  # gold 24: the overall count is over the combined set, never the sum of groups
        template = ("{{metric}} in {{period}}: {{total}} distinct overall. {{top_group}} had the most with {{top_value}}. "
                    "Overall, each is counted once, so the groups can add up to more than the overall figure.")
    else:
        template = ("{{metric}} in {{period}} was {{total}} overall. {{top_group}} was highest at {{top_value}}. "
                    "The overall figure is computed over all rows, not averaged across the groups.")
    bindings = [b for b in bindings if "{{" + b["token"] + "}}" in template]
    return {
        "text_template": template,
        "bindings": bindings,
        # 'led' is a comparative: it must be backed by a checked assertion.
        "assertions": [{"op": "max", "group_pointer": "/derived/top_group", "over": "/rows", "value_key": meta["metric_id"]}],
        "allowed_interpretation": "descriptive",
    }


def resolve(pointer: str, doc: dict):
    node = doc
    for part in pointer.strip("/").split("/"):
        node = node[int(part)] if isinstance(node, list) else node[part]
    return node


def render_claim(claim: dict, evidence: dict) -> tuple[str, list[dict]]:
    """Substitute bound values. Returns text and the character spans each binding occupies."""
    out, spans, pos = [], [], 0
    template = claim["text_template"]
    by_token = {b["token"]: b for b in claim["bindings"]}
    for m in re.finditer(r"\{\{(\w+)\}\}", template):
        out.append(template[pos : m.start()])
        b = by_token[m.group(1)]
        raw = b["literal"] if b.get("literal") is not None else resolve(b["pointer"], evidence)
        shown = fmt(raw, b["format"])
        start = sum(len(x) for x in out)
        out.append(shown)
        spans.append({"token": b["token"], "start": start, "end": start + len(shown), "value": raw, "shown": shown})
        pos = m.end()
    out.append(template[pos:])
    return "".join(out), spans


def validate_claim(text: str, spans: list[dict], claim: dict, evidence: dict) -> list[dict]:
    errors = []
    # 'zero' in "the range includes/excludes zero" is checked by that assertion below, so it is not an unbound number
    backed = {"zero"} if any(a["op"] in ("excludes_zero", "includes_zero") for a in claim.get("assertions", [])) else set()
    for m in NUMBER_RE.finditer(text):
        if m.group().lower() in backed:
            continue
        if not any(s["start"] <= m.start() and m.end() <= s["end"] for s in spans):
            errors.append({"code": "CLAIM_EVIDENCE_MISMATCH", "message": f"Unbound number '{m.group()}' at {m.start()}"})
    for s in spans:  # displayed text must equal the formatted bound value exactly
        b = next(b for b in claim["bindings"] if b["token"] == s["token"])
        if text[s["start"] : s["end"]] != fmt(s["value"], b["format"]):
            errors.append({"code": "CLAIM_EVIDENCE_MISMATCH", "message": f"Token {s['token']} does not match its value"})
    for a in claim.get("assertions", []):
        if a["op"] in ("gt", "lt"):
            v = resolve(a["a"], evidence)
            ok = v > a["b"] if a["op"] == "gt" else v < a["b"]
            if not ok:
                errors.append({"code": "CLAIM_UNSUPPORTED_COMPARATIVE", "message": f"{a['a']} is not {a['op']} {a['b']}"})
        elif a["op"] in ("excludes_zero", "includes_zero"):
            lo, hi = resolve(a["lo"], evidence), resolve(a["hi"], evidence)
            if (lo > 0 or hi < 0) != (a["op"] == "excludes_zero"):
                errors.append({"code": "CLAIM_UNSUPPORTED_COMPARATIVE", "message": f"confidence range does not support '{a['op']}'"})
        elif a["op"] in ("max", "min"):
            rows = resolve(a["over"], evidence)
            group_key = evidence["columns"][0]
            pick = max if a["op"] == "max" else min
            best = pick((r for r in rows if r[a["value_key"]] is not None), key=lambda r: r[a["value_key"]])[group_key]
            if best != resolve(a["group_pointer"], evidence):
                errors.append({"code": "CLAIM_UNSUPPORTED_COMPARATIVE", "message": "'led' is not supported by the table"})
    return errors


def stats_claim(res: dict, outcome: str, group: str, unit: str | None) -> tuple[dict, dict]:
    """Plain-language sentence for a stats result. Returns (claim, derived); every number is a bound token and
    every comparative word ('higher', 'clear', 'together') is backed by an assertion the validator re-checks."""
    money = "inr" if unit == "INR" else "num"
    b = lambda token, style: {"token": token, "pointer": f"/derived/{token}", "format": style}  # noqa: E731
    d: dict = {"outcome": outcome.replace("_", " "), "group": group.replace("_", " "), "conf": 0.95, "p": res["test"]["p"],
               "test": res["test"]["name"]}
    m, e = res["method"], res.get("effect", {})
    if m in ("welch_t", "mann_whitney"):
        d.update(a=res["groups"][0], b=res["groups"][1], diff=e["value"], lo=e["ci_low"], hi=e["ci_high"],
                 stat="average" if m == "welch_t" else "median")
        common = [b("stat", "text"), b("outcome", "text"), b("a", "text"), b("b", "text"), b("diff", money), b("conf", "pct0"),
                  b("lo", money), b("hi", money), b("p", "p"), b("test", "text")]
        if e["ci_low"] > 0 or e["ci_high"] < 0:
            t = "The {{stat}} {{outcome}} for {{a}} is {{diff}} higher than for {{b}} ({{conf}} range {{lo}} to {{hi}}; {{test}}, p {{p}}). This shows an association, not a cause."
            asserts = [{"op": "gt", "a": "/derived/diff", "b": 0}, {"op": "excludes_zero", "lo": "/derived/lo", "hi": "/derived/hi"}]
        else:
            t = "The {{stat}} {{outcome}} for {{a}} and {{b}} differs by {{diff}}, but the {{conf}} range ({{lo}} to {{hi}}) includes zero: no clear difference ({{test}}, p {{p}})."
            asserts = [{"op": "includes_zero", "lo": "/derived/lo", "hi": "/derived/hi"}]
        return {"text_template": t, "bindings": common, "assertions": asserts, "allowed_interpretation": "association"}, d
    if m in ("welch_anova", "kruskal_wallis"):
        top = max(res["describe"], key=lambda r: r["median"])
        d.update(top=str(top[group]) if group in top else str(list(top.values())[0]), top_median=top["median"],
                 k=len(res["posthoc"]), n_sig=sum(p["p_adjusted"] < 0.05 for p in res["posthoc"]))
        clear = res["test"]["p"] < 0.05
        d["verdict"] = "a clear difference" if clear else "no clear difference"
        t = ("{{top}} has the highest median {{outcome}} ({{top_median}}). Across {{group}} groups there is {{verdict}} "
             "({{test}}, p {{p}}); {{n_sig}} of {{k}} pairwise comparisons hold after Holm correction. This shows an association, not a cause.")
        binds = [b("top", "text"), b("outcome", "text"), b("top_median", money), b("group", "text"), b("verdict", "text"),
                 b("test", "text"), b("p", "p"), b("n_sig", "num"), b("k", "num")]
        asserts = [{"op": "lt" if clear else "gt", "a": "/derived/p", "b": 0.05}]
        return {"text_template": t, "bindings": binds, "assertions": asserts, "allowed_interpretation": "association"}, d
    if m == "chi_square":
        clear = res["test"]["p"] < 0.05
        d.update(v=e.get("value") or 0.0, verdict="are associated" if clear else "show no clear association")
        t = "{{group}} and {{outcome}} {{verdict}} (Cramér's V {{v}}; {{test}}, p {{p}})."
        binds = [b("group", "text"), b("outcome", "text"), b("verdict", "text"), b("v", "r"), b("test", "text"), b("p", "p")]
        return {"text_template": t, "bindings": binds, "assertions": [{"op": "lt" if clear else "gt", "a": "/derived/p", "b": 0.05}],
                "allowed_interpretation": "association"}, d
    sp = e["spearman"]
    d.update(rho=sp["value"], lo=sp["ci_low"], hi=sp["ci_high"])
    if sp["ci_low"] > 0:
        d["verdict"], op = "tend to rise together", {"op": "gt", "a": "/derived/lo", "b": 0}
    elif sp["ci_high"] < 0:
        d["verdict"], op = "tend to move in opposite directions", {"op": "lt", "a": "/derived/hi", "b": 0}
    else:
        d["verdict"], op = "show no clear link", {"op": "includes_zero", "lo": "/derived/lo", "hi": "/derived/hi"}
    t = "{{group}} and {{outcome}} {{verdict}} (Spearman {{rho}}, {{conf}} range {{lo}} to {{hi}}). This shows an association, not a cause."
    binds = [b("group", "text"), b("outcome", "text"), b("verdict", "text"), b("rho", "r"), b("conf", "pct0"), b("lo", "r"), b("hi", "r")]
    return {"text_template": t, "bindings": binds, "assertions": [op], "allowed_interpretation": "association"}, d
