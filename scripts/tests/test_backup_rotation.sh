#!/usr/bin/env bash
# Tests of rotation and safe behavior of backup.sh (task 7.4). No Docker or network: pg_dump/aws are stubs.
# Run: ./scripts/tests/test_backup_rotation.sh   Exit code 0 = all checks passed.
# shellcheck disable=SC2015,SC2016  # A && B || C in checks is intentional; single quotes are stub texts
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
ROTATE="$ROOT/docker/backup/rotate.sh"
BACKUP="$ROOT/docker/backup/backup.sh"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fails=0

ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fails=$((fails + 1)); }
check() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (expected: $2 | got: $3)"; fi; }

# ── 1. Rotation: 40 days in a row, 7/4/3 ─────────────────────────────────────
# The expectation is computed independently (GNU date), not by the same code as in rotate.sh.
base=2026-03-01   # 1st day of the month
stamps=""
for i in $(seq 0 39); do
    stamps="$stamps$(date -u -d "$base + $i days" +%Y-%m-%d)_0330"$'\n'
done
today=$(date -u -d "$base + 39 days" +%Y-%m-%d)
expected_keep=""
n=0
for i in $(seq 39 -1 0); do
    d=$(date -u -d "$base + $i days" +%Y-%m-%d)
    [ $n -lt 7 ] && { expected_keep="$expected_keep$d"$'\n'; n=$((n + 1)); }
done
n=0
for i in $(seq 39 -1 0); do
    d=$(date -u -d "$base + $i days" +%Y-%m-%d)
    if [ "$(date -u -d "$d" +%u)" = 7 ] && [ $n -lt 4 ]; then expected_keep="$expected_keep$d"$'\n'; n=$((n + 1)); fi
done
n=0
for i in $(seq 39 -1 0); do
    d=$(date -u -d "$base + $i days" +%Y-%m-%d)
    if [ "${d:8:2}" = 01 ] && [ $n -lt 3 ]; then expected_keep="$expected_keep$d"$'\n'; n=$((n + 1)); fi
done
expected_keep=$(printf '%s' "$expected_keep" | sort -u)
deleted=$(printf '%s' "$stamps" | "$ROTATE" plan 7 4 3 | sort)
kept=$(comm -23 <(printf '%s' "$stamps" | sort) <(printf '%s\n' "$deleted") | cut -c1-10 | sort -u)
check "rotation of 40 days at 7/4/3 keeps exactly the expected dates" "$expected_keep" "$kept"
check "the date of today's (newest) copy is kept ($today)" "$today" "$(printf '%s\n' "$kept" | tail -n 1)"

# Several copies per day: the latest one is kept; junk lines are ignored.
out=$(printf '%s\n' 2026-05-02_0100 2026-05-02_0330 2026-05-02_1200 junk 'x.dump' | "$ROTATE" plan 7 4 3 | sort)
check "of three copies in one day the latest is kept, junk is not touched" $'2026-05-02_0100\n2026-05-02_0330' "$out"

# Invalid arguments.
if printf '' | "$ROTATE" plan 7 x 3 2> /dev/null; then bad "a non-numeric period must give an error"; else ok "a non-numeric period gives an error"; fi

# ── 2. backup.sh with stubs ──────────────────────────────────────────────────
mkdir -p "$TMP/bin"
cat > "$TMP/bin/pg_restore" <<'MOCK'
#!/bin/sh
exit 0
MOCK
cat > "$TMP/bin/aws" <<'MOCK'
#!/bin/sh
echo "aws $*" >> "$MOCK_AWS_LOG"
exit 0
MOCK
chmod +x "$TMP/bin/pg_restore" "$TMP/bin/aws"
printf '#!/bin/sh\necho DUMPDATA > "${2:-}"\n' > /dev/null

make_pg_dump_ok() {
    cat > "$TMP/bin/pg_dump" <<'MOCK'
#!/bin/sh
# pg_dump -Fc -Z 6 -f FILE
while [ "$#" -gt 0 ]; do [ "$1" = "-f" ] && { echo DUMPDATA > "$2"; exit 0; }; shift; done
exit 1
MOCK
    chmod +x "$TMP/bin/pg_dump"
}
make_pg_dump_fail() {
    printf '#!/bin/sh\necho "pg_dump: connection refused" >&2\nexit 1\n' > "$TMP/bin/pg_dump"
    chmod +x "$TMP/bin/pg_dump"
}

run_backup() {  # prints the log, the exit code goes to RC
    set +e
    PATH="$TMP/bin:$PATH" BACKUP_DIR_IN_CONTAINER="$TMP/backups" BACKUP_MEDIA_DIR="$TMP/data/media" \
        BACKUP_PRIVATE_MEDIA_DIR="$TMP/data/private_media" BACKUP_ROTATE_SCRIPT="$ROTATE" \
        MOCK_AWS_LOG="$TMP/aws.log" "$@" sh "$BACKUP" > "$TMP/out.log" 2>&1
    RC=$?
    set -e
}

