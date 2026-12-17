"""Throwaway folders for tests, the gold pack and benches: removed at exit, and ones left by killed runs are swept.

No ciara imports: conftest loads this before it sets the environment the app reads.
"""

import atexit
import os
import shutil
import stat
import tempfile
import time
from pathlib import Path

STALE_S = 6 * 3600  # a folder with our prefix this old is from a run that was killed (atexit never ran)


def remove(d: Path) -> None:
    """rmtree that also clears read-only files (raw uploads are stored read-only; Windows refuses to delete those)."""
    def retry(fn, path, _exc):
        try:
            os.chmod(path, stat.S_IWRITE)
            fn(path)
        except OSError:
            pass  # still open: the next run's sweep gets it
    shutil.rmtree(d, onexc=retry)


def scratch(prefix: str) -> Path:
    root = Path(tempfile.gettempdir())
    for old in root.glob(prefix + "*"):
        try:
            if old.is_dir() and time.time() - old.stat().st_mtime > STALE_S:
                remove(old)
        except OSError:
            pass  # another run removed it first
    d = Path(tempfile.mkdtemp(prefix=prefix))
    atexit.register(remove, d)
    return d
