# Статус всех разборов и штурмов на 2026-12-15

Прошлые аудиты, обзоры и мозговые штурмы сверены с кодом `main` (`c0bb834`). Висящее записано в `ROADMAP.md`.

## Главное

- **Бэкенд готов на 98% к запуску ВОЛНЫ-1, на 66% по задачам ВОЛНЫ-2 и на 56% по всему плану** с этапами 9–12. Метод — ниже.
- **Запуск держит не код.** Нужны сервер, домен, ключи, тексты, ставки от брокера и прайс экспедитора.
- **ВОЛНУ-2 держит код:** 4.9, 5.2, 5.3, 8.1, 8.3, 4.11, 4.12, 8.8, 7.7b и хвосты 10.26, 10.32.
- **Штурм сайта почти весь не в `main`.** Часть кода лежит в открытом PR #109, который конфликтует с `main`.

## Как проверялось

- Статус «сделано» поставлен по коду, тесту или коммиту. Исключение — действия вне кода (учения на сервере, перевыпуск токена): там доказательство — запись в `PROGRESS.md` или слова владельца.
- Код искали агенты `code-scout`; спорные пункты перепроверены отдельно. Это чтение кода: тесты и e2e заново не запускались.
- CI последнего коммита `main` зелёный: run 49445921756, 2026-12-15.
- Источники пересекаются, поэтому одна проблема может стоять в нескольких таблицах. Сумма строк — число проверенных пунктов, а не разных проблем.
- Два локальных документа владельца в git не входят. По ним здесь только темы, для которых в публичном `ROADMAP.md` есть задача; остальное не перенесено и в суммы не вошло.

Статусы:

- **сделано**;
- **частично**;
- **частично (закрыто флагом)** — не исправлено, но модуль выключен и людям недоступен;
- **висит** — можно делать;
- **ждёт владельца** — нужно решение, данные или внешнее условие;
- **отклонено или устарело**.

## Сводка

| Источник | Всего | Сделано | Частично | Закрыто флагом | Висит | Ждёт владельца | Отклонено или устарело |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1. Реестр аудита, критично и важно (`24_TRACEABILITY.md`, отчёты 01–13) | 166 | 143 | 3 | 15 | 3 | 2 | 0 |
| 2. Аудит безопасности (`SECURITY_AUDIT_2026-10-25.md`) | 78 | 74 | 1 | 2 | 1 | 0 | 0 |
| 3. Обзор проекта (`41_REVIEW_2026-11-11.md`, 30 задач этапа 10) | 30 | 25 | 2 | 0 | 0 | 3 | 0 |
| 4. Ревью проекта (`REVIEW_2026-11-16.md`) | 41 | 27 | 1 | 0 | 9 | 1 | 3 |
| 5. Аудит фронтенда (`FRONTEND_MODERN_WEB_2026-11.md`) | 18 | 1 | 4 | 0 | 13 | 0 | 0 |
| 6. Найденные баги (`BUGS_FOUND.md`) | 8 | 2 | 1 | 0 | 2 | 2 | 1 |
| 7. Закрытый бизнес-штурм 2026-11 (локальный документ владельца) | 23 | 8 | 1 | 0 | 3 | 11 | 0 |
| 8. Закрытый штурм инструментов 2026-11 (локальный документ владельца) | 16 | 6 | 1 | 0 | 5 | 4 | 0 |
| 9. Штурм сайта 2026-11 (`2026-11-brainstorm/01–05`, сводка и план) | 38 | 1 | 2 | 0 | 16 | 18 | 1 |
| 10. ТЗ каталога пригона (`SPEC_IMPORT_CATALOG_2026-11.md`) | 8 | 1 | 0 | 0 | 0 | 7 | 0 |
| 11. Вопросы (`QUESTIONS.md`, `ANSWERS.md`) | 4 | 3 | 0 | 0 | 0 | 0 | 1 |
| **Итого** | **430** | **291** | **16** | **17** | **52** | **48** | **6** |

### Проверено только по привязке к задачам

Эти пункты поштучно в коде не сверялись и в сумму выше не входят.

| Источник | Всего | Задача закрыта | Задача открыта, частично или заморожена | Остальное |
|---|---:|---:|---:|---|
| Желательные и C-находки (`31_LEFTOVERS.md`) | 282 | ≈215 | ≈40 | 14 — этап 9, 13 — решено не делать |
| Пункты эталона уровня «Запуск» (`31_PARITY_A_B.md` … `39_PARITY_Q_R.md`) | 207 | 174 | 31 | 2 — задача не нужна |

Пункты эталона уровня «Рост» перенесены в этап 9 (9.1–9.48) и отдельно не считались. Отчёты 20–23, 30 и 40 — сводные: их находки вошли в реестр, задачи или решения владельца. `docs/archive/` — устаревшие версии, не разбирались.

## Готовность бэкенда

**Метод.** Взяты задачи ROADMAP с серверной частью: Django, Celery, бот, база, сервер и деплой.

1. Вес задачи = размер × доля бэкенда.
2. Размер этапов 0–8 — колонка «Сесс.». В этапах 10–12: S = 0,5, S–M = 0,75, M = 1, M–L = 1,5, L = 2.
3. В этапе 9 размеров нет, они оценены здесь, по умолчанию 1.
4. Доля бэкенда: 1 — в основном сервер, 0,5 — сервер и фронтенд, 0 — только фронтенд, тексты или решения.
5. Готовая задача — 100%, не начатая — 0%. Частичные: 9.55 — 80%; 7.5, 9.51, 9.57, 10.20, 10.26 — по 75%.

Доли, размеры этапа 9 и частичные проценты — экспертная оценка, поэтому точность итогов — несколько процентов. Этап 13 почти весь про фронтенд и в расчёт не входит.

| Что считаем | Готово, ед. | Всего, ед. | Готовность | Задач закрыто |
|---|---:|---:|---:|---:|
| (а) Запуск ВОЛНЫ-1 | 73,05 | 74,75 | **97,7%** | 59 из 62 |
| (б) ВОЛНА-2, только её задачи | 21,50 | 32,50 | **66,2%** | 18 из 29 |
| ВОЛНА-1 и ВОЛНА-2 вместе | 94,55 | 107,25 | 88,2% | 77 из 91 |
| (в) Весь план с этапами 9–12 и замороженным | 103,49 | 184,38 | **56,1%** | 87 из 176 |

Что держит остаток:

| Остаток | Единиц | Тип |
|---|---:|---|
| ВОЛНА-1: 2.20 (1,0) — прайс экспедитора; 7.5 (0,5) и 9.55 (0,2) — сервер, домен, аккаунты | 1,70 | внешние условия |
| ВОЛНА-2: 5.2 и 8.8 (по 2,0); 4.11, 4.12, 5.3, 8.1, 8.3 (по 1,0); 10.32 (0,75); 4.9 и 7.7b (по 0,5); 10.26 (0,25) | 11,00 | код |
| Этап 11 | 14,50 | сначала решение владельца и юриста (11.1), затем код |
| Заморожено: 2.9, 2.10, 2.11, 3.3 | 5,50 | решение владельца |
| Этап 9 без 9.55, остаток этапа 10 и этап 12 | 48,19 | код после запуска; часть ждёт владельца |

После расчёта в ROADMAP добавлены строки 9.60 и 10.35 и дополнены 4.11, 9.25, 9.52 и 12.2 (идеи из `docs/audit/43_COMPETITORS_2026-12-15.md`). В процентах они не учтены.

98% — это готовность кода и серверных скриптов. Открывать сайт всё ещё рано: пункты «Мінімум до запуску» в `docs/LAUNCH_CHECKLIST.md` делает владелец.

## Что записано в ROADMAP

