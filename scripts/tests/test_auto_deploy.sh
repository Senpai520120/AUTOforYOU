#!/usr/bin/env bash
# Tests of scripts/auto-deploy.sh. No network or Docker: temporary git repositories, a stub deploy.sh
# committed into them and a stub curl in PATH. Needs git, python3 and flock.
# Run: ./scripts/tests/test_auto_deploy.sh   Exit code 0 = all checks passed.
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

export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=test GIT_AUTHOR_EMAIL=test@example.test
export GIT_COMMITTER_NAME=test GIT_COMMITTER_EMAIL=test@example.test
URL=https://github.com/owner/repo.git

# ── Stubs ────────────────────────────────────────────────────────────────────
BIN="$TMP/bin"
mkdir -p "$BIN"
cat > "$BIN/curl" <<'MOCK'
#!/bin/sh
echo "curl $*" >> "$STUB_DIR/curl.log"
cat > "$STUB_DIR/curl.stdin"
[ -f "$STUB_DIR/on_curl" ] && sh "$STUB_DIR/on_curl"
[ "${STUB_CURL_FAIL:-0}" = 1 ] && exit 22
cat "$STUB_DIR/api.json"
MOCK
chmod +x "$BIN/curl"

# ── Template: a bare origin, a developer clone and the server clone ──────────
T="$TMP/template"
mkdir -p "$T/dev/scripts"
git init -q --bare -b main "$T/origin.git"
git init -q -b main "$T/dev"
cp "$ROOT/scripts/auto-deploy.sh" "$ROOT/scripts/lib-image-tag.sh" "$T/dev/scripts/"
cat > "$T/dev/deploy.sh" <<'MOCK'
#!/usr/bin/env bash
echo "deploy $* sha=${EXPECTED_SHA:-}" >> "$STUB_DIR/deploy.log"
if { true >&8; } 2> /dev/null; then echo "lock fd inherited" >> "$STUB_DIR/deploy.log"; fi
if [ -n "${GITHUB_TOKEN:-}" ]; then echo "token inherited" >> "$STUB_DIR/deploy.log"; fi
echo "head=$(git rev-parse HEAD)" >> "$STUB_DIR/head.log"
echo "registry=${IMAGE_REGISTRY:-}" >> "$STUB_DIR/registry.log"
[ -n "${STUB_DEPLOY_RC:-}" ] && exit "$STUB_DEPLOY_RC"
[ "${STUB_KILL_PARENT:-0}" = 1 ] && { kill -9 "$PPID"; exit 1; }
[ "${STUB_DEPLOY_FAIL:-0}" = 1 ] && exit 1
mkdir -p .deploy
git rev-parse --short HEAD > .deploy/current_tag
MOCK
chmod +x "$T/dev/deploy.sh" "$T/dev/scripts/auto-deploy.sh"
echo ".deploy/" > "$T/dev/.gitignore"
git -C "$T/dev" add -A
git -C "$T/dev" commit -qm first
git -C "$T/dev" push -q "$T/origin.git" main
git clone -q "$T/origin.git" "$T/server"

# A fresh copy of the template; the server has the first commit deployed.
new_project() {
    W=$(mktemp -d -p "$TMP")
    cp -a "$T/." "$W/"
    P="$W/server"
    git -C "$P" config remote.origin.url "$URL"
    git -C "$P" config "url.$W/origin.git.insteadOf" "$URL"
    mkdir -p "$P/.deploy"
    OLD=$(git -C "$P" rev-parse HEAD)
    git -C "$P" rev-parse --short HEAD > "$P/.deploy/current_tag"
    : > "$W/deploy.log"
    : > "$W/curl.log"
    : > "$W/curl.stdin"
    : > "$W/head.log"
    : > "$W/registry.log"
    echo '{"workflow_runs": []}' > "$W/api.json"
}
# A new commit in origin/main; its full sha goes to $NEW.
new_commit() {
    git -C "$W/dev" commit -q --allow-empty -m next
    git -C "$W/dev" push -q "$W/origin.git" main
    NEW=$(git -C "$W/dev" rev-parse HEAD)
}
# One run of the API answer: sha status conclusion [event] [branch] [path] [run_number]
run_json() {
    local conclusion="\"$3\""
    [ "$3" = null ] && conclusion=null
    printf '{"head_sha":"%s","status":"%s","conclusion":%s,"event":"%s","head_branch":"%s","path":"%s","run_number":%s,"run_attempt":1}' \
        "$1" "$2" "$conclusion" "${4:-push}" "${5:-main}" "${6:-.github/workflows/ci-cd.yml}" "${7:-1}"
}
api() { # runs as JSON objects
    local IFS=,
    echo "{\"workflow_runs\": [$*]}" > "$W/api.json"
}
green() { api "$(run_json "$NEW" completed success)"; }

