#!/bin/sh
# Included (sourced) by scripts that call docker compose from the host, AFTER cd into the project root.
# POSIX sh only: included from both bash and /bin/sh scripts (init-letsencrypt.sh; on Ubuntu sh = dash).
# deploy.sh builds images with tag IMAGE_TAG=<git sha> and writes it to .deploy/current_tag;
# without IMAGE_TAG docker-compose.yml takes ${IMAGE_TAG:-local} -> image :local not found / extra build.
#
# Shared with deploy.sh: the state directory STATE_DIR and the tag check is_image_tag.
# Auto-filling IMAGE_TAG: if it is not set and a non-empty $STATE_DIR/current_tag exists - take the tag.
# Not filled in if COMPOSE_CMD is set (a foreign compose project, e.g. e2e: its own images,
# .deploy is the production stack's) and if deploy.sh asked only for functions (IMAGE_TAG_LIB_NO_AUTO=1).
STATE_DIR="${STATE_DIR:-.deploy}"

# The tag goes into docker commands: only a git sha or 'local'.
is_image_tag() { # $1 = tag
    printf '%s\n' "$1" | grep -Eqx '[0-9a-f]{7,40}|local'
}

if [ -z "${IMAGE_TAG:-}" ] && [ -z "${COMPOSE_CMD:-}" ] && [ -z "${IMAGE_TAG_LIB_NO_AUTO:-}" ] && [ -s "$STATE_DIR/current_tag" ]; then
    _image_tag="$(tr -d '[:space:]' < "$STATE_DIR/current_tag")"
    if is_image_tag "$_image_tag"; then
        IMAGE_TAG="$_image_tag"
        export IMAGE_TAG
    else
        echo "WARNING: $STATE_DIR/current_tag is corrupted, IMAGE_TAG is not set" >&2
    fi
    unset _image_tag
fi
