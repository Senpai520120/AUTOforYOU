#!/bin/sh
# First-time Let's Encrypt certificate issuance (task 7.1). Run once after the first deploy:
#   ./scripts/init-letsencrypt.sh
# Needed in .env: DOMAIN, TLS_MODE=letsencrypt, LETSENCRYPT_EMAIL; optionally DOMAIN_WWW=true,
# LETSENCRYPT_STAGING=true (trial run without Let's Encrypt limits).
# Order: nginx starts with a temporary certificate (nginx creates it itself) -> certbot gets
# the real one via webroot -> nginx rereads the config. A repeat run with a real certificate
# changes nothing.
set -eu

cd "$(dirname "$0")/.."
[ -f .env ] || { echo "No .env file" >&2; exit 1; }
# Take only the needed variables, not the whole .env (it may contain values with spaces).
env_get() { grep -E "^$1=" .env | tail -1 | cut -d= -f2- | tr -d '\r"' || true; }
DOMAIN="$(env_get DOMAIN)"
TLS_MODE="$(env_get TLS_MODE)"
EMAIL="$(env_get LETSENCRYPT_EMAIL)"
WWW="$(env_get DOMAIN_WWW)"
STAGING="$(env_get LETSENCRYPT_STAGING)"

[ -n "$DOMAIN" ] || { echo "DOMAIN is not set in .env" >&2; exit 1; }
# DOMAIN goes into the `rm -rf` below: only letters, digits, dots and hyphens, without `..` and a leading dot.
printf '%s
' "$DOMAIN" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9.-]*$' || { echo "DOMAIN contains invalid characters" >&2; exit 1; }
case "$DOMAIN" in *..*) echo "DOMAIN must not contain '..'" >&2; exit 1;; esac
[ "$TLS_MODE" = "letsencrypt" ] || { echo "TLS_MODE=letsencrypt is required in .env (now: '${TLS_MODE}')" >&2; exit 1; }
[ -n "$EMAIL" ] || { echo "LETSENCRYPT_EMAIL is not set in .env" >&2; exit 1; }

# shellcheck source=/dev/null  # scripts/lib-image-tag.sh: CI runs shellcheck without -x
. scripts/lib-image-tag.sh
DC="docker compose --profile letsencrypt"

echo "==> Starting nginx (the temporary certificate is created automatically)"
$DC up -d nginx

# A real certificate already exists (no .dummy marker) - we do nothing.
if $DC exec -T nginx sh -c "[ -s /etc/letsencrypt/live/$DOMAIN/fullchain.pem ] && [ ! -e /etc/letsencrypt/live/$DOMAIN/.dummy ]"; then
    echo "The certificate for $DOMAIN is already obtained, nothing to do."
    $DC up -d certbot
    exit 0
fi

DOMAINS="-d $DOMAIN"
[ "$WWW" = "true" ] && DOMAINS="$DOMAINS -d www.$DOMAIN"
STAGING_ARG=""
[ "$STAGING" = "true" ] && STAGING_ARG="--staging"

echo "==> Removing the temporary certificate"
$DC run --rm --entrypoint sh certbot -c \
    "rm -rf /etc/letsencrypt/live/$DOMAIN /etc/letsencrypt/archive/$DOMAIN /etc/letsencrypt/renewal/$DOMAIN.conf"

echo "==> Requesting the certificate"
# shellcheck disable=SC2086
if ! $DC run --rm --entrypoint certbot certbot certonly --webroot -w /var/www/certbot \
        $DOMAINS --email "$EMAIL" --agree-tos --no-eff-email $STAGING_ARG; then
    echo "Could not get the certificate. Check DNS (A record to this server) and ports 80/443." >&2
    echo "The temporary certificate will be created again on nginx restart: docker compose restart nginx" >&2
    exit 1
fi

echo "==> Reloading nginx"
$DC restart nginx
$DC up -d certbot
echo "Done. Check: curl -I https://$DOMAIN"
