# Ревью-брейншторм AUTOforYOU (2026-12-21)

Шесть независимых read-only ревьюеров, каждый со своим углом:

- **Frontend:** UX и a11y, архитектура и производительность, e2e (Playwright).
- **Backend:** архитектура и ООП, ORM и масштаб, качество тестов.

Код не менялся, тесты и EXPLAIN не запускались. Ключевые факты проверены выборочно: в `e2e/` 0 классов, `workers: 1`, `PASSWORD_HASHERS` для тестов не задан, `pg_trgm` нет, `price_usd` есть и индексирован.

> **Поправка после проверки по коду.** Это сырые выводы ревьюеров. Часть рекомендаций отклонена, часть уже записана в 9.11, 10.27, 10.31 и 10.33. Что делать и что нет — в [`2026-12-brainstorm-plan.md`](2026-12-brainstorm-plan.md); при расхождении верен план.

Усилие: **S** — до часа, **M** — до дня, **L** — несколько дней. Пути frontend даны от `frontend/`.

---

## Группа 1. Frontend (`frontend/`)

### Топ-10

| # | Находка | Где | Почему важно | Как исправить | Усилие |
|---|---|---|---|---|---|
| 1 | В e2e нет Page Object: 0 классов, локаторы прямо в тестах | `e2e/` (90 файлов) | Главное замечание собеседования (критерии 1, 2, 4). Смена вёрстки = правка десятков спеков | `e2e/pages/` с `BasePage` (`goto`, `expectLoaded`, `header`) плюс 5–6 страниц (Login, Register, Calculator, Catalog, ListingForm, Lead) и компоненты Header, Modal, RegisterForm. Делать не на весь набор | M→L |
| 2 | Регистрация и cookie-consent скопированы по спекам: `input[type="password"]).nth(1)` встречается 13 раз | `e2e/register.spec.ts:29`, `e2e/negative.spec.ts:40` и др. | Копипаст и хрупкий индекс вместо подписи поля | `getByLabel('Підтвердіть пароль')` внутри `RegisterForm`. Cookie-consent — фикстура с `{ auto: true }` | M |
| 3 | Проверка sitemap выкачивает все страницы API и перебирает диапазон id | `e2e/seo.spec.ts:176-215` | На 100K+ записей это тысячи запросов и огромный `Set` (критерий 3) | Проверять выборку: последние N и одну pending-запись из seed | M |
| 4 | «Мои объявления» показывают только первую страницу, `next` игнорируется | `api/local.ts:85`, `app/me/local-listings/page.tsx:82` | Продавец с объявлениями больше `PAGE_SIZE` молча не видит часть своих | Параметр `page` и общий хук из п. 6 | S |
| 5 | Результат калькулятора не получает фокус и не объявляется для screen reader | `app/calculator/page.tsx:281` | На мобильном результат остаётся ниже экрана, screen reader молчит | `ref` + `tabIndex={-1}` + `focus()`/`scrollIntoView`, `aria-busy` на время расчёта | S |
| 6 | Логика «список + load more» продублирована в трёх страницах | `app/me/favorites/page.tsx:26-50`, `saved-searches/page.tsx:46-56`, `messages/page.tsx:64-82` | Три копии одного кода, правки расходятся | Хук `usePaginatedList<T>(fetchPage)` в `lib/` | M |
| 7 | Магические таймауты, `waitForTimeout` и `networkidle` в e2e | `e2e/landing.spec.ts` (`toPass({timeout: 90_000, intervals:[5_000]})` около 10 раз); `a11y.spec.ts:282`, `lead.spec.ts:434`, `ssr.spec.ts:104`; `networkidle` 8 раз | Критерии 1 и 6: медленные и флейки-тесты, числа без смысла | `e2e/helpers/timeouts.ts` (`SEED_WARMUP_MS`…), обёртка `eventually()`, ждать признак готовности, а не тишину сети | S |
| 8 | `expect(await x.textContent())` вместо web-first-ассертов | `e2e/landing.spec.ts:51,55`, `seo.spec.ts:81,541`, `texts.spec.ts` (5 мест) | Нет авто-ретрая, текст не нормализуется (критерии 6–7) | `await expect(loc).toHaveText(/…/)` / `not.toHaveText` | S |
| 9 | Лишние и последовательные SSR-запросы | `app/me/page.tsx:10-16` (профиль запрашивается и выбрасывается), `app/ua/page.tsx:74-75`, `app/listings/[id]/page.tsx:64-65` | Лишние round-trip увеличивают TTFB на каждой странице | Убрать лишний вызов, независимые запросы — через `Promise.all` | S |
| 10 | Кнопки управления фото видны только по hover, подписи через `title` | `components/local/PhotoUploadBlock.tsx:133,147` | Клавиатурный пользователь попадает на невидимые кнопки, удаление без подтверждения | `sm:group-focus-within:opacity-100`, `aria-label`, `ConfirmDialog` | S |

