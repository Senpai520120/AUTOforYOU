#!/usr/bin/env bash
# Checks that the backup restores (task 7.4). The working DB is NOT touched: the dump is unpacked
# into a temporary Postgres container without volumes (tmpfs) in a separate docker network, then removed.
#   ./scripts/backup-verify.sh                  latest autoforyou_*.dump from BACKUP_DIR
#   ./scripts/backup-verify.sh --file <path>    a specific dump (*.dump)
#   ./scripts/backup-verify.sh --from-remote    latest encrypted dump from BACKUP_S3_BUCKET (needs passphrase)
# Checks: pg_restore, manage.py migrate --check, key table counts. On success writes BACKUP_DIR/.last_verify.
# Run once a month and record the result in the journal. Non-standard compose (CI): COMPOSE_CMD="...".
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash on Windows must not rewrite paths inside the container

usage() {
    echo "Usage: $0 [--file <file.dump> | --from-remote]" >&2
    exit 2
}

mode=latest
file=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --from-remote) mode=remote; shift ;;
        --file) [ "$#" -ge 2 ] || usage; mode="file"; file="$2"; shift 2 ;;
        *) usage ;;
    esac
done

cd "$(dirname "${BASH_SOURCE[0]}")/.."
# shellcheck source=/dev/null  # scripts/lib-image-tag.sh: CI runs shellcheck without -x
. scripts/lib-image-tag.sh
read -r -a DC <<< "${COMPOSE_CMD:-docker compose}"
ENV_FILE="${ENV_FILE:-.env}"

env_value() {  # value from an environment variable or from the env file (without eval)
    local name="$1" default="$2" v
    v="${!name:-}"
    if [ -z "$v" ] && [ -f "$ENV_FILE" ]; then
        v=$(grep -E "^${name}=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | tr -d '\r' || true)
    fi
    echo "${v:-$default}"
}

backup_dir=$(env_value BACKUP_DIR ./backups)
# The directory is created by the backup container (root, mode 700): read it as root (sudo) or the owner.
if [ ! -d "$backup_dir" ] || [ ! -r "$backup_dir" ] || [ ! -x "$backup_dir" ]; then
    echo "ERROR: backup directory not found or unavailable: $backup_dir (created as root, mode 700: use sudo)" >&2
    exit 2
fi

case "$mode" in
    latest)
        file=$(find "$backup_dir" -maxdepth 1 -name 'autoforyou_*.dump' | sort | tail -n 1)
        [ -n "$file" ] || { echo "ERROR: no autoforyou_*.dump in $backup_dir. Run ./scripts/backup.sh --now first" >&2; exit 2; }
        ;;
    file)
        if [ ! -f "$file" ] || [ ! -r "$file" ]; then echo "ERROR: file not found: $file" >&2; exit 2; fi
        case "$file" in *.dump) ;; *) echo "ERROR: *.dump expected (for .gpg use --from-remote)" >&2; exit 2 ;; esac
        ;;
esac
if [ "$mode" = remote ]; then source_desc="storage BACKUP_S3_BUCKET (latest .dump.gpg)"; else source_desc="$file"; fi

pg_image="${VERIFY_PG_IMAGE:-$(sed -n 's/^[[:space:]]*image:[[:space:]]*\(postgres:[^[:space:]]*\).*/\1/p' docker-compose.yml | head -n 1)}"
[ -n "$pg_image" ] || { echo "ERROR: could not determine the postgres image from docker-compose.yml (set VERIFY_PG_IMAGE)" >&2; exit 2; }

project=$("${DC[@]}" config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["name"])')
suffix="$(date +%s)-$$"
net="afy-verify-$suffix"
cname="afy-verify-db-$suffix"
verify_pw=$(head -c 24 /dev/urandom | base64 | tr -d '/+=
')

# Backend image (built by compose) for migrate --check. Bare docker run: no env_file, no prod secrets.
backend_image=$("${DC[@]}" config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["backend"].get("image",""))')
[ -n "$backend_image" ] || backend_image="${project}-backend"
docker image inspect "$backend_image" > /dev/null 2>&1     || { echo "ERROR: image $backend_image not found. Build: docker compose build backend" >&2; exit 2; }

cleanup() {
    docker rm -f -v "$cname" > /dev/null 2>&1 || true
    docker network rm "$net" > /dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

# A separate internal network (no outside access, no working services): the temporary DB cannot see db/redis.
docker network create --internal "$net" > /dev/null

echo "Verifying restore from: $source_desc (temporary DB $pg_image, working DB not touched)"
docker run -d --name "$cname" --network "$net" --network-alias afy-verify-db --tmpfs /var/lib/postgresql     -e POSTGRES_PASSWORD="$verify_pw" -e POSTGRES_DB=verify "$pg_image" > /dev/null
ready=0
for _ in $(seq 1 60); do
    if docker exec "$cname" psql -U postgres -d verify -Atc 'select 1' > /dev/null 2>&1; then ready=1; break; fi
    sleep 1
done
[ "$ready" -eq 1 ] || { echo "ERROR: temporary Postgres did not start" >&2; exit 1; }

echo "== pg_restore into the temporary DB"
if [ "$mode" = remote ]; then
    "${DC[@]}" run --rm -T backup /usr/local/bin/fetch-remote.sh | docker exec -i "$cname" pg_restore -U postgres -d verify --no-owner --no-acl --exit-on-error
else
    docker exec -i "$cname" pg_restore -U postgres -d verify --no-owner --no-acl --exit-on-error < "$file"
fi

echo "== manage.py migrate --check on the restored database"
docker run --rm --network "$net" --entrypoint python     -e "DATABASE_URL=postgres://postgres:${verify_pw}@afy-verify-db:5432/verify"     -e "SECRET_KEY=verify-only-$(head -c 40 /dev/urandom | base64 | tr -d '/+=
')"     -e DEBUG=false -e ALLOWED_HOSTS=localhost -e REDIS_URL=     "$backend_image" manage.py migrate --check

echo "== Counts of key tables (names and numbers only)"
counts=$(docker exec "$cname" psql -U postgres -d verify -At -F ' : ' -c "
    select table_name, (xpath('/row/c/text()', query_to_xml(format('select count(*) as c from %I.%I', table_schema, table_name), false, true, '')))[1]::text
    from information_schema.tables
    where table_schema = 'public' and table_type = 'BASE TABLE'
      and (table_name = 'users_customuser' or table_name like 'local\_listings\_%' or table_name like 'pricing\_%')
    order by 1")
echo "$counts"
echo "$counts" | grep -q '^users_customuser : ' || { echo "ERROR: restored database has no users_customuser table" >&2; exit 1; }

umask 077
if printf '%s ok source=%s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$([ "$mode" = remote ] && echo remote || basename "$file")" > "$backup_dir/.last_verify"; then
    echo "Check passed. Marker written: $backup_dir/.last_verify"
else
    echo "Check passed, but the marker $backup_dir/.last_verify could not be written (needs directory write access)" >&2
fi