# tick [auto-deploy.sh arguments]: output goes to $OUT, code to $RC. Clean environment, as under systemd.
tick() {
    set +e
    # shellcheck disable=SC2086  # STUB_ENV - several assignments separated by spaces
    OUT=$(env -i PATH="$BIN:$PATH" HOME="$TMP" STUB_DIR="$W" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
        ${STUB_ENV:-} bash "$P/scripts/auto-deploy.sh" "$@" 2>&1)
    RC=$?
    set -e
}
deploys() { grep -c '^deploy ' "$W/deploy.log" || true; }
state() { cat "$P/.deploy/autodeploy_state" 2> /dev/null || echo none; }

# ── Nothing new ──────────────────────────────────────────────────────────────
new_project
tick
check "nothing new: code 0" 0 "$RC"
check "nothing new: no output" "" "$OUT"
check "nothing new: GitHub is not asked" "" "$(cat "$W/curl.log")"
check "nothing new: running commit recorded done" "$OLD 0 done" "$(state)"

# ── Green CI deploys, once ───────────────────────────────────────────────────
new_project; new_commit; green
tick
check "green CI: code 0" 0 "$RC"
check "green CI: deploy.sh with the full sha and args" "deploy --build sha=$NEW" "$(cat "$W/deploy.log")"
check "green CI: the commit is checked out before deploy.sh" "head=$NEW" "$(cat "$W/head.log")"
check "green CI: recorded done" "$NEW 0 done" "$(state)"
contains "green CI: the API is asked about this commit" "$(cat "$W/curl.log")" \
    "https://api.github.com/repos/owner/repo/actions/workflows/ci-cd.yml/runs?head_sha=$NEW&branch=main&event=push"
contains "green CI: https only" "$(cat "$W/curl.log")" "--proto =https"
tick
check "after done: no output" "" "$OUT"
check "after done: no second deploy" 1 "$(deploys)"
# Manual rollback: the running tag is old again, the commit stays done.
git -C "$P" rev-parse --short "$OLD" > "$P/.deploy/current_tag"
tick
check "manual rollback: code 0" 0 "$RC"
check "manual rollback: the commit does not come back" 1 "$(deploys)"

# A commit deployed by hand is also final.
new_project; new_commit; green
git -C "$P" pull -q --ff-only
git -C "$P" rev-parse --short HEAD > "$P/.deploy/current_tag"
tick
git -C "$P" rev-parse --short "$OLD" > "$P/.deploy/current_tag"
tick
check "manual deploy then rollback: not deployed again" 0 "$(deploys)"

# The same, but no run happened between the manual deploy and the rollback (as after --pause).
new_project; new_commit; green
tick --pause
git -C "$P" pull -q --ff-only
git -C "$P" rev-parse --short "$OLD" > "$P/.deploy/current_tag"
git -C "$P" rev-parse --short "$NEW" > "$P/.deploy/previous_tag"
tick --resume
tick
check "rollback during a pause: code 0" 0 "$RC"
check "rollback during a pause: not deployed again" 0 "$(deploys)"
check "rollback during a pause: recorded done" "$NEW 0 done" "$(state)"

