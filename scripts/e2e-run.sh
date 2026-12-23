#!/usr/bin/env bash
# e2e-run.sh - один прогон Playwright на e2e-стеке одной командой (задача 9.58).
#
# Делает по порядку:
#   1. сверяет ключи .env.e2e с .env.e2e.example (печатает только ИМЕНА недостающих ключей, не значения);
#   2. останавливает dev-стек: `docker compose down` БЕЗ -v (тома dev-стека не трогаются никогда);
#   3. поднимает e2e-стек (`up -d --build`) и ждёт, пока сервисы станут healthy;
#   4. сбрасывает Redis (FLUSHALL) и засевает данные (`manage.py e2e_seed`);
#   5. запускает Playwright из frontend/ с вашими аргументами; E2E_PASSWORD берётся из .env.e2e и не печатается;
#   6. ВСЕГДА, даже после падения: `scripts/e2e-cleanup.sh` и `docker compose up -d --scale bot=0` (dev-стек обратно),
#      при успехе удаляет frontend/playwright-report.
# Из git worktree: dev-стек адресуется как проект autoforyou основной копии (её .env и тома), .env.e2e и
# frontend/node_modules временно берутся оттуда же и убираются после прогона (E2E_DEV_DIR - другая папка dev-стека).
# Код возврата = код Playwright (2 - не хватает ключей в .env.e2e, 1 - стек не поднялся).
#
# Примеры:
#   ./scripts/e2e-run.sh                                   # весь набор
#   ./scripts/e2e-run.sh e2e/lead.spec.ts --project=chromium
#   ./scripts/e2e-run.sh --grep @smoke
# Один раз: cp .env.e2e.example .env.e2e (и впишите SECRET_KEY). Из PowerShell: scripts\e2e-run.ps1.

ENV_FILE=.env.e2e
EXAMPLE_FILE=.env.e2e.example
STACK=(docker compose -p autoforyou-e2e --env-file .env.e2e -f docker-compose.yml -f docker-compose.e2e.yml)
# Dev-стек всегда адресуется явно: из git worktree имя проекта по умолчанию = имя папки worktree,
# и `down`/`up` попали бы в чужой (пустой) проект с новыми томами вместо настоящего autoforyou.
DEV_PROJECT=autoforyou
COPIED_ENV=0
LINKED_NM=0

log() { echo "[e2e-run] $*"; }

# Корень основной копии репозитория (первая строка `git worktree list`): там .env dev-стека, .env.e2e и
# frontend/node_modules. E2E_DEV_DIR переопределяет. Вне git - текущая папка.
dev_dir() {
    if [ -n "${E2E_DEV_DIR:-}" ]; then echo "$E2E_DEV_DIR"; return; fi
    local d
    d=$(git worktree list --porcelain 2> /dev/null | sed -n '1s/^worktree //p')
    echo "${d:-$PWD}"
}

# same_dir <a> <b>: 0, если это одна и та же папка (пути из git и из bash пишутся по-разному).
same_dir() { [ "$(cd "$1" 2> /dev/null && pwd -P)" = "$(cd "$2" 2> /dev/null && pwd -P)" ]; }

# Windows (Git Bash): junction через cmd, без перевода аргументов MSYS (иначе /J станет путём).
link_dir() {
    if command -v cygpath > /dev/null 2>&1; then
        MSYS2_ARG_CONV_EXCL='*' cmd /c mklink /J "$(cygpath -w "$1")" "$(cygpath -w "$2")" > /dev/null
    else
        ln -s "$2" "$1"
    fi
}
# Удаляет только саму ссылку, не содержимое цели (rm -rf по junction в Git Bash стёр бы node_modules основной копии).
unlink_dir() {
    if command -v cygpath > /dev/null 2>&1; then
        MSYS2_ARG_CONV_EXCL='*' cmd /c rmdir "$(cygpath -w "$1")"
    else
        rm "$1"
    fi
}

# Запуск из git worktree: временно берём .env.e2e и frontend/node_modules из основной копии.
borrow_from_dev() {
    same_dir "$DEV_DIR" . && return 0
    if [ ! -f "$ENV_FILE" ] && [ -f "$DEV_DIR/$ENV_FILE" ]; then
        cp "$DEV_DIR/$ENV_FILE" "$ENV_FILE" && COPIED_ENV=1 && log "Взял $ENV_FILE из основной копии (удалю после прогона)"
    fi
    if [ ! -e frontend/node_modules ] && [ -d "$DEV_DIR/frontend/node_modules" ]; then
        link_dir frontend/node_modules "$DEV_DIR/frontend/node_modules" && LINKED_NM=1 \
            && log "Связал frontend/node_modules с основной копией (ссылку удалю после прогона)"
    fi
    return 0
}