### Быстрые улучшения (S)
- Skip-link «Перейти до змісту» и `id="main"` — `app/layout.tsx:56`.
- Чат: `role="log" aria-live="polite"`, `scrollIntoView` с учётом `prefers-reduced-motion` — `app/me/messages/page.tsx:154,309`.
- Кнопка отправки объявления заблокирована без объяснения причины — `components/local/LocalListingForm.tsx:643`.
- `reportError` вместо пустых `catch` — `components/content/CalculatorFaq.tsx:18`, `components/layout/Header.tsx:29`, `components/local/LocalListingFilters.tsx:90,101`.
- `HeartButton`: `aria-pressed`, зона касания 44 px — `components/favorites/HeartButton.tsx:67,70`.
- `MobileNav`: возвращать фокус на бургер при Esc — `components/layout/MobileNav.tsx:52`.
- Таймеры без cleanup — `components/local/SaveSearchButton.tsx:59`, `CityAutocomplete.tsx:156`.
- Общие `PLACEHOLDER_IMAGE` и `formatPrice` вместо копий и `toLocaleString('uk-UA')` (больше 10 мест) — `lib/format.ts`.
- Именованные константы вместо чисел (`86400000`, `15000`, `10000`) и понятные имена вместо `l/c/v`.
- Один хелпер разбора денег вместо трёх в e2e; `[\u00a0\u202f ]` вместо невидимых пробелов внутри регэкса — `e2e/calculator-config.spec.ts:277`.

### Крупные рефакторинги (M/L)
- Калькулятор: загружать справочники на сервере, сейчас цепочка HTML→JS→fetch — `app/calculator/page.tsx:297-307` (M).
- Разбить страницы на 350–460 строк (`me/local-listings`, `me/messages`, `calculator`) на компоненты, строки списков обернуть в `memo` (M).
- `LocalListingDetail` целиком клиентский ради галереи: сделать серверный каркас и клиентские «островки» (M).
- Проверять доступ к `/me/*` на сервере (`proxy.ts`/layout), а не через redirect в `useEffect` (M).
- `error.tsx` для сегментов `app/me/` и `app/ua/`, `useTransition` у фильтров (M). `loading.tsx` для `/ua` не добавлять: убран намеренно (10.2).
- Слой запросов с кэшем (TanStack Query или SWR) для кабинета (L).
- TS-типы генерировать из `openapi.yaml`, критичные ответы проверять в рантайме (zod) (L).
- e2e: `test.step` в длинных сценариях, `expect.soft` в циклах, параллельный read-only проект вместо `workers: 1` (M).

---

## Группа 2. Backend (Django / DRF, без `cars/`)

### Топ-10

