#!/usr/bin/env bash
# deploy.sh - deploys the stack on any Linux VPS with Docker Engine and Compose v2 (task 7.5).
#
# Order: checks -> git pull (--pull) -> DB backup -> build and start with tag IMAGE_TAG=<git short sha>
#          -> smoke (/healthz and / via local nginx) -> result.
#          Visitors are served throughout: the new backend and frontend start next to the old ones, which are
#          removed only when the new ones are healthy; nginx reloads instead of restarting. So a DB migration must
#          work with the old code too; for one that does not, use --recreate (docs/RUNBOOK.md).
#          With --pull-images the images of this commit are downloaded from a registry (built by CI, job
#          `images`) and checked BEFORE the backup; nothing is built on the server. If start or smoke fails,
#          images of the previous deploy are brought up automatically (.deploy/previous_tag).
#
# Usage: ./deploy.sh [--pull] [--build | --pull-images] [--skip-backup] [--recreate] [--rollback] [--smoke-e2e] [--help]
#
# Environment variables (all optional):
#   DEPLOY_ENV_FILE       settings file (default: .env in the script directory)
#   COMPOSE_FILE          compose files (standard Compose variable, separator :)
#   COMPOSE_PROJECT_NAME  Compose project name (standard Compose variable)
#   EXPECTED_SHA          full sha of the commit that must be on the server after --pull (set by CI)
#   DEPLOY_WAIT_TIMEOUT   seconds for `up --wait` (default 300)
#   DEPLOY_SEQUENTIAL_BUILD  1 = build images one after another, for a weak machine that must keep serving
#   DEPLOY_OVERLAP_MIN_MB  free memory needed to run a second backend or frontend (default 600); below it the
#                          service is stopped before the new one starts
#   IMAGE_REGISTRY        required with --pull-images: where CI publishes the images, e.g. ghcr.io/<owner>
#   DEPLOY_PULL_RETRIES, DEPLOY_PULL_SLEEP  number and pause (s) of download attempts (3 and 20)
#
# Exit code 75: --pull-images could not download an image; nothing was touched, try again later.
#   DEPLOY_SMOKE_RETRIES, DEPLOY_SMOKE_SLEEP  number and pause (s) of smoke attempts (15 and 2)
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

ENV_FILE="${DEPLOY_ENV_FILE:-.env}"
STATE_DIR=".deploy"
# Tag check is_image_tag is shared with scripts/lib-image-tag.sh; IMAGE_TAG is not read from .deploy here:
# deploy.sh sets IMAGE_TAG itself for each command.
export IMAGE_TAG_LIB_NO_AUTO=1
# shellcheck source=/dev/null  # scripts/lib-image-tag.sh: CI runs shellcheck without -x
. scripts/lib-image-tag.sh
WAIT_TIMEOUT="${DEPLOY_WAIT_TIMEOUT:-300}"
SMOKE_RETRIES="${DEPLOY_SMOKE_RETRIES:-15}"
SMOKE_SLEEP="${DEPLOY_SMOKE_SLEEP:-2}"
# Services we wait for (healthy), besides nginx. bot exits with 0 without a token, so bot and backup are not
# waited for: they are started by a second call without --wait.
APP_SERVICES=(db redis backend frontend celery_worker celery_beat)
OVERLAP_MIN_MB="${DEPLOY_OVERLAP_MIN_MB:-600}"
# Services with a `build:` section in docker-compose.yml; bot and celery use the backend image.
BUILD_SERVICES=(backend frontend backup)
PULL_RETRIES="${DEPLOY_PULL_RETRIES:-3}"
PULL_SLEEP="${DEPLOY_PULL_SLEEP:-20}"
EXIT_DOWNLOAD_FAILED=75

log() { echo "[deploy] $*"; }
warn() { echo "[deploy] WARNING: $*" >&2; }
die() { echo "ERROR: $*" >&2; exit 1; }

usage() {
    cat <<'USAGE'
Usage: ./deploy.sh [options]

  --pull         run git pull --ff-only before the deploy
  --build        rebuild images (usually needed on the server after --pull)
  --pull-images  download the images of this commit from IMAGE_REGISTRY instead of building them
  --skip-backup  do not back up the DB before the deploy (only deliberately)
  --recreate     stop the old containers before starting the new ones (the site is down for a minute or two):
                 for a DB migration that the old code cannot work with
  --rollback     bring up images of the previous deploy (.deploy/previous_tag); DB data is not rolled back
  --smoke-e2e    run Playwright @smoke after the deploy (needs node/npx and `npm ci` in frontend/)
  --help         this help

Settings are read from .env (or DEPLOY_ENV_FILE). Details: DEPLOY_NOTES.md.
USAGE
}

