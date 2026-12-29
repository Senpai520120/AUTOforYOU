#!/usr/bin/env bash
# pre-commit: eslint for changed frontend/**/*.{ts,tsx}. Gets paths relative to the repo root.
# Errors break the commit, warnings do not.
set -uo pipefail
[ "$#" -eq 0 ] && exit 0
ROOT=$(git rev-parse --show-toplevel)
cd "$ROOT/frontend" || exit 1
files=()
for f in "$@"; do files+=("${f#frontend/}"); done
echo "[pre-commit] eslint: ${#files[@]} file(s)"
npx eslint --max-warnings=-1 "${files[@]}"