| # | Находка | Где | Почему важно | Как исправить | Усилие |
|---|---|---|---|---|---|
| 1 | Расчёт стоимости продублирован в двух местах | `pricing/views.py:152-260` (`_calculate`), `landings/services.py:105-160` | Деньги: суммы на лендинге и в калькуляторе могут разойтись | `pricing/services.py: run_calculation(params, calc_date)`, оба места вызывают его | M |
| 2 | Сортировка каталога TOP → bump → дата не покрыта индексом | `local_listings/filters.py:162-180`, индексы — `models.py:328-337` | Самый горячий эндпоинт. На 1M строк — сортировка всех ACTIVE на каждый запрос | Хранимые `is_top`/`rank_at` и составной индекс, или TOP отдельным маленьким запросом | M |
| 3 | `icontains` по make/model/description без trigram | `local_listings/filters.py:111-131` | `LIKE '%x%'` — это seq scan; на 1M строк поиск занимает секунды | `TrigramExtension` + `GinIndex(opclasses=['gin_trgm_ops'])`; для description — FTS или убрать из поиска | M |
| 4 | Фильтр и сортировка по цене идут через вычисляемую `price_uah`, хотя индексированный `price_usd` уже есть | `local_listings/filters.py:91-151`, `models.py:246` | Индекс по цене не используется: полный перебор и сортировка | Перевести границы в USD один раз и фильтровать по `price_usd` | M |
| 5 | Создание платежа собирается во view, рядом дубль | `local_listings/views.py:778-860`, `payments/views.py:81-110` | Деньги в двух местах; новая услуга = правка двух view | `payments.services.start_checkout(...)` (обязательно ревью security-reviewer) | M |
| 6 | Эффекты оплаты — цепочки `if purpose == …` | `payments/services.py:88,99,173,236` | Новая платная услуга требует правок в 4–5 местах (нарушение OCP) | Реестр `PaymentEffect` с `apply`/`revert` по purpose | L |
| 7 | `anonymize_user` вручную обходит 10 приложений | `users/services.py:294-400` | Новое приложение с ПДн легко забыть, это юридический риск | Реестр `register_anonymizer` в `AppConfig.ready()` и тест «у каждой модели с FK на user есть обработчик» | M |
| 8 | Машина состояний объявления живёт в `serializer.update` (~120 строк) | `local_listings/serializers.py:487-600` | Serializer отвечает и за формат, и за бизнес-правила; правила дублируются в services | `local_listings/services.apply_owner_update(...)`, таблица переходов — одна константа | L |
| 9 | Для тестов не задан быстрый `PASSWORD_HASHERS` | `core/settings.py` (блок `if _TESTING:`), `tests/factories.py:30` | `make_*` вызывается 939 раз, и каждый вызов — PBKDF2: самый дешёвый способ ускорить CI и мутации | `PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']` в `if _TESTING:` | S |
| 10 | `check_saved_searches` — O(поиски × объявления) в одной задаче, предикат `Coalesce` не индексируется | `saved_searches/tasks.py:32-111` | При 10–50K подписок задача не уложится в 900 с, и уведомления потеряются | Предикат через `Q(...) \| Q(...)` с индексом, fan-out `.delay(ss_id)`, ранний выход | M–L |

### Быстрые улучшения (S)
- Индексы: `Notification(user, -created_at)` и удалить одиночные `is_read`/`type`; `Message(conversation, -created_at)` + частичный индекс по непрочитанным; `Deal(seller, status)`.
- `LocalListingAdmin`: `show_full_result_count = False`, `list_select_related`, префиксные `search_fields`.
- `search_fields=['=vin', '^make', '^model']` в `listings/views.py:59,105` и `vehicles/views.py:38`.
- `.iterator(chunk_size=500)` + `.only(...)` и пакетный `update` в `local_listings/tasks.py:36-110`.
- Антиспам-режим скопирован в 3 места с дефолтом `'soft'` (`local_listings/serializers.py:405,580`, `messaging/services.py:189`) — сделать один `antispam.check_text`, дефолт держать только в settings.
- Миксин локализованного троттлинга (`core/throttles.py`) вместо копий в `local_listings/views.py:188,652,691`, `reports/views.py:20`.
- `calculate_landed_cost` мутирует входной `rates` (`pricing/calculator.py` ~296-300) — возвращать новый snapshot.
- Роли `CustomUser.Role.*` вместо строк `'dealer'`/`'buyer'` в `users/services.py`.
- Тесты: `assertIn(..., (401, 403))` заменить одним кодом (`tests/test_authz_matrix.py:741`); `assertTrue(results)` + `.get('results', [])` заменить на `assertEqual(len(...), 1)` (`local_listings/tests.py:117`); 13 вызовов `create_user(password='pass')` в `telegram_bot/tests.py` перевести на `make_user`.
- Лимиты троттлинга в тестах брать из settings, а не `range(21)` (`leads/tests_api.py:452`).

