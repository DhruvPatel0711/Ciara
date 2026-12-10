"""Every test run uses a throwaway database and storage folder, never backend/storage (loaded before any test module)."""

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="ciara-test-"))
os.environ["METADATA_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(_TMP / "storage")
os.environ["PLANNER_ENABLED"] = "false"  # tests never call a real model; planner tests inject a fake one
