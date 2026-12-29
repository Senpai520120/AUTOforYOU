#!/usr/bin/env bash
# pre-push: quick CI checks (lint, check, migrations, LF, tsc, frontend guards). Full tests and build - no.
# Python steps - if the pushed commits contain *.py/requirements*, frontend steps - if there is frontend/.
set -uo pipefail
ROOT=$(git rev-parse --show-toplevel)
cd "$ROOT" || exit 1

if changed=$(git diff --name-only '@{push}..HEAD' 2>/dev/null); then :
elif changed=$(git diff --name-only origin/main...HEAD 2>/dev/null); then :
else changed=""; echo "[pre-push] could not determine the changes - running everything"; ALL=1; fi
ALL=${ALL:-${PRE_PUSH_ALL:-0}}   # PRE_PUSH_ALL=1 - run everything regardless of the diff

want_py=$ALL; want_fe=$ALL
printf '%s\n' "$changed" | grep -Eq '\.py$|^requirements.*\.txt$|^ruff\.toml$' && want_py=1
printf '%s\n' "$changed" | grep -q '^frontend/' && want_fe=1

# Interpreter: $VIRTUAL_ENV, ./.venv, the .venv of the main repo, otherwise python from PATH.
find_python() {
    local cand common
    common=$(cd "$ROOT" && cd "$(git rev-parse --git-common-dir)/.." 2>/dev/null && pwd)
    for base in "${VIRTUAL_ENV:-}" "$ROOT/.venv" "$common/.venv"; do
        [ -n "$base" ] || continue
        for cand in "$base/Scripts/python.exe" "$base/bin/python"; do
            [ -x "$cand" ] && { echo "$cand"; return; }
        done
    done
    command -v python || command -v python3
}

fail=0
step() { # step <name> <command...>
    local name=$1; shift
    echo "[pre-push] $name..."
    if "$@"; then echo "[pre-push] $name ok"; else echo "[pre-push] $name ERROR" >&2; fail=1; fi
}

PY=$(find_python)
# Environment as in CI: without .env (not in the worktree) and without DB/Redis/external tokens.
DJ_ENV=(DATABASE_URL= REDIS_URL= SECRET_KEY=pre-push-not-used DEBUG=true LIQPAY_PUBLIC_KEY=dummy LIQPAY_PRIVATE_KEY=dummy TELEGRAM_BOT_TOKEN=)
if [ "$want_py" = 1 ]; then
    [ -n "$PY" ] || { echo "[pre-push] python not found" >&2; exit 1; }
    step ruff "$PY" -m ruff check .
    step "manage.py check" env "${DJ_ENV[@]}" "$PY" manage.py check
    step "makemigrations --check" env "${DJ_ENV[@]}" "$PY" manage.py makemigrations --check --dry-run
else
    echo "[pre-push] python: no changes, skipped"
fi
step "LF in *.sh" scripts/check-infra.sh lf
if [ "$want_fe" = 1 ]; then
    step "eslint" bash -c 'cd frontend && npm run lint'
    step "tsc" bash -c 'cd frontend && npx tsc --noEmit'
    # Fast frontend guards that CI runs in other jobs (no browser, no stack, < 1 min); without them a
    # frontend-only change goes red in CI: links to frozen modules, orphan pages / sections (13.11), forms
    # without method="post".
    [ -n "$PY" ] && step "frozen-module links (core.tests_module_flags)" \
        env "${DJ_ENV[@]}" "$PY" manage.py test core.tests_module_flags.TestFrontendHasNoFrozenLinks --verbosity 0
    [ -n "$PY" ] && step "forms never send fields in the URL (core.tests_frontend_forms)" \
        env "${DJ_ENV[@]}" "$PY" manage.py test core.tests_frontend_forms --verbosity 0
    if [ -f frontend/e2e/orphans.spec.ts ]; then
        step "orphans.spec (no browser)" bash -c \
            'cd frontend && npx playwright test e2e/orphans.spec.ts --project=chromium --no-deps --reporter=line'
    fi
else
    echo "[pre-push] frontend: no changes, skipped"
fi

echo "[pre-push] NOT checked here: tests (scripts/test-backend.ps1), openapi.yaml, build, e2e - CI runs them."
exit "$fail"
