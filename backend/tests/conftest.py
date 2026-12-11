"""Every test run uses a throwaway Postgres database and storage folder, never the real ones (loaded before any test module)."""

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="ciara-test-"))
os.environ["STORAGE_DIR"] = str(_TMP / "storage")
os.environ["THROWAWAY_DB"] = "test"  # fresh Postgres database, dropped at exit
os.environ["PLANNER_ENABLED"] = "false"  # tests never call a real model; planner tests inject a fake one
