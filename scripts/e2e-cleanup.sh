#!/usr/bin/env bash
# e2e-cleanup.sh - takes down the e2e stack and frees the disk after a Playwright run.
#
# Each `up --build` leaves the previous image layers "dangling" (~0.5 GB per service), so
# after several runs the disk fills up. Run this script after EVERY e2e run.
#
# Removes: the e2e stack with volumes; dangling images; build cache older than 7 days; outdated images
#          of AUTOforYOU (old naming autoforyou-e2e-*, :latest, deploy tags with sha) not used by containers;
#          frontend/test-results.
# Does not touch: containers and volumes of the dev stack, images with tag :local (used by the dev stack),
#          the current and previous deploy tags (.deploy/), images of other projects.
#
# Usage: ./scripts/e2e-cleanup.sh
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

log() { echo "[e2e-cleanup] $*"; }

log "Disk usage before cleanup:"
docker system df

# Compose requires the mandatory variables even for down: without .env.e2e we take the template.
ENV_FILE=.env.e2e
[ -f "$ENV_FILE" ] || ENV_FILE=.env.e2e.example
log "Taking down the e2e stack with volumes (project autoforyou-e2e)"
docker compose -p autoforyou-e2e --env-file "$ENV_FILE" \
    -f docker-compose.yml -f docker-compose.e2e.yml down -v --remove-orphans

# Deploy tags needed for rollback.
keep_tags=" local "
for f in .deploy/current_tag .deploy/previous_tag; do
    if [ -f "$f" ]; then keep_tags+="$(cat "$f") "; fi
done

log "Removing outdated AUTOforYOU images (except tags: ${keep_tags} and those used by containers)"
docker image ls --format '{{.Repository}}:{{.Tag}}' |
    grep -E '^autoforyou(-e2e)?-[a-z_]+:' |
    while read -r ref; do
        tag="${ref##*:}"
        if [[ "$keep_tags" == *" $tag "* ]]; then continue; fi
        # An image used by a container is not removed by docker - that is normal.
        if docker image rm "$ref" > /dev/null 2>&1; then log "  removed $ref"; fi
    done

log "Removing dangling images and build cache older than 7 days"
docker image prune -f
docker builder prune -f --filter until=168h

rm -rf frontend/test-results

log "Disk usage after cleanup:"
docker system df
