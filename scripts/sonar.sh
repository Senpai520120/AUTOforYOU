#!/usr/bin/env bash
# Analysis in the local SonarQube (container sonarqube, http://localhost:9000).
#   SONAR_TOKEN=squ_... bash scripts/sonar.sh
# Token - a personal one (My Account -> Security), only from the environment; do not put it in git.
# Before running (optional):
#   coverage run manage.py test && coverage xml -o coverage.xml     -> coverage
#   bash scripts/mutation.sh <module> && python scripts/mutation_to_sonar.py .mutation/*.sqlite
#                                                                     -> surviving mutants as issues
# The scanner is the docker image sonarsource/sonar-scanner-cli; the server for it is host.docker.internal.
set -euo pipefail

: "${SONAR_TOKEN:?Set SONAR_TOKEN (a personal SonarQube token)}"
host="${SONAR_HOST_URL:-http://host.docker.internal:9000}"

if ! curl -fs -m 5 "${host/host.docker.internal/localhost}/api/system/status" | grep -q '"UP"'; then
    echo "SonarQube does not respond. Start it: docker start sonarqube" >&2
    exit 2
fi

[ -f coverage.xml ] || echo "coverage.xml is missing - the analysis will run without coverage." >&2
[ -f .mutation/sonar-issues.json ] || { mkdir -p .mutation; echo '{"rules": [], "issues": []}' > .mutation/sonar-issues.json; }

# Git Bash on Windows: path D:/... for docker -v and without MSYS auto-conversion.
src="$(pwd -W 2>/dev/null || pwd)"
MSYS_NO_PATHCONV=1 docker run --rm \
    -e SONAR_HOST_URL="$host" -e SONAR_TOKEN \
    -v "${src}:/usr/src" \
    sonarsource/sonar-scanner-cli