mkdir -p "$TMP/data/media" "$TMP/data/private_media" "$TMP/backups"
echo photo > "$TMP/data/media/a.jpg"
chmod 700 "$TMP/backups"

# 2a. the dump failed -> code != 0, old files intact, no temporary files.
for d in 2026-01-01 2026-01-02 2026-01-03; do : > "$TMP/backups/autoforyou_${d}_0330.dump"; done
make_pg_dump_fail
run_backup env BACKUP_KEEP_DAILY=1 BACKUP_KEEP_WEEKLY=0 BACKUP_KEEP_MONTHLY=0
check "failed pg_dump -> code 1" 1 "$RC"
check "failed pg_dump -> no old copy deleted" 3 "$(find "$TMP/backups" -name 'autoforyou_*.dump' | wc -l | tr -d ' ')"
check "failed pg_dump -> no temporary directories" 0 "$(find "$TMP/backups" -name '.tmp.*' | wc -l | tr -d ' ')"
grep -q "old copies left untouched" "$TMP/out.log" && ok "the log explains that old copies are untouched" || bad "no explanation in the log"

# 2b. successful dump: file + sha256 + permissions, rotation deletes the old one, success marker.
make_pg_dump_ok
run_backup env BACKUP_KEEP_DAILY=1 BACKUP_KEEP_WEEKLY=0 BACKUP_KEEP_MONTHLY=0
check "successful backup -> code 0" 0 "$RC"
new=$(find "$TMP/backups" -name 'autoforyou_*.dump' -newer "$TMP/bin/pg_dump" | head -n 1)
[ -n "$new" ] && ok "new dump created: $(basename "$new")" || bad "new dump not created"
check "one dump left (old ones deleted after the successful new one)" 1 "$(find "$TMP/backups" -name 'autoforyou_*.dump' | wc -l | tr -d ' ')"
[ -f "$new.sha256" ] && ok "checksum created" || bad "no .sha256"
(cd "$TMP/backups" && sha256sum -c "$(basename "$new").sha256" > /dev/null) && ok "sha256 matches" || bad "sha256 does not match"
# On NTFS (Git Bash) chmod has no effect - we check permissions only where the file system keeps them.
probe="$TMP/probe"; : > "$probe"; chmod 600 "$probe"
if [ "$(stat -c %a "$probe")" = 600 ]; then
    check "dump file permissions 600" 600 "$(stat -c %a "$new")"
    check "directory permissions 700" 700 "$(stat -c %a "$TMP/backups")"
else
    echo "skip - 600/700 permissions (file system does not support chmod; checked in CI and in the container)"
fi
[ -f "$TMP/backups/.last_success" ] && ok "marker .last_success written" || bad "no .last_success"
mkdir "$TMP/status"
run_backup env BACKUP_STATUS_DIR="$TMP/status"
[ -f "$TMP/status/last_success" ] && ok "watchdog marker copied" || bad "no watchdog marker"
# cp refuses to write into the status volume: the backup itself stays successful and says why.
printf '#!/bin/sh\ncase "$*" in *status-broken*) exit 1 ;; esac\nexec "%s" "$@"\n' "$(command -v cp)" > "$TMP/bin/cp"
chmod +x "$TMP/bin/cp"
mkdir "$TMP/status-broken"
run_backup env BACKUP_STATUS_DIR="$TMP/status-broken"
check "a failed write of the watchdog marker does not spoil the backup" 0 "$RC"
grep -q "watchdog marker was not written" "$TMP/out.log" && ok "the marker write failure is visible in the log" || bad "the marker write failure is not in the log"
rm -f "$TMP/bin/cp"
ls "$TMP"/backups/autoforyou-media_*.tar.gz > /dev/null 2>&1 && ok "media archive created (S3 not set)" || bad "no media archive"

# 2c. S3_BUCKET_NAME is set -> media are not archived, the log gives the reason.
rm -f "$TMP"/backups/autoforyou-media_*
run_backup env S3_BUCKET_NAME=b PRIVATE_S3_BUCKET_NAME=p
check "with S3 code 0" 0 "$RC"
check "with S3 no media archive is created" 0 "$(find "$TMP/backups" -name 'autoforyou-media_*' | wc -l | tr -d ' ')"
grep -q "media not archived" "$TMP/out.log" && ok "the log says why there is no media archive" || bad "no explanation about S3"

