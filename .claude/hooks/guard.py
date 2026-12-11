"""PreToolUse guard for Ciara's hard rules (CLAUDE.md asks; this enforces).

- Shell commands and file tools (Read, Grep, Edit, Write) that touch the root .env are denied.
- `git add -f` is denied: every local-only path is gitignored, so forcing is the only way to stage one. The hook runs
  before the whole command, so `git add -f x && git commit` must be caught here, not by the staged-file check.
- git commit / git push are denied when what git would send (staged files, or commits not yet on the upstream) includes
  .env, data/ (except data/sample/), docs/ or planning docs. This catches files staged in an earlier command.
- Edits to server code (backend/src, Vite and Playwright configs) that mention 0.0.0.0 are denied (Ciara binds to 127.0.0.1 only).

Reads the hook JSON on stdin, prints a deny decision as JSON and exits 0; prints nothing to allow.
"""

import json
import os
import re
import subprocess
import sys

LOCAL_ONLY = ("docs/", "Industry-Research", "task_plan.md", "findings.md", "progress.md", "gap_research.md", "CLAUDE.local.md")
ENV_WORD = re.compile(r"(?<![\w.-])\.env(?![\w.-])")


def forbidden(path: str) -> bool:
    p = path.replace("\\", "/")
    name = p.rsplit("/", 1)[-1]
    return name == ".env" or (p.startswith("data/") and not p.startswith("data/sample/")) or p.startswith(LOCAL_ONLY)


def git_files(*args: str) -> list[str]:
    r = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", cwd=os.environ.get("CLAUDE_PROJECT_DIR") or None)
    return r.stdout.split() if r.returncode == 0 else []


def outgoing(command: str) -> list[str]:
    files: list[str] = []
    if re.search(r"\bgit\b.*\bcommit\b", command):
        files += git_files("diff", "--cached", "--name-only")
        if re.search(r"\scommit\b.*\s-\w*a", command):  # commit -a / -am also sends modified tracked files
            files += git_files("diff", "--name-only")
    if re.search(r"\bgit\b.*\bpush\b", command):
        files += git_files("diff", "--name-only", "@{u}..HEAD") or git_files("diff", "--name-only", "origin/main..HEAD")
    return files


def reason(event: dict) -> str | None:
    tool, inp = event.get("tool_name", ""), event.get("tool_input") or {}
    if tool in ("Bash", "PowerShell", "Monitor"):
        cmd = inp.get("command", "")
        # Heredoc bodies and -m "..." messages are text, not file access (a commit message may name the file).
        scan = re.sub(r"-m\s+(\"[^\"]*\"|'[^']*')", "", cmd.split("<<", 1)[0])
        if ENV_WORD.search(scan):
            return "The root .env holds keys: never read, print or stage it. Use config.settings in code, or ask the user."
        for seg in re.split(r"&&|\|\||[;|\n]", scan):
            if re.search(r"\bgit\b.*\badd\b", seg) and re.search(r"(?:^|\s)(--force|-[a-zA-Z]*f[a-zA-Z]*)(?=\s|$)", seg):
                return "git add -f would stage a gitignored file; those stay local. Add the file without -f, or ask the user."
        bad = sorted({f for f in outgoing(cmd) if forbidden(f)})
        if bad:
            return f"These files must stay local: {', '.join(bad[:8])}. Unstage them (git restore --staged <file>) and retry."
    path = str(inp.get("file_path") or inp.get("path") or "").replace("\\", "/")
    if tool in ("Read", "Grep", "Edit", "Write", "MultiEdit", "NotebookEdit") and path.rsplit("/", 1)[-1] == ".env":
        return "The root .env holds keys: never read or change it. Use config.settings in code, or ask the user."
    if tool in ("Edit", "Write", "MultiEdit") and re.search(r"backend/src/|frontend/(vite|playwright)\.config", path):
        text = str(inp.get("new_string", "")) + str(inp.get("content", "")) + json.dumps(inp.get("edits", []))
        if "0.0.0.0" in text:
            return "Ciara binds to 127.0.0.1 only. Use host=\"127.0.0.1\"."
    return None


def main() -> None:
    event = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    why = reason(event)
    if why:
        out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": why}}
        sys.stdout.buffer.write(json.dumps(out).encode("utf-8"))


if __name__ == "__main__":
    main()
