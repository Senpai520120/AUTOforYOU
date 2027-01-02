#!/bin/sh
# nginx configuration from .env (task 7.1). Run from the entrypoint in docker-compose.yml
# (via `.`, not via /docker-entrypoint.d, so it does not depend on the execute bit on Windows).
# Selects server blocks by TLS_MODE, builds CSP and HSTS, generates certificates
# (selfsigned and the temporary one for the first letsencrypt start). Any settings error stops it.
set -eu
SRC="${NGINX_SRC:-/nginx-src}"
GEN="${NGINX_GEN:-/etc/nginx/generated}"
CONF_OUT="${NGINX_CONF_OUT:-/etc/nginx/conf.d/default.conf}"

NL="$(printf '\nx')"; NL="${NL%x}"
CR="$(printf '\r')"

fail() { echo "[afy-nginx] ERROR: $*" >&2; exit 1; }
need_chars() { # name value regex
    # grep checks line by line: a multi-line value (newline) is rejected in advance.
    case "$2" in *"$NL"*|*"$CR"*) fail "value $1 contains a line break";; esac
    printf '%s\n' "$2" | grep -Eq "$3" || fail "value $1 contains invalid characters or has a wrong format"
}

# The image's nginx.conf has its own http-level access_log (full client IP, query string, User-Agent). nginx adds
# such directives up instead of replacing them, so it would log personal data next to our anonymized main_anon.
MAIN_CONF="${NGINX_MAIN_CONF:-/etc/nginx/nginx.conf}"
if [ -f "$MAIN_CONF" ] && grep -Eq '^[[:space:]]*access_log[[:space:]]' "$MAIN_CONF"; then
    sed -i '/^[[:space:]]*access_log[[:space:]]/d' "$MAIN_CONF" || fail "could not remove access_log from $MAIN_CONF"
fi

DOMAIN="${DOMAIN:-}"
[ -n "$DOMAIN" ] || fail "DOMAIN is not set (.env)"
need_chars DOMAIN "$DOMAIN" '^[A-Za-z0-9.-]+$'
TLS_MODE="${TLS_MODE:-off}"
case "$TLS_MODE" in off|selfsigned|letsencrypt|external) ;; *) fail "TLS_MODE=$TLS_MODE is not supported (off, selfsigned, letsencrypt, external)";; esac

NGINX_MAX_BODY_SIZE="${NGINX_MAX_BODY_SIZE:-20M}"
need_chars NGINX_MAX_BODY_SIZE "$NGINX_MAX_BODY_SIZE" '^[0-9]+[kKmMgG]?$'
NGINX_AUTH_RATE="${NGINX_AUTH_RATE:-20r/m}"
need_chars NGINX_AUTH_RATE "$NGINX_AUTH_RATE" '^[0-9]+r/[ms]$'
NGINX_PAGES_RATE="${NGINX_PAGES_RATE:-10r/s}"
need_chars NGINX_PAGES_RATE "$NGINX_PAGES_RATE" '^[0-9]+r/[ms]$'
NGINX_API_RATE="${NGINX_API_RATE:-30r/s}"
need_chars NGINX_API_RATE "$NGINX_API_RATE" '^[0-9]+r/[ms]$'
INTERNAL_HOST="${INTERNAL_HOST:-nginx}"
need_chars INTERNAL_HOST "$INTERNAL_HOST" '^[A-Za-z0-9.-]+$'

SERVER_NAMES="$DOMAIN"
DOMAIN_WWW="${DOMAIN_WWW:-false}"

