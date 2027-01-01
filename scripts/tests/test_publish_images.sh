#!/usr/bin/env bash
# Tests of scripts/publish-images.sh. No Docker or network: a stub docker in PATH.
# Run: ./scripts/tests/test_publish_images.sh   Exit code 0 = all checks passed.
# shellcheck disable=SC2015,SC2016  # A && B || C in checks is intentional; single quotes are stub texts
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fails=0

ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fails=$((fails + 1)); }
check() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (expected: $2 | got: $3)"; fi; }
contains() { if grep -qF -- "$3" <<< "$2"; then ok "$1"; else bad "$1 (no '$3' in: $(head -c 400 <<< "$2"))"; fi; }
lacks() { if grep -qF -- "$3" <<< "$2"; then bad "$1 (did not expect '$3')"; else ok "$1"; fi; }

SHA=cccccccccccccccccccccccccccccccccccccccc
mkdir -p "$TMP/bin"
cat > "$TMP/bin/docker" <<'MOCK'
#!/bin/sh
echo "docker $*" >> "$STUB_LOG"
if [ "$1" = push ] && [ "$(grep -c "^docker push" "$STUB_LOG")" -le "${STUB_PUSH_FAILS:-0}" ]; then exit 1; fi
case "$*" in *"${STUB_FAIL:-no-failure}"*) exit 1 ;; esac
exit 0
MOCK
chmod +x "$TMP/bin/docker"

# publish [VAR=value ...]: the job environment, later assignments override. Output in $OUT, code in $RC.
publish() {
    : > "$TMP/docker.log"
    set +e
    OUT=$(env -i PATH="$TMP/bin:/usr/bin:/bin" STUB_LOG="$TMP/docker.log" GITHUB_SHA="$SHA" \
        GITHUB_REPOSITORY_OWNER=Some-Owner GITHUB_REPOSITORY=Some-Owner/Repo GITHUB_SERVER_URL=https://github.com \
        PUBLIC_API_URL=https://api.example.test PUBLIC_SITE_URL=https://shop.example.test \
        PUBLIC_IMAGE_HOSTS=cdn.example.test "$@" bash "$ROOT/scripts/publish-images.sh" 2>&1)
    RC=$?
    set -e
}
line() { grep -F -- "$1" "$TMP/docker.log" | head -n 1 || true; }

publish
check "publish: code 0" 0 "$RC"
for name in backend frontend backup; do
    ref="ghcr.io/some-owner/autoforyou-$name:$SHA"
    contains "publish: $name pushed under the lowercased owner and the full sha" "$(cat "$TMP/docker.log")" "docker push $ref"
    built=$(line "-t $ref")
    contains "publish: $name has the revision label" "$built" "--label org.opencontainers.image.revision=$SHA"
    contains "publish: $name has the source label" "$built" "--label org.opencontainers.image.source=https://github.com/Some-Owner/Repo"
done
contains "publish: backend Dockerfile and context as in compose" "$(line autoforyou-backend)" "-f Dockerfile.backend -t ghcr.io/some-owner/autoforyou-backend:$SHA ."
front=$(line autoforyou-frontend)
contains "publish: frontend Dockerfile" "$front" "-f Dockerfile.frontend"
contains "publish: frontend context" "$front.END" " ./frontend.END"
contains "publish: backup context" "$(line autoforyou-backup).END" " ./docker/backup.END"
for pair in API_URL=https://api.example.test SITE_URL=https://shop.example.test IMAGE_HOSTS=cdn.example.test; do
    key=${pair%%=*}; value=${pair#*=}
    contains "publish: build arg NEXT_PUBLIC_$key" "$front" "--build-arg NEXT_PUBLIC_$key=$value"
    contains "publish: label of NEXT_PUBLIC_$key" "$front" "--label autoforyou.next_public_${key,,}=$value"
done
lacks "publish: no latest tag" "$(cat "$TMP/docker.log")" ":latest"
last_build=$(grep -n '^docker build' "$TMP/docker.log" | tail -n 1 | cut -d: -f1)
first_push=$(grep -n '^docker push' "$TMP/docker.log" | head -n 1 | cut -d: -f1)
[ "$last_build" -lt "$first_push" ] && ok "publish: everything is built before the first push" || bad "a push before the last build"

publish PUBLIC_IMAGE_HOSTS=
check "no image hosts (optional): code 0" 0 "$RC"

publish STUB_FAIL=autoforyou-backup
[ "$RC" -ne 0 ] && ok "failed build: code != 0" || bad "failed build: expected code != 0"
lacks "failed build: nothing is pushed" "$(cat "$TMP/docker.log")" "docker push"

publish STUB_PUSH_FAILS=2 PUBLISH_RETRY_SLEEP=0
check "push refused twice: retried, code 0" 0 "$RC"
check "push refused twice: two extra attempts" 5 "$(grep -c '^docker push' "$TMP/docker.log")"
publish STUB_PUSH_FAILS=99 PUBLISH_RETRY_SLEEP=0
[ "$RC" -ne 0 ] && ok "push always refused: code != 0" || bad "push always refused: expected code != 0"
check "push always refused: stops after three attempts" 3 "$(grep -c '^docker push' "$TMP/docker.log")"

for bad_value in PUBLIC_API_URL= PUBLIC_SITE_URL= PUBLIC_SITE_URL=shop.example.test PUBLIC_API_URL=https://user:pw@api.example.test; do
    publish "$bad_value"
    [ "$RC" -ne 0 ] && ok "$bad_value: code != 0" || bad "$bad_value: expected code != 0"
    contains "$bad_value: the variable is named" "$OUT" "${bad_value%%=*}"
    check "$bad_value: docker not called" "" "$(cat "$TMP/docker.log")"
done
publish GITHUB_SHA=abc1234
[ "$RC" -ne 0 ] && ok "short sha: code != 0" || bad "short sha: expected code != 0"

echo
if [ "$fails" -eq 0 ]; then echo "All checks passed."; else echo "Failed checks: $fails"; exit 1; fi