return_borrowed() {
    if [ "$LINKED_NM" = 1 ]; then unlink_dir frontend/node_modules || log "Не удалось удалить ссылку frontend/node_modules"; fi
    if [ "$COPIED_ENV" = 1 ]; then rm -f "$ENV_FILE"; fi
    return 0
}

# Имена ключей KEY=... (без комментариев и пустых строк), по одному в строке, без значений.
env_keys() { sed -n 's/^[[:space:]]*\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p' "$1" | sort -u; }

# check_env_keys <env> <example>: 0 - все ключи шаблона есть; 2 - есть недостающие (печатаются только имена);
# 1 - нет файла. Лишние ключи в .env.e2e не мешают. Значения нигде не выводятся.
check_env_keys() {
    local env_file=$1 example=$2
    [ -f "$example" ] || { echo "Нет шаблона $example" >&2; return 1; }
    if [ ! -f "$env_file" ]; then
        echo "Нет файла $env_file. Создайте: cp $example $env_file (и впишите SECRET_KEY)" >&2
        return 1
    fi
    local missing
    missing=$(comm -23 <(env_keys "$example") <(env_keys "$env_file") | paste -sd, - | sed 's/,/, /g')
    if [ -n "$missing" ]; then
        echo "В $env_file нет ключей из $example: $missing" >&2
        echo "Добавьте их строками KEY=значение из шаблона (значения по умолчанию - в $example)." >&2
        return 2
    fi
    return 0
}

wait_healthy() {
    local deadline=$((SECONDS + 420)) svc state
    for svc in backend frontend nginx; do
        while :; do
            state=$(docker inspect -f '{{.State.Health.Status}}' "autoforyou-e2e-$svc-1" 2> /dev/null || echo missing)
            [ "$state" = healthy ] && break
            if [ "$SECONDS" -ge "$deadline" ]; then
                log "Сервис $svc не стал healthy (состояние: $state)"
                return 1
            fi
            sleep 4
        done
    done
}

restore() {
    local rc=$?
    log "Очистка e2e-стека и возврат dev-стека (без -v)"
    bash scripts/e2e-cleanup.sh || log "e2e-cleanup.sh завершился с ошибкой (код $?)"
    "${DEV[@]}" up -d --scale bot=0 || log "Не удалось поднять dev-стек: docker compose -p $DEV_PROJECT up -d --scale bot=0"
    # Отчёт нужен только для разбора падения.
    if [ "$rc" -eq 0 ]; then rm -rf frontend/playwright-report; fi
    return_borrowed
    exit "$rc"
}

main() {
    cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
    DEV_DIR=$(dev_dir)
    DEV=(docker compose -p "$DEV_PROJECT" --project-directory "$DEV_DIR" -f "$DEV_DIR/docker-compose.yml")
    borrow_from_dev
    trap return_borrowed EXIT
    check_env_keys "$ENV_FILE" "$EXAMPLE_FILE" || exit $?
    trap restore EXIT

    log "Останавливаю dev-стек (docker compose -p $DEV_PROJECT down, без -v)"
    "${DEV[@]}" down || { log "Не удалось остановить dev-стек"; exit 1; }
    log "Поднимаю e2e-стек"
    "${STACK[@]}" up -d --build || { log "Не удалось поднять e2e-стек"; exit 1; }
    wait_healthy || exit 1

    log "FLUSHALL и e2e_seed"
    "${STACK[@]}" exec -T redis redis-cli FLUSHALL > /dev/null || { log "FLUSHALL не выполнен"; exit 1; }
    "${STACK[@]}" exec -T backend python manage.py e2e_seed > /dev/null || { log "e2e_seed не выполнен (код $?)"; "${STACK[@]}" ps -a; exit 1; }

    # Как читает Compose: без \r (CRLF) и без обрамляющих кавычек.
    E2E_PASSWORD=$(grep -E '^E2E_PASSWORD=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\\(.*\\)'\$/\\1/")
    export E2E_PASSWORD
    # Тестовые ключи LiqPay (только e2e): Playwright подписывает ими callback. Не печатаются.
    E2E_LIQPAY_PRIVATE_KEY=$(grep -E '^LIQPAY_PRIVATE_KEY=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\\(.*\\)'\$/\\1/")
    E2E_LIQPAY_PUBLIC_KEY=$(grep -E '^LIQPAY_PUBLIC_KEY=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\\(.*\\)'\$/\\1/")
    export E2E_LIQPAY_PRIVATE_KEY E2E_LIQPAY_PUBLIC_KEY
    log "Playwright: npx playwright test $*"
    (cd frontend && npx playwright test "$@")
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
fi