# ─── CSP: base policy + *_EXTRA from .env (provider domains are not in the code, except Turnstile) ──
# Only tokens of the form https://host[:port] are allowed in *_EXTRA: no `*` and no bare `https:`.
for v in CSP_SCRIPT_SRC_EXTRA CSP_CONNECT_SRC_EXTRA CSP_FRAME_SRC_EXTRA CSP_IMG_SRC_EXTRA; do
    eval "val=\${$v:-}"
    need_chars "$v" "$val" '^[A-Za-z0-9 :/.-]*$'
    for tok in $val; do
        printf '%s\n' "$tok" | grep -Eq '^https://[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:[0-9]+)?$' \
            || fail "$v: only values of the form https://host[:port] are allowed, got '$tok'"
    done
done
join() { # base-value extra
    if [ -z "$1" ]; then printf '%s' "$2"; elif [ -n "$2" ]; then printf '%s %s' "$1" "$2"; else printf '%s' "$1"; fi
}
CSP_SCRIPT_SRC_EXTRA="${CSP_SCRIPT_SRC_EXTRA:-}"
CSP_FRAME_SRC_EXTRA="${CSP_FRAME_SRC_EXTRA:-}"
CSP_CONNECT_SRC_EXTRA="${CSP_CONNECT_SRC_EXTRA:-}"
CSP_IMG_SRC_EXTRA="${CSP_IMG_SRC_EXTRA:-}"
# Cloudflare Turnstile (CAPTCHA_PROVIDER=turnstile): the widget script and iframe are added automatically.
if [ "$(printf '%s' "${CAPTCHA_PROVIDER:-}" | tr 'A-Z' 'a-z')" = "turnstile" ]; then
    CSP_SCRIPT_SRC_EXTRA="$(join "$CSP_SCRIPT_SRC_EXTRA" "https://challenges.cloudflare.com")"
    CSP_FRAME_SRC_EXTRA="$(join "$CSP_FRAME_SRC_EXTRA" "https://challenges.cloudflare.com")"
fi
# Web analytics (task 3.5): domains are added only when an ID of the correct format is set
# (the same pattern as in core/analytics.py). Without an ID or with a broken value there are no domains.
case "${GA4_MEASUREMENT_ID:-}${CLOUDFLARE_ANALYTICS_TOKEN:-}${POSTHOG_PROJECT_KEY:-}" in *"$NL"*|*"$CR"*) fail "GA4_MEASUREMENT_ID/CLOUDFLARE_ANALYTICS_TOKEN/POSTHOG_PROJECT_KEY contain a line break";; esac
if printf '%s\n' "${GA4_MEASUREMENT_ID:-}" | grep -Eq '^G-[A-Z0-9]{4,20}$'; then
    CSP_SCRIPT_SRC_EXTRA="$(join "$CSP_SCRIPT_SRC_EXTRA" "https://www.googletagmanager.com")"
    CSP_CONNECT_SRC_EXTRA="$(join "$CSP_CONNECT_SRC_EXTRA" "https://www.googletagmanager.com https://www.google-analytics.com https://*.google-analytics.com https://*.analytics.google.com")"
fi
if printf '%s\n' "${CLOUDFLARE_ANALYTICS_TOKEN:-}" | grep -Eq '^[A-Za-z0-9]{16,64}$'; then
    CSP_SCRIPT_SRC_EXTRA="$(join "$CSP_SCRIPT_SRC_EXTRA" "https://static.cloudflareinsights.com")"
    CSP_CONNECT_SRC_EXTRA="$(join "$CSP_CONNECT_SRC_EXTRA" "https://cloudflareinsights.com")"
fi
# PostHog is bundled with the site (no script-src): it only sends to the EU cloud.
if printf '%s\n' "${POSTHOG_PROJECT_KEY:-}" | grep -Eq '^phc_[A-Za-z0-9]{20,64}$'; then
    CSP_CONNECT_SRC_EXTRA="$(join "$CSP_CONNECT_SRC_EXTRA" "https://eu.i.posthog.com")"