DO_PULL=0
DO_BUILD=0
DO_PULL_IMAGES=0
SKIP_BACKUP=0
DO_ROLLBACK=0
DO_E2E=0
RECREATE=0
for arg in "$@"; do
    case "$arg" in
        --pull) DO_PULL=1 ;;
        --build) DO_BUILD=1 ;;
        --pull-images) DO_PULL_IMAGES=1 ;;
        --skip-backup) SKIP_BACKUP=1 ;;
        --rollback) DO_ROLLBACK=1 ;;
        --recreate) RECREATE=1 ;;
        --smoke-e2e) DO_E2E=1 ;;
        --help | -h) usage; exit 0 ;;
        *) usage >&2; die "unknown argument: $arg" ;;
    esac
done

[ "$DO_BUILD" = 0 ] || [ "$DO_PULL_IMAGES" = 0 ] || die "--build and --pull-images exclude each other."

# ─── Protection against parallel deploys ──────────────────────────────────────────
# A parallel deploy/rollback would mix up tags and containers. The lock is released on exit.
command -v flock > /dev/null 2>&1 || die "the flock utility is required (package util-linux)."
(umask 077 && mkdir -p "$STATE_DIR")
exec 9> "$STATE_DIR/lock"
flock -n 9 || die "deploy is already running (lock $STATE_DIR/lock). Wait for it to finish."

