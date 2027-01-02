#!/usr/bin/env bash
# All infrastructure checks in one command: the same as the infra-lint job and the nginx -t step in CI.
# Run: ./scripts/check-infra.sh [section ...]   no arguments - all sections.
# Sections: lf shellcheck compose nginx shell-tests cloudflare
# Needs Docker (except lf; shellcheck - if there is no local one). On Windows (Git Bash) shell tests
# run in ubuntu:24.04: NTFS does not store file permissions, and test_deploy.sh falsely fails there.
# Exit code 0 = all selected sections passed.
# shellcheck disable=SC2317,SC2329  # check_* functions are called by section name ("check_${s//-/_}")
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT" || exit 1
export MSYS_NO_PATHCONV=1   # Git Bash does not rewrite paths inside containers
NGINX_IMAGE=nginx:1.31-alpine
SHELLCHECK_IMAGE=koalaman/shellcheck:v0.9.0
LINUX_IMAGE=ubuntu:24.04
PYTHON_IMAGE=python:3.12
ALL_SECTIONS="lf shellcheck compose nginx shell-tests cloudflare"

hostpath() { if command -v cygpath > /dev/null; then cygpath -m "$1"; else printf '%s' "$1"; fi; }
is_windows() { case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) return 0;; *) return 1;; esac; }
need_docker() { docker info > /dev/null 2>&1 || { echo "Docker is unavailable: start Docker Desktop" >&2; return 1; }; }

check_lf() {
    local bad=0
    git ls-files --eol -- '*.sh' 'scripts/systemd/*' | awk '$1 != "i/lf" {print; bad=1} END {exit bad}' || bad=1
    # -U: grep in Git Bash otherwise strips \r and does not see CRLF.
    if git ls-files -z '*.sh' 'scripts/systemd/*' | xargs -0 grep -lIU $'\r'; then echo "CRLF in *.sh or systemd units" >&2; bad=1; fi
    # Runnable scripts must have the execute bit in git: on Windows it is lost ("Permission denied" on Linux)
    # (2026-11-16: init-letsencrypt.sh, update-cloudflare-ips.sh, tests/test_image_tag.sh). lib-*.sh: source.
    local noexec
    noexec=$(git ls-files -s -- 'scripts/*.sh' 'scripts/tests/*.sh' deploy.sh | awk '$1 != "100755" && $4 !~ /\/lib-[^\/]*\.sh$/ {print $4}')
    if [ -n "$noexec" ]; then echo "without execute bit (git update-index --chmod=+x):" >&2; echo "$noexec" >&2; bad=1; fi
    return "$bad"
}

