#!/usr/bin/env bash
# Tests for key checks of scripts/e2e-run.sh (task 9.58). No Docker: only check_env_keys is tested.
# Run: ./scripts/tests/test_e2e_run.sh   Exit code 0 = all checks passed.
# shellcheck disable=SC2015  # A && B || C in the checks is intentional
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fails=0

ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fails=$((fails + 1)); }
check() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (expected: $2 | got: $3)"; fi; }
contains() { if grep -qF -- "$3" <<< "$2"; then ok "$1"; else bad "$1 (no '$3' in: $(head -c 300 <<< "$2"))"; fi; }
lacks() { if grep -qF -- "$3" <<< "$2"; then bad "$1 (found '$3')"; else ok "$1"; fi; }

# shellcheck disable=SC1091  # the path is built from $ROOT at run time
source "$ROOT/scripts/e2e-run.sh"

EXAMPLE="$TMP/example"
ENVF="$TMP/env"
cat > "$EXAMPLE" << 'EOF'
# comment: COMMENTED_KEY=1 does not count as a key
# COMMENTED_KEY=1
POSTGRES_PASSWORD=e2e_local_db_pass
SECRET_KEY=
# empty value: the key is present; the check looks only at the keys
E2E_RELAX_THROTTLES=true
E2E_SEED_ALLOWED=true

LOGIN_MAX_FAILURES=5
EOF

run() { local rc=0 out; out=$(check_env_keys "$1" "$2" 2>&1) || rc=$?; echo "$rc|$out"; }

# 1. all keys present (values differ, an empty value also counts as present) - exit 0
cat > "$ENVF" << 'EOF'
POSTGRES_PASSWORD=другой
SECRET_KEY=
# empty value: the key is present; the check looks only at the keys
E2E_RELAX_THROTTLES=false
E2E_SEED_ALLOWED=true
LOGIN_MAX_FAILURES=9
EXTRA_KEY=лишний ключ не мешает
EOF
res=$(run "$ENVF" "$EXAMPLE")
check "full file passes" "0" "${res%%|*}"

# 2. missing key: exit 2, name in the output, secret values are not printed
cat > "$ENVF" << 'EOF'
POSTGRES_PASSWORD=SUPER_SECRET_VALUE_123
SECRET_KEY=ANOTHER_SECRET_456
E2E_SEED_ALLOWED=true
EOF
res=$(run "$ENVF" "$EXAMPLE")
check "missing keys: exit 2" "2" "${res%%|*}"
contains "error names E2E_RELAX_THROTTLES" "$res" "E2E_RELAX_THROTTLES"
contains "error names LOGIN_MAX_FAILURES" "$res" "LOGIN_MAX_FAILURES"
lacks "secret value is not printed" "$res" "SUPER_SECRET_VALUE_123"
lacks "second secret is not printed" "$res" "ANOTHER_SECRET_456"
lacks "present key is not in the missing list" "$res" "POSTGRES_PASSWORD,"

# 3. commented-out template keys are not required
res=$(run "$ENVF" "$EXAMPLE")
lacks "commented-out key is not required" "$res" "COMMENTED_KEY"

# 4. no .env.e2e: exit 1 and a cp hint
res=$(run "$TMP/нет-такого" "$EXAMPLE")
check "no file: exit 1" "1" "${res%%|*}"
contains "cp hint" "$res" "cp "

# 5. no template: exit 1
res=$(run "$ENVF" "$TMP/нет-шаблона")
check "no template: exit 1" "1" "${res%%|*}"

# 6. the real repository template passes the check against itself
res=$(run "$ROOT/.env.e2e.example" "$ROOT/.env.e2e.example")
check "template passes the check against itself" "0" "${res%%|*}"

# 7. the template has the flag because of which an outdated .env.e2e copy must fail
grep -q '^E2E_RELAX_THROTTLES=true' "$ROOT/.env.e2e.example" && ok "template contains E2E_RELAX_THROTTLES=true" \
    || bad "template does not contain E2E_RELAX_THROTTLES=true"

# 8. the script keeps the Playwright exit code and always cleans up: key lines are in place
grep -q 'trap restore EXIT' "$ROOT/scripts/e2e-run.sh" && ok "cleanup on EXIT" || bad "no trap restore EXIT"
# we look for the literal script text: $ is intentionally not expanded
# shellcheck disable=SC2016
grep -qF '"${DEV[@]}" down || ' "$ROOT/scripts/e2e-run.sh" && ok "dev stack is stopped" || bad "no down for dev stack"
# shellcheck disable=SC2016
grep -qF 'DEV=(docker compose -p "$DEV_PROJECT"' "$ROOT/scripts/e2e-run.sh" && grep -q '^DEV_PROJECT=autoforyou$' "$ROOT/scripts/e2e-run.sh" \
    && ok "dev stack uses explicit project autoforyou" || bad "dev stack without explicit -p autoforyou"

# 9. from a worktree: dev_dir comes from E2E_DEV_DIR, same_dir compares the folder, not the path text
check "E2E_DEV_DIR overrides the dev stack folder" "$TMP" "$(E2E_DEV_DIR=$TMP dev_dir)"
same_dir "$TMP" "$TMP/." && ok "same_dir: one folder" || bad "same_dir did not recognize the same folder"
same_dir "$TMP" "$ROOT" && bad "same_dir confused different folders" || ok "same_dir: different folders"

# 10. the node_modules link is removed, the target content stays
mkdir -p "$TMP/target" "$TMP/wt"
echo keep > "$TMP/target/marker"
link_dir "$TMP/wt/node_modules" "$TMP/target"
check "link points to the target" "keep" "$(cat "$TMP/wt/node_modules/marker" 2> /dev/null)"
unlink_dir "$TMP/wt/node_modules"
[ -e "$TMP/wt/node_modules" ] && bad "link not removed" || ok "link removed"
check "target untouched" "keep" "$(cat "$TMP/target/marker" 2> /dev/null)"

# 11. return_borrowed removes only what we took ourselves
mkdir -p "$TMP/run/frontend" && echo E2E_PASSWORD=x > "$TMP/run/.env.e2e"
(cd "$TMP/run" && COPIED_ENV=0 LINKED_NM=0 return_borrowed)
[ -f "$TMP/run/.env.e2e" ] && ok "own .env.e2e is not removed" || bad "foreign .env.e2e was deleted"
(cd "$TMP/run" && COPIED_ENV=1 LINKED_NM=0 return_borrowed)
[ -f "$TMP/run/.env.e2e" ] && bad "borrowed .env.e2e not removed" || ok "borrowed .env.e2e removed"
if grep -nE 'down[^|]*-v|--volumes' "$ROOT/scripts/e2e-run.sh" | grep -v '^[0-9]*:#' | grep -v 'without -v' > /dev/null; then
    bad "e2e-run.sh has down with -v/--volumes for the dev stack"
else
    ok "dev stack is not removed with its volumes"
fi

echo
if [ "$fails" -eq 0 ]; then echo "All checks passed."; else echo "Failed checks: $fails"; exit 1; fi
