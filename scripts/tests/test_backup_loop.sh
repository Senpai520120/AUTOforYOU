#!/usr/bin/env bash
# Tests of docker/backup/loop.sh: catching up a missed window, retries, BACKUP_TIME=off. No Docker, backup.sh is a stub.
# Run: ./scripts/tests/test_backup_loop.sh   Exit code 0 = all checks passed.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fails=0

check() {
    if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 (expected: $2 | got: $3)"; fails=$((fails + 1)); fi
}

cat > "$TMP/backup.sh" <<'STUB'
#!/bin/sh
echo run >> "$BACKUP_DIR_IN_CONTAINER/runs"
[ -f "$BACKUP_DIR_IN_CONTAINER/fail" ] && exit 1
touch "$BACKUP_DIR_IN_CONTAINER/.last_success"
STUB
chmod +x "$TMP/backup.sh"

# run_loop <dir> <BACKUP_TIME> [VAR=value...]: lets the loop work for 4 seconds, prints the number of backups.
run_loop() {
    local dir="$1" time_of_day="$2"
    shift 2
    env BACKUP_DIR_IN_CONTAINER="$dir" BACKUP_SCRIPT="$TMP/backup.sh" BACKUP_TIME="$time_of_day" \
        BACKUP_TICK_SECONDS=1 "$@" timeout 4 sh "$ROOT/docker/backup/loop.sh" > "$dir/log" 2>&1 || true
    if [ -f "$dir/runs" ]; then wc -l < "$dir/runs" | tr -d ' '; else echo 0; fi
}

# Windows are set relative to the current time, so the tests do not depend on the hour they run at.
past=$(date -d '-10 minutes' +%H:%M)
future=$(date -d '+10 minutes' +%H:%M)

mkdir "$TMP/missed"; touch -d '-3 days' "$TMP/missed/.last_success"
check "a window missed while the container was down is caught up once" 1 "$(run_loop "$TMP/missed" "$past")"

mkdir "$TMP/yesterday"; touch -d '-3 days' "$TMP/yesterday/.last_success"
check "yesterday's window counts when today's has not come yet" 1 "$(run_loop "$TMP/yesterday" "$future")"

mkdir "$TMP/fresh"; touch -d '-1 minute' "$TMP/fresh/.last_success"
check "no extra backup when the window is covered" 0 "$(run_loop "$TMP/fresh" "$past")"

mkdir "$TMP/first"
check "first start without a mark waits for the next window" 0 "$(run_loop "$TMP/first" "$past")"

mkdir "$TMP/onstart"
check "BACKUP_ON_START runs once" 1 "$(run_loop "$TMP/onstart" "$past" BACKUP_ON_START=true)"

mkdir "$TMP/failing"; touch -d '-3 days' "$TMP/failing/.last_success"; touch "$TMP/failing/fail"
check "a failed backup is not retried at once" 1 "$(run_loop "$TMP/failing" "$past")"

mkdir "$TMP/retry"; touch -d '-3 days' "$TMP/retry/.last_success"; touch "$TMP/retry/fail"
runs=$(run_loop "$TMP/retry" "$past" BACKUP_RETRY_SECONDS=1)
check "a failed backup is retried after BACKUP_RETRY_SECONDS" yes "$([ "$runs" -ge 2 ] && echo yes || echo "no ($runs)")"

mkdir "$TMP/off"; touch -d '-3 days' "$TMP/off/.last_success"
check "BACKUP_TIME=off never runs a backup" 0 "$(run_loop "$TMP/off" off)"
check "healthcheck is green with BACKUP_TIME=off" 0 \
    "$(BACKUP_TIME=off BACKUP_DIR_IN_CONTAINER="$TMP/off" sh "$ROOT/docker/backup/healthcheck.sh" 2> /dev/null && echo 0 || echo 1)"
check "healthcheck is red with a stale mark" 1 \
    "$(BACKUP_DIR_IN_CONTAINER="$TMP/off" sh "$ROOT/docker/backup/healthcheck.sh" 2> /dev/null && echo 0 || echo 1)"

mkdir "$TMP/bad"
run_loop "$TMP/bad" 25:00 > /dev/null
check "a wrong BACKUP_TIME is reported" 1 "$(grep -c 'BACKUP_TIME=' "$TMP/bad/log")"

[ "$fails" -eq 0 ] || { echo "Failed: $fails" >&2; exit 1; }
echo "All checks passed"
