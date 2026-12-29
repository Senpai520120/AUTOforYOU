#!/bin/bash
# Backend tests via .venv. We empty DATABASE_URL/REDIS_URL: the local .env is a docker template
# with hosts db/redis, and core/settings.py loads it (load_dotenv).
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
    PYTHON="$ROOT/.venv/Scripts/python.exe"
elif [ -x "$ROOT/.venv/bin/python" ]; then
    PYTHON="$ROOT/.venv/bin/python"
else
    echo ".venv not found in $ROOT. Create it: python -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
    exit 1
fi
cd "$ROOT"
DATABASE_URL= REDIS_URL= "$PYTHON" manage.py test "$@"
