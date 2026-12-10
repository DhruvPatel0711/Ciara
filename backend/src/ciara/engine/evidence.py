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
        return "₹" + indian_group(round(value))
    if style == "pct":
        return f"{value * 100:.1f}%"
    return str(value)


def derive(result: dict) -> dict:
    """Engine-computed values that the sentence may cite (never computed by a model)."""
    metric_id = result["metadata"]["metric_id"]
    group = result["columns"][0]
    rows = result["rows"]
    top = max(rows, key=lambda r: r[metric_id])
    total = result["metadata"]["total"]
    return {
        "total": total,
        "top_group": top[group],
        "top_value": top[metric_id],
        "top_share": top[metric_id] / total if total else None,
        "group_count": len(rows),
    }


def build_claim(result: dict, derived: dict) -> dict:
    meta = result["metadata"]
    period = meta["period"]["label"] if meta["period"] else "the whole file"
    bindings = [
        {"token": "metric", "pointer": "/metadata/metric", "format": "text"},
        {"token": "period", "pointer": "/metadata/period/label" if meta["period"] else None, "format": "text", "literal": period},
        {"token": "total", "pointer": "/derived/total", "format": "inr"},
        {"token": "top_group", "pointer": "/derived/top_group", "format": "text"},
        {"token": "top_value", "pointer": "/derived/top_value", "format": "inr"},
        {"token": "top_share", "pointer": "/derived/top_share", "format": "pct"},
    ]
    return {
        "text_template": "{{metric}} in {{period}} was {{total}}. {{top_group}} led with {{top_value}}, {{top_share}} of the total.",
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
    for m in NUMBER_RE.finditer(text):
        if not any(s["start"] <= m.start() and m.end() <= s["end"] for s in spans):
            errors.append({"code": "CLAIM_EVIDENCE_MISMATCH", "message": f"Unbound number '{m.group()}' at {m.start()}"})
    for s in spans:  # displayed text must equal the formatted bound value exactly
        b = next(b for b in claim["bindings"] if b["token"] == s["token"])
        if text[s["start"] : s["end"]] != fmt(s["value"], b["format"]):
            errors.append({"code": "CLAIM_EVIDENCE_MISMATCH", "message": f"Token {s['token']} does not match its value"})
    for a in claim.get("assertions", []):
        if a["op"] == "max":
            rows = resolve(a["over"], evidence)
            group_key = evidence["columns"][0]
            best = max(rows, key=lambda r: r[a["value_key"]])[group_key]
            if best != resolve(a["group_pointer"], evidence):
                errors.append({"code": "CLAIM_UNSUPPORTED_COMPARATIVE", "message": "'led' is not supported by the table"})
    return errors