check_shellcheck() {
    # SC1007 is excluded: `DATABASE_URL= REDIS_URL= cmd` in scripts/test-backend.sh clears them on purpose.
    local files=(deploy.sh docker/*.sh docker/backup/*.sh scripts/*.sh scripts/tests/*.sh)
    if command -v shellcheck > /dev/null; then
        shellcheck -e SC1007 "${files[@]}"
    else
        need_docker || return 1
        docker run --rm -v "$(hostpath "$ROOT"):/mnt:ro" -w /mnt "$SHELLCHECK_IMAGE" -e SC1007 "${files[@]}"
    fi
}

check_compose() {
    need_docker || return 1
    # docker-compose.yml requires .env and .env.e2e (required: true). Existing files are not touched,
    # missing ones are created for the check and removed afterwards.
    local made_env=0 made_e2e=0 rc=0 empty
    # An empty env file instead of /dev/null: docker compose on Windows does not understand /dev/null.
    empty=$(mktemp)
    [ -f .env ] || { : > .env; made_env=1; }
    [ -f .env.e2e ] || { cp .env.e2e.example .env.e2e; made_e2e=1; }
    (
        export POSTGRES_PASSWORD=x REDIS_PASSWORD=x NEXT_PUBLIC_API_URL=http://x NEXT_PUBLIC_SITE_URL=http://x
        docker compose --env-file "$(hostpath "$empty")" config --quiet &&
            docker compose --env-file .env.e2e -f docker-compose.yml -f docker-compose.e2e.yml config --quiet
    ) || rc=1
    [ "$made_env" = 1 ] && rm -f .env
    [ "$made_e2e" = 1 ] && rm -f .env.e2e
    rm -f "$empty"
    return "$rc"
}

# nginx from templates: the setup script and the command after it. Last argument is the command.
# Output (setup script warnings) is shown only on error.
nginx_run() {
    local envs=() cmd out rc
    while [ $# -gt 1 ]; do envs+=(-e "$1"); shift; done
    cmd=$1
    out=$(docker run --rm --add-host backend:127.0.0.1 --add-host frontend:127.0.0.1 \
        -v "$(hostpath "$ROOT/nginx"):/nginx-src:ro" -e DOMAIN=ci.example.test "${envs[@]}" \
        "$NGINX_IMAGE" sh -c ". /nginx-src/docker-entrypoint.d/15-afy-nginx-setup.sh && $cmd" 2>&1); rc=$?
    [ "$rc" = 0 ] || printf '%s\n' "$out" | grep -v 'WARNING' | tail -5 >&2
    return "$rc"
}

check_nginx() {
    need_docker || return 1
    local bad=0 mode
    for mode in off external selfsigned letsencrypt; do
        nginx_run TLS_MODE="$mode" TRUSTED_PROXY_IPS=10.0.0.0/8 'nginx -t' || { echo "nginx -t: TLS_MODE=$mode" >&2; bad=1; }
    done
    # Another spelling of the admin address must not open it (502 inside = passed to the backend, shown as 503).
    # shellcheck disable=SC2016  # expanded by the shell inside the container
    nginx_run TLS_MODE=external TRUSTED_PROXY_IPS=10.0.0.0/8 'nginx && sleep 1 &&
        code() { curl -s --path-as-is -o /dev/null -w "%{http_code}" -H "Host: ci.example.test" "http://127.0.0.1$1"; } &&
        [ "$(code /admin/login/)" = 503 ] && for p in /admin%2Flogin/ //admin/login/ /%61dmin/login/ /x/../admin/login/; do
            [ "$(code "$p")" = 404 ] || { echo "$p: $(code "$p")"; exit 1; }; done' \
        || { echo "the admin opens at another spelling of its address" >&2; bad=1; }
    # CAPTCHA_PROVIDER=turnstile: the Turnstile domain gets into the CSP by itself (else the captcha fails).
    nginx_run TLS_MODE=off CAPTCHA_PROVIDER=turnstile 'grep -rq challenges.cloudflare.com /etc/nginx/' \
        || { echo "Turnstile is not in CSP" >&2; bad=1; }
    # Analytics (3.5): GA4, Cloudflare WA and PostHog domains are in the CSP only when IDs are set and correct.
    nginx_run TLS_MODE=off GA4_MEASUREMENT_ID=G-TEST000000 CLOUDFLARE_ANALYTICS_TOKEN=CFTEST0000000000 \
        'nginx -t && grep -rq www.googletagmanager.com /etc/nginx/ && grep -rq static.cloudflareinsights.com /etc/nginx/' \
        || { echo "GA4/Cloudflare WA are not in CSP" >&2; bad=1; }
    nginx_run TLS_MODE=off POSTHOG_PROJECT_KEY=phc_TEST0000000000000000 \
        'nginx -t && grep -rq "https://eu.i.posthog.com" /etc/nginx/' \
        || { echo "PostHog is not in CSP" >&2; bad=1; }
    nginx_run TLS_MODE=off 'POSTHOG_PROJECT_KEY=phc_"><script>' '! grep -rq posthog.com /etc/nginx/' \
        || { echo "invalid POSTHOG_PROJECT_KEY got into CSP" >&2; bad=1; }
    nginx_run TLS_MODE=off '! grep -rqE "googletagmanager|google-analytics|cloudflareinsights|posthog" /etc/nginx/' \
        || { echo "analytics domains in CSP without IDs" >&2; bad=1; }
    nginx_run TLS_MODE=off 'GA4_MEASUREMENT_ID=G-"><script>' '! grep -rqE "googletagmanager|google-analytics" /etc/nginx/' \
        || { echo "invalid GA4_MEASUREMENT_ID got into CSP" >&2; bad=1; }
    # Cloudflare without a range file: nginx must fail to start.
    if nginx_run CLOUDFLARE_PROXY=true 'true' 2> /dev/null; then
        echo "CLOUDFLARE_PROXY=true without a range file must fail" >&2; bad=1
    fi
    return "$bad"
}

# Runs a test and shows only failures (the whole output if the test failed without FAIL lines).
run_quiet() {
    local out rc
    out=$("$@" 2>&1); rc=$?
    if [ "$rc" != 0 ]; then
        grep -E '^FAIL|Failed' <<< "$out" || tail -20 <<< "$out"
    fi
    return "$rc"
}

check_shell_tests() {
    local bad=0 t
    for t in test_backup_rotation test_restore_inner test_backup_loop test_deploy test_check_memory test_e2e_run test_image_tag test_publish_images; do
        echo "-- $t"
        if is_windows; then
            need_docker || return 1
            run_quiet docker run --rm -v "$(hostpath "$ROOT"):/repo:ro" -w /repo "$LINUX_IMAGE" bash "scripts/tests/$t.sh" || bad=1
        else
            run_quiet "scripts/tests/$t.sh" || bad=1
        fi
    done
    # Needs git and python3 besides flock, which ubuntu:24.04 does not have: on Windows in the python image.
    echo "-- test_auto_deploy"
    if is_windows; then
        need_docker || return 1
        run_quiet docker run --rm -v "$(hostpath "$ROOT"):/repo:ro" -w /repo "$PYTHON_IMAGE" bash scripts/tests/test_auto_deploy.sh || bad=1
    else
        run_quiet scripts/tests/test_auto_deploy.sh || bad=1
    fi
    # Separately and always on the host: needs openssl (ubuntu:24.04 has none, Git Bash has it).
    echo "-- test_check_tls"
    run_quiet scripts/tests/test_check_tls.sh || bad=1
    return "$bad"
}

check_cloudflare() {
    need_docker || return 1
    run_quiet bash scripts/tests/test_cloudflare_realip.sh
}

sections=("$@")
[ ${#sections[@]} -gt 0 ] || read -r -a sections <<< "$ALL_SECTIONS"
results=() failed=0
for s in "${sections[@]}"; do
    case " $ALL_SECTIONS " in *" $s "*) ;; *) echo "Unknown section: $s (available: $ALL_SECTIONS)" >&2; exit 2;; esac
    echo "=== $s"
    start=$SECONDS
    if "check_${s//-/_}"; then
        results+=("ok   $s ($((SECONDS - start)) s)")
    else
        results+=("FAIL $s ($((SECONDS - start)) s)"); failed=1
    fi
done
echo "=== Summary"
printf '%s\n' "${results[@]}"
exit "$failed"