# A commit merged after the CI check does not get in: it is pushed while the API is asked.
new_project; new_commit; green
cat > "$W/on_curl" <<HOOK
git -C "$W/dev" -c user.name=test -c user.email=test@example.test commit -q --allow-empty -m newer
git -C "$W/dev" push -q "$W/origin.git" main
HOOK
tick
[ "$(git -C "$W/origin.git" rev-parse main)" != "$NEW" ] && ok "newer commit during the CI check: pushed" || bad "the newer commit was not pushed"
check "newer commit during the CI check: the checked one is deployed" "head=$NEW" "$(cat "$W/head.log")"

# ── CI did not succeed or cannot be read ─────────────────────────────────────
no_deploy() { # $1 = case name
    tick
    check "$1: code 0" 0 "$RC"
    check "$1: no deploy" 0 "$(deploys)"
    lacks "$1: not recorded done" "$(state)" " done"
}
new_project; new_commit
no_deploy "no run yet"; check "no run yet: quiet" "" "$OUT"
api "$(run_json "$NEW" in_progress null)"
no_deploy "CI running"; check "CI running: quiet" "" "$OUT"
api "$(run_json "$OLD" completed success)"
no_deploy "run of another commit"
api "$(run_json "$NEW" completed success pull_request)"
no_deploy "run of a pull request"
api "$(run_json "$NEW" completed success push feature)"
no_deploy "run of another branch"
api "$(run_json "$NEW" completed success push main .github/workflows/other.yml)"
no_deploy "run of another workflow"
api "$(run_json "$NEW" completed failure push main .github/workflows/ci-cd.yml 2)" "$(run_json "$NEW" completed success)"
no_deploy "the newest run failed, an older one succeeded"
echo 'not json' > "$W/api.json"
no_deploy "garbage instead of JSON"; contains "garbage JSON: warning" "$OUT" "WARNING: could not read the CI status"
echo '{"message": "Not Found"}' > "$W/api.json"
no_deploy "unexpected JSON"; contains "unexpected JSON: warning" "$OUT" "could not read the CI status"
green
STUB_ENV="STUB_CURL_FAIL=1"; no_deploy "API error"; contains "API error: warning" "$OUT" "could not read the CI status"; STUB_ENV=""

new_project; new_commit
api "$(run_json "$NEW" completed failure)"
no_deploy "CI failed"; contains "CI failed: logged" "$OUT" "ended with 'failure'"
no_deploy "CI still failed"; check "CI failed: logged once" "" "$OUT"
green
tick
check "rerun went green: deployed" 1 "$(deploys)"

# ── Pause, resume, status ────────────────────────────────────────────────────
new_project; new_commit; green
tick --pause
check "pause: code 0" 0 "$RC"
tick
check "paused: no output" "" "$OUT"
check "paused: no deploy" 0 "$(deploys)"
tick --status
contains "status: paused" "$OUT" "paused: yes"
contains "status: running tag" "$OUT" "running tag: $(cat "$P/.deploy/current_tag")"
tick --resume
tick
check "resumed: deployed" 1 "$(deploys)"
tick --status
contains "status: not paused" "$OUT" "paused: no"
contains "status: last commit" "$OUT" "$NEW (done, failed attempts: 0)"
tick --help
contains "help" "$OUT" "--resume"
tick --bogus
check "unknown argument: code 1" 1 "$RC"

# ── Failed deploys ───────────────────────────────────────────────────────────
new_project; new_commit; green
STUB_ENV="STUB_DEPLOY_FAIL=1"
tick
check "failed deploy: code 1" 1 "$RC"
check "failed deploy: attempt 1 recorded" "$NEW 1 failed" "$(state)"
tick
check "retry with HEAD already at the commit: code 1" 1 "$RC"
check "failed deploy: attempt 2 recorded" "$NEW 2 failed" "$(state)"
tick
check "limit reached: code 0" 0 "$RC"
contains "limit reached: logged" "$OUT" "failed 2 times"
tick
check "limit reached: logged once" "" "$OUT"
check "limit reached: only 2 deploys" 2 "$(deploys)"
new_commit; green
STUB_ENV=""
tick
check "newer commit is tried: code 0" 0 "$RC"
check "newer commit is tried: deployed" 3 "$(deploys)"
check "newer commit: recorded done" "$NEW 0 done" "$(state)"