# ─── Loading settings ───────────────────────────────────────────────────────
# The file is not executed as shell (values may contain spaces, # and $): only KEY=VALUE lines are read.
# `KEY = value`, `KEY: value`, `export KEY=value` are read differently by Compose: errors with line number.
# Quotes and CRLF are stripped as in Compose. Variables already in the environment are not overwritten,
# EXCEPT check keys (SECURITY_KEYS): their values come only from the file, never from the shell.
SECURITY_KEYS=(DEBUG CORS_ALLOW_ALL_ORIGINS ALLOWED_HOSTS TLS_MODE SITE_URL DOMAIN SECRET_KEY NUM_PROXIES)
# Variables that change the behavior of the shell, the loader or Docker/git do not belong in .env.
is_dangerous_key() {
    case "$1" in
        BASH_ENV | ENV | LD_PRELOAD | LD_LIBRARY_PATH | PATH | IFS | PS4 | SHELLOPTS | BASHOPTS | DOCKER_HOST | DOCKER_CONFIG | GIT_*) return 0 ;;
    esac
    return 1
}
load_env() {
    local line key val n=0 k
    local -A from_file=()
    for k in "${SECURITY_KEYS[@]}"; do unset "$k"; done
    while IFS= read -r line || [ -n "$line" ]; do
        n=$((n + 1))
        line="${line%$'\r'}"
        line="${line#"${line%%[![:space:]]*}"}"
        case "$line" in '' | '#'*) continue ;; esac
        if ! [[ "$line" =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
            die "$ENV_FILE, line $n: expected KEY=value, no spaces around '=' or 'export' ('${line%%=*}')."
        fi
        key="${BASH_REMATCH[1]}"
        val="${BASH_REMATCH[2]}"
        is_dangerous_key "$key" && die "$ENV_FILE, line $n: variable $key is not allowed in .env."
        if [[ "$val" =~ ^\"(.*)\"[[:space:]]*$ ]] || [[ "$val" =~ ^\'(.*)\'[[:space:]]*$ ]]; then
            val="${BASH_REMATCH[1]}"
        else
            val="${val%%[[:space:]]#*}"
            val="${val%"${val##*[![:space:]]}"}"
        fi
        # A repeated key in the file: the last line wins (as in Compose).
        if [ -z "${!key+x}" ] || [ -n "${from_file[$key]+x}" ]; then
            export "$key=$val"
            from_file[$key]=1
        fi
    done < "$ENV_FILE"
}

if [ ! -f "$ENV_FILE" ]; then
    die "$ENV_FILE not found. Create it: cp .env.example .env and fill it in (DEPLOY_NOTES.md)."
fi
load_env

dc() { docker compose --env-file "$ENV_FILE" "$@"; }
# For scripts/backup.sh and restore.sh: the same env file (COMPOSE_FILE / COMPOSE_PROJECT_NAME).
export COMPOSE_CMD="docker compose --env-file $ENV_FILE"

is_true() { [[ "$(printf '%s' "${1:-}" | tr '[:upper:]' '[:lower:]')" =~ ^(true|1|yes)$ ]]; }

require_var() {
    local name="$1"
    if [ -z "${!name:-}" ]; then
        die "$name is not set. Add it to $ENV_FILE before the deploy."
    fi
}

# ─── Checks ────────────────────────────────────────────────────────────────
detect_platform() {
    local arch
    arch="$(uname -m)"
    case "$arch" in
        x86_64 | amd64) PLATFORM="linux/amd64" ;;
        aarch64 | arm64) PLATFORM="linux/arm64" ;;
        *) die "architecture '$arch' is not supported (x86_64 or aarch64/arm64 required)." ;;
    esac
    export DOCKER_DEFAULT_PLATFORM="${DOCKER_DEFAULT_PLATFORM:-$PLATFORM}"
    log "Architecture $arch, image platform $DOCKER_DEFAULT_PLATFORM."
}

check_docker() {
    command -v docker > /dev/null 2>&1 || die "docker not found. Install Docker Engine (scripts/server-setup.sh or DEPLOY_NOTES.md)."
    docker compose version > /dev/null 2>&1 || die "Docker Compose v2 is required (command 'docker compose')."
    docker info > /dev/null 2>&1 || die "no access to Docker: the daemon is not running or the user is not in the docker group."
}

preflight() {
    require_var SECRET_KEY
    require_var POSTGRES_PASSWORD
    require_var DATABASE_URL
    require_var DOMAIN

    # Safety net against copy-paste from templates.
    if grep -qi "REPLACE" <<< "$SECRET_KEY"; then
        echo "ERROR: SECRET_KEY looks like a placeholder (contains 'REPLACE')." >&2
        echo "       Generate a real key:" >&2
        echo "       python -c \"from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())\"" >&2
        exit 1
    fi
    if grep -qiE "local-docker-dev|django-insecure" <<< "$SECRET_KEY"; then
        die "SECRET_KEY is a dev fallback (local-docker-dev / django-insecure) - do not use on prod."
    fi
    if grep -qiE "^(autoforyou_dev_pass|autopass123|password|changeme)$" <<< "$POSTGRES_PASSWORD"; then
        die "POSTGRES_PASSWORD is a known dev/placeholder value - change it before deploying."
    fi
    if grep -q "host.docker.internal" <<< "$DATABASE_URL"; then
        die "DATABASE_URL still points to host.docker.internal - update to db:5432 for Docker deployment."
    fi
    if grep -q '<[A-Za-z_]*>' <<< "$DATABASE_URL ${REDIS_URL:-}"; then
        die "DATABASE_URL or REDIS_URL contains a placeholder like <POSTGRES_PASSWORD>. Set the real password."
    fi

    # DEBUG=true in production turns off SECURE_* headers, shows tracebacks and makes Celery synchronous.
    if is_true "${DEBUG:-false}"; then
        die "DEBUG is enabled. Set DEBUG=false in $ENV_FILE before deploying."
    fi
    # Combined with CORS_ALLOW_CREDENTIALS=true, open CORS lets any site call the API as the user.
    if is_true "${CORS_ALLOW_ALL_ORIGINS:-false}"; then
        die "CORS_ALLOW_ALL_ORIGINS is enabled. Set it to false and list real origins in CORS_ALLOWED_ORIGINS."
    fi

    # Django takes the client address from X-Forwarded-For by this count; with nginx as the only hop it is 1.
    # Anything else puts all visitors under one per-IP limit or lets them forge the address.
    if [ "${NUM_PROXIES:-}" != 1 ]; then
        die "NUM_PROXIES='${NUM_PROXIES:-}', but the site behind nginx (also with Cloudflare) needs NUM_PROXIES=1."
    fi

    case "${TLS_MODE:-}" in
        off | external | selfsigned | letsencrypt) ;;
        *) die "TLS_MODE='${TLS_MODE:-}' is not supported (off, external, selfsigned, letsencrypt)." ;;
    esac
    if [ "$TLS_MODE" != "off" ] && [[ "${SITE_URL:-}" != https://* ]]; then
        die "TLS_MODE=$TLS_MODE, but SITE_URL='${SITE_URL:-}' does not start with https://."
    fi

    # DOMAIN must pass ALLOWED_HOSTS: otherwise Django answers 400 to every request (including /healthz).
    local found=0 host
    local -a hosts
    IFS=',' read -r -a hosts <<< "${ALLOWED_HOSTS:-}"
    for host in "${hosts[@]}"; do
        host="${host//[[:space:]]/}"
        [ "$host" = "*" ] && die "ALLOWED_HOSTS contains '*': Host header spoofing. List the real domains."
        # As in Django: '.example.test' covers example.test and any subdomain.
        if [ "$host" = "$DOMAIN" ]; then found=1; fi
        if [[ "$host" == .* ]] && { [ "${host#.}" = "$DOMAIN" ] || [[ "$DOMAIN" == *"$host" ]]; }; then found=1; fi
    done
    [ "$found" = 1 ] || die "ALLOWED_HOSTS ('${ALLOWED_HOSTS:-}') does not contain DOMAIN ($DOMAIN)."

    # Frozen modules (WAVE-1): they must be off in production. A warning, not an error.
    local flag
    for flag in LOTS_ENABLED B2B_ENABLED DEALERS_ENABLED SHIPMENTS_ENABLED VIN_REPORTS_ENABLED; do
        if is_true "${!flag:-false}"; then
            warn "$flag=true with DEBUG=false: the module is frozen by the launch plan. Is this intentional?"
        fi
    done

    if [ "$DO_E2E" = 1 ] && ! command -v npx > /dev/null 2>&1; then
        die "--smoke-e2e needs node/npx (and 'npm ci' in frontend/). Without them, curl smoke still runs."
    fi

    if [ "$DO_PULL_IMAGES" = 1 ]; then
        require_var IMAGE_REGISTRY
        [[ "$IMAGE_REGISTRY" =~ ^[a-z0-9.-]+(:[0-9]+)?(/[a-z0-9._-]+)+$ ]] ||
            die "IMAGE_REGISTRY='$IMAGE_REGISTRY' is not a lowercase registry path like ghcr.io/owner."
    fi

    detect_platform
    check_docker
    # Empty required compose variables (REDIS_PASSWORD, NEXT_PUBLIC_*) fail here, before backup/build.
    dc config --quiet || die "docker compose config failed: check the variables in $ENV_FILE."
    log "Checks passed."
}

# ─── Tag state ─────────────────────────────────────────────────────────────
# The tag goes into docker commands: we read only a git sha or 'local'.
read_state() {
    local v=""
    if [ -s "$STATE_DIR/$1" ]; then v="$(tr -d '[:space:]' < "$STATE_DIR/$1")"; fi
    if [ -n "$v" ] && ! is_image_tag "$v"; then
        die "$STATE_DIR/$1 is corrupted (expected a git sha, got '$v'). Delete the file manually."
    fi
    printf '%s' "$v"
}
write_state() { (umask 077 && mkdir -p "$STATE_DIR" && printf '%s\n' "$2" > "$STATE_DIR/$1"); }

# ─── Steps ────────────────────────────────────────────────────────────────
do_pull() {
    log "git pull --ff-only"
    git pull --ff-only
}

LAST_DUMP=""
do_backup() {
    if [ "$SKIP_BACKUP" = 1 ]; then
        warn "backup skipped (--skip-backup)."
        return 0
    fi
    if [ -z "$(dc ps -q db 2> /dev/null || true)" ]; then
        log "The DB container is not created yet (first start) - nothing to back up."
        return 0
    fi
    log "Backup before the deploy: scripts/backup.sh --now"
    # backup.sh does not read the tag from .deploy itself: pass the running stack's tag explicitly.
    IMAGE_TAG="${CURRENT:-}" ./scripts/backup.sh --now || die "backup failed, deploy cancelled (--skip-backup)."
    local dir="${BACKUP_DIR:-./backups}"
    LAST_DUMP="$(find "$dir" -maxdepth 1 -name 'autoforyou_*.dump' 2> /dev/null | sort | tail -n 1 || true)"
    if [ -n "$LAST_DUMP" ]; then
        log "Dump before the deploy: $LAST_DUMP (to roll back data: ./scripts/restore.sh $LAST_DUMP)"
    fi
}

image_label() { # $1 = image, $2 = label; empty if the image has no such label
    docker image inspect -f "{{ index .Config.Labels \"$2\" }}" "$1"
}

download_image() { # $1 = reference
    local i
    for ((i = 1; i <= PULL_RETRIES; i++)); do
        docker pull "$1" && return 0
        [ "$i" = "$PULL_RETRIES" ] || sleep "$PULL_SLEEP"
    done
    return 1
}

# Downloads and checks all images of a commit, and only then gives them the local names Compose starts:
# a failure leaves the running site and its images as they were.
pull_images() { # $1 = full sha, $2 = local tag
    local sha="$1" tag="$2" name ref value var
    for name in "${BUILD_SERVICES[@]}"; do
        ref="$IMAGE_REGISTRY/autoforyou-$name:$sha"
        log "Downloading $ref"
        if ! download_image "$ref"; then
            echo "ERROR: could not download $ref (network, no access, or CI has not published it). The running site is not touched." >&2
            exit "$EXIT_DOWNLOAD_FAILED"
        fi
        value="$(image_label "$ref" org.opencontainers.image.revision)"
        [ "$value" = "$sha" ] || die "$ref was built from commit '$value', not from $sha."
        value="$(docker image inspect -f '{{.Os}}/{{.Architecture}}' "$ref")"
        [ "$value" = "$PLATFORM" ] || die "$ref is for $value, but this server is $PLATFORM."
    done
    # Next.js bakes these into the browser code at build time: .env cannot change them afterwards.
    ref="$IMAGE_REGISTRY/autoforyou-frontend:$sha"
    for var in NEXT_PUBLIC_API_URL NEXT_PUBLIC_SITE_URL NEXT_PUBLIC_IMAGE_HOSTS; do
        value="$(image_label "$ref" "autoforyou.${var,,}")"
        [ "$value" = "${!var:-}" ] ||
            die "the frontend image was built with $var='$value', but $ENV_FILE has '${!var:-}'. Make the repository variable and $ENV_FILE equal."
    done
    for name in "${BUILD_SERVICES[@]}"; do
        docker tag "$IMAGE_REGISTRY/autoforyou-$name:$sha" "autoforyou-$name:$tag" || die "could not tag autoforyou-$name:$tag."
    done
}

# Health of a container; "stopped" if it does not run.
health_of() { # $1 = id
    docker inspect -f '{{if .State.Running}}{{.State.Health.Status}}{{else}}stopped{{end}}' "$1"
}

# True if compose would leave the container of a service as it is. Compose is asked itself: `config --hash` does
# not give the hash it writes to a container of a service with a `build:` section.
is_unchanged() { # $1 = tag, $2 = service, then --no-build or nothing
    local tag="$1" service="$2" plan
    shift 2
    plan="$(IMAGE_TAG="$tag" dc up -d "$@" --no-deps --dry-run "$service" 2>&1)" || return 1
    ! grep -q Recreate <<< "$plan"
}

free_memory_mb() {
    awk '/^MemAvailable:/ {print int($2 / 1024)}' "${DEPLOY_MEMINFO:-/proc/meminfo}"
}

nginx_reload() {
    # The pause lets the new workers take over before the caller goes on.
    dc exec -T nginx nginx -s reload > /dev/null 2>&1 && sleep 1
}

# True if the running nginx can take the new templates by a reload: it serves, and compose would not change it.
nginx_is_current() { # $1 = tag, then --no-build or nothing
    local tag="$1" id
    shift
    id="$(dc ps -aq nginx)"
    [ -n "$id" ] && [ "$(health_of "$id")" = healthy ] && is_unchanged "$tag" nginx "$@"
}

# The templates are rendered when the container starts: render them again in the running one. A config that
# nginx refuses is not loaded, and recreating the container with it would take the site down.
nginx_render_and_reload() {
    dc exec -T -e NGINX_RENDER_ONLY=1 nginx sh -c '. /nginx-src/docker-entrypoint.d/15-afy-nginx-setup.sh && nginx -t' &&
        nginx_reload
}

# Removes containers that are replaced. nginx keeps resolved addresses for 10 s: the first reload makes it
# learn the address of the new container before the old one stops, the second makes it forget the old one.
retire() { # container ids
    [ "$#" -gt 0 ] || return 0
    nginx_reload || true
    docker stop "$@" > /dev/null || return 1
    nginx_reload || true
    docker rm "$@" > /dev/null || return 1
}

# Brings a service to the image of tag $1 without a gap: the new container starts next to the old one, which is
# removed only after the new one is healthy. Until the new one listens, nginx and Node get "connection refused"
# from its address and take the other. With nothing serving, or not enough memory for two, compose replaces the
# container as usual.
switch_service() { # $1 = tag, $2 = service, then --no-build or nothing
    local tag="$1" service="$2" id free=""
    shift 2
    local -a ids=() serving=() leftover=() failed=()
    local -a wait_up=(up -d "$@" --wait --wait-timeout "$WAIT_TIMEOUT")
    mapfile -t ids < <(dc ps -aq "$service")
    for id in "${ids[@]}"; do
        if [ "$(health_of "$id")" = healthy ]; then serving+=("$id"); else leftover+=("$id"); fi
    done
    if [ "${#serving[@]}" -gt 0 ]; then
        # Nothing to replace: a rollback after the new one failed to start.
        if [ "${#serving[@]}" = 1 ] && is_unchanged "$tag" "$service" "$@"; then
            retire "${leftover[@]}"
            return
        fi
        free="$(free_memory_mb)"
        if [ "${free:-0}" -lt "$OVERLAP_MIN_MB" ]; then
            warn "only ${free:-0} MB of memory is free (need $OVERLAP_MIN_MB): $service is restarted with a gap."
            serving=()
        fi
    fi
    if [ "${#serving[@]}" = 0 ]; then
        IMAGE_TAG="$tag" dc "${wait_up[@]}" "$service"
        return
    fi
    retire "${leftover[@]}" || return 1
    log "Starting the new $service next to the old one"
    if ! IMAGE_TAG="$tag" dc "${wait_up[@]}" --no-recreate --scale "$service=$((${#serving[@]} + 1))" "$service"; then
        warn "the new $service did not become healthy: removing it, the old one keeps serving."
        mapfile -t ids < <(dc ps -aq "$service")
        for id in "${ids[@]}"; do
            if [[ " ${serving[*]} " != *" $id "* ]]; then
                docker logs --tail 50 "$id" >&2 || true
                failed+=("$id")
            fi
        done
        retire "${failed[@]}" || warn "could not remove the failed $service container"
        return 1
    fi
    log "Removing the old $service"
    retire "${serving[@]}"
}

up_stack() { # $1 = tag; $2 = --build, --no-build (the images must be there already) or empty
    local tag="$1" build="${2:-}" service
    local -a no_build=()
    if [ "$build" = --no-build ]; then no_build=(--no-build); build=""; fi
    local -a args=(up -d --wait --wait-timeout "$WAIT_TIMEOUT" "${no_build[@]}")
    # Build first, then start: the backend image is built only by the backend service, while celery/bot take
    # it by tag. With `up --build`, Compose may ask the registry for this tag before the build ends
    # build finished ("pull access denied for autoforyou-backend", CI 2026-11-03).
    if [ -n "$build" ]; then
        if [ "${DEPLOY_SEQUENTIAL_BUILD:-}" = 1 ]; then
            # Parallel builds on an HDD starve the running site of disk and memory.
            for service in "${BUILD_SERVICES[@]}"; do
                IMAGE_TAG="$tag" dc build "$service" || return 1
            done
        else
            IMAGE_TAG="$tag" dc build || return 1
        fi
    fi
    if [ "$RECREATE" = 1 ]; then
        # Worker and beat stop before the backend of another version starts, so an old worker takes no task of the
        # new code. The reverse is not covered: on a rollback see docs/RUNBOOK.md.
        IMAGE_TAG="$tag" dc stop celery_worker celery_beat || return 1
        IMAGE_TAG="$tag" dc "${args[@]}" "${APP_SERVICES[@]}" || return 1
        recreate_nginx "$tag" "${no_build[@]}" || return 1
        IMAGE_TAG="$tag" dc up -d "${no_build[@]}" || return 1
        return 0
    fi
    local reload_nginx=0
    if nginx_is_current "$tag" "${no_build[@]}"; then
        # First of all: a refused config stops the deploy before anything is touched, and the new one makes
        # nginx try the second container during the switch.
        log "Reloading nginx with the new templates"
        nginx_render_and_reload || { warn "the new nginx config was not loaded: nginx keeps serving the old one."; return 1; }
        reload_nginx=1
    fi
    # See above about worker and beat. bot keeps working until its turn at the end.
    IMAGE_TAG="$tag" dc stop celery_worker celery_beat || return 1
    IMAGE_TAG="$tag" dc "${args[@]}" db redis || return 1
    switch_service "$tag" backend "${no_build[@]}" || return 1
    switch_service "$tag" frontend "${no_build[@]}" || return 1
    # From here on --no-deps: compose must not touch the containers just switched.
    IMAGE_TAG="$tag" dc "${args[@]}" --no-deps celery_worker celery_beat || return 1
    if [ "$reload_nginx" = 1 ]; then
        # A container replaced with a gap has a new address.
        nginx_reload || return 1
    else
        recreate_nginx "$tag" "${no_build[@]}" || return 1
    fi
    # The other services (bot, backup, mailpit in e2e): without --wait.
    local -a others=()
    mapfile -t others < <(IMAGE_TAG="$tag" dc config --services |
        grep -vxE 'db|redis|backend|frontend|nginx|celery_worker|celery_beat')
    [ "${#others[@]}" = 0 ] || IMAGE_TAG="$tag" dc up -d "${no_build[@]}" --no-deps "${others[@]}" || return 1
}

# Compose changes the container itself (ports, environment, image), or there is none that serves.
recreate_nginx() { # $1 = tag, then --no-build or nothing
    local tag="$1"
    shift
    log "Recreating nginx"
    IMAGE_TAG="$tag" dc up -d "$@" --no-deps --force-recreate --wait --wait-timeout "$WAIT_TIMEOUT" nginx
}

# Each deploy leaves images with its tag (~1.5 GB each): keep only the current and previous tag
# (needed for --rollback); other tags and dangling layers are removed so the server disk does not fill up.
prune_old_tags() {
    local prev ref tag
    prev="$(read_state previous_tag)"
    log "Removing old image tags (keeping $TAG${prev:+ and $prev})"
    # Local names carry the short sha, names downloaded from a registry the full one: compare by prefix.
    docker image ls --format '{{.Repository}}:{{.Tag}}' |
        { grep -E '^(autoforyou-[a-z_]+:[0-9a-f]{7,40}|.+/autoforyou-(backend|frontend|backup):[0-9a-f]{40})$' || true; } |
        while read -r ref; do
            tag="${ref##*:}"
            if [[ "$tag" == "$TAG"* ]] || { [ -n "$prev" ] && [[ "$tag" == "$prev"* ]]; }; then continue; fi
            docker image rm "$ref" > /dev/null 2>&1 || warn "could not remove $ref (in use by a container?)"
        done
    docker image prune -f > /dev/null || warn "docker image prune failed"
    # Layers of old builds are not images and survive both removals above; a week of cache keeps builds fast.
    docker builder prune -f --filter until=168h > /dev/null || warn "docker builder prune failed"
}

smoke_check() { # $1 = path
    local path="$1" i code
    for ((i = 1; i <= SMOKE_RETRIES; i++)); do
        code="$(curl -s "${SMOKE_CURL_OPTS[@]}" -o /dev/null -w '%{http_code}' -m 10 --resolve "$SMOKE_HOST:$SMOKE_PORT:127.0.0.1" "$SMOKE_SCHEME://$SMOKE_HOST:$SMOKE_PORT$path" || true)"
        if [ "$code" = "200" ]; then return 0; fi
        # Behind an external balancer the request from the server is untrusted: Django may redirect to https.
        if [ "${TLS_MODE:-}" = "external" ] && [[ "$code" =~ ^30[1278]$ ]]; then return 0; fi
        sleep "$SMOKE_SLEEP"
    done
    echo "[deploy] smoke: $SMOKE_SCHEME://$SMOKE_HOST:$SMOKE_PORT$path returned '$code', expected 200" >&2
    return 1
}

smoke() {
    # Checks local nginx with the site name from DOMAIN/SITE_URL via --resolve: no DNS or Cloudflare.
    if [ "$TLS_MODE" = "selfsigned" ] || [ "$TLS_MODE" = "letsencrypt" ]; then
        SMOKE_SCHEME="https"
        SMOKE_HOST="${SITE_URL#*://}"
        SMOKE_HOST="${SMOKE_HOST%%/*}"
        SMOKE_HOST="${SMOKE_HOST%%:*}"
        SMOKE_PORT="${NGINX_HTTPS_PORT:-443}"
    else
        SMOKE_SCHEME="http"
        SMOKE_HOST="$DOMAIN"
        SMOKE_PORT="${NGINX_PORT:-80}"
    fi
    # Certificate check is off only for selfsigned and the temporary letsencrypt cert (before init).
    SMOKE_CURL_OPTS=()
    if [ "$TLS_MODE" = "selfsigned" ]; then
        SMOKE_CURL_OPTS=(-k)
    elif [ "$TLS_MODE" = "letsencrypt" ] && dc exec -T nginx sh -c "[ -e /etc/letsencrypt/live/$DOMAIN/.dummy ]" > /dev/null 2>&1; then
        warn "nginx has a temporary certificate (init-letsencrypt.sh not run): smoke cert check is off."
        SMOKE_CURL_OPTS=(-k)
    fi
    log "Smoke: $SMOKE_SCHEME://$SMOKE_HOST:$SMOKE_PORT (via 127.0.0.1) /healthz and /"
    smoke_check /healthz && smoke_check /
}

smoke_e2e() {
    log "Playwright @smoke against $SMOKE_SCHEME://$SMOKE_HOST"
    local base="$SMOKE_SCHEME://$SMOKE_HOST"
    if [ "$SMOKE_SCHEME" = "https" ] && [ "$SMOKE_PORT" != "443" ]; then base="$base:$SMOKE_PORT"; fi
    if [ "$SMOKE_SCHEME" = "http" ] && [ "$SMOKE_PORT" != "80" ]; then base="$base:$SMOKE_PORT"; fi
    (cd frontend && E2E_BASE_URL="$base" E2E_ALLOW_REMOTE=1 npx playwright test --project=smoke --grep @smoke)
}

images_exist() { # $1 = tag
    docker image inspect "autoforyou-backend:$1" "autoforyou-frontend:$1" "autoforyou-backup:$1" > /dev/null 2>&1
}

# Brings up images with tag $1. DB migrations are not rolled back automatically.
roll_to() {
    local tag="$1"
    images_exist "$tag" || die "images with tag '$tag' not found locally (docker image ls); no rollback."
    log "Bringing up images with tag $tag"
    up_stack "$tag" --no-build || die "could not bring up images $tag."
}

rollback_notice() {
    warn "DB migrations are NOT rolled back automatically. If old code does not fit a new migration,"
    warn "restore data if needed: ./scripts/restore.sh ${LAST_DUMP:-<dump from backups/>} (DEPLOY_NOTES.md)."
}

manual_rollback() {
    local prev cur
    prev="$(read_state previous_tag)"
    cur="$(read_state current_tag)"
    [ -n "$prev" ] || die "no $STATE_DIR/previous_tag: nowhere to roll back (no earlier deploy)."
    roll_to "$prev"
    # Swap them so that a repeated --rollback brings things back.
    write_state current_tag "$prev"
    [ -n "$cur" ] && write_state previous_tag "$cur"
    rollback_notice
    log "Rollback to $prev done."
}

# ─── Main scenario ─────────────────────────────────────────────────────────
preflight

if [ "$DO_ROLLBACK" = 1 ]; then
    manual_rollback
    exit 0
fi

[ "$DO_PULL" = 1 ] && do_pull

# CI passes the SHA of the commit that passed the checks; exactly that commit must be on the server.
if [ -n "${EXPECTED_SHA:-}" ]; then
    [[ "$EXPECTED_SHA" =~ ^[0-9a-f]{40}$ ]] || die "EXPECTED_SHA must be a full git sha (40 hex characters)."
    HEAD_SHA="$(git rev-parse HEAD 2> /dev/null || true)"
    if [ "$HEAD_SHA" != "$EXPECTED_SHA" ]; then
        die "the server is not at the commit that passed CI (server ${HEAD_SHA:-unknown}, need $EXPECTED_SHA). Deploy cancelled; for the newest commit run the workflow again."
    fi
fi

TAG="$(git rev-parse --short HEAD 2> /dev/null || true)"
[ -n "$TAG" ] || die "could not determine the git commit for IMAGE_TAG (run from a repository clone)."
CURRENT="$(read_state current_tag)"

if [ "$DO_PULL_IMAGES" = 1 ]; then
    FULL_SHA="$(git rev-parse HEAD)"
    pull_images "$FULL_SHA" "$TAG"
fi

# Cloudflare: update the IP ranges before the start; nginx reads them when its templates are rendered.
if is_true "${CLOUDFLARE_PROXY:-false}"; then
    log "CLOUDFLARE_PROXY=true: scripts/update-cloudflare-ips.sh"
    ./scripts/update-cloudflare-ips.sh
fi

do_backup

log "Deploying tag $TAG (currently running: ${CURRENT:-none})"
BUILD_ARG=""
[ "$DO_BUILD" = 1 ] && BUILD_ARG="--build"
[ "$DO_PULL_IMAGES" = 1 ] && BUILD_ARG="--no-build"

fail_deploy() {
    echo "ERROR: $1" >&2
    PREV="$(read_state previous_tag)"
    if [ -n "$CURRENT" ] && [ "$CURRENT" != "$TAG" ]; then PREV="$CURRENT"; fi
    if [ -z "$PREV" ]; then
        warn "no previous images (first deploy) - nowhere to roll back. Logs: docker compose logs --tail 100"
    else
        warn "automatic rollback to $PREV"
        if images_exist "$PREV" && up_stack "$PREV" --no-build; then
            log "Rollback to $PREV done."
        else
            warn "rollback to $PREV failed. See: docker compose ps; docker compose logs --tail 100"
        fi
        rollback_notice
    fi
    exit 1
}

up_stack "$TAG" "$BUILD_ARG" || fail_deploy "the new version was not started (see above)."
smoke || fail_deploy "smoke check failed."
if [ "$DO_E2E" = 1 ]; then
    smoke_e2e || fail_deploy "Playwright @smoke failed."
fi

# Tags change only after a successful smoke: a failed deploy must not overwrite the real previous tag
# (else a manual --rollback would bring up the same tag, and prune_old_tags would delete old images).
if [ -n "$CURRENT" ] && [ "$CURRENT" != "$TAG" ]; then write_state previous_tag "$CURRENT"; fi
write_state current_tag "$TAG"
prune_old_tags
log "Done. Tag $TAG is running."
dc ps