- **Новые строки:** 9.59, 10.31–10.34, 11.17, 13.27, 13.28. Строка 11.16 добавлена задним числом: палитра была сделана, но в плане её не было.
- **Закрыто:** 10.4 (PR #38 слит 2026-11-17). **Частично:** 10.26.
- **Дополнены:** 3.2b, 5.2, 9.16, 9.31, 9.34, 9.57, 10.27, 11.1, 11.10.
- Порядок критического пути ВОЛНЫ-2 не менялся. 10.26 и 10.32 нужно закрыть до открытия C2C.
- Вопросы владельцу — раздел «Вопросы владельцу (сверка разборов 2026-12-15)» в `ROADMAP.md`.

### Топ-5 висящих

1. **10.26 и 10.32** — хвосты безопасности перед открытием C2C.
2. **4.9** — отписка одной ссылкой и `/me/payments`.
3. **5.2 → 5.3** — публикация в Telegram-канал: `message_id` не сохраняется, поэтому пост нельзя обновить или снять.
4. **8.1 и 8.3** — справочник марок и поля объявления; от них зависят следующие задачи каталога.
5. **10.31** — хвосты ревью бэкенда.

## Таблицы

Колонка «ROADMAP» — задача, в которой пункт сделан или записан.

### 1. Реестр аудита, критично и важно (`24_TRACEABILITY.md`, отчёты 01–13)

| Пункт | Суть | Статус | Доказательство | ROADMAP |
|---|---|---|---|---|
| 12-Q8 | Два venv, в venv/ нет celery: manage.py test падает (важно) | сделано | `scripts/test-backend.sh` использует `.venv` | 0.1 |
| 12-Q14 | CRLF в entrypoint.sh, нет .gitattributes: backend на Windows в цикле рестартов (важно) | сделано | .gitattributes:2-4 eol=lf для `*.sh` и docker/*; `\r` в `docker/entrypoint.sh` не найден | 0.1 |
| 13-S9 | Тесты без мока платного API: при ключе в .env будут реальные запросы (важно) | сделано | `core/test_runner.py:69` | 0.2 |
| 13-Q1 | Фальшиво-зелёный e2e «без згоди форма не відправляється» (важно) | сделано | `frontend/e2e/register.spec.ts:23` | 0.3 |
| 13-Q2 | Фальшиво-зелёный e2e «порожня форма» калькулятора (важно) | сделано | `frontend/e2e/negative.spec.ts:166–177` | 0.3 |
| 13-Q5 | Фальшиво-зелёный test_phone_not_in_list_response (важно) | сделано | `local_listings/tests.py:109-117` объявление создаётся ACTIVE напрямую, телефон проверяется | 0.3 |
| 13-Q6 | TestAuctionFeeBoundary не проверяет границы тиров (важно) | сделано | `pricing/tests.py:574–584` | 0.3 |
| 13-Q13 | Кэш тарифов переживает откат транзакции: скрытая зависимость от порядка (важно) | сделано | `pricing/tests.py:16,544` классы наследуют CleanCacheTestCase | 0.2 |
| 13-Q18 | Нет авторизованных e2e, мобильного проекта, Firefox/WebKit (важно) | сделано | `frontend/playwright.config.ts:58–82`, `frontend/e2e/a11y.spec.ts:107` | 0.4, 0.5 |
| 01-S1 | JWT access/refresh (7 дней) в localStorage, нет httpOnly cookie (критично) | сделано | `users/views.py:97-149` cookie-auth; `frontend/lib/auth-context.tsx:43-44` только removeItem | 1.3 |
| 01-S2 | Нет лимита попыток входа по аккаунту и временной блокировки (критично) | сделано | `core/settings.py:277-279`; `users/views.py:112-145` lockout.is_locked/reserve_attempt | 1.5 |
| 05-S1 | Тип фото только по content-type клиента: хранимый XSS через /media/ (критично) | сделано | `core/uploads.py:113-160`; `nginx/templates/media-location.conf.template:1-7` — тип по содержимому, nosniff, sandbox, вложение | 1.10 |
| 05-S2 | EXIF/GPS не удаляется из фото объявлений (критично) | сделано | `core/uploads.py:153-159` — exif_transpose и пересохранение без EXIF | 1.10 |
| 08-S1 | access и refresh JWT в localStorage (критично) | сделано | `frontend/api/client.ts:4`; `frontend/lib/auth-context.tsx:41-48` — httpOnly-cookie, legacy-токены очищаются | 1.4 |
| 08-Q1 | Refresh не сохраняет ротированный токен и гоняется: выкидывает через 15–30 мин (критично) | сделано | `frontend/api/client.ts:54-84` — single-flight refresh и Web Lock между вкладками | 1.4 |
| 11-S1 | Не указан владелец ПДн (название, ЄДРПОУ, адрес), issue #10 (критично) | сделано | `frontend/components/legal/LegalPage.tsx:20` (значения вносит владелец) | 1.12 |
| 11-S2 | Права на удаление/выгрузку заявлены в privacy, механизма нет (критично) | сделано | `frontend/app/me/data/page.tsx:36–122`, `frontend/app/privacy/page.tsx:133` | 1.8 |
| 12-S1 | Реальный токен Telegram-бота в публичном репозитории (критично) | сделано | файл не в git (`.gitignore:69`); токен перевыпущен владельцем | 1.1 |
| 13-S1 | listing-buyers отдаёт email/ФИО покупателей, тестов нет вовсе (критично) | сделано | `deals/tests.py:343` ListingBuyersAPITest; `deals/serializers.py:16-23` без email | 1.9 |
| 01-S3 | Нет сброса/смены пароля и отзыва всех сессий (важно) | сделано | `users/urls.py:37,42-44` logout-all, password-reset, password-change | 1.7 |
| 01-S4 | Email не подтверждается, is_email_verified не используется (важно) | сделано | `core/settings.py:307` EMAIL_VERIFICATION_REQUIRED=true; `users/permissions.py:48-59` | 1.6 |
| 01-S5 | Нет капчи/антибота на регистрации, входе, заявке дилера (важно) | сделано | `integrations/captcha.py:160` require_captcha; `users/views.py:118,243` | 1.6 |
| 01-S6 | Нет удаления аккаунта и выгрузки данных (важно) | сделано | `users/urls.py:46,48` cancel-deletion, me/export; `users/services.py:247` schedule_account_deletion | 1.8 |
| 01-S7 | Нет роли broker (важно) | сделано | `users/models.py:57,154-155` Role.BROKER, is_broker | 1.2 |
| 01-S8 | DEFAULT_PERMISSION_CLASSES = AllowAny глобально (важно) | сделано | `core/settings.py:350-352` DEFAULT_PERMISSION_CLASSES=IsAuthenticated | 1.2 |
| 01-Q1 | Нет очистки token_blacklist (flushexpiredtokens/clearsessions) (важно) | сделано | `core/settings.py:763-766` flush-expired-tokens-daily; `users/tasks.py:15` | 1.7 |
| 01-Q2 | Одобрение дилера через форму админки обходит сервис (важно) | сделано | `users/admin.py:257` approve_application вместо прямой правки | 1.2 |
| 01-Q3 | Роль выбирается при регистрации и декоративна: два источника истины о правах (важно) | сделано | `users/serializers.py:44`: роль из запроса игнорируется, меняет её только действие админки | 1.2 |
| 02-S6 | Заявки некому видеть по роли: роли broker нет (важно) | сделано | `users/models.py:57` роль broker; `leads/views.py` использует IsBroker | 1.2, 2.4 |
| 04-S4 | Фото VehicleImage/TrackingEvent: нет EXIF-очистки, лимита, безопасных имён; tracking-фото публичны (важно) | сделано | `core/uploads.py:7-8,153` EXIF/uuid/лимиты; `vehicles/models.py:45`; `shipments/models.py:94` private storage | 1.10 |
| 05-S3 | owner_name раскрывает локальную часть email в публичном списке и SSR (важно) | сделано | `local_listings/serializers.py:156-157` — owner_name через public_display_name | 1.9 |
| 06-S5 | Email контрагента в сделках, чате, списке покупателей, уведомлениях (важно) | сделано | `deals/serializers.py:17` — контрагент только публичное имя; email в messaging не найден | 1.9 |
| 06-S9 | Все is_staff видят диалоги импортных лотов; роли broker нет (важно) | сделано | `messaging/services.py:32-37` — импортные диалоги только broker и admin | 1.2 |
| 08-S2 | Выход не отзывает refresh (token/logout не вызывается) (важно) | сделано | `frontend/lib/auth-context.tsx:118-123` — logout вызывает /auth/token/logout/ | 1.4 |
| 08-S3 | Нет CSRF-инфраструктуры для cookie-аутентификации (важно) | сделано | `frontend/api/client.ts:43-46` — X-CSRFToken на небезопасных методах | 1.3 |
| 08-S4 | Регистрация без подтверждения email и без капчи (важно) | сделано | `frontend/app/register/page.tsx:9,67,172-173`; `users/views.py:257` — капча и письмо подтверждения | 1.6 |
| 08-S5 | Нет UI сброса/смены пароля и выхода со всех устройств (важно) | сделано | `frontend/app/me/security/page.tsx:24,40`; `frontend/app/password-reset/page.tsx` — смена пароля, выход со всех устройств | 1.7 |
| 08-S6 | Нет UI удаления аккаунта и выгрузки данных (важно) | сделано | `frontend/app/me/data/page.tsx:36-122` — удаление аккаунта и выгрузка данных | 1.8 |
| 08-Q2 | apiFetch при любом 401 редиректит на /login, в т.ч. гостя (важно) | сделано | `frontend/api/client.ts:98-112` — 401 не редиректит, шлётся событие auth:expired | 1.4 |
| 08-Q8 | Нет роли broker и кабинета брокера со статусами заявок (важно) | сделано | `frontend/app/me/MeDashboard.tsx:109-112`; `frontend/api/leads.ts:15-31` — кабинет брокера /broker/leads | 2.4 |
| 08-Q9 | Нет редактирования профиля (имя, телефон), хотя API есть (важно) | сделано | `frontend/app/me/profile/page.tsx:50` — редактирование имени и телефона через meApi.profile.update | 1.8 |
| 09-S1 | JWT в localStorage (фронт пригона) (важно) | сделано | `frontend/api/client.ts:1-12` сессия только в httpOnly-cookie, токенов в JS нет | 1.4 |
| 09-Q7 | Протухший токен выкидывает анонима из калькулятора на /login (важно) | сделано | `frontend/api/client.ts:9` 401 не редиректит, кидает ApiError и auth:expired | 1.4 |
| 10-S1 | owner_name с частью email попадает в SSR-HTML и каталог (важно) | сделано | `local_listings/serializers.py:156-157` owner_name через `users/display.py` public_display_name, без email | 1.9 |
| 10-S2 | Токены в localStorage для всех вызовов C2C-пакета (важно) | сделано | `frontend/api/client.ts` cookie-only аутентификация, токенов в localStorage нет | 1.4 |
| 10-S3 | listing-buyers отдаёт продавцу email покупателей (важно) | сделано | `deals/serializers.py:16-23` контрагент отдаёт только id и display_name | 1.9 |
| 11-S3 | Перечень собираемых данных в privacy не соответствует моделям (важно) | сделано | `frontend/app/privacy/page.tsx:50–104` (юрист вычитывает) | 1.12 |
| 11-S4 | Не названы третьи лица-получатели и трансграничная передача (важно) | сделано | `frontend/app/privacy/page.tsx:100–109` | 1.12 |
| 11-S5 | Cookie-страница закрепляет хранение JWT в localStorage (важно) | сделано | `frontend/app/cookies/page.tsx:85-86` описаны httpOnly access/refresh, JWT в localStorage не описан | 1.4 |
| 11-S6 | Нет срока хранения ПДн и права жалобы Омбудсмену (важно) | сделано | `frontend/app/privacy/page.tsx:129`, `:150` | 1.12 |
| 13-S2 | me/calculations, me/shipments, me/trusted-shops, dealers/application без тестов 401/изоляции (важно) | сделано | `tests/test_authz_matrix.py:700` | 1.11 |
| 13-S3 | confirm/cancel/review сделки посторонним через API не проверены (важно) | сделано | `deals/tests.py:315–355` | 1.11 |
| 13-S4 | mark-read чужого id, чужой saved-search, DELETE telegram/link без тестов 401/403 (важно) | сделано | `tests/test_favorites_notifications_saved_searches.py:65`, `:138` | 1.11 |
| 13-S7 | Нет тестов на требования §3 (cookie/CSRF, сброс пароля, лимит входа и т.д.) (важно) | сделано | `tests/test_authz_matrix.py:513–700` | 1.11 |
| 13-S8 | Нет тестов лимита размера, подмены содержимого, EXIF при загрузке фото (важно) | сделано | `local_listings/tests.py:597` | 1.10 |
| 02-Q1 | Нет заявки после расчёта, уведомления брокера и статусов (критично) | сделано | `leads/notify.py:46`, `leads/tasks.py:48` | 2.1 |
| 04-S1 | listings/create открыт любому залогиненному: публикация на любой лот без модерации (критично) | сделано | `listings/views.py:91` ListingCreateView permission IsBrokerOrAdmin | 2.8 |
| 07-Q2 | Заявок брокеру в Telegram нет: нет модели, роли, chat_id (критично) | сделано | `leads/notify.py:46`, `leads/tasks.py:48` | 2.2 |
| 09-Q1 | Нет заявки после расчёта: ни формы, ни эндпоинта, ни модели (критично) | сделано | `frontend/components/calculator/CalcBreakdown.tsx:4,126,142` LeadCta и LeadForm после расчёта | 2.1, 2.3 |
| 09-Q2 | Лоты с B2B-доски открываются 404 (SSR лота анонимный) (критично) | частично (закрыто флагом) | `frontend/app/listings/[id]/page.tsx:64` requireModule('lots'); LOTS_ENABLED=false в `core/settings.py:283` | 2.9 |
| 02-S1 | Ответ 500 калькулятора отдаёт str(exc) клиенту (важно) | сделано | `pricing/views.py:145-150` общий ответ, str(exc) только в лог | 2.6 |
| 02-S2 | Анонимный /calculate/ пишет Calculation без отдельного throttle и очистки (важно) | сделано | `pricing/views.py:138-139` scoped throttle; `pricing/tasks.py:35-51` purge; `core/settings.py:728` | 2.6 |
| 02-Q2 | Брекет пенсионного сбора выбирается по цене аукциона, не по базе (важно) | ждёт владельца | правило в БД (`pricing/calculator.py:429`, `:528`); значения подтверждает брокер | 2.5 |
| 02-Q3 | Акциз EV/PHEV всегда 0: нет battery_capacity_kwh (важно) | сделано | `pricing/serializers.py:68-72` обязательная ёмкость; `calculator.py:241` excise по kWh | 2.5 |
| 02-Q4 | При перекрытии периодов тарифов побеждает старая/случайная запись, нет валидации (важно) | сделано | `pricing/calculator.py:465-470` приоритет по valid_from; `pricing/models.py:34-56` clean() проверяет пересечение | 2.5 |
| 02-Q5 | Фоллбэк курса берёт самый новый курс, а не предыдущий (важно) | сделано | `pricing/calculator.py:521-525` курс не позже даты расчёта | 2.5 |
| 02-Q6 | Подбор тарифов во view, а не в сервисе (CLAUDE.md §1) (важно) | сделано | `pricing/views.py:159` select_rates из `calculator.py` | 2.5 |
| 02-Q7 | Таможенная стоимость без доставки до границы UA (юридически не проверено) (важно) | ждёт владельца | база пенсионного — настройка правила (`pricing/calculator.py:260–290`); подтверждает брокер | 2.5 |
| 04-S2 | /api/v1/vehicles/ публично отдаёт VIN wholesale- и контейнерных авто (важно) | сделано | `vehicles/views.py:14-29` visible_vehicles: только авто с листингом | 2.8 |
| 04-S3 | Legacy /api/calculate/ публичен, хардкод-ставки, float, без is_estimate (важно) | частично (закрыто флагом) | `core/urls.py:50-57` при LEGACY_CARS_API_ENABLED `(core/settings.py:290`, дефолт false); float и хардкод в `cars/views.py:29-37` остались | 2.8 |
| 04-Q1 | max_price=abc роняет публичный каталог с 500 (важно) | сделано | `listings/views.py:18-20` фильтр через DRF; `listings/serializers.py:86` DecimalField | 2.8 |
| 04-Q2 | Нет уведомлений о статусе контейнера; админка обходит VALID_TRANSITIONS (важно) | частично (закрыто флагом) | `core/settings.py:286` SHIPMENTS_ENABLED=false; `shipments/admin.py:57-62` админка меняет статус мимо can_transition_to | 2.10 |
| 04-Q3 | Истёкший срочный выкуп остаётся вверху B2B-доски (важно) | частично (закрыто флагом) | `listings/views.py:110`; B2B выключен | 2.9 |
| 09-S2 | B2B на клиенте проверяется по самовыбранной role, а не is_staff (важно) | сделано | `frontend/app/b2b/page.tsx:17` доступ по is_verified_dealer/is_admin_role, не по role | 1.2 |
| 09-S3 | Фото Copart/IAAI проксируются и уходят в og:image без атрибуции (#11) (важно) | частично (закрыто флагом) | `frontend/app/listings/[id]/page.tsx:64` лоты 404 при выключенном LOTS_ENABLED | 2.11 |
| 09-C1 | Справочники калькулятора (аукционы, порты, локации, топливо) зашиты во фронт (важно) | сделано | `frontend/app/calculator/page.tsx:305` справочники берутся через pricingApi.options() | 2.6 |
| 09-C2 | Подписи «Пошлина 10%», «НДС 20%» зашиты во фронт (важно) | сделано | `frontend/components/calculator/CalcBreakdown.tsx`: строк «Пошлина 10%»/«НДС 20%» нет (grep) | 2.6 |
| 09-C3 | Демо-баннер по build-флагу NEXT_PUBLIC_DEMO_MODE, не по данным (важно) | сделано | `frontend/components/ui/DemoBanner.tsx:4` и `calculator/page.tsx:203` показ по data.is_demo | 2.6 |
| 09-Q3 | «Порахувати вартість» подставляет розничную цену как цену аукциона в USD (важно) | сделано | `frontend/components/listings/ListingDetail.tsx:139-145` в калькулятор не передаётся цена лота | 2.6 |
| 09-Q4 | Нет поля ёмкости батареи: акциз EV всегда 0 (важно) | сделано | `frontend/app/calculator/page.tsx:92-94` поле ёмкости батареи с валидацией | 2.5 |
| 09-Q5 | В разбивке нет доставки по UA, услуг брокера, дат курса и тарифов (важно) | сделано | `pricing/calculator.py:261`, `:264` | 2.7 |
| 09-Q6 | Ошибки калькулятора сырым JSON, 422 не превращается в «не настроено» (важно) | сделано | `frontend/app/calculator/page.tsx:192-194` describeCalcError и подсветка полей вместо сырого JSON | 2.6 |
| 09-Q8 | Заявка дилера читает err.detail вместо err.data: ошибки 409/полей не видны (важно) | частично (закрыто флагом) | DEALERS_ENABLED=false в `core/settings.py:285`; заявка дилера не открыта | 2.9 |
| 09-Q10 | B2B: ошибки 403/500 показываются как «лотов нет», нет пагинации и фильтров (важно) | частично (закрыто флагом) | B2B_ENABLED=false в `core/settings.py:284`; страница B2B не отдаётся | 2.9 |
| 13-S5 | Нет теста утечки VIN через /api/v1/vehicles/ (важно) | сделано | `vehicles/tests.py:204–223` | 2.8 |
| 03-S1 | Ключ Opendatabot утекает в JSON-ответ и кэш БД через текст ошибки httpx (критично) | сделано | `integrations/providers.py:245,432` mask_secrets(str(exc)) в логе; `views.py:191-196` ошибки не кэшируются | 1.1 |
| 03-S2 | Сырой ответ реестра (raw, owners) отдаётся всем залогиненным и хранится бессрочно (важно) | частично (закрыто флагом) | `integrations/views.py:33` VinReportsFlagMixin 404 при VIN_REPORTS_ENABLED=false; raw при включении не проверял | 3.2 |
| 03-S3 | VIN/номер без regex: можно менять URL запроса к внешнему API (важно) | частично | VIN: `integrations/validators.py:5`; номер авто — нет, модуль выключен | 3.2b |
| 03-S5 | upload_lot_photos: без лимита размера, проверки типа, удаления EXIF (важно) | сделано | `integrations/management/commands/upload_lot_photos.py:17` sanitize через `core/uploads.py` | 1.10 |
| 03-C1 | Плейсхолдеры в .env.example включают real-режим с неверным ключом (важно) | сделано | .env.example:157-167 плейсхолдеры пустые, OPENDATABOT_MODE=off | 3.1 |
| 03-Q1 | RegistryReport кэширует ошибки и demo-ответы навсегда (важно) | частично (закрыто флагом) | `integrations/views.py:191`: ошибки не кэшируются; модуль выключен | 3.2 |
| 03-Q2 | Повторный импорт лота создаёт второе объявление на тот же Vehicle (важно) | частично (закрыто флагом) | `integrations/importer.py:35-48` update_or_create по VIN; импорт заморожен (LOTS_ENABLED) | 3.3 |
| 03-Q3 | Нечисловой year/engine/mileage в лоте даёт 500 (важно) | частично (закрыто флагом) | `integrations/providers.py:359`; импорт заморожен | 3.3 |
| 03-Q4 | VinReportView смешивает реальные данные Opendatabot со stub под demo:true (важно) | частично (закрыто флагом) | `integrations/views.py:33` флаг; `views.py:78-99` demo-stub пишется в VinReport | 3.2 |
| 03-Q5 | autoretry_for не ловит ошибки httpx: ретраи не работают (важно) | частично | `integrations/tasks.py:87` готово; импорт лота (`:43`) заморожен | 3.3 |
| 03-Q6 | Apify без токена даёт 400 «VIN обязателен» вместо «не настроено» (важно) | частично (закрыто флагом) | `integrations/providers.py:404`; импорт заморожен | 3.3 |
| 06-S1 | При пустом LIQPAY_PRIVATE_KEY callback подделывается, платёж → completed (критично) | сделано | `payments/liqpay_client.py:104-106` — без LIQPAY_PRIVATE_KEY исключение, подделки не пройдут | 4.1 |
| 06-S2 | Checkout: сумма и чужой listing_id от клиента, оплата 0.01 меняет статус (#24) (критично) | сделано | `payments/serializers.py:10-17`; `payments/views.py:70-78` — сумма и listing берутся на сервере | 4.1 |
| 10-Q1 | Редактирование объявления стирает телефон продавца (критично) | сделано | `frontend/components/local/LocalListingForm.tsx:294,298-299` телефон не уходит при редактировании, шлются только изменённые поля | 4.2 |
| 05-S4 | Обход модерации: правка expired + RENEW сразу делает объявление active (важно) | сделано | `local_listings/views.py:532-558` — правка expired/hidden уходит на ремодерацию | 4.3 |
| 05-S5 | Жёсткое удаление объявления каскадно стирает сделки, отзывы и жалобы (важно) | сделано | `deals/models.py:22` PROTECT; `reports/models.py:28` PROTECT — сделки и жалобы не удаляются каскадом | 4.3 |
| 05-S6 | Показ телефона не журналируется, массовый сбор номеров не обнаружить (важно) | сделано | `local_listings/views.py:606` — журнал контакта: record_contact_view, порядок проверок | 4.5 |
| 05-S7 | Избранное раскрывает непубличные (pending/hidden) объявления (важно) | сделано | `favorites/serializers.py:15-22` — is_local_visible, скрытые не отдаются | 4.4 |
| 05-Q1 | Сохранённый поиск теряет объявления, одобренные после запуска задачи (важно) | сделано | `saved_searches/tasks.py:64-71` — since по published_at (moderated_at или created_at) | 4.4 |
| 05-Q2 | Кривой JSON фильтра сохранённого поиска роняет всю задачу рассылки (важно) | сделано | `saved_searches/serializers.py:12-30` — normalize_saved_filters валидирует JSON фильтра | 4.4 |
| 05-Q3 | Фильтр и сортировка по цене сравнивают разные валюты (важно) | сделано | `local_listings/filters.py:91-96` — price_uah в одной валюте для фильтра и сортировки | 4.4 |
| 05-Q4 | price_min=abc даёт 500 (ValidationError не ловится) (важно) | сделано | `local_listings/filters.py:106` — невалидный price даёт ValidationError (400), не 500 | 4.4 |
| 05-Q5 | Промо можно оплатить для pending/hidden/sold объявления (важно) | сделано | `local_listings/views.py:768-771` — промо только для ACTIVE | 4.3 |
| 05-Q6 | Продление истёкшего только платное, бесплатного нет (вопрос владельцу) (важно) | сделано | `local_listings/serializers.py:249-262` — бесплатные продления есть (free_renewals_limit) | 4.3 |
| 05-Q7 | Владелец не может вернуть hidden-объявление в каталог (важно) | сделано | `local_listings/views.py:468`, 557-558 — владелец возвращает hidden в active | 4.3 |
| 05-Q8 | Избранное: невалидный listing_id даёт 500, нет CHECK «ровно один FK» (важно) | сделано | `favorites/views.py:30-36` — 400 на мусор; `favorites/migrations/0002_favorite_one_target_check.py` | 4.4 |
| 05-Q9 | Нет уведомлений о жалобах, новых pending и скрытии по жалобе (важно) | сделано | `reports/views.py:33`, `local_listings/tests_moderation_notify.py` | 4.5 |
| 05-Q10 | Фронт определяет владельца по owner_name, API не отдаёт is_owner (важно) | сделано | `frontend/app/local/[id]/LocalListingDetail.tsx:68-78`; `local_listings/serializers.py:208` — is_owner из API | 4.2 |
| 06-S3 | Callback не сверяет amount/currency с Payment (важно) | сделано | `payments/views.py:30-35` — _callback_matches сверяет action, currency, amount | 4.1 |
| 06-S4 | Статус sandbox засчитывается как оплата в боевом режиме (важно) | сделано | `payments/liqpay_client.py:120` — sandbox засчитывается только при LIQPAY_SANDBOX (комментарий) | 4.1 |
| 06-S6 | Нет спам-лимита на ответы в существующем диалоге (важно) | сделано | `messaging/views.py:120,128-133` — ScopedRateThrottle на ответы в диалоге | 4.7 |
| 06-S7 | result_url/server_url задаёт клиент: открытый редирект, увод callback (важно) | сделано | `payments/serializers.py:10-12`; `payments/views.py:46` — result_url/server_url строит сервер | 4.1 |
| 06-S8 | Callback без блокировки строки: повторное применение эффекта, reversed не откатывает (важно) | сделано | `payments/views.py:166` — select_for_update на платеже в callback | 4.1 |
| 06-Q1 | ANTISPAM_MODE=hard: старт диалога падает с 500 (важно) | сделано | `messaging/services.py:192-193`; `messaging/views.py:177-178` — ContactsInTextError обрабатывается, не 500 | 4.7 |
| 06-Q2 | confirm_deal без блокировки: можно подтвердить две сделки по объявлению (важно) | сделано | `deals/services.py:122-131` — лок листинга и проверка уже подтверждённой сделки | 4.6 |
| 06-Q3 | propose_deal не проверяет статус объявления (sold/hidden/expired) (важно) | сделано | `deals/services.py:81-86` — только ACTIVE или модерированный HIDDEN | 4.6 |
| 06-Q4 | Нельзя повторно предложить сделку после отмены (важно) | сделано | `deals/services.py:97`; `deals/models.py:53-56` — отменённая сделка не блокирует новую | 4.6 |
| 06-Q5 | Ошибки уведомлений глушатся except Exception: pass (важно) | сделано | `deals/services.py:14-17` — нет except Exception: pass в deals и messaging | 4.7 |
| 06-Q6 | N+1 и загрузка всех сообщений в списке диалогов без пагинации (важно) | сделано | `messaging/views.py:81-103` — пагинация и subquery для списка диалогов | 4.7 |
| 10-Q2 | Владелец определяется по совпадению owner_name (важно) | сделано | `frontend/app/local/[id]/LocalListingDetail.tsx:70-78` владелец по API is_owner, не по owner_name | 4.2 |
| 10-Q3 | Любое сохранение активного объявления отправляет его на модерацию (важно) | сделано | `frontend/components/local/LocalListingForm.tsx:297-299` diffPayload: без изменений модерация не запускается | 4.2 |
| 10-Q4 | Ошибки description, contact_phone, detail, 429 не показываются в форме (важно) | сделано | `frontend/components/local/LocalListingForm.tsx:53-58` мапинг 429 и полей ошибок в форму | 4.2 |
| 10-Q5 | Ошибка загрузки фото после создания теряется за экраном успеха (важно) | сделано | `frontend/components/local/LocalListingForm.tsx:314-316` ошибка загрузки фото показывается пользователю | 4.2 |
| 10-Q6 | ReportButton читает err.detail вместо err.data: причины отказа не видны (важно) | сделано | `frontend/components/reports/ReportButton.tsx:56-58` причина из err.data через firstDataMessage | 4.2 |
| 10-Q8 | Владелец не видит своё pending/hidden объявление, проданное даёт 404 (важно) | сделано | `frontend/app/me/local-listings/page.tsx:283`; публично только active и sold | 4.3 |
| 13-S6 | Тесты закрепляют сумму checkout от клиента (#24) (важно) | сделано | `payments/tests_liqpay_security.py:94–273` | 4.1 |
| 07-S1 | Любой Listing сразу публикуется в официальный канал без модерации (критично) | частично (закрыто флагом) | `telegram_bot/signals.py:10-14` — гейт module_enabled('lots'); проверки модерации нет | 5.2 |
| 05-Q11 | C2C-объявления не публикуются в Telegram-канал (важно) | висит | `telegram_bot/tasks.py:79–110`: публикации объявлений в канал нет | 5.3 |
| 07-S2 | Wholesale-лоты при пустом B2B-канале уходят в публичный канал (важно) | частично (закрыто флагом) | `telegram_bot/tasks.py:61–64`; лоты выключены | 5.2 |
| 07-S3 | make/model без html.escape в HTML-сообщениях: 500 и подмена разметки (важно) | сделано | `telegram_bot/formatting.py:15-29` — значения экранируются через get_text (`texts.py` не перечитан) | 5.1 |
| 07-Q1 | Занятый telegram_id: IntegrityError, webhook 500 и повторы апдейта (важно) | сделано | `telegram_bot/handlers.py:155`, 162-171 — проверка занятости и savepoint вместо IntegrityError | 5.1 |
| 07-Q3 | C2C-объявления не публикуются в канал (важно) | висит | `telegram_bot/signals.py:7-21` — C2C (LocalListing) в канал не публикуется, как 05-Q11 | 5.3 |
| 07-Q4 | Нет message_id поста: нельзя удалить, обновить, защититься от дублей (важно) | висит | `telegram_bot/tasks.py:79–110` не сохраняет `message_id` | 5.2 |
| 07-Q5 | .delay() в post_save без on_commit; в eager-режиме sleep(3) в запросе (важно) | частично | `telegram_bot/signals.py:21` — on_commit есть; `telegram_bot/tasks.py:108` time.sleep(3) остался | 5.2 |
| 07-Q6 | Webhook синхронный, без дедупликации update_id; исключение даёт 500 и повторы (важно) | сделано | `telegram_bot/views.py:122-139` — дедупликация update_id через cache.add, 200 при ошибке | 5.1 |
| 08-Q4 | Мобильная шапка без бургер-меню, навигация скрыта (важно) | сделано | `frontend/components/layout/Header.tsx:48,100` — мобильное меню MobileNav | 6.1 |
| 08-Q5 | Сообщения не адаптивны: список диалогов фиксированной ширины (важно) | сделано | `frontend/app/me/messages/page.tsx:216` — список диалогов w-full на мобильном | 6.1 |
| 08-Q6 | Ошибки API в кабинете маскируются под пустое состояние (важно) | сделано | 9 файлов `frontend/app/me/*/page.tsx` — ErrorState вместо пустого состояния | 6.2 |
| 08-Q7 | Оптимистичные изменения при ошибке, create/delete без try/catch (важно) | сделано | обработка ошибок во всех страницах `frontend/app/me/` | 6.2 |
| 10-Q7 | Пустые и ошибочные состояния C2C молчат или рендерят null (важно) | сделано | `ErrorState` и `EmptyState` в `frontend/app/me/`, `frontend/app/local/[id]/edit` | 6.2 |
| 11-Q1 | Sitemap берёт только первую страницу каждого списка (важно) | сделано | `frontend/app/sitemap.ts:19-38` fetchAll идёт по page=N до лимита | 6.3 |
| 11-Q2 | URL лотов в sitemap не совпадают с canonical (важно) | сделано | `frontend/app/sitemap.ts:74` и `frontend/app/listings/[id]/page.tsx:69` оба через listingSlug | 6.3 |
| 11-Q3 | Двойной суффикс «\ (важно) | сделано | `frontend/app/layout.tsx:31`, `frontend/lib/seo.ts:19` | 6.3 |
| 11-Q4 | robots не закрывает /me, /b2b, /local/new; у них нет noindex (важно) | сделано | `frontend/app/robots.ts:17-22` disallow /me, /b2b, /local/new; noindex на страницах не проверял | 6.3 |
| 12-S2 | HTTPS нет: nginx только :80, Django редиректит на несуществующий https (критично) | сделано | `nginx/templates/server-https.conf.template:3` | 7.1 |
| 01-S9 | Нет CSP; HSTS в nginx закомментирован (важно) | сделано | `nginx/templates/security-headers.conf.template:8-9` HSTS и CSP; CSP_VALUE в `docker-entrypoint.d/15-afy-nginx-setup.sh:72-81` | 7.1 |
| 01-S10 | DEBUG=true в проде отключает SECURE_* и включает известный SECRET_KEY (важно) | сделано | `core/settings.py:17-18` DEBUG по умолчанию false; `docker-compose.yml:281,312` DEBUG=false | 7.2 |
| 01-C1 | S3 настроен удалёнными в Django 5.1 настройками, медиа в S3 не пойдут (важно) | сделано | `core/settings.py:177` STORAGES вместо удалённых настроек | 7.2 |
| 12-S3 | На страницах Next нет HSTS, CSP и других security-заголовков (важно) | сделано | `nginx/docker-entrypoint.d/15-afy-nginx-setup.sh:72–81`, `frontend/e2e/security-headers.spec.ts` | 7.1 |
| 12-S4 | .dockerignore пропускает .claude, pgdata, dump.sql в образ (важно) | сделано | .dockerignore:5,23,25 исключены .claude/, pgdata/, dump.sql | 7.3 |
| 12-S5 | Все контейнеры работают от root (важно) | сделано | Dockerfile.backend:47 USER app; Dockerfile.frontend:44 USER node | 7.3 |
| 12-S6 | Бэкапов Postgres нет вообще (важно) | сделано | `docker-compose.yml:81-84` сервис backup с ночным pg_dump | 7.4 |
| 12-S8 | Access-логи с query-строкой (ПДн) и без ротации, нет LOGGING (важно) | сделано | `nginx/templates/default.conf.template:69–71` | 7.2 |
| 12-S9 | Throttling обходится подменой X-Forwarded-For (нет NUM_PROXIES) (важно) | сделано | `nginx/docker-entrypoint.d/15-afy-nginx-setup.sh:92–115` | 1.5 |
| 12-S13 | Нет мониторинга ошибок (Sentry/аналог) и алертов (важно) | сделано | `core/monitoring.py:150` (ключ подключает владелец) | 7.6 |
| 12-C1 | Часть env-переменных, читаемых кодом, не описана в .env*.example (важно) | сделано | `core/tests_env_templates.py:176` | 7.7 |
| 12-C2 | NEXT_PUBLIC_DEMO_MODE не пробрасывается в Docker-сборку фронта (важно) | сделано | `core/tests_env_templates.py:206-208` тест: NEXT_PUBLIC_DEMO_MODE нигде нет | 2.6, 7.7 |
| 12-Q1 | deploy.sh не загружает .env, нет git pull, бэкапа, отката (важно) | сделано | `deploy.sh:21,247` читает .env, git pull --ff-only, --rollback | 7.5 |
| 12-Q2 | Deploy-джоба красная на каждом push в main (важно) | сделано | `.github/workflows/ci-cd.yml:495`; main зелёный | 7.5 |
| 12-Q4 | Неполные healthchecks, нет /healthz (важно) | сделано | `docker-compose.yml:138,171,377` healthcheck у сервисов, /healthz в `docker/entrypoint.sh:10` | 7.3 |
| 12-Q11 | DEPLOY_NOTES.md устарел (SQLite, dumpdata) (важно) | сделано | `DEPLOY_NOTES.md`: упоминаний SQLite и dumpdata нет (grep) | 7.5 |

### 2. Аудит безопасности (`SECURITY_AUDIT_2026-10-25.md`)

| Пункт | Суть | Статус | Доказательство | ROADMAP |
|---|---|---|---|---|
| A1 | extend_schema отделён от класса (функции между ними нет) | сделано | `pricing/views.py:80` декоратор, :136 class CalculateView, между ними def нет | 3.4 |
| A2 | smtp без хоста не «Налаштовано» в real | сделано | `integrations/email.py:79-88,101-104` _smtp_ok проверяет EMAIL_HOST | 3.4 |
| A3 | backoff/повторы почты | сделано | `core/settings.py:617-619` backoff 60, max 900, retries 6 | 3.4 |
| A4 | курс НБУ ловит сетевые ошибки | сделано | `pricing/tasks.py:11,17` NBU_RETRYABLE включает RETRYABLE_EXCEPTIONS | 3.4 |
| A5 | заглушка From / noreply@localhost | сделано | .env.docker.example:129 пусто; `integrations/email.py:69-77` _from_ok отсекает localhost/example | 3.4 |
| A6 | ссылки сброса в demo/логах | сделано | `integrations/email.py:123-131` тело маскируется, в лог тема; `integrations/checks.py:28-34` E002 Error при DEBUG=False | 3.4 |
| A7 | кнопки НБУ/тест-письмо без отдельного права | сделано | `integrations/admin.py:88-91` _check_status_perm: superuser и право на страницу | 3.4 |
| A8 | 201 без email_sent | сделано | `users/views.py:262-267` body['email_sent'] в ответе 201 | 3.4 |
| A9 | skipped без record_error | сделано | `integrations/email.py:141-145` record_error и logger.warning | 3.4 |
| A10 | пустой NBU_API_URL | сделано | `core/settings.py:626-627` os.environ.get(...) or default | 3.4 |
| A11 | давность курса только по USD/UAH | сделано | `pricing/calculator.py:679-683` oldest по USD/UAH и USD/EUR | 3.4 |
| A12 | «оновлено» по полученным, без транзакции | сделано | `pricing/nbu.py:66-67` transaction.atomic и список changed | 3.4 |
| A13 | логика курса во views | сделано | `pricing/calculator.py:673` exchange_rate_info; `views.py:247` только вызывает | 3.4 |
| A14 | слабый _redact | сделано | `integrations/email.py:53-55` scrub(mask_secrets(text)) | 3.4 |
| A15 | нет assertNotIn и тестов на A2/A4 | сделано | `integrations/tests_email.py:285`, `pricing/tests_rates_provider.py:236` assertNotIn; мутацию не гонял | 3.4 |
| B1 | продление/правка expired обходит модерацию | сделано | `local_listings/serializers.py:533-536` правка → PENDING; `services.py:190` EXPIRED в REMODERATED_STATUSES | 4.3 |
| B2 | фото в active без модерации | сделано | `local_listings/views.py:524,564,576` send_back_to_moderation на добавление, удаление, is_primary | 4.3 |
| B3 | скрытые объявления в избранном | сделано | `favorites/views.py:78-81` проверка видимости до get_or_create, иначе 404 | 4.4 |
| B4 | listing_id мусор → 500 | сделано | `favorites/views.py:31-36` сериализатор, 400; :80 404 для отсутствующего | 4.4 |
| B5 | filters не валидируются, падает рассылка | сделано | `saved_searches/serializers.py:12-31,48-52` схема и лимит; `saved_searches/tasks.py:33` try на поиск | 4.4 |
| B6 | price_min=abc → 500 | сделано | `local_listings/serializers.py:617` DecimalField, валидация до фильтра (`filters.py:109`) | 2.17 |
| B7 | алерт по created_at, а не по публикации | сделано | `saved_searches/tasks.py:70-71` published_at=Coalesce(moderated_at, created_at) | 4.4 |
| B8 | жалобы без троттлинга/IsEmailVerified/max_length | сделано | `reports/views.py:16-18` IsEmailVerified и scope reports; `reports/serializers.py:31-33` длина comment | 4.13 |
| B9 | reported_user от клиента, чужое pending | сделано | `reports/serializers.py:21,41` нарушитель из объявления; выбор только ACTIVE | 4.13 |
| B10 | promote без проверки статуса | сделано | `local_listings/views.py:771` не ACTIVE или expired → 400 | 4.3 |
| B11 | pending → sold/hidden выводит из очереди | сделано | `local_listings/serializers.py:485-490` из pending разрешён только hidden; sold не из pending | 4.3 |
| B12 | списки без пагинации/лимита | сделано | `favorites/views.py:69-72` пагинация; `saved_searches/views.py:17-18` пагинация; `serializers.py:52` лимит | 4.4 |
| B13 | seller публично в каталоге лотов | частично (закрыто флагом) | `listings/serializers.py:18`; лоты выключены | 3.3 |
| B14 | флаг C2C_ENABLED отсутствовал | сделано | `core/c2c.py` и `core/settings.py` ссылаются на C2C_ENABLED; `core/tests_c2c_flag.py` есть | 6.7 |
| B15 | тесты на B1–B6 | сделано | `local_listings/tests_moderation_notify.py:107`, `tests/test_favorites_notifications_saved_searches.py` | 4.3 |
| C1 | next < 16.4.3 (RCE) | сделано | `frontend/package.json:23` next 16.4.6, :41 eslint-config-next 16.5.1; lock и пересборку образа не смотрел | 1.16 |
| C2 | токен бота в истории git | сделано | файл не в git; токен перевыпущен владельцем | владелец |
| C3 | Pillow 12.2.0 | сделано | `requirements.txt:6` Pillow==13.0.0 | 1.16 |
| C4 | PyJWT 2.13.0 | сделано | `requirements.txt:8` PyJWT==2.15.1 | 1.16 |
| C5 | Django/DRF устарели; нет audit в CI | сделано | `requirements.txt:2-3` Django 6.0.11, DRF 3.18.3; `.github/workflows/ci-cd.yml:175-185` pip-audit и npm audit | 1.16 |
| C6 | dump.sql, pgdata и др. в образ | сделано | .dockerignore:5,17-18,23,25,27,36 исключены .claude, .env.*, pgdata, dump.sql, private_media, .coverage | 7.3 |
| C7 | нет CSP, frame-ancestors; HTTPS закомментирован | сделано | `nginx/docker-entrypoint.d/15-afy-nginx-setup.sh:72–81` | 7.1 |
| C8 | root в образах, dev-deps в runtime | сделано | Dockerfile.backend:47 USER app; Dockerfile.frontend:36-44 standalone и USER node | 7.3 |
| C9 | Redis без пароля | сделано | `docker-compose.yml:156-158` redis-server --requirepass ${REDIS_PASSWORD} обязательный | 7.3 |
| C10 | /admin открыт в интернет | сделано | `nginx/docker-entrypoint.d/15-afy-nginx-setup.sh:179-181` allow по списку и deny all; `locations.conf.template:79-83` limit_req на /admin | 7.1 |
| C11 | нет permissions, actions не по SHA, нет fingerprint | сделано | `.github/workflows/ci-cd.yml:11-12` permissions contents read; actions по SHA; :533 fingerprint | 7.5 |
| C12 | мёртвый Dockerfile в корне | сделано | корневого Dockerfile нет (Glob нашёл только docker/backup/Dockerfile) | 7.3 |
| C13 | слабый дефолтный пароль БД | сделано | .env.docker.example:23 POSTGRES_PASSWORD пустой | 7.3 |
| D1 | смена пароля отзывает сессии (admin, changepassword) | сделано | `users/models.py:106-146` set_password→revoke_all_sessions on save; `admin.py:195-199`; `tests_hardening.py:75-88` | 1.17 |
| D2 | регистр email при входе/регистрации | сделано | `users/models.py:44` iexact, :100 UniqueConstraint(Lower('email')), `serializers.py:59` lower(), `views.py:249` iexact | 1.17 |
| D3 | validate_password без user (similarity) | сделано | `users/serializers.py:65-70` CustomUser(email=…) передан в validate_password | 1.17 |
| D4 | лимит писем сброса/«уже есть аккаунт» только по IP | сделано | `users/throttles.py:4,22` HMAC адреса; `views.py:260` и :356 consume_email_slot | 1.17 |
| D5 | _TESTING по 'test' in argv | сделано | `core/settings.py:21-29` argv[1:2]==['test'] | 1.17 |
| D6 | staff правит is_superuser/groups и т.п. | сделано | `users/admin.py:140-144` PRIVILEGE_FIELDS readonly для не-superuser | 1.17 |
| D7 | телефон при регистрации без валидатора | сделано | `users/serializers.py:56` phone validators=[UA_PHONE_VALIDATOR] в RegisterSerializer | 1.17 |
| D8 | гонка двух pending-заявок дилера | сделано | `users/models.py:252-253` UniqueConstraint condition pending; `services.py:53-54` IntegrityError→duplicate | 1.17 |
| D9 | предохранитель не ловит connect_ex/sendto | сделано | `core/test_runner.py:69-81` guarded_connect_ex и guarded_sendto | 1.17 |
| E1 | демо-курс при каждом старте | сделано | `pricing/management/commands/seed_rates.py:138` демо только при force/demo/пустой ExchangeRate | 1.18 |
| E2 | get_or_create-сиды воскрешают удалённые ставки | сделано | `pricing/management/commands/seed_rates.py:78,84-88` _should_seed пустая таблица + exists по ключу; `seed_auction_fees.py:61-62` | 1.18 |
| E3 | брокер помечает чужие сообщения прочитанными | сделано | `messaging/services.py:118-128` incoming_q; :159-167 mark_as_read | 4.7 |
| E4 | список диалогов без пагинации, N+1, DoS | сделано | `messaging/views.py:97-115` Subquery, пагинация; :153 порции MESSAGES_PAGE_SIZE | 4.7 |
| E5 | ответ в закрытый диалог и удалённому получателю | сделано | `messaging/services.py:146–155`, `notifications/services.py:64` | 4.7 |
| E6 | двойной клик «Написати» → 500 | сделано | `messaging/services.py:103-115` IntegrityError → существующий диалог | 4.7 |
| E7 | mark-read {"id":"abc"} → 500 | сделано | `notifications/views.py:25` IntegerField(min_value=1), :44 is_valid | 4.7 |
| E8 | наблюдатель видит VIN/фото чужих авто | сделано | `shipments/serializers.py:31-39` явный fields; `views.py:16-28` _visible_to(watchers) | 2.10 |
| E9 | перекрывающиеся тиры аукциона проходят clean() | сделано | `pricing/models.py:59-71` tiers_overlap; :129-141 clean() ValidationError | 2.17 |
| E10 | calculation_date без ограничения (будущие тарифы) | сделано | `pricing/serializers.py:55–59` | 2.17 |
| E11 | короткие строки открыто в task_ledger | сделано | `task_ledger/sanitize.py:17-19` SAFE_ARG_NAMES; :60-66 _arg маскирует вне allowlist | 2.17 |
| E12 | нет тестов доступа к импортным диалогам | висит | недостающий тест записан в ROADMAP | 10.32 |
| F1 | пустой LIQPAY_PRIVATE_KEY → подделка callback | сделано | `payments/liqpay_client.py:106` LiqPayNotConfigured; `payments/views.py:145,153` 503 | 1.15 |
| F2 | сумма/листинг от клиента, чужой Listing | сделано | `payments/views.py:70` seller=request.user, :74-78 цена сервера; `payments/services.py:74` seller_id check | 1.15 |
| F3 | callback без atomic, переход из COMPLETED | сделано | `payments/views.py:164-166` atomic+select_for_update; :180 COMPLETED терминален | 1.15 |
| F4 | не сверяются amount/currency/action | сделано | `payments/views.py:31-35` проверка; :214 warning, FAILED | 1.15 |
| F5 | server_url/result_url от клиента | сделано | `payments/services.py:20-25` build_liqpay_urls из SITE_URL; `views.py:46` клиентские игнорируются | 1.15 |
| F6 | LIQPAY_SANDBOX по умолчанию true | сделано | `core/settings.py:486-488` default 'false'; ветки ImproperlyConfigured при not DEBUG не проверены | 1.15 |
| F7 | несколько CONFIRMED сделок на одно объявление | сделано | `deals/services.py:124-131` select_for_update, SOLD/CONFIRMED → ValueError | 4.6 |
| F8 | vin/plate в URL Opendatabot без quote, raw/owners наружу | частично (закрыто флагом) | `integrations/providers.py:233–235`; `VIN_REPORTS_ENABLED=false` | 3.2b |
| F9 | привязка Telegram → IntegrityError → 500 | сделано | `telegram_bot/handlers.py:140-171` atomic, select_for_update, except IntegrityError | 5.5 |
| F10 | сетевые ошибки Telegram не повторяются | сделано | `integrations/tasks.py:43` autoretry_for OSError/ConnectionError; :97 сетевой сбой через ResilientTask | 5.5 |
| F11 | retry глотается, time.sleep держит воркер | частично | `telegram_bot/tasks.py:98-99` Retry пробрасывается; :108 time.sleep(_CHANNEL_THROTTLE_SECONDS) висит | 5.2 |
| F12 | сравнение подписи и секрета через != | сделано | `payments/liqpay_client.py:108` compare_digest; `telegram_bot/views.py:105` compare_digest | 1.15, 5.5 |
| F13 | cancel/confirm сделки без блокировки | сделано | `deals/services.py:124,156,174` select_for_update в confirm/cancel | 4.6 |
| F14 | нет тестов на пустой ключ, чужой listing, mismatch, откат из COMPLETED | сделано | `payments/tests_liqpay_security.py:94–273` | 1.15 |

### 3. Обзор проекта (`41_REVIEW_2026-11-11.md`, 30 задач этапа 10)

| Пункт | Суть | Статус | Доказательство | ROADMAP |
|---|---|---|---|---|
| 10.1 | Полный итог в USD | сделано | `pricing/calculator.py:265-315` total_usd_full с акцизом/ПДВ; `landings/services.py:168`; `frontend/components/calculator/CalcBreakdown.tsx:111,117` «РАЗОМ»; `frontend/components/landing/LandingCalc.tsx:66`; `frontend/app/prigon/[slug]/page.tsx:109` (в ROADMAP строка :88, сдвиг) | 10.1 |
| 10.2 | Каталог /ua без скелетона в HTML | сделано | `frontend/app/ua/loading.tsx` отсутствует (путь не существует); `ssr.spec.ts` не запускал | 10.2 |
| 10.3 | Фото с публичного адреса | сделано | `frontend/lib/server-api.ts:26` publicMedia(); использование: `frontend/app/listings/[id]/page.tsx:25`, `frontend/lib/landings.ts:34` | 10.3 |
| 10.4 | Слияние ветки и боевой путь | сделано | PR #38 слит 2026-11-17 | 10.4 |
| 10.5 | Минимум до запуска | сделано | `docs/LAUNCH_CHECKLIST.md:12` «Мінімум до запуску», :847 «Після запуску» | 10.5 |
| 10.6 | Алерты о заявках | сделано | `leads/tasks.py:329`, коммит `1f33b05` | 10.6 |
| 10.7 | Тупики перед заявкой | сделано | `frontend/components/ui/FallbackContact.tsx` существует; текст «Спробувати ще раз» в файле не сверял | 10.7 |
| 10.8 | Доверие | сделано | `site_settings/migrations/0004_trust_fields.py`; `frontend/app/about/page.tsx`; `LeadSuccess.tsx` | 10.8 |
| 10.9 | Ссылки на лендинги | сделано | `frontend/components/landing/PopularModels.tsx`, `SimilarModels.tsx`; hasLandings в `frontend/lib/landings.ts`, используется `frontend/app/layout.tsx:49` | 10.9 |
| 10.10 | Лендинги без тонкого контента | сделано | `landings/models.py:132` min_text_chars; `landings/services.py:188-194` проверка порога | 10.10 |
| 10.11 | Учёт комиссии | ждёт владельца | полей комиссии нет: `leads/models.py`, `deals/models.py` | 10.11 |
| 10.12 | Форма заявки в два шага | сделано | `frontend/components/leads/LeadForm.tsx`, коммит `024caac` | 10.12 |
| 10.13 | Дубли заявок | сделано | `leads/views.py:55-60` Idempotency-Key; `leads/migrations/0012_lead_idempotency_duplicates.py`; `core/settings.py:837` LEAD_DUPLICATE_WINDOW_MINUTES | 10.13 |
| 10.14 | Второй шанс | ждёт владельца | нет ссылки на расчёт и текста согласия | 10.14 |
| 10.15 | События воронки | сделано | `metrics/migrations/0003_funnel_event_keys.py:16` lead_form_start, lead_submit_error | 10.15 |
| 10.16 | Устойчивость API | сделано | `core/throttles.py:45`, коммит `05020b2` | 10.16 |
| 10.17 | Удобство калькулятора | сделано | `pricing/migrations/0012_place_names_uk.py`; `frontend/lib/format.ts` (formatUsd/formatUah по ROADMAP); e2e не запускал | 10.17 |
| 10.18 | Шапка и мобильные мелочи | сделано | `frontend/lib/plural.ts`, `frontend/lib/labels.ts` существуют | 10.18 |
| 10.19 | Запасной получатель | сделано | `leads/migrations/0013_lead_backup_chat_id.py`; `leads/tests_backup_recipient.py` | 10.19 |
| 10.20 | Обязательные оповещения | частично | `core/launch.py:140` BACKUP_HEARTBEAT_URL; `docker/backup/backup.sh:199-200` пинг только при успехе; `docs/RUNBOOK.md:43` redis-cli исправлен; алерт TLS нет | 10.20 |
| 10.21 | Уборка | сделано | файлов «nginx;C» и kompas.html в корне нет (Glob) | 10.21 |
| 10.22 | Сохранённые поиски | сделано | `saved_searches/tasks.py:32-41` try/except на каждую запись, SoftTimeLimitExceeded отдельно | 10.22 |
| 10.23 | Телефон в объявлении | сделано | `local_listings/serializers.py:267` effective_contact_phone/verified_phone; `telegram_bot/handlers.py:47-60` /unlink; `handlers.py:166-168` сброс verified_phone | 10.23 |
| 10.24 | Каталог на мобильном | сделано | коммит `b723837` | 10.24 |
| 10.25 | Подача объявления | сделано | коммит `8e6024a` | 10.25 |
| 10.26 | Ворота C2C | частично | готовы 4.3a, 4.4, 4.6; остались `local_listings/views.py:483`, `users/oidc_views.py:139` | 10.26 |
| 10.27 | Очистка по сроку | ждёт владельца | чистятся только анонимные расчёты (`pricing/tasks.py:49`); сроки — владелец | 10.27 |
| 10.28 | Axe на публичных страницах | сделано | `frontend/e2e/a11y.spec.ts`, коммит `d9cce8c` | 10.28 |
| 10.29 | Советы и место под VIN | сделано | `site_settings/migrations/0005_listing_check_tips.py`; `frontend/components/calculator/PartnerVinLink.tsx:27` место под VIN-проверку | 10.29 |
| 10.30 | Ревью безопасности | сделано | коммит `57787ef` | 10.30 |

### 4. Ревью проекта (`REVIEW_2026-11-16.md`)

| Пункт | Суть | Статус | Доказательство | ROADMAP |
|---|---|---|---|---|
| 1 | expires→expire_seconds в CELERY_BEAT_SCHEDULE | сделано | `core/settings.py:703-725` только expire_seconds; `core/tests_celery_config.py:7-18` | — |
| 2 | кэш тарифов сброс через on_commit | сделано | `pricing/cache.py:141-150` _delete_on_commit через transaction.on_commit | — |
| 3 | callback не переводит COMPLETED в FAILED | сделано | `payments/views.py:178-180` COMPLETED конечный, не-REVERSED игнорится | — |
| 4 | удалённые объявление/тариф до callback: лог, без applied_at | сделано | `payments/services.py:91` logger.error; :172,:188 applied_at не ставится | — |
| 5 | ExchangeRate.rate > 0 | сделано | `pricing/models.py:382` CheckConstraint rate__gt=0 | — |
| 6 | устаревший курс: пробросить exchange_rate_info | сделано | `pricing/calculator.py:673-691`; `landings/services.py:167` пробрасывает; блокировки нет, только флаг | — |
| 7 | engine_cc=0 для ДВС | сделано | `pricing/serializers.py:64-66` engine_cc<1 для не-EV (EV_FUEL_TYPES `calculator.py:418`); `tests_review_1116.py:68` | — |
| 8 | сетевые ошибки в telegram задаче пробрасываются | сделано | `telegram_bot/tasks.py:89-90` и 100-101 raise | — |
| 9 | telegram signal .delay без on_commit | сделано | `telegram_bot/signals.py:21` transaction.on_commit | — |
| 10 | лимиты времени и max-tasks-per-child | сделано | `core/settings.py:699-700`; `docker-compose.yml:277` --max-tasks-per-child | — |
| 11 | saved_searches дубли при acks_late | сделано | `saved_searches/tasks.py:94-133` атомарно на поиск, select_for_update:96, курсор:127 | — |
| 12 | expire_listings перезаписывает продлённое | сделано | `local_listings/tasks.py:85-89` условный update по status и expires_at | — |
| 13 | previous_tag до up_stack | сделано | `deploy.sh:443-445` запись previous_tag после smoke | — |
| 14 | ua ?page без нормализации, canonical /ua для page>1 | отклонено или устарело | решение 6.3a: `frontend/app/ua/page.tsx:31–35` | — |
| а | тема алерта диска «ростуть невдалі завдання» | сделано | отдельная тема `DISK_ALERT_SUBJECT` в `core/tasks.py` | — |
| б | пауза алерта до проверки каналов | сделано | `core/tasks.py:162-169` проверка канала до cache.add | — |
| в | publicMedia как пластырь | отклонено или устарело | принятое решение 10.3: `frontend/lib/server-api.ts:26` | — |
| г | заглушка LocalListingCard не сбрасывается | сделано | `frontend/components/local/LocalListingCard.tsx:25-26` заглушка привязана к адресу, сбрасывается при смене src | — |
| д | .deploy продублирован в lib-image-tag.sh | сделано | `scripts/lib-image-tag.sh:18` | — |
| е | тег из .deploy при чужом COMPOSE_CMD | сделано | `scripts/lib-image-tag.sh:18` условие с -z COMPOSE_CMD | — |
| ж | ssr.spec.ts тест без 404 | сделано | `frontend/e2e/ssr.spec.ts:91-95` page.route с status 404 | — |
| з | S3_REGION без проверки формата | висит | `core/storage_settings.py:43` region = env.get('S3_REGION') без валидации | 10.31 |
| и | used/total в алерте не учитывает резерв ext4 | сделано | `core/tasks.py:158` | — |
| j | 403 vs 404 раскрывает чужие объявления | висит | `local_listings/views.py:265-267` и :451-452 BLOCKED отдаёт 403 любому; чужие в :757-758 и :847 дают 404 | 10.31 |
| м | id в /local/[id] без проверки | сделано | `frontend/app/local/[id]/page.tsx:25` regex ^/d{1,10}$ | — |
| н | useRequireAuth теряет query | сделано | `frontend/lib/use-require-auth.ts:20` next включает window.location.search | — |
| о | HeartButton без отмены эффекта | сделано | `frontend/components/favorites/HeartButton.tsx:28-36` флаг cancelled и cleanup | — |
| п | миниатюры галереи без onError | сделано | `frontend/app/local/[id]/LocalListingDetail.tsx:146,167` onError → markFailed | — |
| р | калькулятор не сбрасывает результат при правке полей | отклонено или устарело | результат на отдельном экране: `frontend/app/calculator/page.tsx:181`, `:283` | — |
| с | calculate_landed_cost мутирует входной снимок | висит | `pricing/calculator.py:283-284` rates.pension_fund_rate и rates.meta присваиваются | 10.31 |
| т | порядок округления пошлины/НДС | ждёт владельца | порядок округления сверяется по инвойсам брокера | 9.52 |
| у | курсы USD→UAH и USD→EUR с разных дат | частично | `pricing/calculator.py:105-106` даты добавлены в снимок; eur_to_uah (:245) считается без сверки дат | 10.31 |
| ф | перекрытия акциза/пенсионных брекетов не ловит clean() | сделано | `pricing/models.py:32` базовый clean по overlap_key_fields; используют excise (:412) и pension (:430) | — |
| х | date.today() вместо timezone.localdate() | висит | `pricing/fee_tables.py:100`; `pricing/management/commands/fetch_nbu_rates.py:37`; `integrations/providers.py:60` | 10.31 |
| ц | валидация PromotionTariff | висит | `local_listings/models.py:97-118` нет clean(), только MinValueValidator на price | 10.31, 9.16 |
| ч | нет дедупликации pending-платежей | висит | `payments/views.py:94` создаётся новый PENDING без проверки существующих | 10.31 |
| ш | нет flock от параллельных деплоев | сделано | `deploy.sh:73-76` flock -n 9 и die | — |
| щ | collectstatic --clear даёт окно 404 | висит | `docker/entrypoint.sh:45` collectstatic --noinput --clear | 10.31 |
| ы | CELERY_TASK_IGNORE_RESULT | висит | `core/settings.py`: поиска по IGNORE_RESULT нет (ignore_result только у отдельных задач, `metrics/tasks.py:17`) | 10.31 |
| э | алерт на длину очереди при maxmemory 128mb | висит | core/: поиск maxmemory/llen/queue_len без результатов | 9.34 |
| ю | сброс SENDING без проверки возраста | сделано | `leads/services.py:426` SENDING_STALE=5 мин, :442 фильтр journal_sending_at__lt | — |

### 5. Аудит фронтенда (`FRONTEND_MODERN_WEB_2026-11.md`)

| Пункт | Суть | Статус | Доказательство | ROADMAP |
|---|---|---|---|---|
| 1 | Модалка на div role=dialog, не <dialog> | висит | `frontend/components/ui/Modal.tsx:82-83` role/aria-modal, :35-73 свой focus-trap и Esc | 10.33 |
| 2 | priority у next/image в деталях | висит | `frontend/app/local/[id]/LocalListingDetail.tsx:144` и `components/listings/ListingDetail.tsx:43` — priority остался; в карточках eager+fetchPriority сделано | 10.33 |
| 3 | toLocaleString без локали, нет общего форматера | частично | `frontend/lib/format.ts:13-23` formatNumber добавлен, CalcBreakdown использует его; голый toLocaleString() в `LocalListingDetail.tsx:91`, `LocalListingCard.tsx:34`, `me/local-listings/page.tsx:308` | 10.33 |
| 4 | sellers: дата без timeZone | висит | `frontend/app/sellers/[id]/page.tsx:135` toLocaleDateString('uk-UA') без timeZone | 10.33 |
| 5 | даты в клиентских компонентах без общего formatDate | висит | `me/calculations/page.tsx:47`, `me/leads/page.tsx:57`, `me/local-listings/page.tsx:315,353`, `me/saved-searches/page.tsx:122`, `components/leads/BrokerLeadCard.tsx:13`, `BrokerLeadList.tsx:16`; `format.ts` без formatDate | 10.33 |
| 6 | /86400000 для дней до срока | висит | `frontend/app/me/local-listings/page.tsx:36` Math.ceil(... / 86400000) | 10.33 |
| 7 | register: autocomplete полей | частично | `frontend/app/register/page.tsx:116-120` given-name, tel+inputMode, new-password сделаны; email:117 autoComplete='email', не 'username' | 10.33 |
| 8 | login/password-reset: email autocomplete | висит | `frontend/app/login/page.tsx:73` autoComplete="email"; `app/password-reset/page.tsx:50` то же | 10.33 |
| 9 | dealers/apply и телефон в объявлении без autocomplete | висит | `frontend/app/dealers/apply/page.tsx:99-135` без autoComplete; `components/local/LocalListingForm.tsx` без autocomplete | 10.33 |
| 10 | Enter без проверки IME | висит | `frontend/app/me/messages/page.tsx:185` нет isComposing/keyCode 229; `components/listings/ListingFilters.tsx:61` onKeyDown без проверки | 10.33 |
| 11 | type=number для сумм/пробега | висит | `app/calculator/page.tsx:208-235`; `components/local/LocalListingFilters.tsx:188-268`; `LocalListingForm.tsx:436-478`; `ListingFilters.tsx:46` | 10.33 |
| 12 | :user-invalid для невалидных полей | висит | :user-invalid нигде нет; noValidate остался `app/me/profile/page.tsx:76`, `app/calculator/page.tsx:204` | 10.33 |
| 13 | MobileNav: закрытие только Esc и маршрутом | висит | `components/layout/MobileNav.tsx:55-57` keydown Escape на document; popover-атрибутов нет | 10.33 |
| 14 | CookieBanner role=dialog без фокуса | висит | `components/ui/CookieBanner.tsx:85` role="dialog" | 10.33 |
| 15 | focus:outline-none поверх :focus-visible | частично | сделано: `app/page.tsx` focus:* убраны, HeartButton на focus-visible; ВИСИТ: `app/dealers/apply/page.tsx:99-135`, `app/register/page.tsx:128,177`, `components/listings/ListingCard.tsx:24`, `ListingDetail.tsx:28,64,116,121` | 10.33 |
| 16 | reduced-motion, transition-all, spinner | частично | сделано: `app/page.tsx` motion-safe, `LeadCta.tsx:10` matchMedia; ВИСИТ: `components/ui/Spinner.tsx:5` animate-spin без motion-safe; `components/shadcn/skeleton.tsx:7` animate-pulse; `app/me/messages/page.tsx:154` smooth без проверки; `ListingCard.tsx:25` transition-all | 10.33 |
| 17 | color-scheme | сделано | `frontend/app/globals.css:9` color-scheme: light, :43 color-scheme: dark; тёмная тема уже есть (:48) | — |
| 18 | content-visibility на длинных каталогах | висит | content-visibility во frontend нигде не найден | 10.33 |

### 6. Найденные баги (`BUGS_FOUND.md`)

| Пункт | Суть | Статус | Доказательство | ROADMAP |
|---|---|---|---|---|
| B1 | telegram_bot/models.py:12 | висит | token = models.UUIDField(default=uuid.uuid4) — хранится открытым текстом, хэша нет | 10.32 |
| B2 | telegram_bot/models.py:53 unlink не сбрасывает verified_phone | сделано | `telegram_bot/models.py:55` | — |
| B3 | telegram_bot/phone_verify.py:58 нет проверки is_banned/удаления | висит | `telegram_bot/phone_verify.py:58` | 10.32 |
| B4 | pricing/views.py FORM_DEFAULTS member_type=broker | ждёт владельца | сетки обновлены (2.18, 9.51), тариф брокера аукциона даёт брокер; `pricing/views.py:56` | 9.51 |
| B5 | pricing/calculator.py:188 age_offset_years=0 | ждёт владельца | настройка правила `pricing/models.py:478`; значение — по ответу брокера | 2.19 |
| B6 | record_price_change обходится импортом из Telegram | отклонено или устарело | отдельного импорта нет, staff вносит через админку: `local_listings/admin.py:252–255` | — |
| B7 | Review.text без проверки контактов | частично | публично скрывается (`local_listings/views.py:681`); остальное — в ROADMAP | 10.32 |
| B8 | ua/loading.tsx скелетон в hidden | сделано | `frontend/app/ua/loading.tsx` отсутствует (glob пуст); `listings/loading.tsx` остался (риск по документу, тест fixme НЕ ПРОВЕРЕНО) | — |

### 7. Закрытый бизнес-штурм 2026-11 (локальный документ владельца)

| Пункт | Суть | Статус | Доказательство | ROADMAP |
|---|---|---|---|---|
| Партнёр | Учёт комиссии и подтверждение результата клиентом | ждёт владельца | полей комиссии и опроса клиента в коде нет | 9.49, 10.11 |
| Воронка | Визиты лендингов, еженедельный отчёт, медиана ответа | сделано | `metrics/reports.py:90`, `metrics/tasks.py:18`, `core/settings.py:723` | 9.50 |
| Ставки: сверка | Сверка акциза, ПДВ и пенсионного с брокером | ждёт владельца | `pricing/models.py:478` — значения ставит владелец | 2.19 |
| Ставки: сборы | Сетки сборов с источником и датой, команда сверки | сделано | `pricing/models.py:76`, команда `check_fee_tables` | 9.51 |
| Ставки: диапазон | Диапазон «від–до» в расчёте | висит | `calculate_range` в `pricing/` нет | 9.51 |
| Ставки: логистика | Прайс доставки по регионам США | ждёт владельца | регионов в `pricing/models.py` нет | 2.20 |
| Сверка с фактом | Модель факта и эталонные примеры | ждёт владельца | `DealActual` в коде нет; нужны инвойсы | 9.52 |
| Сервер | Боевой сервер, домен, автодеплой | частично | EC2 пройден 2026-11-16 (`PROGRESS.md`); боевого сервера и домена нет | 7.5 |
| Доверие | «Про нас», срок ответа, «Що далі» | сделано | `site_settings/migrations/0004_trust_fields.py`, `frontend/app/about/page.tsx` | 10.8 |
| Кейсы | Кейсы клиентов | ждёт владельца | `ImportCase` в коде нет | 9.25, 13.23 |
| Консультации | Заявка «консультація» | ждёт владельца | такого типа в `leads/models.py` нет | 9.53 |
| SEO: разметка | Organization, WebSite, BreadcrumbList, Vehicle и Offer | сделано | `frontend/lib/jsonld-core.ts:52–82` | 9.54, 12.1 |
| SEO: калькулятор | Снять `noindex` с `/calculator` | ждёт владельца | `frontend/app/calculator/layout.tsx:12`; после сверки ставок | 9.54 |
| SEO: статьи | Статьи и гайды | висит | маршрутов блога в `frontend/app` нет | 9.31, 13.21 |
| Runbook | Runbook, heartbeat Celery и бэкапа | сделано | `core/tasks.py:49`, `docker/backup/backup.sh:199`, `docs/RUNBOOK.md` | 9.55 |
| Оповещения | Внешние мониторы вживую | ждёт владельца | нужны аккаунты владельца | 9.55, 10.20 |
| Email | Письмо брокеру без ПДн | сделано | `leads/tasks.py:184` | 9.56 |
| Каналы | Поле источника и отчёт по каналам | сделано | `local_listings/models.py:307`, `leads/management/commands/channel_report.py` | 9.57 |
| Каналы: правила | Абзац о сторонних данных | ждёт владельца | в `frontend/app/rules/page.tsx` абзаца нет | 9.57 |
| E2E | Скрипт прогона и единый флаг лимитов | сделано | `scripts/e2e-run.sh` | 9.58 |
| Расчёт себе | Ссылка на расчёт, «надіслати собі» | ждёт владельца | нужен текст согласия | 9.24, 10.14 |
| Подборки | Рассылки и ежедневная подборка в канал | висит | зависит от 5.2 и 5.3 | 9.43, 9.44 |
| Юридический минимум | Тексты документов | ждёт владельца | владелец и юрист | 9.27 |

### 8. Закрытый штурм инструментов 2026-11 (локальный документ владельца)

| Пункт | Суть | Статус | Доказательство | ROADMAP |
|---|---|---|---|---|
| Restore drill | Восстановление из удалённой копии | сделано | `scripts/backup-verify.sh`; EC2 2026-11-16 (`PROGRESS.md`), на боевом сервере повторить | 10.20 |
| Uptime и TLS | Внешний монитор и срок сертификата | ждёт владельца | проверки срока TLS в коде нет; нужен домен | 10.20 |
| Антибот | Ключи Turnstile и правила Cloudflare | ждёт владельца | код готов: `integrations/captcha.py:160` | LAUNCH_CHECKLIST |
| Обновления ОС | Автоматические обновления безопасности | сделано | `scripts/server-setup.sh:96` | 7.5 |
| Dependabot | Группы и задержка обновлений | частично | группы: `.github/dependabot.yml:17`; `cooldown` нет | 10.34 |
| Защита ветки | Защита `main` | ждёт владельца | настройка GitHub, из кода не видна | LAUNCH_CHECKLIST |
| Набор лотов | Проверка калькулятора на реальных лотах | ждёт владельца | нужны инвойсы | 9.52 |
| Файлы окружения | Запрет чтения `.env` для агентов | висит | в `.claude/settings.json` запрета нет | 10.34 |
| zizmor | Аудит GitHub Actions | висит | в `.github/workflows` нет | 10.34 |
| Медленные запросы | Лог медленных запросов | висит | в `docker-compose.yml` нет | 10.34 |
| Первые 15 минут | Короткий раздел в runbook | висит | раздела в `docs/RUNBOOK.md` нет | 10.34 |
| Инцидент с данными | Порядок действий и сроки | висит | регламента в `docs/` нет | 10.34 |
| Откат | Репетиция отката на сервере | сделано | EC2 2026-11-16 (`PROGRESS.md`), `scripts/deploy.sh` | 7.5 |
| Миграции | Правило обратно совместимых миграций | сделано | `DEPLOY_NOTES.md:113` | 7.5 |
| HSTS | Удалить старый `nginx.conf` | сделано | коммит `0a076e6` | 10.21 |
| Тесты параллельно | Параллельный прогон с предохранителем сети | сделано | `core/test_runner.py:69` | 9.47 |

### 9. Штурм сайта 2026-11 (`2026-11-brainstorm/01–05`, сводка и план)

| Пункт | Суть | Статус | Доказательство | ROADMAP |
|---|---|---|---|---|
| CTA | Один калькулятор в шапке, третий CTA, карточка «Імпорт» | висит | `frontend/app/page.tsx:140`, `:229`; код в PR #109 | 13.2, 13.3 |
| Метрики | `home_visit`, `home_cta_*`, `telegram_click` | висит | ключей нет: `metrics/models.py:4–16`; код в PR #109 | 13.1 |
| Трекинг | Убрать обещание отслеживания | висит | `frontend/app/page.tsx:67`; код в PR #109 | 13.4 |
| Демо-плашка | Вынести из hero и футера | висит | `frontend/app/page.tsx:126`; код в PR #109 | 13.5 |
| Мобильная шапка | Одна строка на узком экране | висит | `Header.tsx:42`, `:96`; код в PR #109 | 13.6 |
| Заголовки | H2 с запросами, «Детальніше», description | висит | `frontend/app/page.tsx:137`, `:183`; код в PR #109 | 13.7 |
| Тупик каталога | «Незабаром» без ссылки | висит | `frontend/app/page.tsx:169–175`; код в PR #109 | 13.8 |
| Продать авто | Страница `/sell` | висит | маршрута нет; код в PR #109 | 13.9 |
| Контакты | Страница `/contacts` | ждёт владельца | маршрута нет; нужны реквизиты | 13.10 |
| Сироты | Единые видимые разделы и тест | висит | `frontend/lib/sections.ts` нет; код в PR #109 | 13.11 |
| Шапка | Меню по намерениям и аватар | ждёт владельца | `MobileNav.tsx:27–36`; названия пунктов | 13.12 |
| Футер | Колонки по ролям | висит | `Footer.tsx:30–78`; код в PR #109 | 13.13 |
| Кабинет | Плитки по флагам и ролям | висит | `MeDashboard.tsx:83`; код в PR #109 | 13.14 |
| Заявка | Форма менеджеру на главной | висит | источника `home` нет: `leads/models.py:36–39` | 13.15 |
| Hero | Два сценария во вкладках | ждёт владельца | `frontend/app/page.tsx:118–124`; вкладка и фото | 13.16 |
| Цифры | Полоса цифр и пример расчёта | частично | курс НБУ есть (`frontend/app/page.tsx:231`), примера нет | 13.17 |
| Объявления | Свежие объявления на главной | ждёт владельца | блока нет; порог и `[DEMO]` | 13.18 |
| Telegram | Блок Telegram и тизер кабинета | висит | только ссылка: `Footer.tsx:24` | 13.19 |
| Хаб моделей | Цены «від» в `/prigon` | частично | список есть (`frontend/app/prigon/page.tsx:45`), цен нет | 13.20 |
| Растаможка | Страница «з чого складається сума» | висит | маршрута нет | 13.21 |
| Viber | Второй канал связи | ждёт владельца | `leads/models.py:45` есть, в `site_settings` нет | 13.22 |
| Отзывы | Кейсы «план против факта» | ждёт владельца | нужны согласия клиентов | 13.23 |
| Бюджет и электро | Посадочные по бюджету | ждёт владельца | маршрутов нет | 13.24 |
| Три цены | Ставка, под ключ, медиана рынка | ждёт владельца | медианы в коде нет | 13.25 |
| Марки и города | Хабы марка, модель, город | висит | маршрутов нет | 9.9 |
| Лоты на главной | Лоты и каталог пригона | ждёт владельца | лоты выключены, ждёт 11.1 | 13.26, 11.1 |
| Фильтры аукциона | Повреждение, документ, Buy It Now | ждёт владельца | фильтров нет; ждёт 11.1 | 11.10 |
| Алерт с расчётом | Бот сразу шлёт цену под ключ | ждёт владельца | бот-алертов нет; ждёт 11.1 | 11.10 |
| Расчёт по лоту | Калькулятор по ссылке или VIN | ждёт владельца | нет; законность — 11.1 | 11.17 |
| Прайс | Открытый прайс и этапы оплаты | ждёт владельца | страницы нет | 13.28 |
| Кредит и страховка | Партнёрские услуги | ждёт владельца | нет | 9.59 |
| Мелочи главной | Ритм секций, FAQ, условия у формы, «Мої партнери» | висит | `frontend/app/page.tsx:102–137`, `MeDashboard.tsx:83` | 13.27 |
| Европа | Упоминание пригона из Европы | ждёт владельца | в `frontend/app` нет | 11.6 |
| Контент | Лендинги, FAQ, «Як працює», реквизиты | ждёт владельца | данные админки | LAUNCH_CHECKLIST |
| Search Console | Подключить и отправить sitemap | ждёт владельца | вне кода | LAUNCH_CHECKLIST |
| Доступ к доставке | `/me/shipments` закрыт флагом | сделано | `frontend/app/me/shipments/layout.tsx:8` | 13.14 |
| Таб-панель | Нижняя панель на мобильных | ждёт владельца | есть `MobileActionBar.tsx`, панели нет | 13.12 |
| Тёмная тема | Включить тёмную тему | отклонено или устарело | токены готовы (`frontend/app/globals.css:43–48`), отложена решением 11.14 | 11.14 |

### 10. ТЗ каталога пригона (`SPEC_IMPORT_CATALOG_2026-11.md`)

| Пункт | Суть | Статус | Доказательство | ROADMAP |
|---|---|---|---|---|
| A | Источники и парсеры | ждёт владельца | в `integrations/providers.py` только старый импорт, выключен | 11.1, 11.2, 11.5, 11.6 |
| B | Планировщик сбора | ждёт владельца | задач сбора в `CELERY_BEAT_SCHEDULE` нет | 11.4 |
| C | Жизненный цикл лота и проверка актуальности | ждёт владельца | полей `last_seen_at`, `unavailable_since` нет | 11.3, 11.7, 11.8 |
| D | Публикация в канал | ждёт владельца | `telegram_bot/tasks.py:79–110` без `message_id` | 5.2, 11.9 |
| E | Подписки сайт и бот | ждёт владельца | `saved_searches/` только объявления по Украине | 11.10 |
| F | Лучшие объявления | ждёт владельца | нет | 11.11 |
| G | Каталог Украины в бот | ждёт владельца | только лоты: `telegram_bot/signals.py:7–17` | 5.3, 11.12 |
| H | Редизайн и Storybook | сделано | `docs/design/DESIGN_SYSTEM.md`, коммиты `e8d8c09`, `65175fa` | 11.13–11.16 |

### 11. Вопросы (`QUESTIONS.md`, `ANSWERS.md`)

| Пункт | Суть | Статус | Доказательство | ROADMAP |
|---|---|---|---|---|
| Q1–Q14 | Решения до начала работ | сделано | ответы в `docs/ANSWERS.md`; значения по Q5 ждут брокера (2.19) | — |
| Q15 | Журнал аудита | сделано | сделан на ВОЛНЕ-2 | 1.13 |
| Q16 | B2B-доска и `/vin-check` | отклонено или устарело | заморожены сверкой с бизнес-планом | 2.9, 3.2b |
| Q17 | Callback LiqPay при выключенном разделе | сделано | `core/middleware.py:84`, тест `core/tests_c2c_flag.py:202` | 4.1 |
