# Сторонние скиллы: происхождение и проверка

Проверка 2026-12-10, до установки: прочитаны все файлы скилла, искались скрытые инструкции,
сетевые команды, скачивание и запуск кода, чтение `.env`/секретов, отправка данных наружу, обфускация.
Файлы скопированы без изменений (кроме CRLF → LF у `command.md`, хэш совпадает с апстримом).
Обновлять — только с повторной проверкой диффа.

## Установлены

| Скилл | Источник | Коммит | Что делает | Итог проверки |
|---|---|---|---|---|
| `frontend-design` | [anthropics/skills](https://github.com/anthropics/skills/tree/main/skills/frontend-design) | `c82f95bc9d46711013adb11f692bcd915f559ce0` (2026-12-04) | Дизайн-направление, типографика, текст интерфейса, самокритика | Только текст (SKILL.md + лицензия). Ни скриптов, ни команд, ни сети |
| `web-design-guidelines` | [vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills/tree/main/skills/web-design-guidelines) | `5a37a6329fbad3666c3207392a6a7c0110e92efb` (2026-11-20) | Аудит UI-кода по 100+ правилам (a11y, фокус, формы, анимация, типографика), вывод `file:line` | Только текст. Правила вшиты (`references/command.md`, SHA-256 `d246b026…0234` совпадает с апстримом `web-interface-guidelines@434b7f9`), прямо запрещено тянуть их из сети. Раздел «Updating» с `curl` — только ручное обновление |
| `seo`, `core-web-vitals`, `performance` | [addyosmani/web-quality-skills](https://github.com/addyosmani/web-quality-skills) | `afa8da942115f2961fdbfa80807ea0b232ff6c00`, проверка 2026-12-15 | SEO и JSON-LD, доступ ИИ-ботов; замер и ускорение LCP, INP, CLS | Только текст, MIT. Скриптов, хуков и скрытых символов нет. Не взяты `accessibility` и `best-practices` (дублируют установленное) и `web-quality-audit` (bash-скрипт, нужен `jq`). Политика ботов и `llms.txt` - решения владельца (12.3), скилл их не меняет |

## Отклонены

| Скилл | Источник | Причина |
|---|---|---|
| `impeccable` | [pbakaus/impeccable](https://github.com/pbakaus/impeccable) `ea6c368` | Лаунчер `scripts/impeccable` скачивает `curl`/`wget` и запускает бинарный движок (сверка контрольной суммы есть, но код бинаря не проверить); `live-browser.js` — 581 КБ минифицированного JS; ставит хук, который запускается после каждой правки UI. Прочитать и проверить целиком нельзя |
| `ui-ux-pro-max` | [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) `95b29e8` | Сети в скриптах не найдено, но это ~4 МБ (Python-скрипты на 200+ КБ, CSV/JSON-базы) — целиком не проверить, а работа идёт через запуск Python. По сути генератор новых палитр и шрифтов: для проекта с готовой системой «Графіт і лайм» скорее вреден |
| `shadcn` | [shadcn-ui/ui](https://github.com/shadcn-ui/ui/tree/main/skills/shadcn) `c666d3c` | При каждой загрузке сам выполняет `npx shadcn@latest info --json` (неприкреплённая версия из npm), а `allowed-tools` заранее разрешает любые `npx shadcn@latest *`, включая `add <любой URL реестра>` — канал supply-chain. Правила из `rules/*.md` полезны, их можно читать как справку |
| `claude-seo` | [AgriciDaniel/claude-seo](https://github.com/AgriciDaniel/claude-seo) `e878b34` | Проверка 2026-12-15, выборочно: 646 файлов, 12 МБ, десятки Python-скриптов, установщики и хуки на чтение и правку файлов. Целиком не проверить, часть функций требует платных сервисов. Нужное закрывает `seo` |
