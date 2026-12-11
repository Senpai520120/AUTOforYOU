"""Claude Code PreToolUse hook for Edit/Write: blocks edits that CLAUDE.md
allows only with the owner's decision.

Blocks (exit 2, the reason is sent back to the model):
- environment files .env, .env.* (*.example templates are allowed);
- the legacy cars/ app;
- edits to existing migrations (creating a new migration is allowed).

Standard library only: the hook runs with any python on PATH.
"""

import json
import os
import sys
from pathlib import Path


def project_root() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()


def reason_to_block(file_path: str, root: Path) -> str | None:
    path = Path(file_path)
    if not path.is_absolute():
        path = root / path
    path = path.resolve()
    try:
        rel = path.relative_to(root)
    except ValueError:
        return None  # outside the project: not our concern
    parts = rel.parts
    name = path.name

    if (name == ".env" or name.startswith(".env.")) and not name.endswith(".example"):
        return f"{rel.as_posix()}: environment files with secrets must not be edited (use the *.example template)."
    if parts and parts[0] == "cars":
        return "cars/ is legacy: edit only with the owner's decision (CLAUDE.md)."
    if "migrations" in parts[:-1] and name != "__init__.py" and path.exists():
        return (
            f"{rel.as_posix()}: applied migrations must not be edited. "
            "Create a new migration (makemigrations) or ask the owner."
        )
    return None


def main() -> int:
    # Windows: stdin/stderr default to cp1251, Claude Code expects UTF-8.
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    tool_input = payload.get("tool_input") or {}
    file_path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not file_path:
        return 0
    reason = reason_to_block(file_path, project_root())
    if reason:
        print(f"Blocked by guard hook: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
