"""PostToolUse-хук Claude Code для Edit/Write: ruff check по изменённому .py.

Файл не меняет (как и pre-commit: «без --fix»). Если ruff нашёл ошибки —
exit 2, вывод ruff уходит модели, и она чинит сразу, а не на коммите.
ruff ищется в .venv проекта, затем в .venv основного checkout (для worktree),
затем в PATH. Не нашёлся — хук молча пропускает.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def project_root() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()


def find_ruff(root: Path) -> str | None:
    roots = [root]
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
        if common:
            roots.append(Path(common).parent)
    except (OSError, subprocess.SubprocessError):
        pass
    for base in roots:
        for rel in (".venv/Scripts/ruff.exe", ".venv/bin/ruff"):
            candidate = base / rel
            if candidate.is_file():
                return str(candidate)
    return shutil.which("ruff")


def main() -> int:
    # Windows: stdin/stderr по умолчанию в cp1251, Claude Code ждёт UTF-8.
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    tool_input = payload.get("tool_input") or {}
    file_path = tool_input.get("file_path")
    if not file_path or not file_path.endswith(".py"):
        return 0
    root = project_root()
    path = Path(file_path)
    if not path.is_absolute():
        path = root / path
    if not path.is_file():
        return 0
    ruff = find_ruff(root)
    if not ruff:
        return 0
    result = subprocess.run(
        [ruff, "check", "--quiet", "--force-exclude", str(path)],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        output = (result.stdout + result.stderr).strip()
        print(f"ruff check нашёл ошибки, исправь их:\n{output}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