# 2d. bucket without passphrase -> code != 0, aws not called, success marker not updated.
rm -f "$TMP/aws.log" "$TMP/backups/.last_success"
run_backup env BACKUP_S3_BUCKET=bk BACKUP_S3_ACCESS_KEY_ID=k BACKUP_S3_SECRET_ACCESS_KEY=s BACKUP_ENCRYPTION_PASSPHRASE=
check "bucket without passphrase -> code 1" 1 "$RC"
grep -q "encryption is not configured" "$TMP/out.log" && ok "in the log: encryption is not configured" || bad "no message about encryption"
[ ! -e "$TMP/aws.log" ] && ok "aws was not called, no data left the server" || bad "aws was called without encryption"
[ ! -f "$TMP/backups/.last_success" ] && ok "marker .last_success not updated after the error" || bad "marker .last_success updated after the error"

# 2e. successful sending: only *.gpg go outside, no secrets in the log, marker updated.
cat > "$TMP/bin/gpg" <<'MOCK'
#!/bin/sh
# gpg stub: reads the passphrase from stdin (like the real --passphrase-fd 0) and writes "ciphertext" to -o.
out=""
while [ "$#" -gt 0 ]; do [ "$1" = "-o" ] && { out="$2"; shift; }; shift; done
cat > /dev/null
echo ENCRYPTED > "$out"
MOCK
chmod +x "$TMP/bin/gpg"
rm -f "$TMP/aws.log" "$TMP/backups/.last_success"
run_backup env BACKUP_S3_BUCKET=bk BACKUP_S3_ENDPOINT_URL=http://s3.invalid BACKUP_S3_ACCESS_KEY_ID=KEYID-ZZ-111     BACKUP_S3_SECRET_ACCESS_KEY=SECRET-ZZ-222 BACKUP_ENCRYPTION_PASSPHRASE=PASS-ZZ-333
check "successful sending -> code 0" 0 "$RC"
[ -f "$TMP/backups/.last_success" ] && ok "after successful sending the marker is written" || bad "no marker after successful sending"
uploads=$(grep -c ' cp ' "$TMP/aws.log" || true)
[ "$uploads" -ge 2 ] && ok "dump and media archive sent ($uploads cp)" || bad "expected >= 2 cp calls, got $uploads"
if grep ' cp ' "$TMP/aws.log" | grep -Evq '\.gpg [^ ]*\.gpg$'; then bad "cp without .gpg in source or destination"; else ok "all cp: source and destination are *.gpg"; fi
if grep -Eq '\.(dump|tar\.gz)( |$)' "$TMP/aws.log"; then bad "aws calls contain an unencrypted .dump/.tar.gz"; else ok "no .dump/.tar.gz without .gpg in aws calls"; fi
if grep -q 'PASS-ZZ-333\|SECRET-ZZ-222\|KEYID-ZZ-111' "$TMP/out.log" "$TMP/aws.log"; then bad "passphrase or keys got into the log"; else ok "no passphrase or keys in the logs"; fi

# 2f. no new media archive (media in S3) -> the last old archive is kept, the others are rotated out.
find "$TMP/backups" -name 'autoforyou*' -delete
for d in 2026-01-01 2026-01-02 2026-01-03; do
    : > "$TMP/backups/autoforyou_${d}_0330.dump"; echo m > "$TMP/backups/autoforyou-media_${d}_0330.tar.gz"
done
run_backup env S3_BUCKET_NAME=b PRIVATE_S3_BUCKET_NAME=p BACKUP_KEEP_DAILY=1 BACKUP_KEEP_WEEKLY=0 BACKUP_KEEP_MONTHLY=0
check "rotation without a new media archive -> code 0" 0 "$RC"
check "only the last old media archive is left" "autoforyou-media_2026-01-03_0330.tar.gz" "$(cd "$TMP/backups" && ls autoforyou-media_*.tar.gz)"

# 2g. media archives: only the newest BACKUP_KEEP_MEDIA stay, and only once the newer one is safe.
seed_media() {
    find "$TMP/backups" -name 'autoforyou*' -delete
    for d in 2026-01-01 2026-01-02 2026-01-03; do
        echo m > "$TMP/backups/autoforyou-media_${d}_0330.tar.gz"; echo s > "$TMP/backups/autoforyou-media_${d}_0330.tar.gz.sha256"
    done
}
media_count() { find "$TMP/backups" -name "autoforyou-media_*.tar.gz$1" | wc -l | tr -d ' '; }

seed_media
run_backup env
check "by default two media archives stay" 2 "$(media_count '')"
check "their checksums go with them" 2 "$(media_count .sha256)"
[ -f "$TMP/backups/autoforyou-media_2026-01-03_0330.tar.gz" ] && ok "the older one that stays is the latest" || bad "the latest older archive was deleted"

seed_media
run_backup env BACKUP_KEEP_MEDIA=1
check "BACKUP_KEEP_MEDIA=1 leaves only the new archive" 1 "$(media_count '')"

