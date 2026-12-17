"""`uv run python -m gold [--json PATH]`: run the gold pack against a throwaway database and storage folder."""

import os
import sys
from pathlib import Path

from gold.scratch import scratch  # noqa: E402

_TMP = scratch("ciara-gold-")
os.environ["STORAGE_DIR"] = str(_TMP / "storage")
os.environ["THROWAWAY_DB"] = "gold"  # fresh Postgres database, dropped at exit
os.environ["PLANNER_ENABLED"] = "false"  # deterministic: no real model is called


def main() -> int:
    import json

    from fastapi.testclient import TestClient

    from ciara.main import app

    from .tasks import run_all

    with TestClient(app) as c:
        results = run_all(c)
    for r in results:
        print(f"{r['id']:>2}  {r['status']:<10}  {r['title']}\n              {r['detail']}")
    counts = {s: sum(r["status"] == s for r in results) for s in ("pass", "fail", "skip", "gap", "gap_passes")}
    print(f"\n{counts['pass']} pass · {counts['fail']} fail · {counts['skip']} skipped · {counts['gap']} known gaps · {counts['gap_passes']} gaps now passing")
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    return 1 if counts["fail"] else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
