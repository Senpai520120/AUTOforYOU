#!/usr/bin/env bash
# Tests of deploy.sh and scripts/server-setup.sh (task 7.5). No Docker, network or root: stubs in PATH.
# Run: ./scripts/tests/test_deploy.sh   Exit code 0 = all checks passed.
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
lacks() { if grep -qF -- "$3" <<< "$2"; then bad "$1 (did not expect '$3')"; else ok "$1"; fi; }

# ── Stubs ────────────────────────────────────────────────────────────────────
BIN="$TMP/bin"
STATE="$TMP/state"
mkdir -p "$BIN" "$STATE"
cat > "$BIN/docker" <<'MOCK'
#!/bin/sh
echo "docker platform=${DOCKER_DEFAULT_PLATFORM:-} tag=${IMAGE_TAG:-} $*" >> "$STUB_LOG"
# Containers are lines "<service>-<image tag>" in $STUB_STATE/svc_<service>.
case "$1" in
    info) exit 0 ;;
    inspect)
        case " ${STUB_UNHEALTHY:-} " in *" $4 "*) echo unhealthy ;; *) echo healthy ;; esac; exit 0 ;;
    stop | logs) exit 0 ;;
    rm)
        shift
        for id in "$@"; do sed -i "/^$id\$/d" "$STUB_STATE/svc_${id%-*}"; done
        exit 0 ;;
    pull)
        case "$2" in
            */autoforyou-"${STUB_PULL_FAIL:-none}":*)
                echo x >> "$STUB_STATE/pull_failures"
                [ "$(wc -l < "$STUB_STATE/pull_failures")" -le "${STUB_PULL_FAIL_TIMES:-99}" ] && exit 1 ;;
        esac
        exit 0 ;;
    tag) exit 0 ;;
    image)
        if [ "$2" = inspect ] && [ "$3" = -f ]; then
            bad=0
            case "$5" in */autoforyou-"${STUB_BAD_IMAGE:-none}":*) bad=1 ;; esac
            case "$4" in
                *image.revision*) [ "$bad" = 1 ] && echo dddddddddddddddddddddddddddddddddddddddd || echo cccccccccccccccccccccccccccccccccccccccc ;;
                *.Os*) case "$5" in */autoforyou-"${STUB_BAD_PLATFORM:-none}":*) echo linux/arm64 ;; *) echo linux/amd64 ;; esac ;;
                *next_public_api_url*) echo "${STUB_API_URL:-https://shop.example.test}" ;;
                *next_public_site_url*) echo "${STUB_SITE_URL:-https://shop.example.test}" ;;
                *next_public_image_hosts*) echo "${STUB_IMAGE_HOSTS:-}" ;;
            esac
            exit 0
        fi
        if [ "$2" = ls ]; then printf 'autoforyou-backend:a1a1a1a
autoforyou-backend:b2b2b2b
autoforyou-backend:9f9f9f9
autoforyou-frontend:9f9f9f9
autoforyou-backend:local
other-app:9f9f9f9
ghcr.io/owner/autoforyou-backend:9f9f9f9999999999999999999999999999999999
ghcr.io/owner/autoforyou-backup:a1a1a1a111111111111111111111111111111111
ghcr.io/owner/autoforyou-frontend:b2b2b2b222222222222222222222222222222222
ghcr.io/owner/other-app:9f9f9f9999999999999999999999999999999999
'; exit 0; fi
        [ "${STUB_NO_IMAGES:-0}" = 1 ] && exit 1; exit 0 ;;
esac
[ "$1" = compose ] || exit 0
shift
sub=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --env-file) shift 2 ;;
        -*) shift ;;
        *) sub="$1"; break ;;
    esac
done
case "$sub" in
    ps)
        for last in "$@"; do :; done
        if [ "$last" = db ]; then [ "${STUB_DB_RUNNING:-0}" = 1 ] && echo abc123def; exit 0; fi
        cat "$STUB_STATE/svc_$last" 2> /dev/null; exit 0 ;;
    config)
        case "$*" in *--services) printf '%s\n' volume_init db redis backend frontend nginx celery_worker celery_beat bot backup ;; esac
        exit 0 ;;
    exec)
        case "$*" in
            *"nginx -t"*) [ "${STUB_NGINX_BAD:-0}" = 1 ] && exit 1; exit 0 ;;
            *"-s reload"*) exit 0 ;;
        esac
        [ "${STUB_NO_DUMMY:-0}" = 1 ] && exit 1; exit 0 ;;
    up)
        for last in "$@"; do :; done
        case "$*" in
            *--dry-run*)
                if [ "$last" = nginx ]; then [ "${STUB_NGINX_CHANGED:-0}" = 1 ] && echo " Container nginx Recreate"
                else grep -qx "$last-${IMAGE_TAG:-}" "$STUB_STATE/svc_$last" || echo " Container $last Recreate"; fi
                exit 0 ;;
            *--scale*)
                echo "$last-${IMAGE_TAG:-}" >> "$STUB_STATE/svc_$last"
                [ "$last:${IMAGE_TAG:-}" = "${STUB_NEW_FAIL:-none}" ] && exit 1 ;;
        esac
        case "$*" in *"--force-recreate"*) [ "${STUB_NGINX_FAIL:-0}" = 1 ] && exit 1; exit 0 ;; esac
        if [ "${IMAGE_TAG:-}" = "${STUB_UP_FAIL_TAG:-none}" ]; then exit 1; fi
        echo "${IMAGE_TAG:-}" > "$STUB_STATE/last_up_tag"
        exit 0 ;;
    build) [ "$*" = "build ${STUB_BUILD_FAIL:-none}" ] && exit 1; exit 0 ;;
    *) exit 0 ;;
esac
MOCK
cat > "$BIN/curl" <<'MOCK'
#!/bin/sh
echo "curl $*" >> "$STUB_LOG"
last=$(cat "$STUB_STATE/last_up_tag" 2> /dev/null || echo none)
if [ "$last" = "${STUB_SMOKE_BAD_TAG:-none}" ]; then printf '503'; else printf '%s' "${STUB_CURL_CODE:-200}"; fi
MOCK
printf '#!/bin/sh\nexit 0\n' > "$BIN/sleep"
echo 'MemAvailable:    4096000 kB' > "$TMP/meminfo"
echo 'MemAvailable:     102400 kB' > "$TMP/meminfo_low"
cat > "$BIN/uname" <<'MOCK'
#!/bin/sh
[ "$1" = "-m" ] && echo "${STUB_ARCH:-x86_64}" || echo Linux
MOCK
cat > "$BIN/git" <<'MOCK'
#!/bin/sh
echo "git $*" >> "$STUB_LOG"
case "$1" in
    rev-parse)
        case "$*" in
            *--short*) echo "${STUB_SHA:-b2b2b2b}" ;;
            *) echo "${STUB_FULL_SHA:-cccccccccccccccccccccccccccccccccccccccc}" ;;
        esac ;;
