#!/usr/bin/env bash
# CLOUDFLARE_PROXY echo test (task 7.1): which client IP nginx passes to the backend.
# Also, on the same stand: what the access and error logs hold and what the API limit refuses.
# The real nginx from nginx/templates + an echo backend (answers with the received XFF and X-Real-IP)
# in a separate Docker network; the client sends CF-Connecting-IP and a spoofed X-Forwarded-For.
# Run: ./scripts/tests/test_cloudflare_realip.sh   Needs Docker. Exit code 0 = all checks passed.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
IMAGE=nginx:1.31-alpine
NET=afy-cf-realip-test
SUBNET=172.31.250.0/24
CLIENT_IP=172.31.250.50
FAKE_IP=198.51.100.7
export MSYS_NO_PATHCONV=1   # Git Bash on Windows does not rewrite paths inside the container
fails=0

ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fails=$((fails + 1)); }
contains() { if grep -qF -- "$3" <<< "$2"; then ok "$1"; else bad "$1 (no '$3' in: $(head -c 300 <<< "$2"))"; fi; }
lacks() { if grep -qF -- "$3" <<< "$2"; then bad "$1 (found '$3' in: $(head -c 300 <<< "$2"))"; else ok "$1"; fi; }
hostpath() { if command -v cygpath > /dev/null; then cygpath -m "$1"; else printf '%s' "$1"; fi; }

TMP=$(mktemp -d "$ROOT/.cf-realip-test.XXXXXX")
cleanup() {
    docker rm -f afy-cf-nginx afy-cf-echo > /dev/null 2>&1 || true
    docker network rm "$NET" > /dev/null 2>&1 || true
    rm -rf "$TMP"
}
trap cleanup EXIT
cleanup_containers() { docker rm -f afy-cf-nginx afy-cf-echo > /dev/null 2>&1 || true; }

docker network rm "$NET" > /dev/null 2>&1 || true
docker network create --subnet "$SUBNET" "$NET" > /dev/null

# Echo backend: one container under the names backend and frontend (the template upstreams).
cat > "$TMP/echo.conf" <<'CONF'
server {
    listen 8000;
    listen 3000;
    default_type text/plain;
    location / { return 200 "xff=[$http_x_forwarded_for] real=[$http_x_real_ip]\n"; }
}
CONF

start_stack() { # $1 - contents of cloudflare-ips.conf ("" = no file), then nginx environment variables
    cleanup_containers
    docker run -d --name afy-cf-echo --network "$NET" --network-alias backend --network-alias frontend         -v "$(hostpath "$TMP/echo.conf"):/etc/nginx/conf.d/default.conf:ro" "$IMAGE" > /dev/null
    # Copy of nginx/: the ranges file is put next to the templates, as update-cloudflare-ips.sh creates it.
    rm -rf "$TMP/nginx"
    cp -r "$ROOT/nginx" "$TMP/nginx"
    rm -f "$TMP/nginx/cloudflare-ips.conf"
    [ -n "$1" ] && printf '%s
' "$1" > "$TMP/nginx/cloudflare-ips.conf"
    shift
    local envs=(-e DOMAIN=localhost -e TLS_MODE=external)
    for e in "$@"; do envs+=(-e "$e"); done
    docker run -d --name afy-cf-nginx --network "$NET" --network-alias nginx         -v "$(hostpath "$TMP/nginx"):/nginx-src:ro" "${envs[@]}"         --entrypoint /bin/sh "$IMAGE" -c '. /nginx-src/docker-entrypoint.d/15-afy-nginx-setup.sh && exec nginx -g "daemon off;"' > /dev/null
    for _ in $(seq 1 30); do
        [ "$(docker inspect -f '{{.State.Running}}' afy-cf-nginx 2> /dev/null)" = "false" ] && return 1
        docker exec afy-cf-nginx wget -qO- http://127.0.0.1/api/ping > /dev/null 2>&1 && return 0
        sleep 1
    done
    return 1
}

ask() { # path [XFF] - echo backend response to a client request from a fixed IP
    docker run --rm --network "$NET" --ip "$CLIENT_IP" "$IMAGE"         wget -qO- --header "CF-Connecting-IP: $FAKE_IP" --header "X-Forwarded-For: ${2:-203.0.113.9}" "http://nginx$1"
}

CF=CLOUDFLARE_PROXY=true

echo "# 1. Source in a Cloudflare range: the client IP is taken from CF-Connecting-IP"
if start_stack "set_real_ip_from $SUBNET;" "$CF"; then
    for path in /api/v1/echo /; do
        out=$(ask "$path")
        contains "$path: X-Forwarded-For = only CF-Connecting-IP" "$out" "xff=[$FAKE_IP] real="
        contains "$path: X-Real-IP = CF-Connecting-IP" "$out" "real=[$FAKE_IP]"
        lacks "$path: spoofed client X-Forwarded-For is not passed" "$out" "203.0.113.9"
    done
else
    bad "nginx did not start with a Cloudflare range: $(docker logs afy-cf-nginx 2>&1 | tail -5)"
fi

echo "# 2. Source outside Cloudflare ranges: CF-Connecting-IP is ignored (spoofing)"
if start_stack "set_real_ip_from 203.0.113.0/24;" "$CF"; then
    for path in /api/v1/echo /; do
        out=$(ask "$path")
        contains "$path: X-Forwarded-For = sender address" "$out" "xff=[$CLIENT_IP] real="
        contains "$path: X-Real-IP = sender address" "$out" "real=[$CLIENT_IP]"
        lacks "$path: CF-Connecting-IP is not accepted" "$out" "$FAKE_IP"
    done
