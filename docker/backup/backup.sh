#!/bin/sh
# Postgres backup (+ media without S3), encryption, off-server delivery, rotation (task 7.4).
# DB connection - standard PGHOST/PGUSER/PGPASSWORD/PGDATABASE. Exit code 0 = everything configured was done.
# The password, passphrase and keys never get into the log (aws/gpg receive them via variables and stdin).
set -eu
umask 077

BACKUP_DIR="${BACKUP_DIR_IN_CONTAINER:-/backups}"
KEEP_DAILY="${BACKUP_KEEP_DAILY:-7}"
KEEP_WEEKLY="${BACKUP_KEEP_WEEKLY:-4}"
KEEP_MONTHLY="${BACKUP_KEEP_MONTHLY:-3}"
# Media archives are full copies of every photo, so fewer of them stay on this disk than dumps.
KEEP_MEDIA="${BACKUP_KEEP_MEDIA:-2}"
MEDIA_DIR="${BACKUP_MEDIA_DIR:-/media}"
PRIVATE_MEDIA_DIR="${BACKUP_PRIVATE_MEDIA_DIR:-/private_media}"
ROTATE="${BACKUP_ROTATE_SCRIPT:-/usr/local/bin/rotate.sh}"
PREFIX=autoforyou
MEDIA_PREFIX=autoforyou-media

log() { printf '%s [backup] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }
err() { printf '%s [backup] ERROR: %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >&2; }

for pair in "KEEP_DAILY=$KEEP_DAILY" "KEEP_WEEKLY=$KEEP_WEEKLY" "KEEP_MONTHLY=$KEEP_MONTHLY" "KEEP_MEDIA=$KEEP_MEDIA"; do
    case "${pair#*=}" in
        '' | *[!0-9]*) err "BACKUP_${pair%%=*} must be a number, got '${pair#*=}'"; exit 2 ;;
    esac
done
if [ "$KEEP_DAILY" -lt 1 ]; then
    err "BACKUP_KEEP_DAILY must be at least 1 (otherwise the new copy would be deleted at once)"
    exit 2
fi
if [ "$KEEP_MEDIA" -lt 1 ]; then
    err "BACKUP_KEEP_MEDIA must be at least 1 (otherwise the new archive would be deleted at once)"
    exit 2
fi
case "$BACKUP_DIR" in
    /?*) ;;
    *) err "BACKUP_DIR_IN_CONTAINER must be an absolute path"; exit 2 ;;
esac

mkdir -p "$BACKUP_DIR"
# The host directory may belong to the deploy user: chmod on someone else's directory fails - not an error.
chmod 700 "$BACKUP_DIR" 2> /dev/null || log "warning: could not chmod 700 $BACKUP_DIR (other owner); files stay 600"
stamp=$(date '+%Y-%m-%d_%H%M')
work="$BACKUP_DIR/.tmp.$$"
if ! mkdir -p "$work"; then
    err "no write access to $BACKUP_DIR (owner: $(stat -c '%u:%g' "$BACKUP_DIR" 2> /dev/null || echo '?')). Needs DAC_OVERRIDE"
    exit 1
fi
# shellcheck disable=SC2329,SC2317  # cleanup is called indirectly, via trap EXIT
cleanup() { rm -rf "$work"; }
trap cleanup EXIT
trap 'err "interrupted by signal"; exit 1' INT TERM

dump_name="${PREFIX}_${stamp}.dump"
media_name="${MEDIA_PREFIX}_${stamp}.tar.gz"
failed=0

# ─── 1. Database dump ──────────────────────────────────────────────────────
log "pg_dump -> $dump_name (database ${PGDATABASE:-?} on ${PGHOST:-?})"
if ! pg_dump -Fc -Z 6 -f "$work/$dump_name"; then
    err "pg_dump failed, backup not created (old copies left untouched)"
    exit 1
fi
if ! pg_restore --list "$work/$dump_name" > /dev/null; then
    err "pg_restore --list check failed: the dump is corrupted, backup not created (old copies left untouched)"
    exit 1
