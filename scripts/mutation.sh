#!/usr/bin/env bash
# Mutation testing of one module (cosmic-ray). Configs - mutation/<name>.toml.
#   bash scripts/mutation.sh security      # core/security_settings.py, ~10 min
#   bash scripts/mutation.sh liqpay        # payments/liqpay_client.py, ~15 min
#   MUTATION_WORKERS=6 bash scripts/mutation.sh calculator   # pricing/calculator.py
# Variables:
#   MUTATION_WORKERS=N      - N parallel workers, each in its own copy of the repo (git worktree
#                             from HEAD: uncommitted edits do not get there). Default 1.
#   MUTATION_MAX_SURVIVAL=P - fail if survivors are more than P %.
#   MUTATION_PORT_BASE=9800 - worker ports: base+1..base+N.
#
# cosmic-ray edits the source in place and reverts after each mutant, so the module
# must have no uncommitted edits; if interrupted, it is restored from git.
# Equivalent mutants (no behavior change) are filtered by scripts/mutation_skip_noise.py; the rest are
# marked in code with `# pragma: no mutate (why)`.
# Report: .mutation/<name>.html. Environment - as for the tests (CLAUDE.md).
set -euo pipefail

name="${1:?Specify the module: config name from mutation/ (calculator, security, liqpay, payments, access, deals, antispam, sso, callback, posting)}"
cfg="mutation/${name}.toml"
[ -f "$cfg" ] || { echo "No config $cfg" >&2; exit 2; }

# module-path is a string or a list: all paths from this string are quoted.
read -r -a modules <<< "$(grep '^module-path' "$cfg" | grep -o '"[^"]*"' | tr -d '"' | tr '\n' ' ')"
out="${MUTATION_DIR:-.mutation}"
db="${out}/${name}.sqlite"
workers="${MUTATION_WORKERS:-1}"
mkdir -p "$out"

if ! git diff --quiet -- "${modules[@]}" || ! git diff --cached --quiet -- "${modules[@]}"; then
    echo "${modules[*]} has uncommitted edits: cosmic-ray mutates files in place. Commit them." >&2
    exit 2
fi

export DEBUG="${DEBUG:-true}" SECRET_KEY="${SECRET_KEY:-mutation-testing-not-secret}"
export DATABASE_URL="" REDIS_URL="" TELEGRAM_BOT_TOKEN=""
# Windows: Django prints in Russian in cp1251, while cosmic-ray reads the test output as UTF-8 and
# fails (the mutant goes to INCOMPETENT instead of KILLED).
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8

worker_pids=()
# Worker copies are outside the project: repo-scanning tests (test_bot_constructed_only_in_provider,
# .env templates) would otherwise find "extra" files there and break the baseline.
wdir="$(mktemp -d "${TMPDIR:-/tmp}/afy-mutation-XXXXXX")"
cleanup() {
    for pid in "${worker_pids[@]:-}"; do [ -n "$pid" ] && kill "$pid" 2>/dev/null || true; done
    for i in $(seq 1 "$workers"); do
        [ -d "${wdir}/w${i}" ] && git worktree remove --force "${wdir}/w${i}" 2>/dev/null || true
    done
    git checkout -- "${modules[@]}"
    git worktree prune
    rm -rf "$wdir"
}
trap cleanup EXIT

# test-command with an absolute path to the current python: on Windows Popen("python") finds
# the system interpreter, not .venv.
py="$(python -c 'import sys; print(sys.executable.replace(chr(92), "/"))')"
run_cfg="${out}/${name}.toml"
sed "s|\"python manage.py|\"${py} manage.py|" "$cfg" > "$run_cfg"
# baseline (tests on unmutated code) - always local, in this folder.
base_cfg="${out}/${name}.base.toml"
cp "$run_cfg" "$base_cfg"

if [ "$workers" -gt 1 ]; then
    urls=""
    for i in $(seq 1 "$workers"); do
        port=$((${MUTATION_PORT_BASE:-9800} + i))
        git worktree add --force --detach "${wdir}/w${i}" HEAD > /dev/null
        (cd "${wdir}/w${i}" && exec cosmic-ray http-worker --port "$port") > "${out}/worker${i}.log" 2>&1 &
        worker_pids+=("$!")
        urls="${urls:+${urls}, }\"http://127.0.0.1:${port}\""
    done
    for i in $(seq 1 "$workers"); do
        for _ in $(seq 1 60); do
            curl -s -o /dev/null "http://127.0.0.1:$((${MUTATION_PORT_BASE:-9800} + i))/" && break
            sleep 1
        done
    done
    sed -i "s|^name = \"local\"|name = \"http\"\n\n[cosmic-ray.distributor.http]\nworker-urls = [${urls}]|" "$run_cfg"
fi

cosmic-ray init "$run_cfg" "$db" --force
cr-filter-operators "$db" "$run_cfg"
cr-filter-pragma "$db"
python scripts/mutation_skip_schema.py "$db"
python scripts/mutation_skip_noise.py "$db"
cosmic-ray baseline "$base_cfg"
cosmic-ray exec "$run_cfg" "$db"
python scripts/mutation_skip_noise.py --after "$db"

cr-html "$db" > "${out}/${name}.html"
echo "HTML report: ${out}/${name}.html"

# cr-rate counts filtered (SKIPPED) mutants as survivors, so this percentage is computed separately.
python - "$db" "${MUTATION_MAX_SURVIVAL:-}" <<'EOF'
import sqlite3, sys

db, limit = sys.argv[1], sys.argv[2]
con = sqlite3.connect(db)
counts = dict(con.execute(
    "SELECT COALESCE(test_outcome, worker_outcome), COUNT(*) FROM work_results GROUP BY 1"))
killed, survived = counts.get('KILLED', 0), counts.get('SURVIVED', 0)
incompetent, skipped = counts.get('INCOMPETENT', 0), counts.get('SKIPPED', 0)
tested = killed + survived + incompetent
rate = 100 * survived / tested if tested else 0.0
print(f'killed {killed}, survived {survived}, incompetent {incompetent}, skipped {skipped}; '
      f'survivors {rate:.1f}% of {tested}')
for path, row, op in con.execute(
        "SELECT s.module_path, s.start_pos_row, s.operator_name FROM mutation_specs s "
        "JOIN work_results w ON w.job_id = s.job_id WHERE w.test_outcome = 'SURVIVED' ORDER BY 2"):
    print(f'  survivor: {path}:{row} {op}')
if incompetent:
    sys.exit(f'{incompetent} mutants INCOMPETENT: the test did not run, see the report.')
if limit and rate > float(limit):
    sys.exit(f'Survivors {rate:.1f}% > threshold {limit}%.')
EOF
