#!/bin/sh
# Runs INSIDE the backup container by the command of scripts/restore.sh (task 7.4). Data comes via stdin.
#   restore-inner.sh dump        stdin = .dump      -> pg_restore into PGDATABASE (clean, if-exists, no-owner)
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

# The dump is checked before anything is wiped by --clean.
pg_restore --list "$work/dump" > /dev/null || { err "file is not a valid Postgres dump, database not touched"; exit 1; }
echo "[restore] pg_restore --clean --if-exists --single-transaction --no-owner into ${PGDATABASE:-?}"
pg_restore --clean --if-exists --single-transaction --no-owner --no-acl --exit-on-error -d "${PGDATABASE}" "$work/dump"
echo "[restore] database restored"
