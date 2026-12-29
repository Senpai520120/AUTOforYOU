#!/usr/bin/env bash
# Tests of restore-inner.sh with stubs of psql and pg_restore: what reaches the database and when it is committed.
# Run: ./scripts/tests/test_restore_inner.sh   Exit code 0 = all checks passed.
# shellcheck disable=SC2015,SC2016  # A && B || C in checks is intentional; single quotes are stub texts
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fails=0

ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fails=$((fails + 1)); }

mkdir -p "$TMP/bin"
cat > "$TMP/bin/pg_restore" <<'MOCK'
#!/bin/sh
case "$*" in
    *--list*) exit "${STUB_LIST_EXIT:-0}" ;;
esac
echo "-- DUMP BODY"
exit "${STUB_RESTORE_EXIT:-0}"
MOCK
cat > "$TMP/bin/psql" <<'MOCK'
#!/bin/sh
# The first call reads the schema (output is redirected to a file), the second one receives the restore script.
case "$*" in
    *" -o /dev/null "*) cat > "$STUB_SQL"; exit "${STUB_APPLY_EXIT:-0}" ;;
    *) cat > /dev/null; echo 'DROP SCHEMA public CASCADE;'; exit "${STUB_READ_EXIT:-0}" ;;
esac
MOCK
chmod +x "$TMP/bin/pg_restore" "$TMP/bin/psql"

run_restore() {  # the exit code goes to RC, what reached the database to $TMP/sql
    rm -f "$TMP/sql"
    set +e
    echo DUMP | env PATH="$TMP/bin:$PATH" STUB_SQL="$TMP/sql" PGDATABASE=x "$@" \
        sh "$ROOT/docker/backup/restore-inner.sh" dump > "$TMP/out.log" 2>&1
    RC=$?
    set -e
}

run_restore
[ "$RC" = 0 ] && ok "a good dump -> code 0" || bad "a good dump -> code $RC"
order=$(grep -n -e '^BEGIN;$' -e '^DROP SCHEMA' -e '^-- DUMP BODY$' -e '^COMMIT;$' "$TMP/sql" | cut -d: -f2 | tr '\n' ' ')
[ "$order" = "BEGIN; DROP SCHEMA public CASCADE; -- DUMP BODY COMMIT; " ] \
    && ok "begin, drop, dump, commit in one stream" || bad "wrong order: $order"

run_restore STUB_RESTORE_EXIT=1
[ "$RC" != 0 ] && ok "pg_restore failed midway -> error" || bad "pg_restore failed midway -> code 0"
grep -q '^COMMIT;' "$TMP/sql" && bad "COMMIT sent after a failed pg_restore" || ok "no COMMIT after a failed pg_restore"
grep -q "was not changed" "$TMP/out.log" && ok "the log says the database was not changed" || bad "no explanation in the log"

run_restore STUB_APPLY_EXIT=3
[ "$RC" != 0 ] && ok "psql failed -> error" || bad "psql failed -> code 0"

run_restore STUB_LIST_EXIT=1
[ "$RC" != 0 ] && [ ! -e "$TMP/sql" ] && ok "a broken dump drops nothing" || bad "a broken dump reached the database"

run_restore STUB_READ_EXIT=2
[ "$RC" != 0 ] && [ ! -e "$TMP/sql" ] && ok "unreadable schema -> nothing dropped" || bad "dropped without the schema read"

if [ "$fails" -ne 0 ]; then echo "Failed checks: $fails"; exit 1; fi
echo "All checks passed"