fi
mv "$work/$dump_name" "$BACKUP_DIR/$dump_name"
(cd "$BACKUP_DIR" && sha256sum "$dump_name" > "$work/$dump_name.sha256" && mv "$work/$dump_name.sha256" "$dump_name.sha256")
log "dump ready: $dump_name ($(wc -c < "$BACKUP_DIR/$dump_name") bytes), checksum written"

# ─── 2. Media files (only if stored in volumes, not in S3) ─────────────────
have_media=0
tar_dirs=""
if [ -z "${S3_BUCKET_NAME:-}" ] && [ -d "$MEDIA_DIR" ]; then
    tar_dirs="$tar_dirs $(basename "$MEDIA_DIR")"
else
    log "media not archived: ad photos are in S3 (S3_BUCKET_NAME is set) or $MEDIA_DIR is unavailable"
fi
if [ -z "${PRIVATE_S3_BUCKET_NAME:-}" ] && [ -d "$PRIVATE_MEDIA_DIR" ]; then
    tar_dirs="$tar_dirs $(basename "$PRIVATE_MEDIA_DIR")"
else
    log "private media not archived: PRIVATE_S3_BUCKET_NAME is set or $PRIVATE_MEDIA_DIR is unavailable"
fi
if [ -n "$tar_dirs" ]; then
    # The archive is built from the parent of the directories: media/... and private_media/... inside.
    parent=$(dirname "$MEDIA_DIR")
    # shellcheck disable=SC2086  # tar_dirs is a list of directory names without spaces
    if tar -czf "$work/$media_name" -C "$parent" $tar_dirs && tar -tzf "$work/$media_name" > /dev/null; then
        mv "$work/$media_name" "$BACKUP_DIR/$media_name"
        (cd "$BACKUP_DIR" && sha256sum "$media_name" > "$work/$media_name.sha256" && mv "$work/$media_name.sha256" "$media_name.sha256")
        have_media=1
        log "media archive ready: $media_name (directories:$tar_dirs)"
    else
        err "could not create the media archive; the DB dump is kept"
        failed=1
    fi
fi

# An emptied or half-lost volume still gives a valid archive, only a much smaller one. The largest older archive
# is then kept, on this night and the next ones: it may be the last copy with all the photos.
protected_media=""
if [ "$have_media" -eq 1 ]; then
    largest=0
    # shellcheck disable=SC2012  # names are filtered by sed with a strict pattern
    for f in $(ls -1 "$BACKUP_DIR" | sed -n "/^${MEDIA_PREFIX}_[0-9-]*_[0-9]*\\.tar\\.gz\$/p" | { grep -vxF "$media_name" || true; }); do
        size=$(wc -c < "$BACKUP_DIR/$f")
        if [ "$size" -gt "$largest" ]; then largest=$size; protected_media=$f; fi
    done
    if [ $(($(wc -c < "$BACKUP_DIR/$media_name") * 2)) -lt "$largest" ]; then
        log "WARNING: $media_name is less than half the size of $protected_media, which is kept: check the media volumes, delete it by hand if the loss is intended"
    else
        protected_media=""
    fi
fi