esac
exit 0
MOCK
chmod +x "$BIN"/*

# "Project" directory: a copy of deploy.sh + stub scripts that it calls.
new_project() {
    P=$(mktemp -d -p "$TMP")
    mkdir -p "$P/scripts" "$P/nginx" "$P/frontend"
    cp "$ROOT/deploy.sh" "$P/deploy.sh"
    cp "$ROOT/scripts/lib-image-tag.sh" "$P/scripts/lib-image-tag.sh"
    printf '#!/bin/sh\necho "backup.sh $*" >> "$STUB_LOG"\nmkdir -p "${BACKUP_DIR:-./backups}"\ntouch "${BACKUP_DIR:-./backups}/autoforyou_2026-01-01_0330.dump"\n' > "$P/scripts/backup.sh"
    printf '#!/bin/sh\necho "update-cloudflare-ips.sh" >> "$STUB_LOG"\n' > "$P/scripts/update-cloudflare-ips.sh"
    chmod +x "$P/scripts/"*.sh "$P/deploy.sh"
    : > "$STUB_LOG"
    rm -f "$STATE/last_up_tag" "$STATE/pull_failures" "$STATE"/svc_*
}
# running <tag> <service>...: containers of the previous deploy are serving.
running() {
    local tag=$1 s
    shift
    for s in "$@"; do echo "$s-$tag" > "$STATE/svc_$s"; done
}
STUB_LOG="$TMP/docker.log"
export STUB_LOG STUB_STATE="$STATE"

# A correct .env; KEY=VALUE arguments are appended below and override (the last line wins).
mkenv() {
    {
        cat <<'ENV'
SECRET_KEY=test-only-secret-key-for-deploy-sh-stubs-not-a-real-one
POSTGRES_PASSWORD=test-only-pg-pass
DATABASE_URL=postgres://autoforyou:test-only-pg-pass@db:5432/autoforyou
REDIS_PASSWORD=Strong0RedisXyz
DEBUG=false
NUM_PROXIES=1
DOMAIN=shop.example.test
ALLOWED_HOSTS=shop.example.test,localhost
SITE_URL=https://shop.example.test
TLS_MODE=letsencrypt
NEXT_PUBLIC_API_URL=https://shop.example.test
NEXT_PUBLIC_SITE_URL=https://shop.example.test
ENV
        for kv in "$@"; do echo "$kv"; done
    } > "$P/.env"
}

# run_deploy [deploy.sh arguments]: output (stdout+stderr) goes to $OUT, code to $RC. Clean env, as cron/ssh.
run_deploy() {
    set +e
    # shellcheck disable=SC2086  # STUB_ENV - several assignments separated by spaces
    OUT=$(cd "$P" && env -i PATH="$BIN:/usr/bin:/bin" HOME="$TMP" STUB_LOG="$STUB_LOG" STUB_STATE="$STATE" \
        DEPLOY_SMOKE_RETRIES=2 DEPLOY_SMOKE_SLEEP=0 DEPLOY_MEMINFO="$TMP/meminfo" ${STUB_ENV:-} bash ./deploy.sh "$@" 2>&1)
    RC=$?
    set -e
}
docker_log() { cat "$STUB_LOG"; }

# ── 1. Configuration checks ──────────────────────────────────────────────────
new_project
run_deploy
[ "$RC" -ne 0 ] && ok "no .env: code != 0" || bad "no .env: expected code != 0"
contains "no .env: message" "$OUT" ".env not found"

new_project; mkenv "SECRET_KEY=REPLACE-with-real-key"
run_deploy
[ "$RC" -ne 0 ] && ok "SECRET_KEY with REPLACE: code != 0" || bad "SECRET_KEY with REPLACE: expected code != 0"
contains "SECRET_KEY with REPLACE: placeholder message" "$OUT" "placeholder"

new_project; mkenv "DEBUG=true"
run_deploy
[ "$RC" -ne 0 ] && ok "DEBUG=true: code != 0" || bad "DEBUG=true: expected code != 0"
contains "DEBUG=true: message" "$OUT" "DEBUG is enabled"

new_project; mkenv "SITE_URL=http://shop.example.test"
run_deploy
[ "$RC" -ne 0 ] && ok "SITE_URL http with TLS_MODE=letsencrypt: code != 0" || bad "SITE_URL http with letsencrypt: expected code != 0"
contains "SITE_URL http: message about https" "$OUT" "https://"

new_project; mkenv "ALLOWED_HOSTS=other.example.test"
run_deploy
[ "$RC" -ne 0 ] && ok "ALLOWED_HOSTS without DOMAIN: code != 0" || bad "ALLOWED_HOSTS without DOMAIN: expected code != 0"
contains "ALLOWED_HOSTS without DOMAIN: message" "$OUT" "ALLOWED_HOSTS"

new_project; mkenv "ALLOWED_HOSTS=.example.test"
run_deploy
check "ALLOWED_HOSTS=.example.test covers shop.example.test (as in Django): code 0" "0" "$RC"

new_project; mkenv "ALLOWED_HOSTS=.other.test"
run_deploy
[ "$RC" -ne 0 ] && ok "ALLOWED_HOSTS=.other.test does not cover the domain: code != 0" || bad ".other.test: expected code != 0"

new_project; mkenv "ALLOWED_HOSTS=shop.example.test,*"
run_deploy
[ "$RC" -ne 0 ] && ok "'*' in ALLOWED_HOSTS: code != 0" || bad "'*' in ALLOWED_HOSTS: expected code != 0"
contains "'*' in ALLOWED_HOSTS: message" "$OUT" "contains '*'"

# Other value checks
new_project; mkenv "CORS_ALLOW_ALL_ORIGINS=true"
run_deploy
[ "$RC" -ne 0 ] && ok "CORS_ALLOW_ALL_ORIGINS=true: code != 0" || bad "CORS_ALLOW_ALL_ORIGINS=true: expected code != 0"
contains "CORS_ALLOW_ALL_ORIGINS: message" "$OUT" "CORS_ALLOW_ALL_ORIGINS"

new_project; mkenv "POSTGRES_PASSWORD=changeme"
run_deploy
[ "$RC" -ne 0 ] && ok "weak POSTGRES_PASSWORD: code != 0" || bad "weak POSTGRES_PASSWORD: expected code != 0"
contains "weak POSTGRES_PASSWORD: message" "$OUT" "POSTGRES_PASSWORD"

new_project; mkenv "DATABASE_URL=postgres://autoforyou:<POSTGRES_PASSWORD>@db:5432/autoforyou"
run_deploy
[ "$RC" -ne 0 ] && ok "<...> placeholder in DATABASE_URL: code != 0" || bad "placeholder in DATABASE_URL: expected code != 0"
contains "placeholder in DATABASE_URL: message" "$OUT" "placeholder"

new_project; mkenv "DATABASE_URL=postgres://u:test-only-pg-pass@host.docker.internal:5432/x"
run_deploy
[ "$RC" -ne 0 ] && ok "host.docker.internal in DATABASE_URL: code != 0" || bad "host.docker.internal: expected code != 0"
contains "host.docker.internal: message" "$OUT" "host.docker.internal"

# ── .env format: ambiguous lines are rejected, values are normalized ──────────
for bad_line in "DEBUG = true" "DEBUG: true" "export DEBUG=true"; do
    new_project; mkenv "$bad_line"
    run_deploy
    [ "$RC" -ne 0 ] && ok "line '$bad_line': code != 0" || bad "line '$bad_line': expected code != 0"
    contains "line '$bad_line': the line number is given" "$OUT" "line 13"
done
new_project; mkenv 'NUM_PROXIES=0'
run_deploy
[ "$RC" -ne 0 ] && ok "NUM_PROXIES=0 is refused: code != 0" || bad "NUM_PROXIES=0: expected code != 0"
contains "NUM_PROXIES=0: message" "$OUT" "needs NUM_PROXIES=1"
new_project; mkenv 'NUM_PROXIES=0'
STUB_ENV="NUM_PROXIES=1" run_deploy
[ "$RC" -ne 0 ] && ok "NUM_PROXIES from the shell does not override the file: code != 0" || bad "shell NUM_PROXIES=1 over file 0: expected code != 0"
contains "NUM_PROXIES from the shell: message" "$OUT" "needs NUM_PROXIES=1"
new_project; mkenv 'DEBUG="True"'
run_deploy
[ "$RC" -ne 0 ] && ok 'DEBUG="True" in quotes is recognized as enabled: code != 0' || bad 'DEBUG="True": expected code != 0'
new_project; mkenv "DEBUG='true'"
run_deploy
[ "$RC" -ne 0 ] && ok "DEBUG='true' in quotes: code != 0" || bad "DEBUG='true': expected code != 0"
new_project; mkenv "DEBUG=true"
sed -i 's/$/\r/' "$P/.env"
run_deploy
[ "$RC" -ne 0 ] && ok "CRLF in .env: DEBUG=true recognized: code != 0" || bad "CRLF: DEBUG=true not recognized"
new_project; mkenv
sed -i 's/$/\r/' "$P/.env"
run_deploy
check "CRLF in .env does not break other values: code 0" "0" "$RC"
# DEBUG=false in the shell environment must not mask DEBUG=true from the file
new_project; mkenv "DEBUG=true"
STUB_ENV="DEBUG=false" run_deploy
[ "$RC" -ne 0 ] && ok "DEBUG=false in shell does not mask DEBUG=true in the file" || bad "DEBUG from shell masked the file"
new_project; mkenv "TLS_MODE=off" "SITE_URL=http://localhost" "DOMAIN=localhost" "ALLOWED_HOSTS=localhost"
STUB_ENV="TLS_MODE=letsencrypt" run_deploy
check "TLS_MODE from shell does not replace the file (off in file): code 0" "0" "$RC"
for key in BASH_ENV ENV LD_PRELOAD LD_LIBRARY_PATH PATH IFS PS4 SHELLOPTS BASHOPTS DOCKER_HOST DOCKER_CONFIG GIT_DIR GIT_SSH_COMMAND; do
    new_project; mkenv "$key=/tmp/x"
    run_deploy
    [ "$RC" -ne 0 ] && ok "dangerous key $key in .env: code != 0" || bad "dangerous key $key: expected code != 0"
    contains "dangerous key $key: message" "$OUT" "not allowed"
done

new_project; mkenv "DOMAIN="
run_deploy
[ "$RC" -ne 0 ] && ok "empty DOMAIN: code != 0" || bad "empty DOMAIN: expected code != 0"
contains "empty DOMAIN: message" "$OUT" "DOMAIN is not set"

new_project; mkenv "TLS_MODE=off" "SITE_URL=http://localhost" "DOMAIN=localhost" "ALLOWED_HOSTS=localhost"
run_deploy
check "TLS_MODE=off with http SITE_URL is allowed: code 0" "0" "$RC"

# ── 2. .env is read as data, not executed ────────────────────────────────────
new_project; mkenv "SECRET_KEY=abc#def\$(touch $P/PWNED)(x)<y>zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz" "B2B_ENABLED=\"false\""
run_deploy
check "values with \$(...), #, <> are not executed: code 0" "0" "$RC"
[ ! -e "$P/PWNED" ] && ok "command from a .env value not executed" || bad "command from .env executed!"

new_project; mkenv "DEPLOY_X=1"
mv "$P/.env" "$P/custom.env"
STUB_ENV="DEPLOY_ENV_FILE=custom.env" run_deploy
check "DEPLOY_ENV_FILE=custom.env: code 0" "0" "$RC"
contains "DEPLOY_ENV_FILE is passed to docker compose --env-file" "$(docker_log)" "--env-file custom.env"

# ── 3. Architecture ──────────────────────────────────────────────────────────
for pair in "x86_64:linux/amd64" "aarch64:linux/arm64" "arm64:linux/arm64"; do
    arch=${pair%%:*}; plat=${pair##*:}
    new_project; mkenv
    STUB_ENV="STUB_ARCH=$arch STUB_NO_DUMMY=1" run_deploy
    check "uname -m=$arch: code 0" "0" "$RC"
    contains "uname -m=$arch: platform $plat at docker" "$(docker_log)" "platform=$plat"
    lacks "uname -m=$arch: no warnings" "$OUT" "WARNING"
done
new_project; mkenv
STUB_ENV="STUB_ARCH=riscv64" run_deploy
[ "$RC" -ne 0 ] && ok "riscv64: code != 0" || bad "riscv64: expected code != 0"
contains "riscv64: message" "$OUT" "is not supported"

# ── 4. Successful deploy, tags, backup, flags ────────────────────────────────
new_project; mkenv
mkdir -p "$P/.deploy"; echo a1a1a1a > "$P/.deploy/current_tag"
STUB_ENV="STUB_DB_RUNNING=1" run_deploy --build
check "deploy: code 0" "0" "$RC"
check "deploy: current_tag = new sha" "b2b2b2b" "$(cat "$P/.deploy/current_tag")"
check "deploy: previous_tag = previous current_tag" "a1a1a1a" "$(cat "$P/.deploy/previous_tag")"
contains "deploy: backup called" "$(docker_log)" "backup.sh --now"
contains "deploy: dump path printed" "$OUT" "autoforyou_2026-01-01_0330.dump"
b_line=$(docker_log | grep -n ' build$' | head -1 | cut -d: -f1)
u_line=$(docker_log | grep -n ' up -d --wait' | head -1 | cut -d: -f1)
if [ -n "$b_line" ] && [ -n "$u_line" ] && [ "$b_line" -lt "$u_line" ]; then ok "deploy: --build builds images before up (no race with pull)"; else bad "deploy: no compose build before up (build=$b_line up=$u_line)"; fi
s_line=$(docker_log | grep -n ' stop celery_worker celery_beat$' | head -1 | cut -d: -f1)
if [ -n "$s_line" ] && [ "$s_line" -lt "$u_line" ]; then ok "deploy: worker and beat stopped before up"; else bad "deploy: worker and beat not stopped before up (stop=$s_line up=$u_line)"; fi
if docker_log | grep -qE ' up -d --no-deps volume_init bot backup$'; then ok "deploy: other services (bot, backup) started without --wait"; else bad "deploy: no start of other services"; fi
contains "deploy: old backend tag removed" "$(docker_log)" "image rm autoforyou-backend:9f9f9f9"
contains "deploy: old frontend tag removed" "$(docker_log)" "image rm autoforyou-frontend:9f9f9f9"
lacks "deploy: current tag is not removed" "$(docker_log)" "image rm autoforyou-backend:b2b2b2b"
lacks "deploy: previous tag (for rollback) is not removed" "$(docker_log)" "image rm autoforyou-backend:a1a1a1a"
lacks "deploy: tag :local is not removed" "$(docker_log)" "image rm autoforyou-backend:local"
lacks "deploy: foreign images are not touched" "$(docker_log)" "image rm other-app"
contains "deploy: build cache older than a week is pruned" "$(docker_log)" "builder prune -f --filter until=168h"
contains "deploy: waits for healthy services" "$(docker_log)" "--wait"
contains "deploy: smoke goes to /healthz" "$(docker_log)" "/healthz"
contains "deploy: smoke via --resolve on 127.0.0.1" "$(docker_log)" "--resolve shop.example.test:443:127.0.0.1"
lacks "deploy without --pull does not run git pull" "$(docker_log)" "git pull"
if docker_log | grep -q -- '--no-deps --force-recreate .*nginx'; then ok "deploy: nginx recreated with new templates"; else bad "deploy: nginx not recreated"; fi

new_project; mkenv
mkdir -p "$P/.deploy"; echo a1a1a1a > "$P/.deploy/current_tag"
STUB_ENV="STUB_NGINX_FAIL=1" run_deploy --build
[ "$RC" -ne 0 ] && ok "nginx not recreated: code != 0" || bad "nginx not recreated: expected code != 0"
contains "nginx not recreated: automatic rollback" "$OUT" "automatic rollback"

new_project; mkenv
STUB_ENV="STUB_DB_RUNNING=0" run_deploy
check "first deploy (no DB): code 0" "0" "$RC"
lacks "first deploy: backup is not called" "$(docker_log)" "backup.sh"

new_project; mkenv
STUB_ENV="STUB_DB_RUNNING=1" run_deploy --skip-backup
lacks "--skip-backup: backup is not called" "$(docker_log)" "backup.sh"
contains "--skip-backup: warning" "$OUT" "backup skipped"

new_project; mkenv
run_deploy --pull
contains "--pull: git pull --ff-only" "$(docker_log)" "git pull --ff-only"

new_project; mkenv "B2B_ENABLED=true"
run_deploy
check "frozen flag true: deploy goes on (code 0)" "0" "$RC"
contains "frozen flag true: warning" "$OUT" "B2B_ENABLED=true"

new_project; mkenv "CLOUDFLARE_PROXY=true"
run_deploy
contains "CLOUDFLARE_PROXY=true: update-cloudflare-ips.sh called" "$(docker_log)" "update-cloudflare-ips.sh"
new_project; mkenv "CLOUDFLARE_PROXY=false"
run_deploy
lacks "CLOUDFLARE_PROXY=false: update-cloudflare-ips.sh not called" "$(docker_log)" "update-cloudflare-ips.sh"

builds() { grep -oE ' build( [a-z_]+)?$' "$STUB_LOG" | tr -d '\n' || true; }
new_project; mkenv
run_deploy --build
check "build: one command by default" " build" "$(builds)"
new_project; mkenv
STUB_ENV="DEPLOY_SEQUENTIAL_BUILD=1" run_deploy --build
check "sequential build: code 0" "0" "$RC"
check "sequential build: one service at a time" " build backend build frontend build backup" "$(builds)"
new_project; mkenv
STUB_ENV="DEPLOY_SEQUENTIAL_BUILD=1 STUB_BUILD_FAIL=frontend" run_deploy --build
check "sequential build failure: code 1" "1" "$RC"
check "sequential build failure: stops at the failed service" " build backend build frontend" "$(builds)"
lacks "sequential build failure: nothing is started" "$(docker_log)" " up "

# ── 4a. EXPECTED_SHA, state file check, curl -k ──────────────────────────────
FULL=cccccccccccccccccccccccccccccccccccccccc
new_project; mkenv
STUB_ENV="EXPECTED_SHA=$FULL STUB_FULL_SHA=$FULL" run_deploy --pull
check "EXPECTED_SHA matched HEAD: code 0" "0" "$RC"
new_project; mkenv
STUB_ENV="EXPECTED_SHA=$FULL STUB_FULL_SHA=dddddddddddddddddddddddddddddddddddddddd" run_deploy --pull
[ "$RC" -ne 0 ] && ok "EXPECTED_SHA did not match HEAD: code != 0" || bad "EXPECTED_SHA did not match: expected code != 0"
contains "EXPECTED_SHA: message" "$OUT" "not at the commit"
lacks "EXPECTED_SHA: the stack was not started" "$(docker_log)" " up -d"
new_project; mkenv
STUB_ENV="EXPECTED_SHA=abc" run_deploy --pull
[ "$RC" -ne 0 ] && ok "EXPECTED_SHA is not 40 hex: code != 0" || bad "short EXPECTED_SHA: expected code != 0"
new_project; mkenv
STUB_ENV="EXPECTED_SHA=abc STUB_FULL_SHA=abc" run_deploy --pull
[ "$RC" -ne 0 ] && ok "EXPECTED_SHA not 40 hex (even if equal to HEAD): code != 0" || bad "EXPECTED_SHA=abc=HEAD: expected code != 0"
contains "EXPECTED_SHA format: message" "$OUT" "40 hex"

new_project; mkenv
mkdir -p "$P/.deploy"; echo 'a1a1a1a; touch PWNED' > "$P/.deploy/current_tag"
run_deploy
[ "$RC" -ne 0 ] && ok "corrupted .deploy/current_tag: code != 0" || bad "corrupted tag: expected code != 0"
contains "corrupted tag: message" "$OUT" "is corrupted"

new_project; mkenv
run_deploy
check ".deploy directory created with mode 700" "700" "$(stat -c %a "$P/.deploy")"

new_project; mkenv "TLS_MODE=selfsigned"
run_deploy
contains "selfsigned: curl with -k" "$(docker_log)" "curl -s -k"
new_project; mkenv "TLS_MODE=letsencrypt"
STUB_ENV="STUB_NO_DUMMY=1" run_deploy
lacks "letsencrypt with a real certificate: curl without -k" "$(docker_log)" "curl -s -k"
new_project; mkenv "TLS_MODE=letsencrypt"
run_deploy
contains "letsencrypt with a temporary certificate: curl with -k" "$(docker_log)" "curl -s -k"
new_project; mkenv "TLS_MODE=off" "SITE_URL=http://localhost" "DOMAIN=localhost" "ALLOWED_HOSTS=localhost"
run_deploy
lacks "TLS_MODE=off: curl without -k" "$(docker_log)" "curl -s -k"

# ── 5. Rollback ──────────────────────────────────────────────────────────────
new_project; mkenv
mkdir -p "$P/.deploy"; echo a1a1a1a > "$P/.deploy/current_tag"
STUB_ENV="STUB_SMOKE_BAD_TAG=b2b2b2b" run_deploy --skip-backup
[ "$RC" -ne 0 ] && ok "smoke failure: code != 0" || bad "smoke failure: expected code != 0"
check "smoke failure: previous tag brought up" "a1a1a1a" "$(cat "$STATE/last_up_tag")"
check "smoke failure: current_tag unchanged" "a1a1a1a" "$(cat "$P/.deploy/current_tag")"
contains "smoke failure: DB migrations message" "$OUT" "DB migrations are NOT rolled back automatically"
contains "smoke failure: restore.sh message" "$OUT" "restore.sh"

new_project; mkenv
mkdir -p "$P/.deploy"; echo a1a1a1a > "$P/.deploy/current_tag"
STUB_ENV="STUB_UP_FAIL_TAG=b2b2b2b" run_deploy --skip-backup
[ "$RC" -ne 0 ] && ok "up --wait failure: code != 0" || bad "up --wait failure: expected code != 0"
check "up --wait failure: previous tag brought up" "a1a1a1a" "$(cat "$STATE/last_up_tag")"
check "up --wait failure: current_tag unchanged" "a1a1a1a" "$(cat "$P/.deploy/current_tag")"
[ ! -e "$P/.deploy/previous_tag" ] && ok "up --wait failure: previous_tag not written" || bad "up --wait failure: previous_tag written"

# A failed deploy does not overwrite the real previous tag (review 2026-11-16, item 13)
for fail_env in "STUB_SMOKE_BAD_TAG=b2b2b2b" "STUB_UP_FAIL_TAG=b2b2b2b"; do
    new_project; mkenv
    mkdir -p "$P/.deploy"; echo a1a1a1a > "$P/.deploy/current_tag"; echo 9f9f9f9 > "$P/.deploy/previous_tag"
    STUB_ENV="$fail_env" run_deploy --skip-backup
    [ "$RC" -ne 0 ] && ok "$fail_env: code != 0" || bad "$fail_env: expected code != 0"
    check "$fail_env: previous_tag unchanged" "9f9f9f9" "$(cat "$P/.deploy/previous_tag")"
    check "$fail_env: current_tag unchanged" "a1a1a1a" "$(cat "$P/.deploy/current_tag")"
    lacks "$fail_env: images of the previous tag are not deleted" "$(docker_log)" "image rm"
done

# ── 5a. Parallel deploy is blocked (flock) ───────────────────────────────────
new_project; mkenv
mkdir -p "$P/.deploy"
flock "$P/.deploy/lock" sleep 4 &
LOCK_PID=$!
sleep 1
run_deploy
wait "$LOCK_PID" 2> /dev/null || true   # flock holds the lock until sleep exits
[ "$RC" -ne 0 ] && ok "deploy with the lock held: code != 0" || bad "deploy with the lock held: expected code != 0"
contains "deploy with the lock held: message" "$OUT" "deploy is already running"
lacks "deploy with the lock held: stack not touched" "$(docker_log)" " up -d"
run_deploy
check "after the lock is released the deploy passes" "0" "$RC"

new_project; mkenv
STUB_ENV="STUB_SMOKE_BAD_TAG=b2b2b2b" run_deploy --skip-backup
[ "$RC" -ne 0 ] && ok "first deploy with smoke failure: code != 0" || bad "expected code != 0"
contains "first deploy with failure: nowhere to roll back" "$OUT" "nowhere to roll back"

new_project; mkenv
run_deploy --rollback
[ "$RC" -ne 0 ] && ok "--rollback without previous_tag: code != 0" || bad "--rollback without previous_tag: expected code != 0"
contains "--rollback without previous_tag: clear error" "$OUT" "no .deploy/previous_tag"

new_project; mkenv
mkdir -p "$P/.deploy"; echo a1a1a1a > "$P/.deploy/previous_tag"; echo b2b2b2b > "$P/.deploy/current_tag"
run_deploy --rollback
check "--rollback: code 0" "0" "$RC"
check "--rollback: previous_tag brought up" "a1a1a1a" "$(cat "$STATE/last_up_tag")"
check "--rollback: tags swapped (current)" "a1a1a1a" "$(cat "$P/.deploy/current_tag")"
check "--rollback: tags swapped (previous)" "b2b2b2b" "$(cat "$P/.deploy/previous_tag")"
lacks "--rollback does not make a backup or git pull" "$(docker_log)" "backup.sh"

new_project; mkenv
mkdir -p "$P/.deploy"; echo a1a1a1a > "$P/.deploy/previous_tag"
STUB_ENV="STUB_NO_IMAGES=1" run_deploy --rollback
[ "$RC" -ne 0 ] && ok "--rollback without local images: code != 0" || bad "expected code != 0"
contains "--rollback without images: message" "$OUT" "images with tag"

new_project; mkenv
run_deploy --help
check "--help: code 0" "0" "$RC"
new_project; mkenv
run_deploy --bogus
[ "$RC" -ne 0 ] && ok "unknown argument: code != 0" || bad "unknown argument: expected code != 0"

# ── 5b. Images from the registry (--pull-images) ─────────────────────────────
FULL=cccccccccccccccccccccccccccccccccccccccc
REG="IMAGE_REGISTRY=ghcr.io/owner DEPLOY_PULL_SLEEP=0"
line_of() { docker_log | grep -nE -- "$1" | head -n 1 | cut -d: -f1 || true; }
untouched() { # $1 = case name
    lacks "$1: nothing is started or stopped" "$(docker_log)" " up "
    lacks "$1: worker not stopped" "$(docker_log)" " stop "
    lacks "$1: no backup" "$(docker_log)" "backup.sh"
    lacks "$1: nothing is tagged" "$(docker_log)" " tag autoforyou"
    lacks "$1: local names are not given" "$(grep -E ' tag ghcr' "$STUB_LOG" || true)" "autoforyou"
    check "$1: current_tag unchanged" "a1a1a1a" "$(cat "$P/.deploy/current_tag")"
}
registry_project() { # extra .env lines
    new_project; mkenv "$@"
    mkdir -p "$P/.deploy"; echo a1a1a1a > "$P/.deploy/current_tag"
}

registry_project
STUB_ENV="$REG STUB_DB_RUNNING=1" run_deploy --pull-images
check "pull-images: code 0" 0 "$RC"
check "pull-images: current_tag = new sha" "b2b2b2b" "$(cat "$P/.deploy/current_tag")"
for name in backend frontend backup; do
    contains "pull-images: $name downloaded by the full sha" "$(docker_log)" "pull ghcr.io/owner/autoforyou-$name:$FULL"
    contains "pull-images: $name gets the local name" "$(docker_log)" "tag ghcr.io/owner/autoforyou-$name:$FULL autoforyou-$name:b2b2b2b"
done
check "pull-images: nothing is built" "" "$(grep -E ' compose .* build( |$)' "$STUB_LOG" || true)"
check "pull-images: every up has --no-build" "" "$(grep -E ' compose .* up ' "$STUB_LOG" | grep -v -- '--no-build' || true)"
check "pull-images: every up runs the new tag" "" "$(grep -E ' compose .* up ' "$STUB_LOG" | grep -v 'tag=b2b2b2b ' || true)"
last_tag=$(docker_log | grep -nE ' tag ghcr' | tail -n 1 | cut -d: -f1)
if [ "$(line_of ' pull ghcr')" -lt "$(line_of ' tag ghcr')" ] && [ "$last_tag" -lt "$(line_of 'backup.sh')" ] &&
    [ "$(line_of 'backup.sh')" -lt "$(line_of ' stop ')" ]; then
    ok "pull-images: download, tag, backup, then the stack"
else bad "pull-images: wrong order"; fi
contains "pull-images: old registry reference removed" "$(docker_log)" "image rm ghcr.io/owner/autoforyou-backend:9f9f9f99"
lacks "pull-images: reference of the previous tag kept" "$(docker_log)" "image rm ghcr.io/owner/autoforyou-backup:a1a1a1a1"
lacks "pull-images: reference of the current tag kept" "$(docker_log)" "image rm ghcr.io/owner/autoforyou-frontend:b2b2b2b2"
lacks "pull-images: foreign registry images kept" "$(docker_log)" "image rm ghcr.io/owner/other-app"

for name in backend frontend backup; do
    registry_project
    STUB_ENV="$REG STUB_DB_RUNNING=1 STUB_PULL_FAIL=$name" run_deploy --pull-images
    check "download of $name fails: code 75" 75 "$RC"
    contains "download of $name fails: message" "$OUT" "could not download"
    check "download of $name fails: three attempts" 3 "$(grep -c " pull ghcr.io/owner/autoforyou-$name:" "$STUB_LOG")"
    untouched "download of $name fails"
done
registry_project
STUB_ENV="$REG STUB_PULL_FAIL=frontend STUB_PULL_FAIL_TIMES=2" run_deploy --pull-images
check "download succeeds on the third attempt: code 0" 0 "$RC"

refuses() { # $1 = case name, $2 = environment, $3 = message
    STUB_ENV="$REG STUB_DB_RUNNING=1 $2" run_deploy --pull-images
    check "$1: code 1" 1 "$RC"
    contains "$1: message" "$OUT" "$3"
    untouched "$1"
}
for name in backend frontend backup; do
    registry_project
    refuses "wrong revision of $name" "STUB_BAD_IMAGE=$name" "was built from commit"
    registry_project
    refuses "wrong platform of $name" "STUB_BAD_PLATFORM=$name" "this server is linux/amd64"
done
registry_project
refuses "other API address baked in" "STUB_API_URL=http://localhost" "NEXT_PUBLIC_API_URL='http://localhost'"
registry_project
refuses "other site address baked in" "STUB_SITE_URL=http://localhost" "NEXT_PUBLIC_SITE_URL='http://localhost'"
registry_project
refuses "other image hosts baked in" "STUB_IMAGE_HOSTS=cdn.example.test" "NEXT_PUBLIC_IMAGE_HOSTS"
registry_project "NEXT_PUBLIC_IMAGE_HOSTS=cdn.example.test"
refuses "image hosts only in .env" "" "NEXT_PUBLIC_IMAGE_HOSTS"
registry_project "NEXT_PUBLIC_IMAGE_HOSTS=cdn.example.test"
STUB_ENV="$REG STUB_IMAGE_HOSTS=cdn.example.test" run_deploy --pull-images
check "same image hosts: code 0" 0 "$RC"

registry_project
run_deploy --pull-images
check "no IMAGE_REGISTRY: code 1" 1 "$RC"
contains "no IMAGE_REGISTRY: message" "$OUT" "IMAGE_REGISTRY is not set"
untouched "no IMAGE_REGISTRY"
registry_project
STUB_ENV="IMAGE_REGISTRY=--all-tags" run_deploy --pull-images
check "IMAGE_REGISTRY that is not a registry path: code 1" 1 "$RC"
lacks "bad IMAGE_REGISTRY: nothing downloaded" "$(docker_log)" " pull "
registry_project
STUB_ENV="$REG" run_deploy --pull-images --build
check "--pull-images with --build: code 1" 1 "$RC"
contains "--pull-images with --build: message" "$OUT" "exclude each other"
untouched "--pull-images with --build"

registry_project
STUB_ENV="$REG STUB_SMOKE_BAD_TAG=b2b2b2b" run_deploy --pull-images --skip-backup
check "pull-images, smoke failure: code 1" 1 "$RC"
check "pull-images, smoke failure: previous tag brought up" "a1a1a1a" "$(cat "$STATE/last_up_tag")"
check "pull-images, smoke failure: no up may build" "" "$(grep -E ' compose .* up ' "$STUB_LOG" | grep -v -- '--no-build' || true)"

new_project; mkenv
mkdir -p "$P/.deploy"; echo a1a1a1a > "$P/.deploy/previous_tag"; echo b2b2b2b > "$P/.deploy/current_tag"
run_deploy --rollback
check "--rollback never builds" "" "$(grep -E ' compose .* up ' "$STUB_LOG" | grep -v -- '--no-build' || true)"
contains "--rollback checks all three images" "$(docker_log)" "image inspect autoforyou-backend:a1a1a1a autoforyou-frontend:a1a1a1a autoforyou-backup:a1a1a1a"

new_project; mkenv
run_deploy --build
lacks "--build path: no registry download" "$(docker_log)" " pull "
lacks "--build path: no --no-build" "$(docker_log)" "--no-build"

# ── 5c. The switch without a gap ─────────────────────────────────────────────
serving_project() { # a1a1a1a is deployed and serving
    new_project; mkenv
    mkdir -p "$P/.deploy"; echo a1a1a1a > "$P/.deploy/current_tag"
    running a1a1a1a backend frontend nginx
}
count() { docker_log | grep -cE -- "$1" || true; }
in_order() { # $1 = case name, then patterns that must appear in this order
    local name=$1 from=0 next pattern
    shift
    for pattern in "$@"; do
        next=$(docker_log | awk -v from="$from" -v p="$pattern" 'NR > from && index($0, p) {print NR; exit}')
        if [ -z "$next" ]; then bad "$name (no '$pattern' after line $from)"; return; fi
        from=$next
    done
    ok "$name"
}
containers() { tr '\n' ' ' < "$STATE/svc_$1"; }

serving_project
run_deploy --build --skip-backup
check "switch: code 0" 0 "$RC"
in_order "switch: nginx first, then each new container starts before the old one stops" \
    "nginx -t" "stop celery_worker celery_beat" "--wait-timeout 300 db redis" \
    "--no-recreate --scale backend=2 backend" "nginx -s reload" " stop backend-a1a1a1a" "nginx -s reload" " rm backend-a1a1a1a" \
    "--no-recreate --scale frontend=2 frontend" " stop frontend-a1a1a1a" " rm frontend-a1a1a1a" \
    "--no-deps celery_worker celery_beat"
check "switch: one backend of the new tag is left" "backend-b2b2b2b " "$(containers backend)"
check "switch: one frontend of the new tag is left" "frontend-b2b2b2b " "$(containers frontend)"
check "switch: nginx is not recreated" 0 "$(count 'force-recreate')"
check "switch: no later up converges backend or frontend" "" \
    "$(docker_log | awk '/ stop frontend-a1a1a1a/ {after=1} after && / up / && !/--no-deps/')"

serving_project
STUB_ENV="STUB_NEW_FAIL=backend:b2b2b2b" run_deploy --build --skip-backup
check "new backend fails: code 1" 1 "$RC"
check "new backend fails: the old one is still there, the new one is gone" "backend-a1a1a1a " "$(containers backend)"
check "new backend fails: the old one was never stopped" 0 "$(count ' stop backend-a1a1a1a')"
contains "new backend fails: its log is shown before removal" "$(docker_log)" "logs --tail 50 backend-b2b2b2b"
check "new backend fails: the frontend is not touched" "frontend-a1a1a1a " "$(containers frontend)"
check "new backend fails: the rollback starts no second container" 1 "$(count '--scale')"
contains "new backend fails: rollback done" "$OUT" "Rollback to a1a1a1a done"
in_order "new backend fails: worker and beat are started again" " rm backend-b2b2b2b" "tag=a1a1a1a" "--no-deps celery_worker celery_beat"

serving_project
STUB_ENV="STUB_NEW_FAIL=frontend:b2b2b2b" run_deploy --build --skip-backup
check "new frontend fails: code 1" 1 "$RC"
check "new frontend fails: backend is back on the old tag" "backend-a1a1a1a " "$(containers backend)"
check "new frontend fails: the old frontend stays" "frontend-a1a1a1a " "$(containers frontend)"

serving_project
STUB_ENV="STUB_NGINX_BAD=1" run_deploy --build --skip-backup
check "refused nginx config: code 1" 1 "$RC"
contains "refused nginx config: message" "$OUT" "nginx keeps serving the old one"
for forbidden in ' stop ' ' --scale ' 'force-recreate' '-s reload'; do
    check "refused nginx config: no '$forbidden'" 0 "$(count "$forbidden")"
done

serving_project
STUB_ENV="STUB_NGINX_CHANGED=1" run_deploy --build --skip-backup
check "nginx changed by compose: code 0" 0 "$RC"
check "nginx changed by compose: not rendered in the old container" 0 "$(count 'nginx -t')"
check "nginx changed by compose: recreated once" 1 "$(count 'force-recreate .*nginx$')"

serving_project
STUB_ENV="STUB_UNHEALTHY=nginx-a1a1a1a" run_deploy --build --skip-backup
check "unhealthy nginx: recreated" 1 "$(count 'force-recreate .*nginx$')"

serving_project
running b2b2b2b backend frontend
run_deploy --skip-backup
check "same images again: code 0" 0 "$RC"
check "same images again: nothing is replaced" 0 "$(count ' --scale | stop (backend|frontend)-')"

serving_project
printf 'backend-a1a1a1a\nbackend-dead\n' > "$STATE/svc_backend"
STUB_ENV="STUB_UNHEALTHY=backend-dead" run_deploy --build --skip-backup
check "leftover of an interrupted deploy: code 0" 0 "$RC"
in_order "leftover of an interrupted deploy: removed before the switch" " rm backend-dead" "--scale backend=2"
check "leftover of an interrupted deploy: one backend is left" "backend-b2b2b2b " "$(containers backend)"

serving_project
STUB_ENV="DEPLOY_MEMINFO=$TMP/meminfo_low" run_deploy --build --skip-backup
check "low memory: code 0" 0 "$RC"
contains "low memory: message" "$OUT" "restarted with a gap"
check "low memory: no second container" 0 "$(count ' --scale ')"
for service in backend frontend; do
    check "low memory: compose replaces $service" 1 "$(count "up -d --wait --wait-timeout 300 $service\$")"
done
serving_project
STUB_ENV="DEPLOY_MEMINFO=$TMP/meminfo_low DEPLOY_OVERLAP_MIN_MB=50" run_deploy --build --skip-backup
check "DEPLOY_OVERLAP_MIN_MB lowers the need: both switch" 2 "$(count ' --scale ')"

serving_project
run_deploy --build --skip-backup --recreate
check "--recreate: code 0" 0 "$RC"
check "--recreate: no second container and no reload" 0 "$(count ' --scale |-s reload|--dry-run')"
in_order "--recreate: the old way" "stop celery_worker celery_beat" \
    "db redis backend frontend celery_worker celery_beat" "force-recreate --wait --wait-timeout 300 nginx"

new_project; mkenv
run_deploy
check "first deploy: no second container" 0 "$(count ' --scale ')"
for service in backend frontend; do
    check "first deploy: $service is started" 1 "$(count "up -d --wait --wait-timeout 300 $service\$")"
done

# ── 6. server-setup.sh: a repeated run does not create a second swap ─────────
# Stubs of root commands; swap state and generated files live in the sandbox.
SS="$TMP/ss"
mkdir -p "$SS/bin" "$SS/etc/sysctl.d" "$SS/etc/fstab.d"
: > "$SS/fstab"
SS_LOG="$SS/calls.log"
for cmd in apt-get apt install curl gpg ufw systemctl sysctl useradd usermod chmod chown dpkg mkswap fallocate dd getent id install; do
    printf '#!/bin/sh\necho "%s $*" >> "%s"\nexit 0\n' "$cmd" "$SS_LOG" > "$SS/bin/$cmd"
done
# id -u must return 0 (root), getent group docker - success, user deploy is absent on the first run.
printf '#!/bin/sh\n[ "$1" = "-u" ] && { echo "${STUB_UID:-0}"; exit 0; }\nexit 1\n' > "$SS/bin/id"
printf '#!/bin/sh\nfor p in $STUB_SSHD_PORTS; do echo "port $p"; done\necho "addressfamily any"\n' > "$SS/bin/sshd"
printf '#!/bin/sh\necho "swapon $*" >> "%s"\n[ -f "%s/swap_on" ] && echo "/swapfile file 2G 0B -2"\nexit 0\n' "$SS_LOG" "$SS" > "$SS/bin/swapon"
printf '#!/bin/sh\necho "mkswap $*" >> "%s"\nexit 0\n' "$SS_LOG" > "$SS/bin/mkswap"
chmod +x "$SS/bin/"*
run_setup() {
    set +e
    SS_OUT=$(env -i PATH="$SS/bin:/usr/bin:/bin" HOME="$TMP" SS_ROOT="$SS" SWAP_FILE="$SS/swapfile" FSTAB_FILE="$SS/fstab" \
        SYSCTL_FILE="$SS/etc/sysctl.d/99-autoforyou.conf" SERVER_SETUP_SKIP_APT=1 SWAP_SIZE_GB=1 STUB_SSHD_PORTS="${STUB_SSHD_PORTS:-}" bash "$ROOT/scripts/server-setup.sh" 2>&1)
    SS_RC=$?
    set -e
}
STUB_SSHD_PORTS="2222 22"; export STUB_SSHD_PORTS
run_setup
check "server-setup (1st run): code 0" "0" "$SS_RC"
allow_line=$(grep -n '^ufw allow 2222/tcp' "$SS_LOG" | head -n 1 | cut -d: -f1 || true)
enable_line=$(grep -n '^ufw --force enable' "$SS_LOG" | head -n 1 | cut -d: -f1 || true)
if [ -n "$allow_line" ] && [ -n "$enable_line" ] && [ "$allow_line" -lt "$enable_line" ]; then ok "ufw: SSH port from sshd -T (2222) allowed before enable"; else bad "ufw: allow 2222 not before enable ($allow_line/$enable_line)"; fi
check "ufw: second sshd port (22) also allowed" "1" "$(grep -c '^ufw allow 22/tcp' "$SS_LOG" || true)"
check "ufw: allow 80 and 443 present" "2" "$(grep -cE '^ufw allow (80|443)/tcp' "$SS_LOG" || true)"
check "server-setup: swap created once" "1" "$(grep -c '^mkswap ' "$SS_LOG" || true)"
touch "$SS/swap_on"
run_setup
check "server-setup (repeat, swap already on): code 0" "0" "$SS_RC"
check "server-setup: repeat does not create a second swap" "1" "$(grep -c '^mkswap ' "$SS_LOG" || true)"
contains "server-setup: swap already exists - message" "$SS_OUT" "swap is already configured"
check "server-setup: vm.swappiness written to the sysctl file" "1" "$(grep -c '^vm.swappiness' "$SS/etc/sysctl.d/99-autoforyou.conf" || true)"
check "server-setup: swap entry in fstab is not duplicated" "1" "$(grep -c "$SS/swapfile" "$SS/fstab" || true)"
# sshd returned nothing: fallback port 22
: > "$SS_LOG"; rm -f "$SS/swap_on"
STUB_SSHD_PORTS="" run_setup
check "ufw: sshd -T empty - fallback port 22" "1" "$(grep -c '^ufw allow 22/tcp' "$SS_LOG" || true)"
# SSH_PORT out of range - refusal before any ufw changes
: > "$SS_LOG"
SS_OUT=$(env -i PATH="$SS/bin:/usr/bin:/bin" SS_ROOT="$SS" SWAP_FILE="$SS/swapfile" FSTAB_FILE="$SS/fstab" SYSCTL_FILE="$SS/etc/sysctl.d/99-autoforyou.conf" SERVER_SETUP_SKIP_APT=1 STUB_SSHD_PORTS="2222" SSH_PORT=70000 bash "$ROOT/scripts/server-setup.sh" 2>&1 || true)
contains "SSH_PORT out of 1-65535: refusal" "$SS_OUT" "1-65535"
check "SSH_PORT out of range: ufw not touched" "0" "$(grep -c '^ufw ' "$SS_LOG" || true)"
SS_OUT=$(env -i PATH="$SS/bin:/usr/bin:/bin" STUB_UID=1000 bash "$ROOT/scripts/server-setup.sh" 2>&1 || true)
contains "server-setup not as root: refusal" "$SS_OUT" "root"

echo
if [ "$fails" -eq 0 ]; then echo "All checks passed."; else echo "Failed checks: $fails"; exit 1; fi
