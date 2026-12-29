#!/usr/bin/env bash
# Tests for scripts/lib-image-tag.sh: IMAGE_TAG is taken from .deploy/current_tag. No Docker.
# Run: ./scripts/tests/test_image_tag.sh   Exit code 0 = all checks passed.
# shellcheck disable=SC2016  # single quotes - texts for bash -c
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fails=0

ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fails=$((fails + 1)); }
check() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (expected: '$2' | got: '$3')"; fi; }

mkdir -p "$TMP/scripts" "$TMP/bin"
cp "$ROOT/scripts/lib-image-tag.sh" "$TMP/scripts/"
# docker stub prints the IMAGE_TAG it was called with.
printf '#!/bin/sh\necho "TAG=${IMAGE_TAG:-unset}"\n' > "$TMP/bin/docker"
chmod +x "$TMP/bin/docker"

get() { # get [VAR=value ...] -> IMAGE_TAG after the library is sourced
    (cd "$TMP" && env -u IMAGE_TAG "$@" bash -c '. scripts/lib-image-tag.sh; echo "${IMAGE_TAG:-unset}"' 2> /dev/null)
}

rm -rf "$TMP/.deploy"
check "no current_tag: IMAGE_TAG not set" "unset" "$(get)"

mkdir -p "$TMP/.deploy"; : > "$TMP/.deploy/current_tag"
check "empty current_tag: IMAGE_TAG not set" "unset" "$(get)"

echo a1b2c3d > "$TMP/.deploy/current_tag"
check "current_tag exists: IMAGE_TAG taken from it" "a1b2c3d" "$(get)"
check "explicit IMAGE_TAG is not overwritten" "manual" "$(get IMAGE_TAG=manual)"

echo 'a1b2c3d; touch PWNED' > "$TMP/.deploy/current_tag"
check "corrupted current_tag: IMAGE_TAG not set" "unset" "$(get)"
if [ ! -e "$TMP/PWNED" ]; then ok "corrupted tag is not executed"; else bad "code from current_tag was executed"; fi

echo a1b2c3d > "$TMP/.deploy/current_tag"
# init-letsencrypt.sh and update-cloudflare-ips.sh run under /bin/sh (dash on Ubuntu): must be POSIX.
SH=$(command -v dash || command -v sh)
check "sourcing from POSIX sh ($SH): tag from current_tag" "a1b2c3d"     "$(cd "$TMP" && env -u IMAGE_TAG "$SH" -c '. scripts/lib-image-tag.sh; echo "${IMAGE_TAG:-unset}"' 2>&1)"
check "docker compose sees IMAGE_TAG from current_tag" "TAG=a1b2c3d" "$(cd "$TMP" && env -u IMAGE_TAG PATH="$TMP/bin:$PATH" bash -c '. scripts/lib-image-tag.sh; docker compose ps')"

# Foreign compose project (COMPOSE_CMD): .deploy belongs to the production stack, do not take its tag.
check "COMPOSE_CMD set: tag from current_tag is not taken" "unset" "$(get COMPOSE_CMD='docker compose -p e2e')"
check "COMPOSE_CMD set: explicit IMAGE_TAG is kept" "manual" "$(get COMPOSE_CMD='docker compose -p e2e' IMAGE_TAG=manual)"
check "COMPOSE_CMD empty: tag from current_tag is taken" "a1b2c3d" "$(get COMPOSE_CMD=)"
check "IMAGE_TAG_LIB_NO_AUTO: tag is not substituted" "unset" "$(get IMAGE_TAG_LIB_NO_AUTO=1)"
check "is_image_tag accepts sha and local" "yes" "$(cd "$TMP" && bash -c '. scripts/lib-image-tag.sh; is_image_tag a1b2c3d && is_image_tag local && echo yes' 2> /dev/null)"
check "is_image_tag rejects garbage" "no" "$(cd "$TMP" && bash -c '. scripts/lib-image-tag.sh; is_image_tag "a1b2c3d; x" || is_image_tag "" || echo no' 2> /dev/null)"

if [ "$fails" -eq 0 ]; then echo "All checks passed"; exit 0; else echo "Failed: $fails"; exit 1; fi
