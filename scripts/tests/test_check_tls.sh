#!/usr/bin/env bash
# Тесты scripts/check-tls.sh (задача 10.20). Без сети: `openssl s_client` и curl - заглушки в PATH,
# сертификат настоящий, и его срок проверяет настоящий `openssl x509`.
# Запуск: ./scripts/tests/test_check_tls.sh   Код возврата 0 = все проверки прошли.
# shellcheck disable=SC2016  # одинарные кавычки - тексты заглушек
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fails=0

ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fails=$((fails + 1)); }
check() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (ожидалось: $2 | получено: $3)"; fi; }
contains() { if grep -qF -- "$3" <<< "$2"; then ok "$1"; else bad "$1 (нет '$3' в: $(head -c 300 <<< "$2"))"; fi; }
lacks() { if grep -qF -- "$3" <<< "$2"; then bad "$1 (есть '$3')"; else ok "$1"; fi; }

unset MSYS_NO_PATHCONV  # check-infra.sh sets it, and native openssl then cannot open /tmp paths
REAL_OPENSSL=$(command -v openssl)
# Сертификат на 30 дней. MSYS2_ARG_CONV_EXCL: Git Bash иначе переписывает /CN=... в путь.
MSYS2_ARG_CONV_EXCL=/CN= "$REAL_OPENSSL" req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=shop.test \
    -keyout "$TMP/key.pem" -out "$TMP/cert.pem" 2> /dev/null

BIN="$TMP/bin"
mkdir -p "$BIN"
#   STUB_HANDSHAKE_FAIL=1 - s_client завершается ошибкой, STUB_CURL_FAIL=1 - сторож не отвечает.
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

run() { # run <имя> <ожидаемый код> [VAR=значение ...]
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
    check "$name: код возврата" "$want" "$code"
}

run "свежий сертификат" 0
check "свежий: пинг по адресу из env-файла" "https://watch.test/secret-id" "$PINGED"
contains "свежий: соединение с DOMAIN:443" "$CONNECTED" "-connect shop.test:443"
contains "свежий: проверка имени и цепочки" "$CONNECTED" "-verify_hostname shop.test -verify_return_error"

run "истекает раньше порога" 1 TLS_ALERT_DAYS=60
check "истекает: без пинга" "" "$PINGED"
contains "истекает: причина" "$LAST_OUT" "меньше чем через 60 дн."

run "ошибка проверки сертификата" 1 STUB_HANDSHAKE_FAIL=1
check "ошибка проверки: без пинга" "" "$PINGED"

run "сторож не отвечает" 1 STUB_CURL_FAIL=1
lacks "сторож не отвечает: секретный адрес не печатается" "$LAST_OUT" "secret-id"

run "свой адрес соединения" 0 TLS_CHECK_CONNECT=127.0.0.1:443
contains "свой адрес: соединение" "$CONNECTED" "-connect 127.0.0.1:443"

run "без адреса сторожа" 0 ENV_FILE="$TMP/none.env" DOMAIN=shop.test
contains "без адреса сторожа: предупреждение" "$LAST_OUT" "TLS_HEARTBEAT_URL не задан"

run "TLS_MODE=off" 0 TLS_MODE=off
check "TLS_MODE=off: без соединения" "" "$CONNECTED"

run "без DOMAIN" 2 ENV_FILE="$TMP/none.env"
run "порог не число" 2 TLS_ALERT_DAYS=two

[ "$fails" = 0 ] || { echo "Провалено: $fails"; exit 1; }
echo "Все проверки прошли."
