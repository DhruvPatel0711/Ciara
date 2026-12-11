"""PostToolUse: after Claude edits a backend .py file, run ruff on that file. Errors go back to Claude (exit 2)."""

import json
import os
import subprocess
import sys
from pathlib import Path

event = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
path = Path((event.get("tool_input") or {}).get("file_path", ""))
root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".")
backend = root / "backend"
if path.suffix == ".py" and backend in path.resolve().parents:
    ruff = backend / ".venv" / ("Scripts/ruff.exe" if os.name == "nt" else "bin/ruff")
    cmd = [str(ruff)] if ruff.exists() else ["uv", "run", "--no-sync", "ruff"]
    r = subprocess.run([*cmd, "check", str(path)], capture_output=True, text=True, encoding="utf-8", cwd=backend)
    if r.returncode != 0:
        sys.stderr.write(f"ruff found errors in {path.name}; fix them:\n{(r.stdout + r.stderr)[-3000:]}")
        sys.exit(2)
