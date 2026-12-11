"""InfiAgent-DABench subset (P6, external check). 20 dev questions that fit Ciara's fixed tools (one number: a mean, a
max/argmax, or a correlation), asked end to end through the API with the real planner. Data lives in data/dabench/
(never committed): da-dev-questions.jsonl, da-dev-labels.jsonl, subset_ids.txt, tables/. Run from backend/:
`uv run python -m gold.bench_dabench`. Only the first labelled answer is scored. Files with personal-looking columns
are planned by the local model only (policy), so results mix both planners; the provider is reported per question."""

import json
import os
import re
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="ciara-dabench-"))  # throwaway database and storage, never backend/storage
os.environ["STORAGE_DIR"] = str(_TMP / "storage")
os.environ["THROWAWAY_DB"] = "bench"  # fresh Postgres database, dropped at exit

from fastapi.testclient import TestClient  # noqa: E402

from ciara.main import app  # noqa: E402

DATA = Path(__file__).resolve().parents[2] / "data" / "dabench"


def answer(r: dict):
    """The number (or text) Ciara reported, from whichever engine action ran."""
    if r.get("kind") == "compare":
        e = r["result"].get("effect") or {}
        return e.get("value")
    if r.get("kind") == "aggregate":
        return r["result"]["metadata"]["total"]
    rows = (r.get("result") or {}).get("rows") or []
    if not rows:
        return None
    vals = list(rows[0].values()) if isinstance(rows[0], dict) else list(rows[0])
    nums = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return nums[0] if nums and len(vals) == 1 else (vals[0] if vals else None)


def correct(got, label: str) -> bool:
    if got is None:
        return False
    try:
        want = float(label)
    except ValueError:
        return str(got).strip().lower() == label.strip().lower()
    places = len(label.split(".")[1]) if "." in label else 0
    try:
        return abs(float(got) - want) <= 0.5 * 10 ** -places + 1e-9
    except (TypeError, ValueError):
        return False


def main() -> list[dict]:
    qs = {q["id"]: q for q in map(json.loads, (DATA / "da-dev-questions.jsonl").open(encoding="utf-8"))}
    labels = {x["id"]: x["common_answers"] for x in map(json.loads, (DATA / "da-dev-labels.jsonl").open(encoding="utf-8"))}
    ids = [int(i) for i in (DATA / "subset_ids.txt").read_text().split()]
    out = []
    with TestClient(app) as c:
        uploaded: dict[str, dict] = {}
        for i in ids:
            q = qs[i]
            f = q["file_name"]
            if f not in uploaded:
                r = c.post("/api/datasets", files={"file": (f, (DATA / "tables" / f).read_bytes(), "text/csv")})
                uploaded[f] = r.json() if r.status_code == 200 else {"error": r.text[:200]}
            ds = uploaded[f]
            row = {"id": i, "file": f, "question": q["question"], "label": labels[i][0]}
            if "error" in ds:
                row.update(status="upload_failed", detail=ds["error"])
                out.append(row)
                continue
            text = re.sub(r"^\d+\.\s*", "", q["question"])[:300]
            r = c.post("/api/analyses", json={"dataset_id": ds["id"], "question": text})
            body = r.json()
            if r.status_code != 200:
                row.update(status="refused", detail=body.get("detail"))
            else:
                got = answer(body)
                row.update(status="correct" if correct(got, labels[i][0][1]) else "wrong", got=got, kind=body.get("kind"),
                           provider=((body.get("planner") or {}).get("envelope") or {}).get("provider", "rules"),
                           data_class=ds["profile"].get("data_class"))
            out.append(row)
            print(json.dumps(row, ensure_ascii=False, default=str), flush=True)
    n = {s: sum(r["status"] == s for r in out) for s in ("correct", "wrong", "refused", "upload_failed")}
    print(json.dumps({"summary": n, "of": len(out)}), flush=True)
    return out


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