seed_media
run_backup env BACKUP_KEEP_MEDIA=1 BACKUP_S3_BUCKET=bk BACKUP_S3_ACCESS_KEY_ID=k BACKUP_S3_SECRET_ACCESS_KEY=s BACKUP_ENCRYPTION_PASSPHRASE=
check "off-site copy not done -> no media archive deleted" 4 "$(media_count '')"

seed_media
printf '#!/bin/sh\nexit 1\n' > "$TMP/bin/aws"
run_backup env BACKUP_KEEP_MEDIA=1 BACKUP_S3_BUCKET=bk BACKUP_S3_ACCESS_KEY_ID=k BACKUP_S3_SECRET_ACCESS_KEY=s BACKUP_ENCRYPTION_PASSPHRASE=p
check "off-site sending failed -> no media archive deleted" 4 "$(media_count '')"
printf '#!/bin/sh\nexit 0\n' > "$TMP/bin/aws"
run_backup env BACKUP_KEEP_MEDIA=1 BACKUP_S3_BUCKET=bk BACKUP_S3_ACCESS_KEY_ID=k BACKUP_S3_SECRET_ACCESS_KEY=s BACKUP_ENCRYPTION_PASSPHRASE=p
check "off-site sending succeeded -> older archives deleted" 1 "$(media_count '')"

seed_media
printf '#!/bin/sh\nexit 1\n' > "$TMP/bin/tar"; chmod +x "$TMP/bin/tar"
run_backup env BACKUP_KEEP_MEDIA=1
check "new archive not created -> old ones stay" 3 "$(media_count '')"
rm -f "$TMP/bin/tar"

run_backup env BACKUP_KEEP_MEDIA=0
check "BACKUP_KEEP_MEDIA=0 is refused" 2 "$RC"

# 2h. a new archive much smaller than an older one (an emptied volume): the large one survives both rotations.
seed_media
head -c 100000 /dev/urandom > "$TMP/backups/autoforyou-media_2026-01-01_0330.tar.gz"
run_backup env BACKUP_KEEP_MEDIA=1
check "much smaller new archive -> the large old one is kept" "2 0" "$(media_count '') $RC"
[ -f "$TMP/backups/autoforyou-media_2026-01-01_0330.tar.gz" ] && ok "the kept one is the large one" || bad "the large archive was deleted"
grep -q "WARNING: .*less than half" "$TMP/out.log" && ok "the log warns about the shrunken archive" || bad "no warning in the log"
: > "$TMP/backups/autoforyou_2026-01-01_0330.dump"
run_backup env BACKUP_KEEP_DAILY=1 BACKUP_KEEP_WEEKLY=0 BACKUP_KEEP_MONTHLY=0
[ -f "$TMP/backups/autoforyou-media_2026-01-01_0330.tar.gz" ] && ok "the rotation of dumps keeps it too" || bad "the dump rotation deleted the large archive"

# ── 3. Ping to the watchdog service (9.55) ───────────────────────────────────
make_curl() {  # $1 - exit code of the stub
    printf '#!/bin/sh\necho "curl $*" >> "$MOCK_CURL_LOG"\nexit %s\n' "$1" > "$TMP/bin/curl"
    chmod +x "$TMP/bin/curl"
}
CURL_LOG="$TMP/curl.log"
curl_calls() { if [ -f "$CURL_LOG" ]; then grep -c 'https://hc.example/secret' "$CURL_LOG"; else echo 0; fi; }

make_curl 0
make_pg_dump_ok
run_backup env MOCK_CURL_LOG="$CURL_LOG" BACKUP_HEARTBEAT_URL=https://hc.example/secret
check "successful backup -> code 0 and one ping" "0 1" "$RC $(curl_calls)"

rm -f "$CURL_LOG"
run_backup env MOCK_CURL_LOG="$CURL_LOG" BACKUP_HEARTBEAT_URL=
check "empty address -> no ping" "0 0" "$RC $(curl_calls)"

make_pg_dump_fail
run_backup env MOCK_CURL_LOG="$CURL_LOG" BACKUP_HEARTBEAT_URL=https://hc.example/secret
check "failed backup -> code 1 and no ping" "1 0" "$RC $(curl_calls)"

make_curl 7
make_pg_dump_ok
run_backup env MOCK_CURL_LOG="$CURL_LOG" BACKUP_HEARTBEAT_URL=https://hc.example/secret
check "watchdog failure does not spoil the backup" 0 "$RC"
grep -q "backup watchdog service did not respond" "$TMP/out.log" && ok "watchdog failure is written to the log" || bad "watchdog failure is not in the log"
grep -q "hc.example" "$TMP/out.log" && bad "watchdog address got into the log" || ok "no watchdog address in the log"

if [ "$fails" -ne 0 ]; then echo "Failed checks: $fails"; exit 1; fi
echo "All checks passed"
