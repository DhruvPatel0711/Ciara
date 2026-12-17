"""Every test run uses a throwaway Postgres database and storage folder, never the real ones (loaded before any test module)."""

import os

from gold.scratch import scratch  # noqa: E402  (no ciara imports, safe before the env is set)

_TMP = scratch("ciara-test-")  # removed at exit; folders from killed runs are swept
os.environ["STORAGE_DIR"] = str(_TMP / "storage")
os.environ["THROWAWAY_DB"] = "test"  # fresh Postgres database, dropped at exit
os.environ["PLANNER_ENABLED"] = "false"  # tests never call a real model; planner tests inject a fake one
