#!/usr/bin/env bash
# publish-images.sh - builds the three images of the checked out commit and pushes them to ghcr.io.
# Run by the `images` job of CI (after `docker login ghcr.io`); the server downloads them with
# `deploy.sh --pull-images` (DEPLOY_NOTES.md section 10). The build matches docker-compose.yml.
#
# Environment variables (set by the job):
#   GITHUB_REPOSITORY_OWNER, GITHUB_REPOSITORY, GITHUB_SERVER_URL, GITHUB_SHA  from the runner
#   PUBLIC_API_URL, PUBLIC_SITE_URL   required: baked into the frontend, as NEXT_PUBLIC_* in the server's .env
#   PUBLIC_IMAGE_HOSTS                optional, as NEXT_PUBLIC_IMAGE_HOSTS
#
# The tag is the full commit sha: the length of a short one depends on the clone, and the server's differs.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

die() { echo "::error::$*" >&2; exit 1; }

[[ "${GITHUB_SHA:-}" =~ ^[0-9a-f]{40}$ ]] || die "GITHUB_SHA must be a full git sha."
[ -n "${GITHUB_REPOSITORY_OWNER:-}" ] || die "GITHUB_REPOSITORY_OWNER is not set."
for name in PUBLIC_API_URL PUBLIC_SITE_URL; do
    [[ "${!name:-}" =~ ^https?://[^[:space:]@]+$ ]] ||
        die "repository variable $name is not set or is not an http(s) address (Settings -> Secrets and variables -> Actions -> Variables)."
done
hosts="${PUBLIC_IMAGE_HOSTS:-}"

registry="ghcr.io/${GITHUB_REPOSITORY_OWNER,,}"
labels=(
    --label "org.opencontainers.image.source=$GITHUB_SERVER_URL/$GITHUB_REPOSITORY"
    --label "org.opencontainers.image.revision=$GITHUB_SHA"
)
image() { printf '%s/autoforyou-%s:%s' "$registry" "$1" "$GITHUB_SHA"; }

docker build "${labels[@]}" -f Dockerfile.backend -t "$(image backend)" .
docker build "${labels[@]}" -f Dockerfile.frontend -t "$(image frontend)" \
    --build-arg "NEXT_PUBLIC_API_URL=$PUBLIC_API_URL" \
    --build-arg "NEXT_PUBLIC_SITE_URL=$PUBLIC_SITE_URL" \
    --build-arg "NEXT_PUBLIC_IMAGE_HOSTS=$hosts" \
    --label "autoforyou.next_public_api_url=$PUBLIC_API_URL" \
    --label "autoforyou.next_public_site_url=$PUBLIC_SITE_URL" \
    --label "autoforyou.next_public_image_hosts=$hosts" \
    ./frontend
docker build "${labels[@]}" -t "$(image backup)" ./docker/backup

# Pushed only when all three are built: a server never sees a partly published commit from a failed build.
# ghcr.io sometimes answers "denied" to a push that succeeds a moment later (first run, 2027-01-01).
push() { # $1 = reference
    local i
    for i in 1 2 3; do
        docker push "$1" && return 0
        [ "$i" = 3 ] || sleep "${PUBLISH_RETRY_SLEEP:-20}"
    done
    return 1
}
for name in backend frontend backup; do
    push "$(image "$name")" || die "could not push $(image "$name")."
done
