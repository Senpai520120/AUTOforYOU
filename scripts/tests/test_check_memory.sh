#!/usr/bin/env bash
# Tests of scripts/check-memory.sh (task 7.7a). No Docker: docker is a stub in PATH.
# Run: ./scripts/tests/test_check_memory.sh   Exit code 0 = all checks passed.
# shellcheck disable=SC2015,SC2016  # A && B || C in checks is intentional; single quotes are stub texts
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fails=0

ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fails=$((fails + 1)); }
check() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (expected: $2 | got: $3)"; fi; }
contains() { if grep -qF -- "$3" <<< "$2"; then ok "$1"; else bad "$1 (no '$3' in: $(head -c 300 <<< "$2"))"; fi; }

BIN="$TMP/bin"
mkdir -p "$BIN"
# Stub: two containers. The state is set by STUB_* variables.
#   STUB_WEB_USED - web usage (docker stats format), STUB_WEB_OOM - OOMKilled web,
#   STUB_NO_CONTAINERS=1 - compose ps -q is empty, STUB_WEB_LIMIT - HostConfig.Memory of web (bytes).
cat > "$BIN/docker" <<'MOCK'
#!/bin/sh
case "$1" in
    compose)
        [ "${STUB_NO_CONTAINERS:-0}" = 1 ] && exit 0
        echo aaaaaaaaaaaa1111
        echo bbbbbbbbbbbb2222
        ;;
    stats)
        echo "aaaaaaaaaaaa|${STUB_WEB_USED:-100MiB} / 640MiB"
        echo "bbbbbbbbbbbb|50MiB / 256MiB"
        ;;
    inspect)
        for last; do :; done
        case "$last" in
            aaaaaaaaaaaa1111) echo "${STUB_WEB_LIMIT:-671088640}|${STUB_WEB_OOM:-false}|web" ;;
            bbbbbbbbbbbb2222) echo "268435456|false|worker" ;;
        esac
        ;;
esac
MOCK
chmod +x "$BIN/docker"

run() { # run <name> <expected code> [VAR=value ...]
    local name="$1" want="$2"
    shift 2
    local out code
    set +e
    out=$(cd "$TMP" && env -u MEM_ALERT_PERCENT PATH="$BIN:$PATH" ENV_FILE="$TMP/none.env" "$@" "$ROOT/scripts/check-memory.sh" 2>&1)
    code=$?
    set -e
    LAST_OUT="$out"
    check "$name: exit code" "$want" "$code"
}

run "normal (16% and 20%)" 0
contains "normal: table with services" "$LAST_OUT" "web"
contains "normal: hint about the total" "$LAST_OUT" "all containers within 85%"

run "exceeded at the default threshold (600 of 640 MiB = 94%)" 1 STUB_WEB_USED=600MiB
contains "exceeded: marked in the table" "$LAST_OUT" "EXCEEDED"

run "exactly at the threshold is not exceeded (85% at threshold 85)" 0 STUB_WEB_USED=544MiB
run "threshold from environment: 50% at 330 MiB (51%) -> exceeded" 1 STUB_WEB_USED=330MiB MEM_ALERT_PERCENT=50
run "threshold from environment: 90% at 600 MiB (94%) -> exceeded" 1 STUB_WEB_USED=600MiB MEM_ALERT_PERCENT=90
run "threshold from environment: 99% at 600 MiB (94%) -> normal" 0 STUB_WEB_USED=600MiB MEM_ALERT_PERCENT=99

printf 'MEM_ALERT_PERCENT=40\n' > "$TMP/low.env"
run "threshold from ENV_FILE (40%) at 330 MiB (51%) -> exceeded" 1 STUB_WEB_USED=330MiB ENV_FILE="$TMP/low.env"

run "OOMKilled at low memory -> error" 1 STUB_WEB_OOM=true
contains "OOM: marked in the table" "$LAST_OUT" "OOMKilled"

run "gibibytes in stats are parsed (1GiB > 640 MiB)" 1 STUB_WEB_USED=1GiB
run "container without mem_limit: percentages not computed, code 0" 0 STUB_WEB_LIMIT=0
contains "no limit: mark" "$LAST_OUT" "no mem_limit"

run "invalid threshold -> code 2" 2 MEM_ALERT_PERCENT=abc
run "threshold 0 -> code 2" 2 MEM_ALERT_PERCENT=0
run "threshold 101 -> code 2" 2 MEM_ALERT_PERCENT=101
run "stack not running -> code 2" 2 STUB_NO_CONTAINERS=1

if [ "$fails" -gt 0 ]; then
    echo "Failed checks: $fails"
    exit 1
fi
echo "All checks passed."
