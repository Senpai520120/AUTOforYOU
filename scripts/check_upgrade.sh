#!/usr/bin/env bash
# check_upgrade.sh - a database of an earlier version, filled with data, takes the current migrations (ROADMAP 10.38).
#
# Needs DATABASE_URL of an empty, throwaway database and the variables Django needs (readiness.yml, job
# "migrations"). PYTHON: interpreter with the current requirements. OLD_PYTHON: one with the requirements of
# BASE_REF; when it is not set, a venv is created for them.
set -euo pipefail

# Merge of PR 93 (2026-11-29): a month of migrations behind, and it already has e2e_seed. Move it forward only to the
# version that a server actually runs: the older the base, the more the check covers.
BASE_REF=740e929483d4d1c96d09b3d99fe76b60bd8904a6

: "${DATABASE_URL:?set DATABASE_URL to an empty throwaway database}"
PYTHON=${PYTHON:-python}
cd "$(dirname "${BASH_SOURCE[0]}")/.."
root=$PWD

"$PYTHON" scripts/check_upgrade.py empty

work=$(mktemp -d)
cleanup() {
    git worktree remove --force "$work/old" > /dev/null 2>&1 || true
    rm -rf "$work"
}
trap cleanup EXIT

git worktree add --quiet --detach "$work/old" "$BASE_REF"
if [ -z "${OLD_PYTHON:-}" ]; then
    "$PYTHON" -m venv "$work/venv"
    OLD_PYTHON="$work/venv/bin/python"
    "$OLD_PYTHON" -m pip install --quiet -r "$work/old/requirements.txt"
fi

echo "== $BASE_REF: migrate and seed"
(
    cd "$work/old"
    "$OLD_PYTHON" manage.py migrate --no-input --verbosity 0
    E2E_SEED_ALLOWED=true E2E_PASSWORD="${E2E_PASSWORD:-upgrade-check-Passw0rd}" "$OLD_PYTHON" manage.py e2e_seed
    "$OLD_PYTHON" manage.py shell < "$root/scripts/check_upgrade_seed.py"
)
"$PYTHON" scripts/check_upgrade.py snapshot "$work/before.json"

echo "== current code: migrate the same database"
"$PYTHON" manage.py migrate --no-input
"$PYTHON" manage.py migrate --check
"$PYTHON" manage.py check
"$PYTHON" scripts/check_upgrade.py verify "$work/before.json"
