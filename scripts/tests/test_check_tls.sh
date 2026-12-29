#!/usr/bin/env bash
# Tests of scripts/check-tls.sh (task 10.20). No network: `openssl s_client` and curl are stubs in PATH,
# the certificate is real, and its expiry is checked by the real `openssl x509`.
# Run: ./scripts/tests/test_check_tls.sh   Exit code 0 = all checks passed.
# shellcheck disable=SC2016  # single quotes are stub texts
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fails=0

ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fails=$((fails + 1)); }
check() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (expected: $2 | got: $3)"; fi; }
contains() { if grep -qF -- "$3" <<< "$2"; then ok "$1"; else bad "$1 (no '$3' in: $(head -c 300 <<< "$2"))"; fi; }
lacks() { if grep -qF -- "$3" <<< "$2"; then bad "$1 (found '$3')"; else ok "$1"; fi; }

unset MSYS_NO_PATHCONV  # check-infra.sh sets it, and native openssl then cannot open /tmp paths
REAL_OPENSSL=$(command -v openssl)
# Certificate valid for 30 days. MSYS2_ARG_CONV_EXCL: Git Bash otherwise rewrites /CN=... into a path.
MSYS2_ARG_CONV_EXCL=/CN= "$REAL_OPENSSL" req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=shop.test \
    -keyout "$TMP/key.pem" -out "$TMP/cert.pem" 2> /dev/null

BIN="$TMP/bin"
mkdir -p "$BIN"
#   STUB_HANDSHAKE_FAIL=1 - s_client fails, STUB_CURL_FAIL=1 - the watchdog does not respond.
cat > "$BIN/openssl" <<MOCK
#!/bin/sh
if [ "\$1" = s_client ]; then
    echo "\$*" >> "$TMP/s_client.log"
    [ "\${STUB_HANDSHAKE_FAIL:-0}" = 1 ] && exit 1
    cat "$TMP/cert.pem"
    exit 0
fi
exec "$REAL_OPENSSL" "\$@"
MOCK
cat > "$BIN/curl" <<MOCK
#!/bin/sh
for last; do :; done
echo "\$last" >> "$TMP/curl.log"
[ "\${STUB_CURL_FAIL:-0}" = 1 ] && exit 22
exit 0
MOCK
chmod +x "$BIN/openssl" "$BIN/curl"

printf 'DOMAIN=shop.test\nTLS_MODE=letsencrypt\nTLS_HEARTBEAT_URL="https://watch.test/secret-id"\r\n' > "$TMP/site.env"

run() { # run <name> <expected code> [VAR=value ...]
    local name="$1" want="$2"
    shift 2
    local out code
    rm -f "$TMP/curl.log" "$TMP/s_client.log"
    set +e
    out=$(env -u DOMAIN -u TLS_MODE -u TLS_ALERT_DAYS -u TLS_CHECK_CONNECT -u TLS_HEARTBEAT_URL \
        PATH="$BIN:$PATH" ENV_FILE="$TMP/site.env" "$@" "$ROOT/scripts/check-tls.sh" 2>&1)
    code=$?
    set -e
    LAST_OUT="$out"
    PINGED=$(cat "$TMP/curl.log" 2> /dev/null || true)
    CONNECTED=$(cat "$TMP/s_client.log" 2> /dev/null || true)
    check "$name: exit code" "$want" "$code"
}

run "fresh certificate" 0
check "fresh: ping to the address from the env file" "https://watch.test/secret-id" "$PINGED"
contains "fresh: connection to DOMAIN:443" "$CONNECTED" "-connect shop.test:443"
contains "fresh: name and chain check" "$CONNECTED" "-verify_hostname shop.test -verify_return_error"

run "expires before the threshold" 1 TLS_ALERT_DAYS=60
check "expires: no ping" "" "$PINGED"
contains "expires: reason" "$LAST_OUT" "in less than 60 days"

run "certificate check error" 1 STUB_HANDSHAKE_FAIL=1
check "check error: no ping" "" "$PINGED"

run "watchdog does not respond" 1 STUB_CURL_FAIL=1
lacks "watchdog does not respond: the secret address is not printed" "$LAST_OUT" "secret-id"

run "own connection address" 0 TLS_CHECK_CONNECT=127.0.0.1:443
contains "own address: connection" "$CONNECTED" "-connect 127.0.0.1:443"

run "no watchdog address" 0 ENV_FILE="$TMP/none.env" DOMAIN=shop.test
contains "no watchdog address: warning" "$LAST_OUT" "TLS_HEARTBEAT_URL is not set"

run "TLS_MODE=off" 0 TLS_MODE=off
check "TLS_MODE=off: no connection" "" "$CONNECTED"

run "no DOMAIN" 2 ENV_FILE="$TMP/none.env"
run "threshold is not a number" 2 TLS_ALERT_DAYS=two

[ "$fails" = 0 ] || { echo "Failed: $fails"; exit 1; }
echo "All checks passed."
