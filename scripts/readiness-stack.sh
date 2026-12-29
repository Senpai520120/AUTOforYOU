#!/usr/bin/env bash
# readiness-stack.sh - the throwaway e2e stack for the pre-launch checks (.github/workflows/readiness.yml).
#
#   readiness-stack.sh build                  write .env.e2e and build the backend and frontend images
#   readiness-stack.sh up                     write .env.e2e, start the stack and seed it (http://localhost)
#   readiness-stack.sh flush                  reset the request limits and login lockouts
#   readiness-stack.sh logs                   last lines of every service
#   readiness-stack.sh errors FILE            what the backend logged besides requests answered below 500
#   readiness-stack.sh token EMAIL            access token of a seeded user (E2E_PASSWORD from the job)
#   readiness-stack.sh summary TITLE FILE [N] last N lines of FILE into the job summary
#
# Only for CI: it writes env files and takes over port 80. On a developer machine use scripts/e2e-run.sh.
set -euo pipefail

[ -n "${CI:-}" ] || { echo "readiness-stack.sh runs only in CI (the CI variable is not set)." >&2; exit 1; }
cd "$(dirname "${BASH_SOURCE[0]}")/.."

dc() {
    docker compose -p autoforyou-e2e --env-file .env.e2e -f docker-compose.yml -f docker-compose.e2e.yml "$@"
}

random_string() { head -c "$1" /dev/urandom | base64 | tr -d '\n/+='; }

# The same .env.e2e as the e2e job of ci-cd.yml: the template plus throwaway secrets.
write_env() {
    local secret pg redis pass
    secret=$(random_string 60)
    pg="ci_$(random_string 12)"
    redis="ci_$(random_string 18)"
    pass="e2e_$(random_string 18)"
    echo "::add-mask::${pass}"
    cp .env.e2e.example .env.e2e
    cat >> .env.e2e <<ENV
SECRET_KEY=${secret}
POSTGRES_PASSWORD=${pg}
REDIS_PASSWORD=${redis}
REDIS_URL=redis://:${redis}@redis:6379/0
DATABASE_URL=postgres://autoforyou:${pg}@db:5432/autoforyou
TLS_MODE=off
NGINX_HTTPS_PORT=0
E2E_SEED_ALLOWED=true
E2E_RELAX_THROTTLES=true
E2E_PASSWORD=${pass}
ENV
    # Later steps of the job log in as a seeded user.
    echo "E2E_PASSWORD=${pass}" >> "${GITHUB_ENV:?GITHUB_ENV is not set}"
    # The base compose file names .env; the override keeps its values out of the containers.
    [ -e .env ] || : > .env
}

wait_for() { # $1 = URL, $2 = attempts, 5 s apart
    local i code
    for ((i = 1; i <= $2; i++)); do
        code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$1" || true)
        if [ "$code" = "200" ]; then return 0; fi
        sleep 5
    done
    echo "$1 did not answer 200" >&2
    dc ps
    dc logs --tail 100
    return 1
}

flush() { dc exec -T redis redis-cli FLUSHALL; }

up() {
    write_env
    DEPLOY_ENV_FILE=.env.e2e COMPOSE_FILE=docker-compose.yml:docker-compose.e2e.yml \
        COMPOSE_PROJECT_NAME=autoforyou-e2e ./deploy.sh --build --skip-backup
    wait_for http://localhost/ 60
    flush
    dc exec -T backend python manage.py e2e_seed
    # The frontend cached the public settings before the seed (same step as in ci-cd.yml).
    dc up -d --force-recreate --no-deps frontend
    dc restart nginx
    wait_for http://localhost/terms 30
}

# The access log buries the tracebacks far beyond the last lines that `logs` shows.
errors() {
    dc logs --no-log-prefix backend | { grep -v '" [1-4][0-9][0-9] ' || true; } > "$1"
}

token() {
    local jar value
    jar=$(mktemp)
    curl -sS --fail-with-body -c "$jar" -o /dev/null -H 'Content-Type: application/json' \
        -d "{\"email\":\"$1\",\"password\":\"${E2E_PASSWORD:?E2E_PASSWORD is not set}\"}" \
        http://localhost/api/v1/auth/token/
    value=$(awk '$6 == "access" { print $7 }' "$jar")
    rm -f "$jar"
    [ -n "$value" ] || { echo "no access token for $1" >&2; return 1; }
    echo "$value"
}

summary() { # $1 = title, $2 = file, $3 = lines
    {
        echo "### $1"
        echo '```'
        if [ -s "$2" ]; then tail -n "${3:-40}" "$2"; else echo "no output: the check did not run"; fi
        echo '```'
    } >> "${GITHUB_STEP_SUMMARY:?GITHUB_STEP_SUMMARY is not set}"
}

case "${1:-}" in
    build) write_env; dc build backend frontend ;;
    up) up ;;
    flush) flush ;;
    logs) dc logs --tail 200 ;;
    errors) errors "$2" ;;
    token) token "$2" ;;
    summary) shift; summary "$@" ;;
    *) echo "usage: $0 build|up|flush|logs|errors FILE|token EMAIL|summary TITLE FILE [LINES]" >&2; exit 2 ;;
esac