# An untracked file in the way: the merge fails, deploy.sh does not run, nothing is counted.
new_project
echo x > "$W/dev/blocker"
git -C "$W/dev" add blocker
new_commit; green
echo local > "$P/blocker"
tick
check "merge failed: code 1" 1 "$RC"
contains "merge failed: message" "$OUT" "could not fast-forward"
check "merge failed: no deploy" 0 "$(deploys)"
check "merge failed: not counted" none "$(state)"

# Interrupted deploys (power, OOM, timeout) are counted although nothing ran after them.
new_project; new_commit; green
STUB_ENV="STUB_KILL_PARENT=1"
tick
check "killed deploy: counted" "$NEW 1 failed" "$(state)"
tick; tick; tick
check "killed deploys: stop after the limit" 2 "$(deploys)"
check "killed deploys: given up" "$NEW 2 gave-up" "$(state)"
STUB_ENV=""

new_project; new_commit; green
STUB_ENV="STUB_DEPLOY_FAIL=1 AUTODEPLOY_MAX_ATTEMPTS=1"
tick; tick
check "AUTODEPLOY_MAX_ATTEMPTS=1: one deploy" 1 "$(deploys)"
STUB_ENV=""

# ── Images from the registry ─────────────────────────────────────────────────
new_project; new_commit; green
STUB_ENV="AUTODEPLOY_IMAGE_REGISTRY=ghcr.io/owner"
tick
check "registry set: --pull-images, no --build" "deploy --pull-images sha=$NEW" "$(cat "$W/deploy.log")"
check "registry set: passed to deploy.sh" "registry=ghcr.io/owner" "$(cat "$W/registry.log")"
check "registry set: recorded done" "$NEW 0 done" "$(state)"

new_project; new_commit; green
STUB_ENV="AUTODEPLOY_IMAGE_REGISTRY=ghcr.io/owner STUB_DEPLOY_RC=75"
for _ in 1 2 3 4; do tick; done
check "download failed: code 0" 0 "$RC"
contains "download failed: logged" "$OUT" "will retry"
check "download failed: retried at every run, beyond the limit of attempts" 4 "$(deploys)"
check "download failed: no attempt used up" "$NEW 0 waiting" "$(state)"
check "download failed: never a build" 0 "$(grep -c -- --build "$W/deploy.log" || true)"
STUB_ENV="AUTODEPLOY_IMAGE_REGISTRY=ghcr.io/owner"
tick
check "images appeared: deployed" "$NEW 0 done" "$(state)"

new_project; new_commit; green
STUB_ENV="AUTODEPLOY_IMAGE_REGISTRY=ghcr.io/owner STUB_DEPLOY_RC=1"
tick; tick; tick
check "registry set, deploy failed: counted and given up" "$NEW 2 gave-up" "$(state)"
check "registry set, deploy failed: two deploys" 2 "$(deploys)"

# Without the registry the exit code has no special meaning.
new_project; new_commit; green
STUB_ENV="STUB_DEPLOY_RC=75"
tick
check "no registry, code 75: an ordinary failure" "1:$NEW 1 failed" "$RC:$(state)"
check "no registry: --build" "deploy --build sha=$NEW" "$(cat "$W/deploy.log")"
STUB_ENV=""

