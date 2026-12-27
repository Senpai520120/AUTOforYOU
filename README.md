# AUTOforYOU 🚗

> Маркетплейс автомобілів: імпорт з аукціонів США під ключ і каталог місцевих оголошень по Україні.

---

## Три напрямки

Проєкт складається з трьох частин з різною логікою — це видно і в навігації сайту.

| Напрямок | Що це | Розділи |
|---|---|---|
| **Імпорт з США** | Лоти Copart та IAAI, розрахунок вартості «під ключ», відстеження контейнера | `/listings`, `/calculator`, `/b2b`, `/me/shipments` |
| **Каталог Україна** | Оголошення від власників і дилерів з модерацією, повідомленнями, угодами й відгуками; дилер переносить свої авто файлом або за посиланням | `/ua`, `/local/*`, `/me/*` |
| **Майстри та автопослуги** | Каталог майстрів і заявка для всіх майстрів: майстри відгукуються з ціною, клієнт сортує відгуки й обирає одного | `/services/*`, `/me/master`, `/me/master-requests` |

Розділи вмикаються прапорцями в `.env` (`C2C_ENABLED`, `SERVICES_ENABLED`, `DEALER_FEED_ENABLED`, `LINK_IMPORT_ENABLED` та інші); за замовчуванням вони вимкнені. Увімкнений розділ можна тимчасово призупинити в адмінці. Повний перелік: [`core/modules.py`](core/modules.py) та `.env.example`.

## Знімки екрана

Локальний сайт з демо-даними. Ціни й ставки тестові, фото авто замінено заглушкою.

**Головна: розрахунок «під ключ» ще до ставки**

![Головна сторінка: коротка форма розрахунку пригону та орієнтовні ціни трьох моделей](docs/screenshots/home.webp)

**Калькулятор: деталізація за статтями**

![Результат калькулятора: разом «під ключ», аукціонний збір, доставка, акциз і мито, позначка «Орієнтовно»](docs/screenshots/calculator.webp)

**Авто в Україні: каталог з фільтрами**

![Каталог оголошень: фільтри за маркою, роком, ціною й областю та картки авто](docs/screenshots/catalog.webp)

**Майстри та автопослуги**

![Каталог майстрів: автоелектрики з фільтрами за містом і ціною та картка демо-майстра](docs/screenshots/masters.webp)

**Кабінет дилера: завантаження авто з CSV**

![Перевірка CSV-файлу дилера: рядок без помилок, рядок з помилками й рядок, який уже є](docs/screenshots/dealer-csv.webp)

## Стек

| Шар | Технологія |
|-----|-----------|
| Backend | Python 3.12, Django 6, DRF, SimpleJWT |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS |
| БД | PostgreSQL (SQLite для локальної розробки без налаштування) |
| Черга задач | Celery + Redis, django-celery-beat для розкладу |
| Платежі | LiqPay (протокол v3, власний клієнт) |
| Сповіщення | Telegram-бот на aiogram 3 |
| Розгортання | Docker Compose: nginx, backend, frontend, celery worker і beat, bot, db, redis |
| API-документація | drf-spectacular (Swagger / ReDoc) |
| Тести | Django test runner (понад 7800) + Playwright (близько 1000 перевірок) |

---

## Швидкий старт

### Через Docker — рекомендований спосіб

Піднімає весь стек одразу, разом з БД, Redis, Celery і ботом.

```bash
cp .env.docker.example .env
# у .env задати SECRET_KEY і POSTGRES_PASSWORD
docker compose up -d
docker compose ps
```

Чекаємо, доки `backend` і `db` покажуть `(healthy)`. Сайт: **http://localhost** (порт 80, через nginx).

`docker/entrypoint.sh` сам застосовує міграції та наповнює довідники — окремих команд запускати не потрібно.

### Локально, без Docker

Робоче оточення Python — `.venv` (інших venv у корені немає).

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/Mac

pip install -r requirements.txt
python manage.py migrate

# Усі три обов'язкові: без seed_auction_fees калькулятор віддає 422
python manage.py seed_regions
python manage.py seed_rates
python manage.py seed_auction_fees

