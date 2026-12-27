# Frontend AUTOforYOU

Next.js 16 (App Router), React 19, Tailwind. Весь проект и его запуск описаны в [README](../README.md), правила — в
[CLAUDE.md](../CLAUDE.md) и [AGENTS.md](AGENTS.md), внешний вид — в [DESIGN_SYSTEM](../docs/design/DESIGN_SYSTEM.md).

Сайт открывается через nginx: `docker compose up -d` в корне, затем http://localhost (не `:3000`).

| Команда (из `frontend/`) | Что делает |
|---|---|
| `npm ci` | Установить зависимости |
| `npx tsc --noEmit` | Проверить типы |
| `npm run lint` | ESLint |
| `npm run build` | Боевая сборка |
| `npm run storybook` | Каталог компонентов на :6006 |

E2E-тесты запускаются из корня: `bash scripts/e2e-run.sh <спек>`, подробнее — [TEST_CASES](../docs/TEST_CASES.md).

| Папка | Что внутри |
|---|---|
| `app/` | Страницы |
| `components/` | Компоненты |
| `lib/` | Запросы к API, форматы, общие правила |
| `e2e/` | Тесты Playwright |
