"""Ciara gates, cheapest first, on what changed since HEAD. Prints PASS/FAIL per gate and exits non-zero on any FAIL.

  python .claude/skills/verify/check.py          # changed files only
  python .claude/skills/verify/check.py --full   # everything, including the gold pack and e2e (before a push)
"""

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FULL = "--full" in sys.argv
ENV = {**os.environ, "UV_NO_SYNC": "1"}  # another session's server can lock ciara.exe; run `uv sync` yourself after dependency changes
NPX = "npx.cmd" if os.name == "nt" else "npx"
NPM = "npm.cmd" if os.name == "nt" else "npm"
results: list[tuple[str, bool, str]] = []


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", cwd=ROOT).stdout


def gate(name: str, cmd: list[str], cwd: str) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT / cwd, env=ENV)
    tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-6:])
    results.append((name, r.returncode == 0, tail))


changed = sorted(set(git("diff", "--name-only", "HEAD").split() + git("ls-files", "--others", "--exclude-standard").split()))
back = [f for f in changed if f.startswith("backend/") and f.endswith(".py")]
front = [f for f in changed if f.startswith("frontend/") and re.search(r"\.(tsx?|css)$", f)]

if FULL or any(f.startswith(".claude/hooks/") for f in changed):
    gate("hook self-test", [sys.executable, ".claude/hooks/test_hooks.py"], ".")

if FULL or back:
    gate("ruff", ["uv", "run", "ruff", "check", "."], "backend")
    tests = [f.removeprefix("backend/") for f in back if f.startswith("backend/tests/") and Path(ROOT / f).exists()]
    if FULL:
        gate("pytest (full, includes gold pack)", ["uv", "run", "pytest", "-q"], "backend")
    elif tests:
        gate(f"pytest {' '.join(tests)}", ["uv", "run", "pytest", "-q", *tests], "backend")
    else:
        results.append(("pytest", False, "backend source changed but no test file did: add or run the matching test (new logic needs one test)"))

if FULL or front:
    gate("tsc", [NPX, "tsc", "-b"], "frontend")
    if FULL:
        gate("vitest + build", [NPM, "test"], "frontend")
        gate("build", [NPM, "run", "build"], "frontend")
        gate("e2e + axe", [NPM, "run", "e2e"], "frontend")
    else:
        gate("vitest related", [NPX, "vitest", "related", "--run", *[f.removeprefix("frontend/") for f in front]], "frontend")

# A green run means nothing if a test was loosened to get there.
diff = git("diff", "HEAD", "--", "backend/tests", "backend/gold", "frontend/src/*.test.tsx", "frontend/e2e")
removed = len(re.findall(r"^-(?!--).*\b(assert|expect)\b", diff, re.M))
added = len(re.findall(r"^\+(?!\+\+).*\b(assert|expect)\b", diff, re.M))
skips = re.findall(r"^\+.*(pytest\.mark\.(skip|xfail)|\.skip\(|\.only\(|test\.fixme)", diff, re.M)
weak = removed > added or skips
results.append(("tests not weakened", not weak, f"asserts removed {removed}, added {added}; new skip/only: {len(skips)}"))

for name, ok, tail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok and tail:
        print("      " + tail.replace("\n", "\n      "))
print(f"\nchecked: ({len(back)} backend .py, {len(front)} frontend)")
sys.exit(0 if all(ok for _, ok, _ in results) else 1)
