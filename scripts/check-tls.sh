#!/usr/bin/env bash
# Срок TLS-сертификата сайта (задача 10.20): ./scripts/check-tls.sh
# Открывает соединение с DOMAIN и проверяет цепочку, имя и остаток срока. Коды: 0 - в норме,
# 1 - сертификат истекает/не проходит проверку или сторож не ответил, 2 - ошибка настройки.
# Оповещение - «мёртвая рука», как у бэкапа: TLS_HEARTBEAT_URL пингуется только при успехе, и сервис-сторож
# сам сообщает, что пинг пропал. Запускать из cron раз в сутки (docs/RUNBOOK.md, раздел 7).
# Переменные берутся из окружения, иначе из ENV_FILE (по умолчанию .env): DOMAIN, TLS_MODE, TLS_ALERT_DAYS,
# TLS_CHECK_CONNECT (адрес:порт вместо DOMAIN:443 - проверить свой сервер за прокси), TLS_HEARTBEAT_URL.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
env_file="${ENV_FILE:-.env}"

# Одна строка из env-файла без его выполнения; кавычки и CR снимаются.
setting() { # $1 = имя, $2 = значение из окружения
    if [ -n "$2" ] || [ ! -r "$env_file" ]; then
        printf '%s' "$2"
    else
        grep -E "^$1=" "$env_file" | tail -n 1 | cut -d= -f2- | tr -d '"'"'"' \r' || true
    fi
}

domain=$(setting DOMAIN "${DOMAIN:-}")
tls_mode=$(setting TLS_MODE "${TLS_MODE:-}")
days=$(setting TLS_ALERT_DAYS "${TLS_ALERT_DAYS:-}")
connect=$(setting TLS_CHECK_CONNECT "${TLS_CHECK_CONNECT:-}")
url=$(setting TLS_HEARTBEAT_URL "${TLS_HEARTBEAT_URL:-}")
# 14: Let's Encrypt продлевает раньше, значит до этого порога доходит только сломанное продление.
days="${days:-14}"

if [ "$tls_mode" = "off" ]; then
    echo "TLS_MODE=off: проверять нечего."
    exit 0
fi
if [ -z "$domain" ] || [ "$domain" = "localhost" ]; then
    echo "ОШИБКА: DOMAIN не задан (в $env_file)." >&2
    exit 2
fi
if ! [[ "$days" =~ ^[1-9][0-9]*$ ]]; then
    echo "ОШИБКА: TLS_ALERT_DAYS должен быть целым числом больше 0, получено: $days" >&2
    exit 2
fi
connect="${connect:-$domain:443}"

if ! session=$(timeout 30 openssl s_client -connect "$connect" -servername "$domain" \
        -verify_hostname "$domain" -verify_return_error < /dev/null 2> /dev/null); then
    echo "ПРОБЛЕМА: TLS к $domain ($connect) не установлен или сертификат не прошёл проверку (цепочка, имя, срок)." >&2
    exit 1
fi
if ! end=$(openssl x509 -noout -enddate <<< "$session" 2> /dev/null); then
    echo "ПРОБЛЕМА: $connect не отдал сертификат." >&2
    exit 1
fi
if ! openssl x509 -noout -checkend $((days * 86400)) <<< "$session" > /dev/null; then
    echo "ПРОБЛЕМА: сертификат $domain истекает меньше чем через $days дн. (${end#notAfter=})." >&2
    exit 1
fi
echo "Сертификат $domain в порядке, действует до ${end#notAfter=}."

if [ -z "$url" ]; then
    echo "ПРЕДУПРЕЖДЕНИЕ: TLS_HEARTBEAT_URL не задан - об истечении сертификата никто не сообщит."
elif ! curl -fs -m 10 --retry 2 -o /dev/null "$url"; then
    # The URL is secret: never print it.
    echo "ПРОБЛЕМА: сервис-сторож сертификата не ответил." >&2
    exit 1
fi
