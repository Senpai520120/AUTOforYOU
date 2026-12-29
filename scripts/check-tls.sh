#!/usr/bin/env bash
# TLS certificate expiry of the site (task 10.20): ./scripts/check-tls.sh
# Opens a connection to DOMAIN, checks the chain, name and remaining validity. Codes: 0 - normal,
# 1 - the certificate expires or fails the check, or the watchdog did not respond; 2 - configuration error.
# Alerting is a "dead man's switch", like the backup one: TLS_HEARTBEAT_URL is pinged only on success,
# and the watchdog itself reports a missing ping. Run from cron daily (docs/RUNBOOK.md, section 7).
# Variables: from the environment, else from ENV_FILE (default .env): DOMAIN, TLS_MODE, TLS_ALERT_DAYS,
# TLS_CHECK_CONNECT (address:port instead of DOMAIN:443, e.g. behind a proxy), TLS_HEARTBEAT_URL.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
env_file="${ENV_FILE:-.env}"

# One line from the env file, without executing it; quotes and CR are stripped.
setting() { # $1 = name, $2 = value from the environment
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
# 14: Let's Encrypt renews earlier, so only a broken renewal reaches this threshold.
days="${days:-14}"

if [ "$tls_mode" = "off" ]; then
    echo "TLS_MODE=off: nothing to check."
    exit 0
fi
if [ -z "$domain" ] || [ "$domain" = "localhost" ]; then
    echo "ERROR: DOMAIN is not set (in $env_file)." >&2
    exit 2
fi
if ! [[ "$days" =~ ^[1-9][0-9]*$ ]]; then
    echo "ERROR: TLS_ALERT_DAYS must be an integer greater than 0, got: $days" >&2
    exit 2
fi
connect="${connect:-$domain:443}"

if ! session=$(timeout 30 openssl s_client -connect "$connect" -servername "$domain" \
        -verify_hostname "$domain" -verify_return_error < /dev/null 2> /dev/null); then
    echo "PROBLEM: TLS for $domain ($connect) is not installed or the certificate failed the check." >&2
    exit 1
fi
if ! end=$(openssl x509 -noout -enddate <<< "$session" 2> /dev/null); then
    echo "PROBLEM: $connect did not present a certificate." >&2
    exit 1
fi
if ! openssl x509 -noout -checkend $((days * 86400)) <<< "$session" > /dev/null; then
    echo "PROBLEM: certificate $domain expires in less than $days days. (${end#notAfter=})." >&2
    exit 1
fi
echo "Certificate $domain is fine, valid until ${end#notAfter=}."

if [ -z "$url" ]; then
    echo "WARNING: TLS_HEARTBEAT_URL is not set - nobody will be told about certificate expiry."
elif ! curl -fs -m 10 --retry 2 -o /dev/null "$url"; then
    # The URL is secret: never print it.
    echo "PROBLEM: the TLS watchdog service did not respond." >&2
    exit 1
fi