fi
CSP_VALUE="default-src 'self'"
CSP_VALUE="$CSP_VALUE; script-src $(join "'self' 'unsafe-inline'" "$CSP_SCRIPT_SRC_EXTRA")"
CSP_VALUE="$CSP_VALUE; style-src 'self' 'unsafe-inline'"
CSP_VALUE="$CSP_VALUE; img-src $(join "'self' data: blob: https:" "$CSP_IMG_SRC_EXTRA")"
CSP_VALUE="$CSP_VALUE; font-src 'self' data:"
CSP_VALUE="$CSP_VALUE; connect-src $(join "'self'" "$CSP_CONNECT_SRC_EXTRA")"
if [ -n "$CSP_FRAME_SRC_EXTRA" ]; then CSP_VALUE="$CSP_VALUE; frame-src 'self' $CSP_FRAME_SRC_EXTRA"; fi
CSP_VALUE="$CSP_VALUE; frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self' https://www.liqpay.ua"
CSP_HEADER_NAME="Content-Security-Policy"
if [ "${CSP_REPORT_ONLY:-false}" = "true" ]; then CSP_HEADER_NAME="Content-Security-Policy-Report-Only"; fi

# ─── HSTS (only over https; preload and subdomains by flags, 01-S18) ──────────
HSTS_MAX_AGE="${HSTS_MAX_AGE:-31536000}"
need_chars HSTS_MAX_AGE "$HSTS_MAX_AGE" '^[0-9]+$'
HSTS_VALUE="max-age=$HSTS_MAX_AGE"
if [ "${HSTS_INCLUDE_SUBDOMAINS:-false}" = "true" ]; then HSTS_VALUE="$HSTS_VALUE; includeSubDomains"; fi
if [ "${HSTS_PRELOAD:-false}" = "true" ]; then HSTS_VALUE="$HSTS_VALUE; preload"; fi
if [ "$HSTS_MAX_AGE" = "0" ]; then HSTS_VALUE=""; fi

# ─── Trusted proxies (external mode) ──────────────────────────────────────────
# X-Forwarded-Proto and real_ip are trusted only from addresses in TRUSTED_PROXY_IPS (and Cloudflare ranges
# when CLOUDFLARE_PROXY=true). Otherwise any client would spoof the scheme, and limit_req would be shared.
TRUSTED_LIST=""
if [ "$TLS_MODE" = "external" ]; then
    for ip in $(printf '%s' "${TRUSTED_PROXY_IPS:-}" | tr ',' ' '); do
        need_chars TRUSTED_PROXY_IPS "$ip" '^[0-9a-fA-F:./]+$'
        TRUSTED_LIST="$TRUSTED_LIST $ip"
    done
    if [ -z "$TRUSTED_LIST" ] && [ "${CLOUDFLARE_PROXY:-false}" != "true" ]; then
        fail "TLS_MODE=external requires TRUSTED_PROXY_IPS (balancer addresses, CIDR allowed) or CLOUDFLARE_PROXY=true"
    fi
fi

# ─── Cloudflare: ranges only from the verified list ───────────────────────────
CF_RANGES=""
if [ "${CLOUDFLARE_PROXY:-false}" = "true" ]; then
    CF_FILE="$SRC/cloudflare-ips.conf"
    if [ ! -s "$CF_FILE" ] || ! grep -q '^set_real_ip_from ' "$CF_FILE"; then
        fail "CLOUDFLARE_PROXY=true, but $CF_FILE is empty or missing. Run scripts/update-cloudflare-ips.sh"
    fi
    if grep -Ev '^(set_real_ip_from [0-9a-fA-F:./]+;|#.*|[[:space:]]*)$' "$CF_FILE" >/dev/null; then
        fail "cloudflare-ips.conf contains lines other than set_real_ip_from and comments"
    fi
    CF_RANGES="$(grep '^set_real_ip_from ' "$CF_FILE" | sed 's/^set_real_ip_from //; s/;$//')"
    # CF-Connecting-IP is accepted only from Cloudflare: a balancer reachable bypassing Cloudflare
    # could otherwise inject any IP (bypassing ADMIN_ALLOWED_IPS, limit_req and login locks).
    if [ -n "$TRUSTED_LIST" ]; then
        fail "CLOUDFLARE_PROXY=true and TRUSTED_PROXY_IPS together are not supported: keep only one of them"
    fi
    if [ "$TLS_MODE" = "off" ]; then
        echo "[afy-nginx] WARNING: CLOUDFLARE_PROXY=true with TLS_MODE=off - the server gets http (no HSTS). In production: external or letsencrypt" >&2
    fi