### Крупные рефакторинги (M/L)
- Сервисный слой `local_listings` — самое толстое приложение (views 890, serializers 655 строк): загрузка фото (`views.py:492-556`), публичный профиль продавца, переходы статусов (L).
- Каналы уведомлений: интерфейс `Channel` (InApp/Telegram/Email). `_notify_owner` (`local_listings/services.py:394-431`) обходит `notify()` и держит тексты в коде (M).
- Логин-view как оркестратор политик (`users/views.py:97-157`): вынести в `attempt_login() -> LoginOutcome` (M, security-review).
- Пагинация каталога: кэшировать `COUNT(*)` и ограничить глубокий OFFSET, или перейти на `CursorPagination` (M).
- В списке каталога убрать подзапросы продавца, оставить только `deals_count`; счётчики денормализовать (`local_listings/views.py:84-126`) (M).
- `record_metric` — горячая строка: `INSERT … ON CONFLICT DO UPDATE` или Redis `INCR` (M).
- Тесты: `setUp` → `setUpTestData` (250 против 36), общий хелпер `assert_flat_queries` для N+1 на ~8 списках (сейчас `assertNumQueries` встречается 13 раз), локальные `_make_listing/_make_region` перенести в `tests/factories.py` (M).
- `time.sleep(1)` в гоночном тесте → `threading.Barrier`/`pg_locks` (`local_listings/tests_photo_races.py:125`) (M).

### Что уже хорошо
N+1 в основных списках закрыт: каталог, диалоги, избранное, лиды, платежи; есть образец guard-теста `local_listings/tests.py:1405-1436`. Ставки не захардкожены, `float` в деньгах нет. Платёжный провайдер и интеграции сделаны адаптерами и реестром. Правила тестов почти везде соблюдены: 0 локальных `_make_user`, 0 `if results:`, есть матрица прав `tests/test_authz_matrix.py` и сетевой предохранитель.

---

## Критерии с собеседования → этот репозиторий