python manage.py createsuperuser
python manage.py runserver
```

Фронтенд окремим терміналом:

```bash
cd frontend
npm ci
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local
npm run dev
```

Сайт: http://localhost:3000, API: http://localhost:8000.

---

## Тести

### Backend — понад 7800 тестів

Робоче оточення Python — `.venv` (у PyCharm оберіть інтерпретатор `.venv\Scripts\python.exe`).

```powershell
scripts/test-backend.ps1              # Windows
scripts/test-backend.sh               # Linux/Mac/Git Bash
scripts/test-backend.ps1 pricing      # один застосунок
```

Скрипти самі обнуляють `DATABASE_URL` і `REDIS_URL`: локальний `.env` — шаблон для Docker з хостами `db`/`redis`, а `core/settings.py` його підвантажує. Без обнулення тести йдуть у Postgres/Redis з `.env` або падають. Токен Telegram у тестах обнуляється автоматично.

### Інфраструктура — `scripts/check-infra.sh`

Ті самі перевірки, що й джоба `infra-lint` та крок `nginx -t` у CI: LF у `*.sh`, shellcheck, `docker compose config`, `nginx -t` для всіх `TLS_MODE` і CSP, тести shell-скриптів, ехо-тест Cloudflare. Потрібен запущений Docker (~1 хв). У Git Bash на Windows тести shell-скриптів ідуть у контейнері `ubuntu:24.04`.

```bash
./scripts/check-infra.sh                # усі розділи
./scripts/check-infra.sh nginx lf       # лише вибрані: lf shellcheck compose nginx shell-tests cloudflare
```

### E2E — близько 1000 перевірок, Playwright

Потрібні запущений Docker і файл `.env.e2e` (один раз: `cp .env.e2e.example .env.e2e`, вписати `SECRET_KEY`). Бойовий `.env` не використовується.

```powershell
scripts\e2e-run.ps1 e2e/lead.spec.ts --project=chromium     # PowerShell (потрібен Git Bash)
./scripts/e2e-run.sh --grep @smoke                             # Git Bash / Linux
```

Скрипт звіряє ключі `.env.e2e` із `.env.e2e.example` (друкує лише назви відсутніх ключів, не значення), зупиняє dev-стек `docker compose down` **без `-v`**, піднімає e2e-стек, робить `FLUSHALL` і `e2e_seed`, запускає Playwright з вашими аргументами (`E2E_PASSWORD` береться з `.env.e2e`, не друкується), а потім завжди (навіть після падіння) виконує `scripts/e2e-cleanup.sh` і `docker compose up -d --scale bot=0`. Код повернення — код Playwright (`2` — не вистачає ключів у `.env.e2e`).

Коли стек уже піднято, корисні команди з `frontend/` (не з кореня репозиторію):

| Команда | Що робить |
|---|---|
| `npm run test:e2e:ui` | UI-режим: дерево тестів, watch, trace на льоту |
| `npm run test:e2e:headed` | З видимим браузером |
| `npm run test:e2e:debug` | Інспектор з покроковим виконанням і Pick locator |
| `npm run test:e2e:report` | HTML-звіт останнього прогону |
| `npm run test:e2e:codegen` | Запис дій у код |

Ліміти DRF у e2e-стеку послаблює один прапорець `E2E_RELAX_THROTTLES=true` у `.env.e2e.example` (діє лише разом з `E2E_SEED_ALLOWED=true`; не послаблює блокування входу `LOGIN_*` і ліміт `client_errors`). На сервері його не вмикати: `launch_check` повідомить про помилку.

Ключ SSR-запитів (задача 12.4): сервер Next ходить у backend напряму, тому без ключа всі відвідувачі ділять один анонімний ліміт. Згенеруйте `INTERNAL_SSR_KEY` (мін. 32 символи): `python -c "import secrets;print(secrets.token_urlsafe(48))"` і внесіть у `.env` (на проді обов'язково, див. `docs/LAUNCH_CHECKLIST.md`). У e2e-стеку ключ тестовий у `.env.e2e.example`.

Конфіг відмовляється працювати з `E2E_BASE_URL`, якого немає в білому списку (localhost, 127.0.0.1, nginx, frontend), якщо не задано `E2E_ALLOW_REMOTE=1`.

Детальний розбір усіх тест-кейсів — [`docs/TEST_CASES.md`](docs/TEST_CASES.md).

---

## Вхід через SSO (Keycloak + AD)

Кнопка «Увійти через SSO» на `/login` (задача SSO-1). Keycloak відповідає лише «хто ти»; ролі, бан і видалення лишаються в AUTOforYOU. Вимкнено за замовчуванням (`OIDC_ENABLED=false`): тоді маршрутів `oidc/` немає (404) і кнопки немає.

**Запуск для розробки.** Спершу стек Users & Roles (він створює мережу `sso-shared` і Keycloak у ній), потім AUTOforYOU з overlay:

```powershell
cd D:\Django-application-e2e   # гілка feature/active-directory
docker compose -f docker-compose.yml -f docker-compose.sso.yml -f docker-compose.ad.yml up -d --build --wait
cd D:\pyCharm\AUTOforYOU
# у .env: OIDC_CLIENT_SECRET=dev-only-autoforyou-secret (лише для dev)
docker compose -f docker-compose.yml -f docker-compose.sso.yml up -d --build
```

Браузер ходить у Keycloak на `http://localhost:8080`, backend — на `http://keycloak:8080` (token, certs); `iss` у токенах завжди `http://localhost:8080/realms/myapp`. Консоль Keycloak: `http://localhost:8080/admin` (`admin` / `admin`).