fi

mkdir -p "$GEN"
rm -f "$GEN"/*

# Scheme map for the backend: behind an external balancer we take its X-Forwarded-Proto (only http/https
# and only from a trusted address), otherwise the scheme of our own connection.
if [ "$TLS_MODE" = "external" ]; then
    {
        echo 'geo $realip_remote_addr $trusted_proxy {'
        echo '    default 0;'
        for ip in $TRUSTED_LIST $CF_RANGES; do echo "    $ip 1;"; done
        echo '}'
        echo 'map "$trusted_proxy:$http_x_forwarded_proto" $forwarded_proto {'
        echo '    default     $scheme;'
        echo '    "1:https"   https;'
        echo '    "1:http"    http;'
        echo '}'
    } > "$GEN/proto-map.conf"
else
    cat > "$GEN/proto-map.conf" <<MAP
map \$scheme \$forwarded_proto {
    default  \$scheme;
}
MAP
fi
cat > "$GEN/hsts-map.conf" <<MAP
map \$forwarded_proto \$hsts_value {
    default  "";
    https    "$HSTS_VALUE";
}
MAP

# ─── real_ip: the client's real IP only from trusted addresses ────────────────
if [ "${CLOUDFLARE_PROXY:-false}" = "true" ]; then
    {
        for ip in $CF_RANGES; do echo "set_real_ip_from $ip;"; done
        echo "real_ip_header CF-Connecting-IP;"
        echo "real_ip_recursive off;"
    } > "$GEN/real-ip.conf"
elif [ -n "$TRUSTED_LIST" ]; then
    {
        for ip in $TRUSTED_LIST; do echo "set_real_ip_from $ip;"; done
        echo "real_ip_header X-Forwarded-For;"
        echo "real_ip_recursive on;"
    } > "$GEN/real-ip.conf"
else
    : > "$GEN/real-ip.conf"
fi

# ─── Admin: list of allowed IPs (C10). Empty = open (only limit_req applies) ──
: > "$GEN/admin-access.conf"
if [ -n "${ADMIN_ALLOWED_IPS:-}" ]; then
    for ip in $(printf '%s' "$ADMIN_ALLOWED_IPS" | tr ',' ' '); do
        need_chars ADMIN_ALLOWED_IPS "$ip" '^[0-9a-fA-F:./]+$'
        echo "allow $ip;" >> "$GEN/admin-access.conf"
    done
    echo "deny all;" >> "$GEN/admin-access.conf"
else
    echo "[afy-nginx] WARNING: ADMIN_ALLOWED_IPS is empty, /admin/ is open to the internet (only limit_req protects it)." >&2
fi

# ─── Certificates ──────────────────────────────────────────────────────────────
make_cert() { # directory days
    command -v openssl >/dev/null 2>&1 || apk add --no-cache openssl >/dev/null 2>&1 \
        || fail "openssl is needed for a self-signed certificate (image without openssl and without apk access)"
    mkdir -p "$1"
    openssl req -x509 -nodes -newkey rsa:2048 -days "$2" -subj "/CN=$DOMAIN" \
        -addext "subjectAltName=DNS:$DOMAIN,DNS:www.$DOMAIN" \
        -keyout "$1/privkey.pem" -out "$1/fullchain.pem" >/dev/null 2>&1 || fail "could not create the certificate"
}
SSL_CERT_DIR=""
case "$TLS_MODE" in
    selfsigned)
        SSL_CERT_DIR=/etc/nginx/selfsigned
        if [ ! -s "$SSL_CERT_DIR/fullchain.pem" ]; then make_cert "$SSL_CERT_DIR" 365; fi
        ;;
    letsencrypt)
        SSL_CERT_DIR="/etc/letsencrypt/live/$DOMAIN"
        if [ ! -s "$SSL_CERT_DIR/fullchain.pem" ]; then
            make_cert "$SSL_CERT_DIR" 30
            : > "$SSL_CERT_DIR/.dummy"   # marker of the temporary certificate for scripts/init-letsencrypt.sh
        fi
        # nginx reads the certificate once: we reread it every 6 hours (certbot renews every 12).
        # deploy.sh renders the templates again in the running container: one such loop is enough.
        if [ "${NGINX_RENDER_ONLY:-0}" != 1 ]; then
            ( while :; do sleep 21600; nginx -s reload >/dev/null 2>&1 || true; done ) &
        fi
        ;;
esac

# ─── www -> main domain (DOMAIN_WWW=true): 301 ─────────────────────────────────
: > "$GEN/www-redirect.conf"
if [ "$DOMAIN_WWW" = "true" ]; then
    if [ "$TLS_MODE" = "off" ] || [ "$TLS_MODE" = "external" ]; then
        cat > "$GEN/www-redirect.conf" <<WWW
server {
    listen 80;
    server_name www.$DOMAIN;
    return 301 \$forwarded_proto://$DOMAIN\$request_uri;
}
WWW
    else
        cat > "$GEN/www-redirect.conf" <<WWW
server {
    listen 443 ssl;
    http2 on;
    server_name www.$DOMAIN;
    ssl_certificate     $SSL_CERT_DIR/fullchain.pem;
    ssl_certificate_key $SSL_CERT_DIR/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    return 301 https://$DOMAIN\$request_uri;
}
WWW
    fi
fi

# ─── Template rendering (envsubst with a whitelist: nginx variables such as $host are not touched) ──
export DOMAIN SERVER_NAMES TLS_MODE NGINX_MAX_BODY_SIZE NGINX_AUTH_RATE NGINX_PAGES_RATE NGINX_API_RATE INTERNAL_HOST \
       CSP_VALUE CSP_HEADER_NAME SSL_CERT_DIR
VARS='${DOMAIN} ${SERVER_NAMES} ${NGINX_MAX_BODY_SIZE} ${NGINX_AUTH_RATE} ${NGINX_PAGES_RATE} ${NGINX_API_RATE} ${INTERNAL_HOST} ${CSP_VALUE} ${CSP_HEADER_NAME} ${SSL_CERT_DIR}'
render() { envsubst "$VARS" < "$SRC/templates/$1.template" > "$2"; }

render default.conf "$CONF_OUT"
render security-headers.conf "$GEN/security-headers.conf"
render security-headers-media.conf "$GEN/security-headers-media.conf"
render media-location.conf "$GEN/media-location.conf"
render locations.conf "$GEN/locations.conf"
if [ "$TLS_MODE" = "off" ] || [ "$TLS_MODE" = "external" ]; then
    render server-http.conf "$GEN/server-http.conf"
    printf 'include %s/server-http.conf;\ninclude %s/www-redirect.conf;\n' "$GEN" "$GEN" > "$GEN/active-servers.conf"
else
    render server-redirect.conf "$GEN/server-redirect.conf"
    render server-https.conf "$GEN/server-https.conf"
    printf 'include %s/server-redirect.conf;\ninclude %s/server-https.conf;\ninclude %s/www-redirect.conf;\n' \
        "$GEN" "$GEN" "$GEN" > "$GEN/active-servers.conf"
fi
echo "[afy-nginx] TLS_MODE=$TLS_MODE, DOMAIN=$DOMAIN, CSP=$CSP_HEADER_NAME"
