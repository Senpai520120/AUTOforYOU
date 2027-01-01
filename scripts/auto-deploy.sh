#!/usr/bin/env bash
# auto-deploy.sh - pull-based deploy for a server behind NAT, started by a systemd timer
# (scripts/systemd/, DEPLOY_NOTES.md section 10). One run: if origin/main has a new commit and its CI/CD
# run on GitHub succeeded, fast-forward to it and run `EXPECTED_SHA=<sha> ./deploy.sh --build`, or
# `--pull-images` if AUTODEPLOY_IMAGE_REGISTRY is set.
#
# Usage: ./scripts/auto-deploy.sh [--pause | --resume | --status | --help]
#
# Environment variables (all optional):
#   AUTODEPLOY_MAX_ATTEMPTS  failed deploys of one commit before it is skipped (default 2)
#   AUTODEPLOY_IMAGE_REGISTRY  download the images CI built (e.g. ghcr.io/<owner>) instead of building them here
#   GITHUB_TOKEN             token for the GitHub API, needed only if the repository is private
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

STATE_DIR=".deploy"
export IMAGE_TAG_LIB_NO_AUTO=1
# shellcheck source=/dev/null  # scripts/lib-image-tag.sh: CI runs shellcheck without -x
. scripts/lib-image-tag.sh
STATE_FILE="$STATE_DIR/autodeploy_state"
PAUSE_FILE="$STATE_DIR/autodeploy.paused"
MAX_ATTEMPTS="${AUTODEPLOY_MAX_ATTEMPTS:-2}"
REGISTRY="${AUTODEPLOY_IMAGE_REGISTRY:-}"
# deploy.sh: an image could not be downloaded and nothing was touched.
EXIT_DOWNLOAD_FAILED=75
# No terminal under systemd: git must fail instead of asking for a password.
export GIT_TERMINAL_PROMPT=0
# Kept out of the environment of git, deploy.sh and docker.
TOKEN="${GITHUB_TOKEN:-}"
unset GITHUB_TOKEN

log() { echo "[auto-deploy] $*"; }
warn() { echo "[auto-deploy] WARNING: $*" >&2; }
die() { echo "[auto-deploy] ERROR: $*" >&2; exit 1; }

usage() {
    cat <<'USAGE'
Usage: ./scripts/auto-deploy.sh [option]

  (no option)  one check: deploy origin/main if it is new and its CI/CD run succeeded
  --pause      stop deploying until --resume
  --resume     deploy again
  --status     show the pause flag, the running tag and the last handled commit
  --help       this help
USAGE
}

make_state_dir() { (umask 077 && mkdir -p "$STATE_DIR"); }

read_tag() { # $1 = current_tag or previous_tag (written by deploy.sh)
    local tag=""
    if [ -s "$STATE_DIR/$1" ]; then tag="$(tr -d '[:space:]' < "$STATE_DIR/$1")"; fi
    if [ -n "$tag" ] && ! is_image_tag "$tag"; then
        die "$STATE_DIR/$1 is corrupted (expected a git sha). Delete the file manually."
    fi
    printf '%s' "$tag"
}

tag_commit() { # $1 = as for read_tag; prints the full sha, nothing if unknown
    local tag
    tag="$(read_tag "$1")" || return 1
    if [ -n "$tag" ]; then git rev-parse --verify --quiet "$tag^{commit}" || true; fi
}

# The state is one line "<sha> <failed attempts> <result>" about the last commit this script handled.
STATE_SHA="" STATE_ATTEMPTS=0 STATE_RESULT=""
read_state() {
    [ -e "$STATE_FILE" ] || return 0
    local content
    content="$(cat "$STATE_FILE")"
    [[ "$content" =~ ^([0-9a-f]{40})\ (0|[1-9][0-9]{0,2})\ (done|failed|gave-up|ci-failed|waiting)$ ]] ||
        die "$STATE_FILE is corrupted. Check what is running (./scripts/auto-deploy.sh --status), then delete the file."
    STATE_SHA="${BASH_REMATCH[1]}"
    STATE_ATTEMPTS="${BASH_REMATCH[2]}"
    STATE_RESULT="${BASH_REMATCH[3]}"
}
write_state() { # $1 = sha, $2 = attempts, $3 = result
    (umask 077 && printf '%s %s %s\n' "$1" "$2" "$3" > "$STATE_FILE.tmp")
    mv "$STATE_FILE.tmp" "$STATE_FILE"
}

