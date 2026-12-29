#!/usr/bin/env bash
# e2e-run.sh - one Playwright run on the e2e stack with one command (task 9.58).
#
# It does the following in order:
#   1. checks the keys of .env.e2e against .env.e2e.example (prints only the NAMES of missing keys);
#   2. stops the dev stack: `docker compose down` WITHOUT -v (dev stack volumes are never touched);
#   3. brings up the e2e stack (`up -d --build`) and waits until the services are healthy;
#   4. flushes Redis (FLUSHALL) and seeds the data (`manage.py e2e_seed`);
#   5. runs Playwright from frontend/ with your arguments; E2E_PASSWORD comes from .env.e2e, not printed;
#   6. ALWAYS, even after a failure: `scripts/e2e-cleanup.sh` and `docker compose up -d --scale bot=0`
#      (dev stack back); on success deletes frontend/playwright-report.
# From a git worktree: the dev stack is addressed as project autoforyou of the main copy (its .env and
# volumes); .env.e2e and frontend/node_modules are temporarily taken from there and removed after the run
# (E2E_DEV_DIR - another dev stack folder). Exit code = Playwright exit code (2 - keys missing, 1 - no stack).
#
# Examples:
#   ./scripts/e2e-run.sh                                   # the whole suite
#   ./scripts/e2e-run.sh e2e/lead.spec.ts --project=chromium
#   ./scripts/e2e-run.sh --grep @smoke
# Once: cp .env.e2e.example .env.e2e (and fill in SECRET_KEY). From PowerShell: scripts\e2e-run.ps1.

ENV_FILE=.env.e2e
EXAMPLE_FILE=.env.e2e.example
STACK=(docker compose -p autoforyou-e2e --env-file .env.e2e -f docker-compose.yml -f docker-compose.e2e.yml)
# The dev stack is always addressed explicitly: in a git worktree the default project name is the folder name,
# and `down`/`up` would hit a foreign (empty) project with new volumes instead of the real autoforyou.
DEV_PROJECT=autoforyou
COPIED_ENV=0
LINKED_NM=0

log() { echo "[e2e-run] $*"; }

# Root of the main repository copy (first line of `git worktree list`): dev stack .env, .env.e2e and
# frontend/node_modules are there. E2E_DEV_DIR overrides it. Outside git - the current folder.
dev_dir() {
    if [ -n "${E2E_DEV_DIR:-}" ]; then echo "$E2E_DEV_DIR"; return; fi
    local d
    d=$(git worktree list --porcelain 2> /dev/null | sed -n '1s/^worktree //p')
    echo "${d:-$PWD}"
}

# same_dir <a> <b>: 0 if these are the same folder (paths from git and from bash are written differently).
same_dir() { [ "$(cd "$1" 2> /dev/null && pwd -P)" = "$(cd "$2" 2> /dev/null && pwd -P)" ]; }

# Windows (Git Bash): junction via cmd, without MSYS argument conversion (else /J would become a path).
link_dir() {
    if command -v cygpath > /dev/null 2>&1; then
        MSYS2_ARG_CONV_EXCL='*' cmd /c mklink /J "$(cygpath -w "$1")" "$(cygpath -w "$2")" > /dev/null
    else
        ln -s "$2" "$1"
    fi
}
# Removes only the link, not the target's contents (rm -rf on a junction would wipe the main node_modules).
unlink_dir() {
    if command -v cygpath > /dev/null 2>&1; then
        MSYS2_ARG_CONV_EXCL='*' cmd /c rmdir "$(cygpath -w "$1")"
    else
        rm "$1"
    fi
}

# Running from a git worktree: temporarily take .env.e2e and frontend/node_modules from the main copy.
borrow_from_dev() {
    same_dir "$DEV_DIR" . && return 0
    if [ ! -f "$ENV_FILE" ] && [ -f "$DEV_DIR/$ENV_FILE" ]; then
        cp "$DEV_DIR/$ENV_FILE" "$ENV_FILE" && COPIED_ENV=1 && log "Took $ENV_FILE from the main copy (will delete it)"
    fi
    if [ ! -e frontend/node_modules ] && [ -d "$DEV_DIR/frontend/node_modules" ]; then
        link_dir frontend/node_modules "$DEV_DIR/frontend/node_modules" && LINKED_NM=1 \
            && log "Linked frontend/node_modules to the main copy (the link will be removed after the run)"
    fi
    return 0
}

