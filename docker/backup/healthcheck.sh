#!/bin/sh
# Healthy if the last successful backup (.last_success marker) is not older than 26 hours.
# No marker yet (first run) - counted from the container start (/tmp/backup_started), also 26 hours.
set -eu
# No schedule (e2e stack) - nothing to watch.
[ "${BACKUP_TIME:-}" = off ] && exit 0
dir="${BACKUP_DIR_IN_CONTAINER:-/backups}"
max_min=1560
if [ -f "$dir/.last_success" ]; then
    ref="$dir/.last_success"
elif [ -f /tmp/backup_started ]; then
    ref=/tmp/backup_started
else
    echo "no success marker and no start marker" >&2
    exit 1
fi
if [ -n "$(find "$ref" -mmin "-$max_min" 2>/dev/null)" ]; then
    exit 0
fi
echo "the last successful backup is older than 26 hours" >&2
exit 1