show_status() {
    local paused="no" tag
    [ -e "$PAUSE_FILE" ] && paused="yes"
    tag="$(read_tag current_tag)"
    read_state
    log "paused: $paused"
    log "running tag: ${tag:-none}"
    if [ -n "$STATE_SHA" ]; then
        log "last handled commit: $STATE_SHA ($STATE_RESULT, failed attempts: $STATE_ATTEMPTS)"
    else
        log "last handled commit: none"
    fi
}

# owner/repo of origin. The configured URL is never printed: it may carry credentials.
github_repo() {
    local url re
    url="$(git config --get remote.origin.url)" || die "no remote 'origin'."
    url="${url%/}"
    url="${url%.git}"
    re='^(https://([^/@]*@)?github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9-]+/[A-Za-z0-9._-]+)$'
    [[ "$url" =~ $re ]] || die "origin is not a GitHub repository URL (https://github.com/owner/repo or git@github.com:owner/repo)."
    printf '%s' "${BASH_REMATCH[3]}"
}

# The API answer comes on stdin. Prints success, pending, none or "failed <conclusion>" for the newest
# CI/CD run of a push of this commit to main; the filter is repeated here, not trusted to the query.
PARSE_RUNS='
import json, re, sys

sha = sys.argv[1]
runs = [
    run for run in json.load(sys.stdin)["workflow_runs"]
    if run["head_sha"] == sha and run["event"] == "push" and run["head_branch"] == "main"
    and run["path"] == ".github/workflows/ci-cd.yml"
]
if not runs:
    print("none")
    sys.exit()
newest = max(runs, key=lambda run: (run["run_number"], run["run_attempt"]))
if newest["status"] != "completed":
    print("pending")
elif newest["conclusion"] == "success":
    print("success")
else:
    print("failed", re.sub(r"[^a-z_]", "", str(newest["conclusion"])))
'

ci_result() { # $1 = owner/repo, $2 = sha
    local url body
    url="https://api.github.com/repos/$1/actions/workflows/ci-cd.yml/runs?head_sha=$2&branch=main&event=push&per_page=20"
    # The token goes through a curl config on stdin: arguments are visible to every user of the server.
    body="$(
        { [ -z "$TOKEN" ] || printf 'header = "Authorization: Bearer %s"\n' "$TOKEN"; } |
            curl -fsS --proto =https --connect-timeout 10 --max-time 30 -A autoforyou-autodeploy \
                -H 'Accept: application/vnd.github+json' --config - "$url"
    )" || return 1
    python3 -I -c "$PARSE_RUNS" "$2" <<< "$body" 2> /dev/null
}

deploy_is_running() {
    [ -e "$STATE_DIR/lock" ] || return 1
    # The subshell releases the lock at once: this only asks whether deploy.sh holds it.
    ! (flock -n 7) 7>> "$STATE_DIR/lock"
}

