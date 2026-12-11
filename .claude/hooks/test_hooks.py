"""Self-test for guard.py and lint.py: feeds them synthetic hook JSON. Run: python .claude/hooks/test_hooks.py"""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENV = {**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)}
GUARD, LINT = ROOT / ".claude/hooks/guard.py", ROOT / ".claude/hooks/lint.py"
DOT = "." + "env"  # built at runtime so this file itself never trips the guard
BIND = 'run(app, host="' + "0.0.0." + '0")'


def run(script: Path, event: dict) -> tuple[int, str, str]:
    r = subprocess.run([sys.executable, str(script)], input=json.dumps(event).encode(), capture_output=True, env=ENV, cwd=ROOT)
    return r.returncode, r.stdout.decode(), r.stderr.decode()


def denied(event: dict) -> bool:
    out = run(GUARD, event)[1]
    return bool(out) and json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"


def sh(command: str, tool: str = "Bash") -> dict:
    return {"tool_name": tool, "tool_input": {"command": command}}


CASES = [
    (sh(f"Get-Content {DOT}", "PowerShell"), True),
    (sh(f"cat backend/../{DOT}"), True),
    (sh(f'cat "{DOT}"'), True),
    (sh(f"cat {DOT}.example"), False),
    (sh("git status"), False),
    (sh(f'git commit -m "never commit {DOT}"'), False),
    (sh(f"git commit -F - <<'EOF'\nguard denies {DOT}\nEOF"), False),
    (sh("git add -f docs/_t.md && git commit -m t"), True),
    (sh("git add --force data/x.csv"), True),
    (sh("git add -Af"), True),
    (sh("git add -A && git commit -m t"), False),
    (sh("rm -f a && git add b"), False),
    (sh('git commit -m "t"'), False),
    (sh("git push origin main"), False),
    ({"tool_name": "Read", "tool_input": {"file_path": f"D:\\Ciara\\{DOT}"}}, True),
    ({"tool_name": "Grep", "tool_input": {"pattern": "KEY", "path": f"../{DOT}"}}, True),
    ({"tool_name": "Read", "tool_input": {"file_path": "D:/Ciara/backend/src/ciara/config.py"}}, False),
    ({"tool_name": "Edit", "tool_input": {"file_path": "D:\\Ciara\\backend\\src\\ciara\\main.py", "new_string": BIND}}, True),
    ({"tool_name": "Edit", "tool_input": {"file_path": "D:/Ciara/backend/tests/test_x.py", "new_string": BIND}}, False),
    ({"tool_name": "Write", "tool_input": {"file_path": "D:/Ciara/backend/src/x.py", "content": "host=127.0.0.1"}}, False),
]


def main() -> int:
    fails = [c for c, want in CASES if denied(c) != want]

    # A file staged in an earlier command must still block the commit.
    probe = ROOT / "docs/_hooktest.md"
    probe.parent.mkdir(exist_ok=True)
    probe.write_text("x")
    subprocess.run(["git", "add", "-f", str(probe)], cwd=ROOT)
    try:
        if not denied(sh('git commit -m "t"')):
            fails.append("staged docs/ file did not block the commit")
    finally:
        subprocess.run(["git", "restore", "--staged", str(probe)], cwd=ROOT)
        probe.unlink()

    code, _, err = run(LINT, {"tool_name": "Edit", "tool_input": {"file_path": str(ROOT / "backend/src/ciara/config.py")}})
    if code != 0:
        fails.append(f"lint on a clean file exited {code}: {err}")
    bad = ROOT / "backend/src/ciara/_lint_probe.py"
    bad.write_text("import os\n")
    try:
        code, _, err = run(LINT, {"tool_name": "Write", "tool_input": {"file_path": str(bad)}})
    finally:
        bad.unlink()
    if code != 2 or "F401" not in err:
        fails.append(f"lint on a bad file exited {code}: {err[:300]}")

    print(f"FAIL {fails}" if fails else f"PASS: {len(CASES)} guard cases, staged-file block, lint clean and dirty")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
