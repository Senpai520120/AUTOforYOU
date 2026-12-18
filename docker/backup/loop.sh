#!/bin/sh
# Backup scheduler without a cron daemon (task 7.4). Time zone comes from the container's TZ.
# Instead of sleeping until BACKUP_TIME it checks every minute whether the last window has a successful backup.
# A window missed while the server or the container was down is therefore caught up right after start,
# and a failed backup is retried in BACKUP_RETRY_SECONDS instead of the next day.
# BACKUP_TIME=off - no scheduled backups (e2e stack: it shares BACKUP_DIR with the dev stack).
set -eu

log() { printf '%s [loop] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }

BACKUP_DIR="${BACKUP_DIR_IN_CONTAINER:-/backups}"
BACKUP_SCRIPT="${BACKUP_SCRIPT:-/usr/local/bin/backup.sh}"
TICK="${BACKUP_TICK_SECONDS:-60}"
RETRY="${BACKUP_RETRY_SECONDS:-1800}"

time_of_day="${BACKUP_TIME:-03:30}"
case "$time_of_day" in
    [0-1][0-9]:[0-5][0-9] | 2[0-3]:[0-5][0-9] | off) ;;
    *) log "ОШИБКА: BACKUP_TIME='$time_of_day' - нужен формат ЧЧ:ММ (00:00-23:59) или off"; exit 2 ;;
esac

started=$(date +%s)
touch /tmp/backup_started
trap 'log "получен сигнал остановки"; exit 0' TERM INT

pause() {
    sleep "$1" &
    wait $!
}

if [ "$time_of_day" = off ]; then
    log "BACKUP_TIME=off: бэкапы по расписанию выключены"
    while :; do pause 3600; done
fi

# Start of the most recent window that has already begun.
last_window() {
    window=$(date -d "$(date -d "@$1" +%Y-%m-%d) $time_of_day:00" +%s)
    if [ "$window" -gt "$1" ]; then
        window=$(date -d "$(date -d "@$(($1 - 86400))" +%Y-%m-%d) $time_of_day:00" +%s)
    fi
    echo "$window"
}

# Last successful backup; before the first one - the container start (wait for the next window).
last_success() {
    if [ -f "$BACKUP_DIR/.last_success" ]; then
        stat -c %Y "$BACKUP_DIR/.last_success"
    else
        echo "$started"
    fi
}

next_try=0
run_backup() {
    # A failed backup must not break the loop: it is retried later, and healthcheck turns unhealthy meanwhile.
    if "$BACKUP_SCRIPT"; then
        log "бэкап завершён успешно"
        next_try=0
    else
        next_try=$(($(date +%s) + RETRY))
        log "ОШИБКА: бэкап завершился с ошибкой (см. строки выше), повтор через $RETRY с"
    fi
}

if [ "${BACKUP_ON_START:-false}" = "true" ]; then
    log "BACKUP_ON_START=true: бэкап сразу при старте"
    run_backup
fi

log "бэкап ежедневно в $time_of_day (${TZ:-UTC})"
while :; do
    now=$(date +%s)
    window=$(last_window "$now")
    if [ "$(last_success)" -lt "$window" ] && [ "$now" -ge "$next_try" ]; then
        log "нет успешного бэкапа после $(date -d "@$window" '+%Y-%m-%d %H:%M'): запускаю"
        run_backup
    fi
    pause "$TICK"
done