return_borrowed() {
    if [ "$LINKED_NM" = 1 ]; then unlink_dir frontend/node_modules || log "Could not remove the node_modules link"; fi
    if [ "$COPIED_ENV" = 1 ]; then rm -f "$ENV_FILE"; fi
    return 0
}

# Key names KEY=... (without comments and empty lines), one per line, without values.
env_keys() { sed -n 's/^[[:space:]]*\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p' "$1" | sort -u; }

# check_env_keys <env> <example>: 0 - all template keys present; 2 - some are missing (only names printed);
# 1 - no file. Extra keys in .env.e2e do not matter. Values are never printed.
check_env_keys() {
    local env_file=$1 example=$2
    [ -f "$example" ] || { echo "No template $example" >&2; return 1; }
    if [ ! -f "$env_file" ]; then
        echo "No file $env_file. Create it: cp $example $env_file (and fill in SECRET_KEY)" >&2
        return 1
    fi
    local missing
    missing=$(comm -23 <(env_keys "$example") <(env_keys "$env_file") | paste -sd, - | sed 's/,/, /g')
    if [ -n "$missing" ]; then
        echo "No keys from $example in $env_file: $missing" >&2
        echo "Add them as KEY=value lines from the template (default values are in $example)." >&2
        return 2
    fi
    return 0
}

wait_healthy() {
    local deadline=$((SECONDS + 420)) svc state
    for svc in backend frontend nginx; do
        while :; do
            state=$(docker inspect -f '{{.State.Health.Status}}' "autoforyou-e2e-$svc-1" 2> /dev/null || echo missing)
            [ "$state" = healthy ] && break
            if [ "$SECONDS" -ge "$deadline" ]; then
                log "Service $svc did not become healthy (state: $state)"
                return 1
            fi
            sleep 4
        done
    done
}

restore() {
    local rc=$?
    log "Cleaning up the e2e stack and returning the dev stack (without -v)"
    bash scripts/e2e-cleanup.sh || log "e2e-cleanup.sh failed (code $?)"
    "${DEV[@]}" up -d --scale bot=0 || log "Could not start the dev stack: docker compose -p $DEV_PROJECT up -d --scale bot=0"
    # The report is needed only to analyze a failure.
    if [ "$rc" -eq 0 ]; then rm -rf frontend/playwright-report; fi
    return_borrowed
    exit "$rc"
}

main() {
    cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
    DEV_DIR=$(dev_dir)
    DEV=(docker compose -p "$DEV_PROJECT" --project-directory "$DEV_DIR" -f "$DEV_DIR/docker-compose.yml")
    borrow_from_dev
    trap return_borrowed EXIT
    check_env_keys "$ENV_FILE" "$EXAMPLE_FILE" || exit $?
    trap restore EXIT

    log "Stopping the dev stack (docker compose -p $DEV_PROJECT down, without -v)"
    "${DEV[@]}" down || { log "Could not stop the dev stack"; exit 1; }
    log "Starting the e2e stack"
    "${STACK[@]}" up -d --build || { log "Could not start the e2e stack"; exit 1; }
    wait_healthy || exit 1

    log "FLUSHALL and e2e_seed"
    "${STACK[@]}" exec -T redis redis-cli FLUSHALL > /dev/null || { log "FLUSHALL failed"; exit 1; }
    "${STACK[@]}" exec -T backend python manage.py e2e_seed > /dev/null || { log "e2e_seed failed (code $?)"; "${STACK[@]}" ps -a; exit 1; }

    # As Compose reads it: without \r (CRLF) and without enclosing quotes.
    E2E_PASSWORD=$(grep -E '^E2E_PASSWORD=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\\(.*\\)'\$/\\1/")
    export E2E_PASSWORD
    # LiqPay test keys (e2e only): Playwright signs its callbacks with them. They are not printed.
    E2E_LIQPAY_PRIVATE_KEY=$(grep -E '^LIQPAY_PRIVATE_KEY=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\\(.*\\)'\$/\\1/")
    E2E_LIQPAY_PUBLIC_KEY=$(grep -E '^LIQPAY_PUBLIC_KEY=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\\(.*\\)'\$/\\1/")
    export E2E_LIQPAY_PRIVATE_KEY E2E_LIQPAY_PUBLIC_KEY
    log "Playwright: npx playwright test $*"
    (cd frontend && npx playwright test "$@")
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
fi