check_and_deploy() {
    command -v flock > /dev/null 2>&1 || die "the flock utility is required (package util-linux)."
    make_state_dir
    exec 8> "$STATE_DIR/autodeploy.lock"
    flock -n 8 || return 0
    [ ! -e "$PAUSE_FILE" ] || return 0
    [[ "$MAX_ATTEMPTS" =~ ^[1-9][0-9]?$ ]] || die "AUTODEPLOY_MAX_ATTEMPTS must be a number from 1 to 99."

    local branch dirty err target running previous
    branch="$(git symbolic-ref --quiet --short HEAD || true)"
    [ "$branch" = main ] || die "the checked out branch is '${branch:-detached HEAD}', but only main is deployed."
    dirty="$(git status --porcelain --untracked-files=no)"
    [ -z "$dirty" ] || die "tracked files are modified (git status): commit elsewhere or restore them."

    if ! err="$(timeout 300 git fetch --quiet origin '+refs/heads/main:refs/remotes/origin/main' 2>&1)"; then
        # The first line names the cause; a URL in it may carry credentials.
        warn "git fetch failed, will retry: $(sed -E 's#://[^/@]*@#://***@#g' <<< "${err%%$'\n'*}")"
        return 0
    fi
    target="$(git rev-parse --verify 'refs/remotes/origin/main^{commit}')"

    read_state
    if [ "$STATE_SHA" != "$target" ]; then STATE_ATTEMPTS=0 STATE_RESULT=""; fi
    # Done is final: after a manual `deploy.sh --rollback` the same commit must not come back by itself.
    [ "$STATE_RESULT" != "done" ] || return 0
    running="$(tag_commit current_tag)"
    previous="$(tag_commit previous_tag)"
    # previous: the commit was deployed and rolled back by hand before any run saw it.
    if [ "$running" = "$target" ] || [ "$previous" = "$target" ]; then
        write_state "$target" "$STATE_ATTEMPTS" "done"
        return 0
    fi
    if [ "$STATE_ATTEMPTS" -ge "$MAX_ATTEMPTS" ]; then
        if [ "$STATE_RESULT" != "gave-up" ]; then
            warn "$target failed $STATE_ATTEMPTS times: skipped until a newer commit arrives."
            write_state "$target" "$STATE_ATTEMPTS" gave-up
        fi
        return 0
    fi
    git merge-base --is-ancestor HEAD "$target" ||
        die "origin/main ($target) does not continue the local HEAD (rewritten history?): deploy manually."

    local repo ci
    repo="$(github_repo)"
    if ! ci="$(ci_result "$repo" "$target")"; then
        warn "could not read the CI status of $target from the GitHub API: not deploying."
        return 0
    fi
    case "$ci" in
        success) ;;
        pending | none) return 0 ;;
        failed*)
            if [ "$STATE_RESULT" != "ci-failed" ]; then
                log "CI of $target ended with '${ci#failed }': not deploying."
                write_state "$target" "$STATE_ATTEMPTS" ci-failed
            fi
            return 0
            ;;
        *) die "unexpected CI status of $target." ;;
    esac

    # Asked right before the working copy changes: a manual deploy may have started meanwhile.
    if deploy_is_running; then return 0; fi
    log "CI passed, deploying $target"
    # Not `git pull`: a commit merged since the CI check must not get in.
    git merge --ff-only --quiet "$target" || die "could not fast-forward to $target."
    # Counted before the run: a deploy killed halfway (power, OOM, timeout) must not repeat forever.
    write_state "$target" "$((STATE_ATTEMPTS + 1))" failed
    local rc=0
    if [ -n "$REGISTRY" ]; then
        EXPECTED_SHA="$target" IMAGE_REGISTRY="$REGISTRY" ./deploy.sh --pull-images 8>&- || rc=$?
    else
        EXPECTED_SHA="$target" ./deploy.sh --build 8>&- || rc=$?
    fi
    if [ "$rc" = 0 ]; then
        write_state "$target" "$STATE_ATTEMPTS" "done"
        return 0
    fi
    if [ -n "$REGISTRY" ] && [ "$rc" = "$EXIT_DOWNLOAD_FAILED" ]; then
        # Not a failure of the commit: the attempt is given back, so the download is retried for as long as needed.
        write_state "$target" "$STATE_ATTEMPTS" waiting
        warn "images of $target could not be downloaded: will retry at the next run."
        return 0
    fi
    warn "deploy of $target failed (attempt $((STATE_ATTEMPTS + 1)) of $MAX_ATTEMPTS)."
    exit 1
}

[ $# -le 1 ] || { usage >&2; die "only one option is allowed."; }
case "${1:-}" in
    "") check_and_deploy ;;
    --pause) make_state_dir; : > "$PAUSE_FILE"; log "paused." ;;
    --resume) rm -f "$PAUSE_FILE"; log "resumed." ;;
    --status) show_status ;;
    --help | -h) usage ;;
    *) usage >&2; die "unknown argument: $1" ;;
esac