**Тестові учётки** (пароль у всіх `demo-password-123`): з AD — `ad_alice`, `ad_bob`, вимкнений `ad_disabled`; власні учётки Keycloak — `demo_user`, `demo_admin`. На формі Keycloak можна вводити логін або email.

**Правила прив'язки** (`users/oidc.py`):
- Спершу за `sub` (модель `OidcIdentity`), потім за email — лише якщо Keycloak підтвердив адресу (`email_verified: true`), без урахування регістру, рівно один користувач.
- Нових користувачів SSO не створює: немає акаунта з цим email — `/login?sso_error=no_account` («спершу зареєструйтеся»), бо згоди з умовами пишуться лише при реєстрації.
- Привілейовані (`is_staff`, `is_superuser`, роль `broker`/`moderator`/`admin`) за email не прив'язуються. Їх зв'язують вручну: `python manage.py link_oidc_user <email>=<sub>` (`sub` — ID користувача в консолі Keycloak; `--replace` замінює наявну прив'язку).
- Не пускає `is_active=False`, бан, видалений або запланований до видалення акаунт. Роль і групи вхід через SSO не змінює.
- Вихід користувача, що зайшов через SSO, завершує і сесію Keycloak (мітка-cookie `afy_sso`); Keycloak попросить підтвердити вихід.

**Ловушка cookie.** Cookie не розрізняють порти: Users & Roles на `localhost:8000` і AUTOforYOU на `localhost` ділять `csrftoken`. Для ручної перевірки відкривайте Users & Roles на `http://127.0.0.1:8000`.

**E2E.** Сценарій `@sso` (`frontend/e2e/sso.spec.ts`) пропускається без `E2E_SSO=1`. Потрібен користувач `ad_alice@corp.example.test` (його створює `e2e_seed`, коли `OIDC_ENABLED=true`): `cd frontend && E2E_SSO=1 npx playwright test e2e/sso.spec.ts --project=chromium --no-deps`.

---

## Перевірки перед комітом і пушем

Хуки (pre-commit) повторюють швидкі перевірки CI. Встановлення один раз:

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
git config --unset core.hooksPath   # якщо задано: інакше pre-commit не встановиться
pre-commit install                  # ставить хуки pre-commit і pre-push
```

- Коміт (лише змінені файли): `ruff check`, конфлікти злиття, YAML, великі файли (>1000 КБ), `*.sh` лише LF, eslint для `frontend/**/*.{ts,tsx}`.
- Пуш (`scripts/hooks/pre-push.sh`): `ruff check .`, `manage.py check`, `makemigrations --check`, LF у `*.sh`, `npm run lint` і `tsc --noEmit` (frontend-кроки лише якщо змінювався `frontend/`). Тести, збірка й e2e - окремо (`scripts/test-backend.ps1`) та в CI.
- gitleaks (секрети) — теж перед комітом; при першому запуску pre-commit сам завантажує Go, це кілька хвилин.
- Екстрений пропуск: `git commit --no-verify` / `git push --no-verify` - лише свідомо.

## Захист від витоку секретів

Перед комітом працює gitleaks (конфіг `.gitleaks.toml`, той самий у CI):

```bash
pip install pre-commit
pre-commit install
pre-commit run --all-files   # перевірка всього дерева
```

Ключі й токени — лише в `.env` (він у `.gitignore`), у репозиторій не потрапляють.

## URL-карта

| Адреса | Опис |
|--------|------|
| `/` | Головна: напрямки, етапи роботи, склад розрахунку, свіжі лоти |
| `/ua` | Каталог Україна — місцеві оголошення |
| `/local/new` | Подати оголошення |
| `/me/local-listings/import` | Дилер переносить оголошення: за посиланням, CSV-файлом або файлом за адресою |
| `/dealers/<назва>`, `/sellers/<id>` | Сторінка дилера, профіль продавця |
| `/services`, `/services/request` | Каталог майстрів, заявка для всіх майстрів |
| `/listings` | Каталог імпорту з США |
| `/calculator`, `/customs` | Калькулятор вартості «під ключ», розмитнення |
| `/prigon`, `/prices`, `/how-it-works` | Сторінки моделей, ціни, етапи пригону |
| `/b2b` | B2B-дошка опту (тільки верифіковані дилери) |
| `/dealers/apply` | Заявка на B2B-доступ |
| `/me` | Особистий кабінет |
| `/me/messages`, `/me/deals`, `/me/favorites`, `/me/saved-searches`, `/me/notifications` | Розділи кабінету |
| `/broker/leads` | Кабінет брокера: заявки на пригін |
| `/me/data`, `/me/security` | Мої дані, входи та безпека |
| `/me/shipments`, `/me/trusted-shops`, `/me/telegram`, `/me/calculations` | Логістика, партнери, бот, історія розрахунків |
| `/terms`, `/rules`, `/refund`, `/privacy`, `/cookies` | Юридичні документи |
| `/api/docs/` | Swagger UI (только admin-роль; `API_DOCS_PUBLIC=true` відкриває всім) |
| `/api/redoc/` | ReDoc |
| `/admin/` | Django Admin |

---

## Функціонал

**Каталоги.** Імпорт з США і місцеві оголошення, обидва з фільтрами й серверним рендером — вміст видно пошуковим роботам без виконання JavaScript.

**Калькулятор.** Повна розбивка: аукціонний збір (buyer fee, gate, environmental, virtual bid), логістика США, морський фрахт, доставка ЄС→UA, акциз, мито, ПДВ, пенсійний збір. Кожен розрахунок зберігає заморожений знімок застосованих ставок і курсу НБУ, тож до нього можна повернутися пізніше.

**C2C-частина.** Модерація оголошень з ремодерацією при правці суттєвих полів, антиспам із захистом телефону, скарги з діями в адмінці, підтверджені угоди й відгуки, бейдж перевіреного продавця, підтвердження телефону через Telegram. Платне просування через LiqPay написане, але вимкнене.

**Дилерам.** Сторінка дилера, пакети з більшим лімітом оголошень, завантаження авто з CSV і щоденне оновлення з файлу за адресою. За посиланням на власний допис у Telegram-каналі чи сторінку свого сайту відкривається заповнена форма; сам імпорт нічого не зберігає й не публікує.

**Комунікації.** Внутрішні повідомлення, сповіщення в кабінеті, збережені пошуки з щоденними алертами, Telegram-бот з прив'язкою акаунта. У бот можна надіслати або переслати допис про авто, і він збере з нього оголошення.

**Логістика.** Контейнери з семикроковим статусом від складу США до доставки, доступні тим, хто їх відстежує.

**Майстри.** Профіль з модерацією, послуги з цінами, прямі заявки, стрічка заявок і підтверджені виконані роботи. Телефон клієнта отримує лише обраний майстер.

**Заявки на пригін.** Кабінет брокера зі статусами, нотатками й нагадуваннями. Контакти партнеру передаються лише за окремою згодою клієнта.

**Адмінка.** Тарифи, тексти, банер на весь сайт, призупинення розділів, журнал дій. Раз на тиждень аукціонні збори звіряються з незалежним сервісом; розбіжність лише показується, ставки сама система не змінює.

**Ролі.** Поле `role` — категорія користувача: реєстрація завжди дає `buyer`. Дилер — лише після схвалення заявки (`is_verified_dealer`), модерація — за правом `moderate_locallisting`, брокера й модератора призначає адміністратор. `is_staff` дає тільки вхід до Django Admin.

---

## Координати населених пунктів (пошук «місто + радіус»)

`local_listings/data/city_coordinates.csv` - координати пунктів зі списку `seed_regions`. Джерело: [GeoNames](https://www.geonames.org/)
(дамп UA), ліцензія [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); на сайті джерело названо під полем радіуса.
Заповнюються лише порожні координати (міграція та `seed_regions`), власні значення задаються в адмінці («Міста»).
Пункт без координат у пошуку з радіусом знаходить лише себе - це стосується і пунктів з імпорту КАТОТТГ поза списком.

## Ставки розмитнення

Ставки акцизу, мита та ПДВ відповідають чинному законодавству України (закони № 8487 і № 8488):

| Позиція | Ставка |
|---|---|
| Бензин ≤3000 см³ | 50 €/л |
| Бензин >3000 см³ | 100 €/л |
| Дизель ≤3500 см³ | 75 €/л |
| Дизель >3500 см³ | 150 €/л |
| Електро | 1 €/кВт·год, мито 0%, пенсійний збір не сплачується |
| Гібрид, зокрема plug-in | як бензин або дизель (за двигуном), мито 10% |
| Мито (США) | 10% |
| ПДВ | 20% |

Формула акцизу: `базова ставка × (об'єм ÷ 1000) × вік`, де вік = рік розрахунку − рік випуску − 1 (від 1 до 15).

Пенсійний збір 3/4/5%: пороги - 165 і 290 прожиткових мінімумів на 1 січня (2026: 549 120 і 965 120 грн; 2027: 609 015 і 1 070 390 грн). Звірено з калькулятором митниці 24.12.2026. Рахується від митної вартості авто, а не від повної ціни «під ключ».

**Що дійсно орієнтовне** — логістика й аукціонні збори: вони залежать від брокера та маршруту. Відповідь калькулятора завжди містить `is_estimate: true` і попередження.

Усі ставки зберігаються в редагованих моделях адмінки з полями `valid_from`/`valid_to` — у коді їх немає.

---

## Структура

```
AUTOforYOU/
├── core/              # settings, urls, celery
├── users/             # CustomUser, JWT, заявки дилерів, TrustedShop
├── vehicles/          # Vehicle, VehicleImage — канонічна модель авто
├── pricing/           # Тарифні довідники, калькулятор, Calculation
├── listings/          # Оголошення імпорту: роздріб і опт
├── local_listings/    # C2C-оголошення України, модерація, антиспам, просування
├── shipments/         # Контейнери, TrackingEvent
├── deals/             # Угоди та відгуки, рейтинг продавця
├── messaging/         # Повідомлення між користувачами
├── notifications/     # Сповіщення в кабінеті
├── favorites/         # Обране
├── saved_searches/    # Збережені пошуки з алертами
├── reports/           # Скарги на оголошення й користувачів
├── payments/          # LiqPay: чекаут і вебхук
├── leads/             # Заявки на пригін
├── services/          # Майстри, заявки майстрам, стрічка заявок
├── feedback/          # Звернення з форми контактів
├── content/, landings/ # «Як працює пригон», FAQ, сторінки моделей
├── site_settings/     # Реквізити, контакти, юридичні документи
├── audit/, metrics/, task_ledger/ # Журнал дій, лічильники, збої фонових задач
├── instagram/         # Автопостинг оголошень, вимкнений
├── integrations/      # VIN-провайдери, імпорт лотів
├── telegram_bot/      # Бот на aiogram, вебхук, автопост у канал
├── cars/              # Застаріле, лишається до окремого рішення
├── docs/              # Тест-кейси, демо-сценарій, дорожня карта
├── frontend/          # Next.js App Router
│   ├── app/           # Сторінки й маршрути
│   ├── components/    # Компоненти
│   ├── api/           # Клієнт API
│   ├── lib/           # Типи, серверний шар запитів, згода на cookie
│   └── e2e/           # Playwright
└── nginx/, docker/    # Конфіг проксі та entrypoint-скрипти
```

---

## CI/CD

`.github/workflows/ci-cd.yml`, основні перевірки:

| Джоб | Що робить |
|---|---|
| **Backend checks** | ruff, системні перевірки, незакомічені міграції, усі backend-тести |
| **Frontend checks** | eslint, `tsc --noEmit`, збірка |
| **E2E tests** | Піднімає весь стек через docker compose з `DEBUG=false` і ганяє Playwright. HTML-звіт зберігається артефактом |
| **Infra lint, Workflow lint** | Shell-скрипти, compose, nginx і самі workflow |
| **Secrets scan, Dependency audit** | Секрети в коді та вразливості залежностей |

Окремо `mutation.yml` щотижня запускає мутаційні тести: навмисно ламає код і перевіряє, що тести це помічають.

Зміни потрапляють у `main` через PR із зеленими перевірками.

---

## Документація

| Файл | Про що |
|---|---|
| [`AUDIT.md`](AUDIT.md) | Технічний аудит проєкту та статус закриття знахідок |
| [`docs/TEST_CASES.md`](docs/TEST_CASES.md) | Розбір E2E-тестів на happy і negative path |
| [`docs/BACKEND_TESTS.md`](docs/BACKEND_TESTS.md) | Розбір backend-тестів |
| [`docs/DEMO.md`](docs/DEMO.md) | Сценарій демонстрації |
| [`docs/LAUNCH_CHECKLIST.md`](docs/LAUNCH_CHECKLIST.md) | Чек-лист запуску для власника (змінні `.env`, адмінка, перевірки, `launch_check`) |
| [`DEPLOY_NOTES.md`](DEPLOY_NOTES.md) | Розгортання простою мовою |
| [`docs/RUNBOOK.md`](docs/RUNBOOK.md) | Дії під час збоїв на сервері |
| [`ROADMAP.md`](ROADMAP.md) | Задачі та їхній стан |
| [`docs/HISTORY.md`](docs/HISTORY.md) | Хронологія: які були варіанти, що обрали й чому |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Журнал архітектурних рішень |
| [`PROGRESS.md`](PROGRESS.md) | Журнал прогресу |
| `openapi.yaml` | Схема API, генерується `python manage.py spectacular` |

---

## Що ще не зроблено

Чесний список, щоб не було сюрпризів:

- реквізити компанії у футері й юридичних документах не заповнені;
- права на фото лотів Copart/IAAI не з'ясовані;
- онлайн-оплата вимкнена: цін на платні послуги немає, тому чекаут відхиляє будь-який платіж;
- політику конфіденційності, умови й текст згоди на розсилку має перевірити юрист;
- імпорт оголошення за посиланням вимкнений до відповіді юриста;
- аукціонні збори й доставку ще не підтвердив брокер, результат завжди позначений як орієнтовний;
- партнера, який виконує пригін, не вказано: без нього форма заявки не приймає контакти;
- сайт ще не розгорнуто на публічному сервері;
- застаріле застосування `cars/` лишається в проєкті.

Актуальний перелік — у [`ROADMAP.md`](ROADMAP.md).