# ── Locks ────────────────────────────────────────────────────────────────────
new_project; new_commit; green
exec 5>> "$P/.deploy/lock"; flock -n 5
tick
check "manual deploy running: code 0" 0 "$RC"
check "manual deploy running: no deploy" 0 "$(deploys)"
check "manual deploy running: not counted" none "$(state)"
exec 5>&-
exec 5>> "$P/.deploy/autodeploy.lock"; flock -n 5
tick
check "another run in progress: quiet" "0:" "$RC:$OUT"
check "another run in progress: no deploy" 0 "$(deploys)"
exec 5>&-
tick
check "locks released: deployed" 1 "$(deploys)"
lacks "deploy.sh does not get the lock fd" "$(cat "$W/deploy.log")" "lock fd inherited"

# ── Refusals ─────────────────────────────────────────────────────────────────
refused() { # $1 = case name, $2 = message
    tick
    check "$1: code 1" 1 "$RC"
    contains "$1: message" "$OUT" "$2"
    check "$1: no deploy" 0 "$(deploys)"
}
new_project; new_commit; green
echo "# local edit" >> "$P/deploy.sh"
refused "dirty tree" "tracked files are modified"

new_project; new_commit; green
git -C "$P" checkout -q -b hotfix
refused "other branch" "only main is deployed"

new_project; new_commit; green
git -C "$P" commit -q --allow-empty -m local
refused "history does not continue HEAD" "does not continue the local HEAD"

new_project; new_commit; green
echo "garbage" > "$P/.deploy/autodeploy_state"
refused "corrupted state" "autodeploy_state is corrupted"

new_project; new_commit; green
echo 'x;rm -rf /' > "$P/.deploy/current_tag"
refused "corrupted current_tag" "current_tag is corrupted"

new_project; new_commit; green
git -C "$P" config remote.origin.url https://example.test/owner/repo.git
git -C "$P" config "url.$W/origin.git.insteadOf" https://example.test/owner/repo.git
refused "origin not on GitHub" "not a GitHub repository URL"

new_project; new_commit; green
git -C "$P" config remote.origin.url git@github.com:owner/repo.git
git -C "$P" config "url.$W/origin.git.insteadOf" git@github.com:owner/repo.git
tick
check "ssh origin: deployed" 1 "$(deploys)"
contains "ssh origin: owner/repo parsed" "$(cat "$W/curl.log")" "/repos/owner/repo/actions/"

new_project; new_commit; green
rm -rf "$W/origin.git"
tick
check "fetch failure: code 0" 0 "$RC"
contains "fetch failure: warning" "$OUT" "WARNING: git fetch failed"
check "fetch failure: one line" 1 "$(grep -c . <<< "$OUT")"
check "fetch failure: no deploy" 0 "$(deploys)"
# A stub ssh stands in for a transport whose error quotes a URL with a password.
printf '#!/bin/sh\necho "fatal: unable to access https://user:s3cret@host.invalid/" >&2\nexit 1\n' > "$W/ssh"
chmod +x "$W/ssh"
git -C "$P" config "url.ssh://git@host.invalid/.insteadOf" "$URL"
git -C "$P" config --unset "url.$W/origin.git.insteadOf"
STUB_ENV="GIT_SSH=$W/ssh"
tick
STUB_ENV=""
contains "fetch failure: credentials masked" "$OUT" "://***@host.invalid"
lacks "fetch failure: no password in the output" "$OUT" "s3cret"

# ── Token ────────────────────────────────────────────────────────────────────
new_project; new_commit; green
STUB_ENV="GITHUB_TOKEN=test_token_123"
tick
STUB_ENV=""
check "token: deployed" 1 "$(deploys)"
lacks "token: not in curl arguments" "$(cat "$W/curl.log")" "test_token_123"
lacks "token: not in the output" "$OUT" "test_token_123"
contains "token: passed on stdin" "$(cat "$W/curl.stdin")" "Authorization: Bearer test_token_123"
lacks "token: not passed to deploy.sh" "$(cat "$W/deploy.log")" "token inherited"

echo
if [ "$fails" -eq 0 ]; then echo "All checks passed."; else echo "Failed checks: $fails"; exit 1; fi