# ─── 3. Local rotation (only after a successful new dump) ──────────────────
rotate_local() {
    # Labels of all our files -> deletion plan -> delete the files with these labels.
    # shellcheck disable=SC2012  # names are filtered by sed with a strict pattern
    stamps=$(ls -1 "$BACKUP_DIR" | sed -n -e "s/^${PREFIX}_\\([0-9-]*_[0-9]*\\)\\.dump\$/\\1/p" -e "s/^${MEDIA_PREFIX}_\\([0-9-]*_[0-9]*\\)\\.tar\\.gz\$/\\1/p" | sort -u)
    to_delete=$(printf '%s\n' "$stamps" | "$ROTATE" plan "$KEEP_DAILY" "$KEEP_WEEKLY" "$KEEP_MONTHLY") || return 1
    # No new media archive in this run: the last existing one is not deleted.
    keep_media=""
    if [ "$have_media" -eq 0 ]; then
        # shellcheck disable=SC2012  # names are filtered by sed with a strict pattern
        keep_media=$(ls -1 "$BACKUP_DIR" | sed -n "s/^${MEDIA_PREFIX}_\\([0-9-]*_[0-9]*\\)\\.tar\\.gz\$/\\1/p" | sort | tail -n 1)
    fi
    for s in $to_delete; do
        rm -f "$BACKUP_DIR/${PREFIX}_${s}.dump" "$BACKUP_DIR/${PREFIX}_${s}.dump.sha256"
        if [ "$s" = "$keep_media" ] || [ "${MEDIA_PREFIX}_${s}.tar.gz" = "$protected_media" ]; then
            log "rotation: media archive $s kept"
        else
            rm -f "$BACKUP_DIR/${MEDIA_PREFIX}_${s}.tar.gz" "$BACKUP_DIR/${MEDIA_PREFIX}_${s}.tar.gz.sha256"
        fi
        log "rotation: copy $s deleted"
    done
}
if ! rotate_local; then
    err "local rotation failed"
    failed=1
fi

# ─── 4. Off-server copy (encrypted BEFORE sending) ─────────────────────────
# 1 = nothing is owed to the storage: it is not configured, or this run has sent everything.
offsite_ok=1
[ -z "${BACKUP_S3_BUCKET:-}" ] || offsite_ok=0
if [ -n "${BACKUP_S3_BUCKET:-}" ]; then
    if [ -z "${BACKUP_ENCRYPTION_PASSPHRASE:-}" ]; then
        err "BACKUP_S3_BUCKET is set, but encryption is not configured (no BACKUP_ENCRYPTION_PASSPHRASE): off-server delivery not done, no data left the server"
        failed=1
    elif [ -z "${BACKUP_S3_ACCESS_KEY_ID:-}" ] || [ -z "${BACKUP_S3_SECRET_ACCESS_KEY:-}" ]; then
        err "BACKUP_S3_BUCKET is set, but there is no BACKUP_S3_ACCESS_KEY_ID / BACKUP_S3_SECRET_ACCESS_KEY: off-server delivery not done"
        failed=1
    else
        AWS_ACCESS_KEY_ID="$BACKUP_S3_ACCESS_KEY_ID"
        AWS_SECRET_ACCESS_KEY="$BACKUP_S3_SECRET_ACCESS_KEY"
        AWS_DEFAULT_REGION="${BACKUP_S3_REGION:-auto}"
        # R2 and some S3-compatible storages do not accept the extra checksums of aws-cli v2 by default.
        AWS_REQUEST_CHECKSUM_CALCULATION=when_required
        AWS_RESPONSE_CHECKSUM_VALIDATION=when_required
        export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION AWS_REQUEST_CHECKSUM_CALCULATION AWS_RESPONSE_CHECKSUM_VALIDATION
        remote_prefix="${BACKUP_S3_PREFIX:-autoforyou/}"
        case "$remote_prefix" in */) ;; *) remote_prefix="$remote_prefix/" ;; esac
        remote_base="s3://${BACKUP_S3_BUCKET}/${remote_prefix}"

        aws_s3() {
            if [ -n "${BACKUP_S3_ENDPOINT_URL:-}" ]; then
                aws --endpoint-url "$BACKUP_S3_ENDPOINT_URL" s3 "$@"
            else
                aws s3 "$@"
            fi
        }

        upload() {  # $1 - file in BACKUP_DIR
            enc="$work/$1.gpg"
            if ! printf '%s' "$BACKUP_ENCRYPTION_PASSPHRASE" | gpg --batch --yes --quiet --no-symkey-cache --pinentry-mode loopback \
                    --passphrase-fd 0 --symmetric --cipher-algo AES256 -o "$enc" "$BACKUP_DIR/$1"; then
                err "gpg encryption failed for $1, file not sent"
                return 1
            fi
            if ! aws_s3 cp --only-show-errors "$enc" "${remote_base}$1.gpg"; then
                err "sending $1.gpg to storage failed (check BACKUP_S3_* and access to the bucket)"
                rm -f "$enc"
                return 1
            fi
            rm -f "$enc"
            log "sent off-server (encrypted AES256): $1.gpg"
        }

        remote_ok=1
        upload "$dump_name" || remote_ok=0
        if [ "$have_media" -eq 1 ]; then upload "$media_name" || remote_ok=0; fi

        offsite_ok="$remote_ok"
        if [ "$remote_ok" -eq 1 ]; then
            # Rotation in storage: only after a successful send of the new dump.
            if listing=$(aws_s3 ls "$remote_base" 2>&1); then
                r_stamps=$(printf '%s\n' "$listing" | awk '{print $NF}' \
                    | sed -n -e "s/^${PREFIX}_\\([0-9-]*_[0-9]*\\)\\.dump\\.gpg\$/\\1/p" -e "s/^${MEDIA_PREFIX}_\\([0-9-]*_[0-9]*\\)\\.tar\\.gz\\.gpg\$/\\1/p" | sort -u)
                r_delete=$(printf '%s\n' "$r_stamps" | "$ROTATE" plan "$KEEP_DAILY" "$KEEP_WEEKLY" "$KEEP_MONTHLY") || r_delete=""
                for s in $r_delete; do
                    aws_s3 rm --only-show-errors "${remote_base}${PREFIX}_${s}.dump.gpg" || { err "could not delete old copy $s in storage"; failed=1; }
                    aws_s3 rm --only-show-errors "${remote_base}${MEDIA_PREFIX}_${s}.tar.gz.gpg" > /dev/null 2>&1 || true
                    log "storage rotation: copy $s deleted"
                done
            else
                err "could not list files in storage, storage rotation skipped"
                failed=1
            fi
        else
            failed=1
        fi
    fi
