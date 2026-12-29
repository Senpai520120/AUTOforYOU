#!/usr/bin/env bash
# Memory check of compose containers (task 7.7a): ./scripts/check-memory.sh
# Takes `docker stats --no-stream` for all services, prints a table and exits with code 1 if
#   - any container used more than MEM_ALERT_PERCENT percent of its own mem_limit, or
#   - a container was killed at least once for lack of memory (State.OOMKilled).
# A container without mem_limit is not part of the percent check (warning); OOM is always checked.
# Run under load (after a Playwright run) and manually after opening the site: the threshold is a signal
# to raise MEM_LIMIT_* in .env or the server plan. Codes: 0 - normal, 1 - exceeded or OOM, 2 - launch error.
# MEM_ALERT_PERCENT is taken from the environment, otherwise from the MEM_ALERT_PERCENT= line of ENV_FILE
# (default .env), otherwise 85. Non-standard compose (CI): COMPOSE_CMD="docker compose -p name ...".
set -euo pipefail

# TO CHECK: the 85% threshold is a starting value; clarify it by measurement on the target server under load.
DEFAULT_ALERT_PERCENT=85

cd "$(dirname "${BASH_SOURCE[0]}")/.."
# shellcheck source=/dev/null  # scripts/lib-image-tag.sh: CI runs shellcheck without -x
. scripts/lib-image-tag.sh
read -r -a DC <<< "${COMPOSE_CMD:-docker compose}"

threshold="${MEM_ALERT_PERCENT:-}"
env_file="${ENV_FILE:-.env}"
if [ -z "$threshold" ] && [ -r "$env_file" ]; then
    # Only one line, the file is not executed; quotes at the edges are stripped.
    threshold=$(grep -E '^MEM_ALERT_PERCENT=' "$env_file" | tail -n 1 | cut -d= -f2- | tr -d '"'"'"' \r' || true)
fi
threshold="${threshold:-$DEFAULT_ALERT_PERCENT}"
if ! [[ "$threshold" =~ ^[0-9]+$ ]] || [ "$threshold" -lt 1 ] || [ "$threshold" -gt 100 ]; then
    echo "ERROR: MEM_ALERT_PERCENT must be an integer from 1 to 100, got: $threshold" >&2
    exit 2
fi

mapfile -t ids < <("${DC[@]}" ps -q)
if [ "${#ids[@]}" -eq 0 ]; then
    echo "ERROR: no running compose containers found (is the stack up?)" >&2
    exit 2
fi

stats=$(docker stats --no-stream --format '{{.ID}}|{{.MemUsage}}' "${ids[@]}")

# Size like "45.3MiB" / "1.2GiB" / "800kB" -> bytes.
to_bytes() {
    awk -v s="$1" 'BEGIN {
        n = s + 0; u = s; sub(/^[0-9.]+/, "", u)
        m = 1
        if (u == "KiB") m = 1024; else if (u == "MiB") m = 1048576; else if (u == "GiB") m = 1073741824
        else if (u == "kB" || u == "KB") m = 1000; else if (u == "MB") m = 1000000; else if (u == "GB") m = 1000000000
        printf "%.0f", n * m
    }'
}

problems=0
printf '%-18s %12s %12s %7s  %s\n' SERVICE USED LIMIT '%' STATUS
for id in "${ids[@]}"; do
    short="${id:0:12}"
    info=$(docker inspect -f '{{.HostConfig.Memory}}|{{.State.OOMKilled}}|{{index .Config.Labels "com.docker.compose.service"}}' "$id")
    limit="${info%%|*}"
    rest="${info#*|}"
    oom="${rest%%|*}"
    service="${rest#*|}"
    usage_raw=$(grep -F "$short|" <<< "$stats" | head -n 1 | cut -d'|' -f2 | cut -d'/' -f1 | tr -d ' ' || true)
    used=$(to_bytes "${usage_raw:-0B}")
    status="ok"
    percent="-"
    if [ "$limit" -gt 0 ]; then
        percent=$(awk -v u="$used" -v l="$limit" 'BEGIN { printf "%.0f", u * 100 / l }')
        if [ "$percent" -gt "$threshold" ]; then
            status="EXCEEDED (> ${threshold}%)"
            problems=$((problems + 1))
        fi
    else
        status="no mem_limit"
    fi
    if [ "$oom" = "true" ]; then
        status="OOMKilled"
        problems=$((problems + 1))
    fi
    printf '%-18s %10sMB %10sMB %6s%%  %s\n' "$service" "$((used / 1048576))" "$((limit / 1048576))" "$percent" "$status"
done

if [ "$problems" -gt 0 ]; then
    echo "SUMMARY: problems: $problems. Raise MEM_LIMIT_* in .env or the server plan (docs/LAUNCH_CHECKLIST.md)." >&2
    exit 1
fi
echo "SUMMARY: all containers within ${threshold}% of mem_limit, no OOM."
