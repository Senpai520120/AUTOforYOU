#!/usr/bin/env bash
# Manual Postgres backup (task 7.4): ./scripts/backup.sh --now
# Runs docker/backup/backup.sh in a one-off container of the backup service (same image and settings).
# Exit code 0 - dump created and passed pg_restore --list (and, if configured, sent off-server).
# For a non-standard compose run (CI): COMPOSE_CMD="docker compose -p name --env-file .env.e2e -f ...".
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash on Windows must not rewrite paths inside the container

usage() {
    echo "Usage: $0 --now" >&2
    echo "  --now   make a backup right now (dump, media, encryption and sending if configured, rotation)" >&2
    exit 2
}

if [ "$#" -ne 1 ] || [ "$1" != "--now" ]; then
    usage
fi

cd "$(dirname "${BASH_SOURCE[0]}")/.."
# shellcheck source=/dev/null  # scripts/lib-image-tag.sh: CI runs shellcheck without -x
. scripts/lib-image-tag.sh
read -r -a DC <<< "${COMPOSE_CMD:-docker compose}"

"${DC[@]}" run --rm -T backup /usr/local/bin/backup.sh