else
    log "off-server copy not configured (BACKUP_S3_BUCKET is empty): copies are kept only on this server"
fi

# ─── Local media archives: only the newest BACKUP_KEEP_MEDIA ──────────────
# Only after this run's archive passed its check and, if a storage is configured, reached it.
if [ "$have_media" -eq 1 ] && [ "$offsite_ok" -eq 1 ]; then
    # shellcheck disable=SC2012  # names are filtered by sed with a strict pattern
    old_media=$(ls -1 "$BACKUP_DIR" | sed -n "/^${MEDIA_PREFIX}_[0-9-]*_[0-9]*\\.tar\\.gz\$/p" \
        | { grep -vxF -e "$media_name" -e "$protected_media" || true; } | sort -r | tail -n +"$KEEP_MEDIA")
    for f in $old_media; do
        rm -f "$BACKUP_DIR/$f" "$BACKUP_DIR/$f.sha256"
        log "media archive $f deleted (BACKUP_KEEP_MEDIA=$KEEP_MEDIA)"
    done
fi

# ─── 5. Success marker for the healthcheck ─────────────────────────────────
if [ "$failed" -eq 0 ]; then
    date '+%Y-%m-%d %H:%M:%S' > "$work/.last_success"
    mv "$work/.last_success" "$BACKUP_DIR/.last_success"
    # Copy for the watchdog (9.34): celery_worker reads this volume, never the dumps themselves.
    status_dir="${BACKUP_STATUS_DIR:-/backup_status}"
    if [ -d "$status_dir" ]; then
        { cp -p "$BACKUP_DIR/.last_success" "$status_dir/last_success" && chmod 644 "$status_dir/last_success"; } \
            || err "watchdog marker was not written to $status_dir"
    fi
    log "done"
    # Signal to the watchdog service (9.55): if the ping does not arrive in time, an alert comes.
    if [ -n "${BACKUP_HEARTBEAT_URL:-}" ]; then
        curl -fs -m 10 --retry 2 -o /dev/null "$BACKUP_HEARTBEAT_URL" || err "backup watchdog service did not respond"
    fi
    exit 0
fi
err "backup not fully completed (see errors above); success marker not updated"
exit 1
