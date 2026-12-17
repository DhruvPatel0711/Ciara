import os
import stat
import tempfile
import time
from pathlib import Path

from gold.scratch import STALE_S, remove, scratch


def test_scratch_sweeps_stale_folders_and_keeps_fresh_ones():
    root = Path(tempfile.gettempdir())
    stale = Path(tempfile.mkdtemp(prefix="ciara-scratchtest-", dir=root))
    fresh = Path(tempfile.mkdtemp(prefix="ciara-scratchtest-", dir=root))
    ro = stale / "raw.csv"
    ro.write_text("a\n1\n")
    os.chmod(ro, stat.S_IREAD)  # raw uploads are stored read-only
    old = time.time() - STALE_S - 60
    os.utime(stale, (old, old))
    try:
        new = scratch("ciara-scratchtest-")
        assert not stale.exists()
        assert fresh.exists() and new.exists()
    finally:
        for d in (stale, fresh):
            if d.exists():
                remove(d)
