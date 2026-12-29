#!/bin/sh
# Runs INSIDE the backup container by the command of scripts/restore.sh (task 7.4). Data comes via stdin.
#   restore-inner.sh dump        stdin = .dump      -> recreate schema public in PGDATABASE and restore into it
#   restore-inner.sh dump-gpg    stdin = .dump.gpg  -> decrypt with BACKUP_ENCRYPTION_PASSPHRASE, then same
# It asks nothing itself: confirmation and stopping of services are in scripts/restore.sh.
set -eu
umask 077

err() { printf '[restore] ERROR: %s\n' "$*" >&2; }
mode="${1:-}"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

case "$mode" in
    dump) cat > "$work/dump" ;;
    dump-gpg)
        if [ -z "${BACKUP_ENCRYPTION_PASSPHRASE:-}" ]; then
            err "for .gpg BACKUP_ENCRYPTION_PASSPHRASE is required"
            exit 2
        fi
        cat > "$work/enc"
        printf '%s' "$BACKUP_ENCRYPTION_PASSPHRASE" > "$work/pass"
        gpg --batch --quiet --no-symkey-cache --pinentry-mode loopback --passphrase-file "$work/pass" --decrypt -o "$work/dump" "$work/enc" \
            || { err "decryption failed: wrong password or the file is corrupted"; exit 1; }
        ;;
    *) err "mode: dump | dump-gpg"; exit 2 ;;
esac

# The dump is checked before anything is dropped.
pg_restore --list "$work/dump" > /dev/null || { err "file is not a valid Postgres dump, database not touched"; exit 1; }

# The schema is recreated, not cleaned object by object: `pg_restore --clean` fails over a newer database, where a
# table added after the dump holds a foreign key to an old one. Extensions, the owner and the grants of `public`
# are read first and put back.
psql -X -q -A -t -v ON_ERROR_STOP=1 > "$work/schema.sql" <<'SQL' || { err "could not read schema public, database not touched"; exit 1; }
SELECT 'DROP SCHEMA public CASCADE;';
SELECT 'CREATE SCHEMA public;';
SELECT format('ALTER SCHEMA public OWNER TO %I;', pg_get_userbyid(nspowner)) FROM pg_namespace WHERE nspname = 'public';
SELECT format('GRANT %s ON SCHEMA public TO %s%s;', acl.privilege_type,
              CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE quote_ident(pg_get_userbyid(acl.grantee)) END,
              CASE WHEN acl.is_grantable THEN ' WITH GRANT OPTION' ELSE '' END)
  FROM pg_namespace n, LATERAL aclexplode(coalesce(n.nspacl, acldefault('n', n.nspowner))) acl
 WHERE n.nspname = 'public';
SELECT format('COMMENT ON SCHEMA public IS %L;', obj_description(oid, 'pg_namespace'))
  FROM pg_namespace WHERE nspname = 'public';
SELECT format('CREATE EXTENSION IF NOT EXISTS %I WITH SCHEMA public;', extname)
  FROM pg_extension WHERE extnamespace = 'public'::regnamespace;
SQL

echo "[restore] recreating schema public and restoring into ${PGDATABASE:-?} (one transaction)"
# Everything runs in one transaction, and COMMIT is sent only after pg_restore has written the whole dump:
# any failure leaves the database as it was. The SQL is piped, not stored: /tmp of this container is in memory.
{
    echo 'BEGIN;'
    echo 'SET LOCAL client_min_messages = warning;'
    cat "$work/schema.sql"
    if pg_restore --no-owner --no-acl -f - "$work/dump"; then
        echo 'COMMIT;'
    else
        : > "$work/render_failed"
    fi
} | psql -X -q -o /dev/null -v ON_ERROR_STOP=1 || { err "restore failed, the database was not changed"; exit 1; }
if [ -e "$work/render_failed" ]; then
    err "pg_restore could not read the whole dump, the database was not changed"
    exit 1
fi
echo "[restore] database restored"