| # | Критерий | Что нашли в AUTOforYOU | Что сделать |
|---|---|---|---|
| 1 | ООП: разделение классов и методов, без магических чисел и однобуквенных имён | **e2e:** 0 классов, 87 inline-функций в спеках (`money`, `digits`, `register`…); `timeout: 90_000` около 10 раз, `44`, `3500`; имена `n/d/m/y/x/u`. **Backend:** бизнес-логика во view и serializer (платёж, переходы статусов, загрузка фото, логин); `timedelta(hours=1)`, лимиты в коде; `r`/`c` в тестах. **FE:** `86400000`, `15000`, `l/c/v` | `helpers/timeouts.ts`, `helpers/format.ts`; сервисы `start_checkout`, `run_calculation`, `apply_owner_update`; `<app>/constants.py` |
| 2 | Думать глобально: переиспользование (элемент страницы на другой странице), но с балансом | Header, Modal и RegisterForm копируются по e2e-спекам; cookie-consent — в десятках `beforeEach`. Backend: расчёт в двух местах, `if purpose` вместо реестра, `anonymize_user` знает 10 приложений. FE: три копии load-more | Компоненты Header/Modal/RegisterForm для e2e и фикстура `auto`. **Баланс:** не делать POM на все 90 файлов — достаточно 5–6 страниц и 3–4 компонентов. Реестры `PaymentEffect`/anonymizer |
| 3 | Эффективность на 100K / 1M записей; переписать избыточные проверки | e2e: `seo.spec.ts:176-215` выкачивает весь API; 101 `.first()` по спискам опирается на порядок seed. Backend: сортировка и поиск каталога без индексов, `price_uah` вместо `price_usd`, `check_saved_searches`, `COUNT(*)` + OFFSET, Celery без `.iterator()` | Проверять выборку, а не всё множество; брать конкретный `[E2E]`-объект по id. Индексы, trigram и chunking — см. backend-топ п. 2–4 и 10 |
| 4 | Page Object: наследование, где объявлены локаторы, какими методами искать | POM нет. Локаторы inline в тестах. Методы поиска при этом хорошие: `getByRole` 700, `getByLabel` 268, `getByTestId` 292, XPath почти нет. Слабые места: `.nth(1)` у пароля, `.text-2xl`, `locator('..')`, индекс колонки таблицы | `BasePage` → наследники; локаторы как `readonly` поля в конструкторе; приоритет `getByRole` > `getByLabel` > `getByTestId` > CSS |
| 5 | Организация тестов по документации Playwright | Сильная сторона: projects + setup-проект, `storageState` по ролям, `grep` по `@smoke`/`@mobile`, `forbidOnly`, защита от прода. Слабо: 0 `test.step`, теги строкой в названии вместо `{ tag }`, смесь языков в названиях, почти нет teardown, `workers: 1`, 158 skip/fixme | `test.step` в длинных сценариях, `{ tag: '@smoke' }`, одна конвенция названий, отчёт о skipped в CI, параллельный read-only проект |
| 6 | Правильные ассерты и фикстуры Playwright | В основном web-first (`toHaveCount` 231, `expect.poll` 23). Но: `expect(await textContent())` (около 12 мест), `toBeTruthy` 17 раз, `waitForTimeout` 3 раза вне хелпера, `networkidle` 8 раз, 0 `expect.soft`, фикстура `asRole` почти мёртвая, нет фикстур `buyerPage`/`sellerPage` | `toHaveText`/`toContainText`, `expect.soft` в циклах, фикстуры по ролям и `auto`-фикстура consent |
| 7 | Сравнение значений: строки в тесте и в приложении (пробелы, регистр, локаль, валюта) | Плюс: знание uk-UA (NBSP/NNBSP в `calculator-config.spec.ts:277`, `Intl.DateTimeFormat` в calc-audit). Минусы: невидимые символы прямо в исходнике регэкса; `digits()` ломается на копейках; `toContainText('$300')` сломается на `$1 000`; дата собирается руками `${d}.${m}.${y}`; `toHaveText` нормализует пробелы, а `innerText()` — нет, и в наборе встречаются оба подхода | Один `helpers/format.ts` на `Intl.NumberFormat('uk-UA', …)`, как в приложении; явные `\u00a0`; regex с `/i` для регистра. Важно понимать, где Playwright нормализует текст, а где нет |
| 8 | Codegen допустим, но его локаторы нужно пересмотреть | `test-1.spec.ts` уже вычищен (имя оставлено по решению владельца). Остатки в стиле codegen: `.nth(0..3)` по шагам с точными копиями текста, `.nth(1)` колонки «РАЗОМ», `.text-2xl`, `'Пригон авто з США'` 14 раз | `toHaveText([...])` массивом, `data-testid="total"` или метод `CalcBreakdown.rowValue(label)`, тексты интерфейса — в константы |

---

## Что здесь стоит понять
- **«Тонкий view — толстый сервис» и «реестр вместо if/elif»** закрывают большую часть backend-замечаний про ООП и расширяемость.
- **Масштаб определяют план запроса и индексы, а не N+1.** N+1 в проекте уже ловят тестами; следующий шаг — смотреть, может ли `ORDER BY`/`WHERE` использовать индекс (`EXPLAIN`).
- **Page Object — это про место, где живут локаторы.** Локаторы у проекта уже хорошие (`getByRole`); не хватает структуры вокруг них.