else
    bad "nginx did not start with a foreign range: $(docker logs afy-cf-nginx 2>&1 | tail -5)"
fi

echo "# 3. CLOUDFLARE_PROXY=true without a range file: nginx does not start, with a clear error"
if start_stack "" "$CF"; then
    bad "nginx started without cloudflare-ips.conf"
else
    contains "the error text names the update script" "$(docker logs afy-cf-nginx 2>&1)" "update-cloudflare-ips.sh"
fi

echo "# 4. Foreign line in cloudflare-ips.conf: nginx does not start"
if start_stack "$(printf 'set_real_ip_from %s;
real_ip_header X-Forwarded-For;' "$SUBNET")" "$CF"; then
    bad "nginx started with a foreign directive in cloudflare-ips.conf"
else
    contains "the error text about foreign lines" "$(docker logs afy-cf-nginx 2>&1)" "other than set_real_ip_from"
fi

echo "# 5. CLOUDFLARE_PROXY=true together with TRUSTED_PROXY_IPS: nginx does not start (the load balancer would inject CF-Connecting-IP)"
if start_stack "set_real_ip_from 203.0.113.0/24;" "$CF" "TRUSTED_PROXY_IPS=$SUBNET"; then
    bad "nginx started with CLOUDFLARE_PROXY and TRUSTED_PROXY_IPS"
else
    contains "the error text about incompatibility" "$(docker logs afy-cf-nginx 2>&1)" "together are not supported"
fi

echo "# 6. Without Cloudflare, load balancer in TRUSTED_PROXY_IPS: the client IP is the last untrusted address of XFF"
if start_stack "" "TRUSTED_PROXY_IPS=$SUBNET"; then
    for path in /api/v1/echo /; do
        out=$(ask "$path" "6.6.6.6, 203.0.113.9")
        contains "$path: X-Forwarded-For = the load balancer's client" "$out" "xff=[203.0.113.9] real="
        lacks "$path: a client-injected XFF prefix is discarded" "$out" "6.6.6.6"
        lacks "$path: CF-Connecting-IP is not read without Cloudflare" "$out" "$FAKE_IP"
    done
else
    bad "nginx did not start with TRUSTED_PROXY_IPS: $(docker logs afy-cf-nginx 2>&1 | tail -5)"
fi

echo "# 7. Without Cloudflare, source outside TRUSTED_PROXY_IPS: the client's XFF is ignored"
if start_stack "" "TRUSTED_PROXY_IPS=10.0.0.0/8"; then
    out=$(ask /api/v1/echo "6.6.6.6")
    contains "API: X-Forwarded-For = sender address" "$out" "xff=[$CLIENT_IP] real="
    lacks "API: client XFF is not accepted" "$out" "6.6.6.6"
else
    bad "nginx did not start with a foreign TRUSTED_PROXY_IPS: $(docker logs afy-cf-nginx 2>&1 | tail -5)"
fi

echo "# 8. Access log: no query string and no full client IP (phone numbers are searched with ?search=)"
if start_stack "" "TRUSTED_PROXY_IPS=10.0.0.0/8"; then
    ask "/api/v1/broker/leads/?search=380671234567" > /dev/null
    sleep 1
    log=$(docker logs afy-cf-nginx 2>&1 | grep "/api/v1/broker/leads/" || true)
    contains "the request is logged" "$log" '"GET /api/v1/broker/leads/ HTTP/1.1" 200'
    check_lines=$(grep -c . <<< "$log" || true)
    if [ "$check_lines" = 1 ]; then ok "exactly one log line per request"; else bad "log lines per request: $check_lines"; fi
    lacks "no query string" "$log" "380671234567"
    lacks "no full client IP" "$log" "$CLIENT_IP"
else
    bad "nginx did not start: $(docker logs afy-cf-nginx 2>&1 | tail -5)"
fi

echo "# 9. API limit: 429 in JSON; LiqPay, Telegram and /healthz are never refused; the error log stays clean"
if start_stack "" "TRUSTED_PROXY_IPS=10.0.0.0/8" "NGINX_API_RATE=1r/m"; then
    out=$(docker run --rm --network "$NET" --ip "$CLIENT_IP" "$IMAGE" sh -c '
        i=0; while [ $i -lt 170 ]; do curl -s -o /dev/null "http://nginx/api/v1/echo?phone=380671234567"; i=$((i + 1)); done
        echo "api: $(curl -s -w " %{http_code}" "http://nginx/api/v1/echo?phone=380671234567")"
        for p in /api/v1/payments/liqpay/callback/ /api/v1/telegram/webhook/; do
            echo "$p $(curl -s -o /dev/null -w "%{http_code}" -X POST "http://nginx$p")"
        done
        echo "healthz $(curl -s -o /dev/null -w "%{http_code}" http://nginx/healthz)"
        curl -s -o /dev/null "http://nginx/static/missing.js?phone=380671234567"')
    contains "over the limit: JSON with 429" "$out" '"} 429'
    contains "LiqPay callback passes" "$out" "/api/v1/payments/liqpay/callback/ 200"
    contains "Telegram webhook passes" "$out" "/api/v1/telegram/webhook/ 200"
    contains "/healthz passes" "$out" "healthz 200"
    sleep 1
    log=$(docker logs afy-cf-nginx 2>&1)
    lacks "refusals and missing files: no query string in any log" "$log" "380671234567"
    lacks "refusals and missing files: no full client IP" "$log" "$CLIENT_IP"
else
    bad "nginx did not start with NGINX_API_RATE: $(docker logs afy-cf-nginx 2>&1 | tail -5)"
fi

if [ "$fails" -gt 0 ]; then
    echo "Failed checks: $fails"
    exit 1
fi
echo "All checks passed"
