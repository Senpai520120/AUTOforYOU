#!/bin/bash
set -e

# DEBUG on the server (gunicorn) - only deliberately (task 7.2): tracebacks and disabled SECURE_*.
case "${DEBUG,,}" in
  true|1|yes)
    case "${ALLOW_DEBUG_ON_PUBLIC_HOST,,}" in
      true|1|yes) echo "[entrypoint] WARNING: DEBUG=true on the server (ALLOW_DEBUG_ON_PUBLIC_HOST=true)" >&2 ;;
      *) echo "[entrypoint] DEBUG=true is not allowed for gunicorn: set DEBUG=false in .env" >&2; exit 1 ;;
    esac ;;
esac

echo "[entrypoint] Running database migrations..."
python manage.py migrate --noinput

echo "[entrypoint] Seeding reference data (only into empty tables)..."

# Safe mode (task 1.18, E1/E2): each seed_* fills a reference table ONLY if the table is
# empty (first run, e2e). A repeated start changes no data: rates deleted or closed by the admin
# do not come back, a demo rate does not replace the real NBU rate. Forced seeding is manual:
#   docker compose exec backend python manage.py seed_rates --force  (also seed_auction_fees, seed_regions)

# It used to be `2>/dev/null || true`: any seed error went nowhere.
# So seed_rates failed when Redis was unavailable, the tariffs were not applied, and
# the calculator silently returned 422 "No active tariffs".
# Now the error is visible in the logs but does not bring down the whole stack: seeds are idempotent and
# can be repeated by hand.
run_seed() {
    if ! python manage.py "$1" --no-color; then
        echo "[entrypoint] WARNING: $1 failed - reference data may be incomplete" >&2
    fi
}

run_seed seed_regions
# 8.2: full directory of localities - only if the owner has put the registry file in place (KATOTTG_FILE).
if [ -n "${KATOTTG_FILE:-}" ]; then
    run_seed import_katottg
else
    echo "[entrypoint] KATOTTG_FILE is not set - import of localities skipped (the seed_regions list is used)"
fi
# 8.1: make/model catalogue - only from the owner's file, adds missing records.
if [ -n "${VEHICLE_CATALOG_FILE:-}" ]; then
    run_seed import_vehicle_catalog
fi
run_seed seed_rates
run_seed seed_auction_fees

echo "[entrypoint] Collecting static files..."
# No --clear: it empties the volume nginx is serving from, and every asset is a 404 until the copy ends.
# After a rollback newer files stay in the volume; if the admin looks broken, run collectstatic --clear by hand.
python manage.py collectstatic --noinput

# Workers: 2 is sized for a 4 GB server; more - only after measuring with `docker stats` (task 7.3).
# --max-requests(+jitter) restarts workers and limits memory leaks; --worker-tmp-dir /dev/shm
# removes heartbeat locks on the container disk. The control socket is not used and the app user has no home
# directory for it. Do not change the access-log format (task 7.2); the logger class
# masks the unsubscribe token in the path.
echo "[entrypoint] Starting Gunicorn (workers=${GUNICORN_WORKERS:-2}, threads=${GUNICORN_THREADS:-4}, port=${PORT:-8000})..."
exec gunicorn core.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${GUNICORN_WORKERS:-2}" \
  --threads "${GUNICORN_THREADS:-4}" \
  --timeout "${GUNICORN_TIMEOUT:-120}" \
  --graceful-timeout 30 \
  --max-requests "${GUNICORN_MAX_REQUESTS:-1000}" \
  --max-requests-jitter 100 \
  --worker-tmp-dir /dev/shm \
  --no-control-socket \
  --logger-class core.gunicorn_log.ScrubbedAccessLogger \
  --access-logfile - \
  --access-logformat '%(t)s "%(m)s %(U)s %(H)s" %(s)s %(b)s %(L)s' \
  --error-logfile -
