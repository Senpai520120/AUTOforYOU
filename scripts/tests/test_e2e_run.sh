#!/usr/bin/env bash
# Тесты сверки ключей scripts/e2e-run.sh (задача 9.58). Без Docker: проверяется только check_env_keys.
# Запуск: ./scripts/tests/test_e2e_run.sh   Код возврата 0 = все проверки прошли.
# shellcheck disable=SC2015  # A && B || C в проверках намеренно
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fails=0

ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fails=$((fails + 1)); }
check() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (ожидалось: $2 | получено: $3)"; fi; }
contains() { if grep -qF -- "$3" <<< "$2"; then ok "$1"; else bad "$1 (нет '$3' в: $(head -c 300 <<< "$2"))"; fi; }
lacks() { if grep -qF -- "$3" <<< "$2"; then bad "$1 (найдено '$3')"; else ok "$1"; fi; }

# shellcheck disable=SC1091  # путь строится из $ROOT во время выполнения
source "$ROOT/scripts/e2e-run.sh"

EXAMPLE="$TMP/example"
ENVF="$TMP/env"
cat > "$EXAMPLE" << 'EOF'
# комментарий: COMMENTED_KEY=1 не считается ключом
# COMMENTED_KEY=1
POSTGRES_PASSWORD=e2e_local_db_pass
SECRET_KEY=
# пустое значение: ключ есть, сверка смотрит только на ключи
E2E_RELAX_THROTTLES=true
E2E_SEED_ALLOWED=true

LOGIN_MAX_FAILURES=5
EOF

run() { local rc=0 out; out=$(check_env_keys "$1" "$2" 2>&1) || rc=$?; echo "$rc|$out"; }

# 1. все ключи есть (значения другие, пустое значение тоже «есть») - код 0
cat > "$ENVF" << 'EOF'
POSTGRES_PASSWORD=другой
SECRET_KEY=
# пустое значение: ключ есть, сверка смотрит только на ключи
E2E_RELAX_THROTTLES=false
E2E_SEED_ALLOWED=true
LOGIN_MAX_FAILURES=9
EXTRA_KEY=лишний ключ не мешает
EOF
res=$(run "$ENVF" "$EXAMPLE")
check "полный файл проходит" "0" "${res%%|*}"

# 2. не хватает ключа: код 2, имя в выводе, значения секретов не печатаются
cat > "$ENVF" << 'EOF'
POSTGRES_PASSWORD=SUPER_SECRET_VALUE_123
SECRET_KEY=ANOTHER_SECRET_456
E2E_SEED_ALLOWED=true
EOF
res=$(run "$ENVF" "$EXAMPLE")
check "недостающие ключи: код 2" "2" "${res%%|*}"
contains "в ошибке имя E2E_RELAX_THROTTLES" "$res" "E2E_RELAX_THROTTLES"
contains "в ошибке имя LOGIN_MAX_FAILURES" "$res" "LOGIN_MAX_FAILURES"
lacks "значение секрета не печатается" "$res" "SUPER_SECRET_VALUE_123"
lacks "второй секрет не печатается" "$res" "ANOTHER_SECRET_456"
lacks "присутствующий ключ не в списке недостающих" "$res" "POSTGRES_PASSWORD,"

# 3. закомментированные ключи шаблона не считаются обязательными
res=$(run "$ENVF" "$EXAMPLE")
lacks "закомментированный ключ не требуется" "$res" "COMMENTED_KEY"

# 4. нет .env.e2e: код 1 и подсказка cp
res=$(run "$TMP/нет-такого" "$EXAMPLE")
check "нет файла: код 1" "1" "${res%%|*}"
contains "подсказка cp" "$res" "cp "

# 5. нет шаблона: код 1
res=$(run "$ENVF" "$TMP/нет-шаблона")
check "нет шаблона: код 1" "1" "${res%%|*}"

# 6. настоящий шаблон репозитория и сам себя проходят
res=$(run "$ROOT/.env.e2e.example" "$ROOT/.env.e2e.example")
check "шаблон проходит сверку сам с собой" "0" "${res%%|*}"

# 7. в шаблоне есть флаг, ради которого устаревшая копия .env.e2e должна падать
grep -q '^E2E_RELAX_THROTTLES=true' "$ROOT/.env.e2e.example" && ok "шаблон содержит E2E_RELAX_THROTTLES=true" \
    || bad "шаблон не содержит E2E_RELAX_THROTTLES=true"

# 8. скрипт сохраняет код Playwright и всегда чистит: ключевые строки на месте
grep -q 'trap restore EXIT' "$ROOT/scripts/e2e-run.sh" && ok "cleanup на EXIT" || bad "нет trap restore EXIT"
# шукаємо буквальний текст скрипта: $ не розкривається навмисно
# shellcheck disable=SC2016
grep -qF '"${DEV[@]}" down || ' "$ROOT/scripts/e2e-run.sh" && ok "dev-стек останавливается" || bad "нет down dev-стека"
# shellcheck disable=SC2016
grep -qF 'DEV=(docker compose -p "$DEV_PROJECT"' "$ROOT/scripts/e2e-run.sh" && grep -q '^DEV_PROJECT=autoforyou$' "$ROOT/scripts/e2e-run.sh" \
    && ok "dev-стек адресуется явным проектом autoforyou" || bad "dev-стек без явного -p autoforyou"

# 9. из worktree: dev_dir по E2E_DEV_DIR, same_dir сравнивает по сути, а не по написанию пути
check "E2E_DEV_DIR переопределяет папку dev-стека" "$TMP" "$(E2E_DEV_DIR=$TMP dev_dir)"
same_dir "$TMP" "$TMP/." && ok "same_dir: одна папка" || bad "same_dir не узнал ту же папку"
same_dir "$TMP" "$ROOT" && bad "same_dir спутал разные папки" || ok "same_dir: разные папки"

# 10. ссылка на node_modules удаляется, а содержимое цели остаётся
mkdir -p "$TMP/target" "$TMP/wt"
echo keep > "$TMP/target/marker"
link_dir "$TMP/wt/node_modules" "$TMP/target"
check "ссылка ведёт в цель" "keep" "$(cat "$TMP/wt/node_modules/marker" 2> /dev/null)"
unlink_dir "$TMP/wt/node_modules"
[ -e "$TMP/wt/node_modules" ] && bad "ссылка не удалена" || ok "ссылка удалена"
check "цель не тронута" "keep" "$(cat "$TMP/target/marker" 2> /dev/null)"

# 11. return_borrowed убирает только то, что взяли сами
mkdir -p "$TMP/run/frontend" && echo E2E_PASSWORD=x > "$TMP/run/.env.e2e"
(cd "$TMP/run" && COPIED_ENV=0 LINKED_NM=0 return_borrowed)
[ -f "$TMP/run/.env.e2e" ] && ok "свой .env.e2e не удаляется" || bad "удалён чужой .env.e2e"
(cd "$TMP/run" && COPIED_ENV=1 LINKED_NM=0 return_borrowed)
[ -f "$TMP/run/.env.e2e" ] && bad "взятый .env.e2e не удалён" || ok "взятый .env.e2e удалён"
if grep -nE 'down[^|]*-v|--volumes' "$ROOT/scripts/e2e-run.sh" | grep -v '^[0-9]*:#' | grep -v 'БЕЗ -v\|без -v' > /dev/null; then
    bad "в e2e-run.sh есть down с -v/--volumes для dev-стека"
else
    ok "dev-стек не снимается с томами"
fi

echo
if [ "$fails" -eq 0 ]; then echo "Все проверки пройдены."; else echo "Провалено проверок: $fails"; exit 1; fi
