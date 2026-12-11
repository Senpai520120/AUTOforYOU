"""PreToolUse-хук Claude Code для Edit/Write: запрещает правки, которые CLAUDE.md
разрешает только с решения владельца.

Блокирует (exit 2, причина уходит модели):
- файлы окружения .env, .env.* (шаблоны *.example можно);
- legacy-приложение cars/;
- правку уже существующих миграций (новую миграцию создать можно).

Только стандартная библиотека: хук запускается любым python из PATH.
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
        return None  # вне проекта — не наше дело
    parts = rel.parts
    name = path.name

    if (name == ".env" or name.startswith(".env.")) and not name.endswith(".example"):
        return f"{rel.as_posix()}: файлы окружения с секретами не правим (шаблон — *.example)."
    if parts and parts[0] == "cars":
        return "cars/ — legacy, правки только по решению владельца (CLAUDE.md)."
    if "migrations" in parts[:-1] and name != "__init__.py" and path.exists():
        return (
            f"{rel.as_posix()}: применённые миграции не редактируем. "
            "Нужна новая миграция (makemigrations) или решение владельца."
        )
    return None


def main() -> int:
    # Windows: stdin/stderr по умолчанию в cp1251, Claude Code ждёт UTF-8.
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
        print(f"Заблокировано хуком guard: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
