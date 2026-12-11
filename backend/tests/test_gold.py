"""Gold pack as a regression gate: every built task passes; a known gap that starts passing must be promoted."""

from fastapi.testclient import TestClient

from ciara.main import app
from gold.tasks import TASKS, run_all


def test_gold_pack():
    assert sorted(t.id for t in TASKS) == list(range(1, 49))
    with TestClient(app) as c:
        results = run_all(c)
    failed = [f"{r['id']}: {r['detail']}" for r in results if r["status"] == "fail"]
    promoted = [r["id"] for r in results if r["status"] == "gap_passes"]
    assert not failed, failed
    assert not promoted, f"gap tasks now pass, drop their gap mark: {promoted}"
