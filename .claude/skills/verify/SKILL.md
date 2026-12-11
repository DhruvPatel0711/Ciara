---
name: verify
description: Use after changing Ciara code (backend Python, frontend TS/CSS, tests) and before saying it is done, fixed or passing, or before a commit or push. Runs the repo gates on what changed, checks no test was weakened, and reports pass or fail with evidence.
---

# Verify Ciara changes

1. Run `python .claude/skills/verify/check.py` from the repo root. Before a push, run it with `--full`
   (full pytest with the gold pack, vitest, build, Playwright e2e with axe; about 5 minutes, so run it in the background).
2. Read `git diff HEAD` yourself as well. Check that no assertion was loosened, no expected number changed
   without a reason, and no gold task was edited to match new output.
3. Report each gate as PASS or FAIL with the last lines of its output. Say "done" only when every gate passed.
   If a gate could not run, say which one and why. Don't call it passed.

What the script does: [check.py](check.py) picks gates from `git diff --name-only HEAD` plus untracked files.
- Backend `.py` changed: runs ruff and the touched test files. It fails if source changed but no test did.
- Frontend changed: runs `tsc -b` and `vitest related`.
- Always: compares asserts and expects removed against added in test diffs, and flags any new skip or `.only`.

It sets `UV_NO_SYNC=1` because another session's backend can lock `ciara.exe`. After changing dependencies, run `uv sync` first.
