#!/usr/bin/env bash
# Database (and media) restore from a backup (task 7.4).
#   ./scripts/restore.sh <file.dump|file.dump.gpg> [--media <archive.tar.gz>] [--yes]
# WIPES the working DB of this compose project (schema public is recreated). So the file is mandatory,
# confirmation is required (type the project name; --yes only for CI), and a safety dump is made first.
# To verify a backup WITHOUT risk to the working database, use ./scripts/backup-verify.sh.
# Non-standard compose run (CI): COMPOSE_CMD="docker compose -p name --env-file .env.e2e -f ...".
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash on Windows must not rewrite paths inside the container

usage() {
    echo "Usage: $0 <file.dump|file.dump.gpg> [--media <archive.tar.gz>] [--yes]" >&2
    exit 2
}

file=""
media=""
assume_yes=0
while [ "$#" -gt 0 ]; do
    case "$1" in
        --yes) assume_yes=1; shift ;;
        --media) [ "$#" -ge 2 ] || usage; media="$2"; shift 2 ;;
        -h | --help) usage ;;
        -*) echo "Unknown parameter: $1" >&2; usage ;;
        *) [ -z "$file" ] || usage; file="$1"; shift ;;
    esac
done
[ -n "$file" ] || usage

if [ ! -f "$file" ] || [ ! -r "$file" ]; then echo "ERROR: file not found or not readable: $file (backup directory is root 700: use sudo)" >&2; exit 2; fi
case "$file" in
    *.dump) mode=dump ;;
    *.dump.gpg) mode=dump-gpg ;;
    *) echo "ERROR: expected a *.dump or *.dump.gpg file, got: $file" >&2; exit 2 ;;
esac
if [ -n "$media" ]; then
    if [ ! -f "$media" ] || [ ! -r "$media" ]; then echo "ERROR: media archive not found: $media" >&2; exit 2; fi
    case "$media" in *.tar.gz) ;; *) echo "ERROR: media archive must be *.tar.gz" >&2; exit 2 ;; esac
    # Protection against escaping the volumes: inside only media/ and private_media/, no '..'.
    entries=$(tar -tzf "$media") || { echo "ERROR: media archive is corrupted: $media" >&2; exit 2; }
    if printf '%s\n' "$entries" | grep -Ev '^(media|private_media)(/|$)' > /dev/null || printf '%s\n' "$entries" | grep -F '..' > /dev/null; then
        echo "ERROR: the media archive has paths outside media/ and private_media/ or '..': restore cancelled" >&2
        exit 2
    fi
    # Symlinks and hardlinks in the archive are forbidden: unpacking could write outside the volumes.
    if tar -tvzf "$media" | grep -E '^[lh]' > /dev/null; then
        echo "ERROR: the media archive has symbolic or hard links: restore cancelled" >&2
        exit 2
    fi
fi

cd "$(dirname "${BASH_SOURCE[0]}")/.."
# shellcheck source=/dev/null  # scripts/lib-image-tag.sh: CI runs shellcheck without -x
. scripts/lib-image-tag.sh
read -r -a DC <<< "${COMPOSE_CMD:-docker compose}"

# Checksum: we compute it ourselves and compare with the first field of .sha256. No .sha256 - a warning.
for f in "$file" "$media"; do
    [ -n "$f" ] || continue
    if [ -f "$f.sha256" ]; then
        expected=$(cut -d' ' -f1 "$f.sha256" | head -n 1)
        actual=$(sha256sum "$f" | cut -d' ' -f1)
        if [ -z "$expected" ] || [ "$expected" != "$actual" ]; then
            echo "ERROR: checksum mismatch: $f" >&2; exit 2
        fi
        echo "Checksum matches: $f"
    else
        echo "WARNING: no $f.sha256 file, file integrity not verified" >&2
    fi
done

project=$("${DC[@]}" config --format json 2> /dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["name"])' 2> /dev/null) || project=""
[ -n "$project" ] || { echo "ERROR: could not determine the compose project name (docker compose config / python3). Nothing touched." >&2; exit 2; }
echo "The WORKING database of compose project '$project' will be OVERWRITTEN with data from: $file"
[ -z "$media" ] || echo "and media files from: $media (existing files with the same names will be replaced)"
if [ "$assume_yes" -ne 1 ]; then
    [ -t 0 ] || { echo "ERROR: no terminal for confirmation. Run interactively or add --yes." >&2; exit 2; }
    read -r -p "To confirm, type the project name ($project): " answer
    [ "$answer" = "$project" ] || { echo "Cancelled." >&2; exit 1; }
fi

echo "== 1/5 Stopping backend, celery_worker, celery_beat, bot"
"${DC[@]}" stop backend celery_worker celery_beat bot

echo "== 2/5 Safety dump of the current database (pre-restore_*.dump in the backup directory, kept)"
safety_name="pre-restore_$(date +%Y-%m-%d_%H%M%S).dump"
# shellcheck disable=SC2016  # variables are expanded inside the container, single quotes are intentional
"${DC[@]}" run --rm -T -e SAFETY_NAME="$safety_name" backup sh -c '
    set -eu; umask 077
    f="/backups/$SAFETY_NAME"
    # One command per line: set -e ignores a failure in the middle of an && chain.
    pg_dump -Fc -Z 6 -f "$f.part"
    pg_restore --list "$f.part" > /dev/null
    mv "$f.part" "$f"
    echo "safety dump: $f"
' || { echo "ERROR: safety dump not created, restore stopped (database not touched; services stopped: docker compose up -d)" >&2; exit 1; }

echo "== 3/5 Restoring the database"
if ! "${DC[@]}" run --rm -T backup /usr/local/bin/restore-inner.sh "$mode" < "$file"; then
    echo "ERROR: restore failed. Services are stopped; start them with: docker compose up -d" >&2
    echo "The safety dump made a moment ago is $safety_name in the backup directory (BACKUP_DIR, default ./backups)." >&2
    echo "If the data is wrong, bring it back with: ./scripts/restore.sh <BACKUP_DIR>/$safety_name" >&2
    exit 1
fi

if [ -n "$media" ]; then
    echo "== 4/5 Restoring media"
    "${DC[@]}" run --rm -T --no-deps --entrypoint tar backend --no-same-owner --no-overwrite-dir -xzf - -C /app < "$media"
else
    echo "== 4/5 Media not specified (--media), skipping"
fi

echo "== 5/5 Starting services and checking"
"${DC[@]}" up -d backend celery_worker celery_beat bot
"${DC[@]}" up -d --wait backend celery_worker celery_beat
"${DC[@]}" exec -T backend python manage.py check
echo "Done: database restored, backend is healthy (/healthz), manage.py check has no errors."
