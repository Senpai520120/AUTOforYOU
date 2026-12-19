# PROGRESS.md — Живой журнал прогресса

## Статус: ВОЛНА-1, этап 0 — 0.1–0.6 ✓, 1.2 ✓, 1.2b ✓, 1.3 ✓, 1.4 ✓, 1.5 ✓, 1.6 ✓, 1.12 ✓, 2.1a ✓, 2.1b ✓, 2.2 ✓, 2.3 ✓, 2.4 ✓, 1.14 ✓, 2.15 ✓, 1.1 ✓, 1.7 ✓, 1.9 ✓, 1.10 ✓, 1.11 ✓, 1.8 ✓, 7.2 ✓, 7.6 ✓, 8.9 ✓, 2.14 ✓, 2.5 ✓, 2.6 ✓, 2.7 ✓, 8.7 ✓, 2.8 ✓, 3.1 ✓, 3.2a ✓, 3.4a ✓, 2.12 ✓, 3.4b ✓, 5.1 ✓, 5.4 ✓, 6.7 ✓, 6.1 ✓, 6.2 ✓, 6.3 ✓ (6.3a, 6.3b), 6.4 ✓, 2.13 ✓, 2.16 ✓ (2.16a и 2.16b, 2026-10-28), 3.5 ✓, 7.3 ✓, 7.4 ✓, 7.1 ✓ (2026-11-03), 7.7a ✓ (2026-11-03), 2.18 ✓ (2026-11-19); этап 10: 10.1, 10.2, 10.3, 10.5–10.10, 10.12, 10.13, 10.15–10.19, 10.21–10.25, 10.28–10.30 ✓, 10.4 и 10.20 ◐ (2026-11-20, PR #72) — ВОЛНА-1 по коду закрыта; ждут владельца/брокера: 2.19 (растаможка), 2.20 (прайс экспедитора), 10.11 (комиссия), 10.14 (согласие на рассылку), 10.27 (сроки хранения), вопросы по дизельному гибриду и PHEV (порядок — ROADMAP.md) | Сервер: Hetzner CX23 (запасной CAX11), Docker Compose | Платежи и C2C-подача выключены флагами до ВОЛНЫ-2

> История до 2026-10-12 (фазы 1–2, C2C-промты, Docker, QA, перенос БД) — `docs/PROGRESS_ARCHIVE.md`.

---

## Задача 5.2b: пост в канале следит за лотом — «ПРОДАНО», цена, удаление, повторная публикация (2026-12-19)
- `telegram_bot/provider.py`: `edit_message_text`, `edit_message_caption`, `delete_message` у Real/Demo/Disabled. Ответы Bot API 400 сводятся к стабильным кодам (`message_not_found`, `message_cant_be_deleted`, `no_text_in_message`; «not modified» = успех); ожидаемые исходы не считаются ошибкой интеграции, текст ошибки и токен не сохраняются. Demo пишет правку/удаление в Outbox.
- `telegram_bot/channel.py` (общее для лотов и C2C, 5.3b только подключает сигналы `LocalListing`): `request_update`, `request_delete` (копирует `chat_id`/`message_id` в аргументы задачи, отменяет `queued`/`sending`), `on_object_changed`, `request_publish(force=True)` (старые посты удаляются, объект публикуется заново), `pick_channel(for_edit=True)` (проданное остаётся с пометкой, остальные правила те же), `post_text` с ключом `BotText` `channel_sold_prefix`.
- Задачи `update_channel_post`, `delete_channel_post` с теми же `rate_limit`/повторами, что `publish_to_channel` (`_CHANNEL_TASK`). Пост, которого Telegram уже не находит, — `deleted` без повтора. Статус меняется только если строка ещё указывает на то же сообщение (гонка «повторная публикация ↔ удаление старого»).
- Сигналы `Listing`: `pre_save` запоминает `status`/`price`/`currency`/`channel`/`is_express_buyout`; продажа → «ПРОДАНО» (`on_sold=mark`) или удаление (`delete`); прочие изменения → правка; `pre_delete` → удаление. Всё через `on_commit`, при `LOTS_ENABLED=false` ничего не ставится. `QuerySet.update()` сигналов не шлёт.
- Админка лотов: «Опублікувати в Telegram повторно», «Видалити з Telegram-каналу» (право `publish_channelpost`). Миграция `telegram_bot/0009` — тексты `channel_sold_prefix`, `channel_removed`.
- Решение (сам, «как лучше для сайта»): Telegram удаляет пост только в первые 48 часов — более старый пост заменяется текстом «Оголошення знято з публікації» без кнопки (`<reason>:edited`). Выключатель «Публікація в канал увімкнена» останавливает только новые посты: правка «ПРОДАНО» и удаление идут всегда, иначе проданная машина висит «в продаже».
- security-reviewer: «важно» исправлено — (1) лот, ставший wholesale и проданным в одном сохранении, удаляется из публичного канала, а не правится; (2) смена только `channel`/срочного выкупа тоже снимает пост; (4) удаление во время отправки (`sending`): `publish_to_channel` пишет результат только при своём захвате строки и удаляет только что отправленное сообщение. (3) сигналы C2C — задача 5.3b. Замечания: `force` при `pick_channel → ''` и удаление при выключенном модуле оставлены по ТЗ («ранний выход по `LOTS_ENABLED` сохраняется»).
- Тесты: `telegram_bot/tests_channel_lifecycle.py` (47), `FakeProvider` расширен в `tests_channel.py`. Ручная мутационная проверка: 34 мутанта, 33 убиты; выжил эквивалентный (`instance._state.adding` в `pre_save` — экономит один запрос, у нового объекта `prev` и так `None`).

## Задача 5.3 (как 5.3a): публикация C2C-объявлений в Telegram-канал (2026-12-19)
- Деление: в 5.2a нет `edit/delete` в адаптере (это 5.2b), поэтому снятие и правка поста C2C (sold/hidden/expired/blocked/ремодерация/удаление, повторная публикация после продления) вынесены в 5.3b (`docs/tasks/5.3b-c2c-channel-lifecycle.md`, зависит от 5.2b). До 5.3b автопост C2C в проде не включать (LAUNCH_CHECKLIST).
- `telegram_bot/channel.py`: тот же `request_publish` для `Listing` и `LocalListing` (`_target` выбирает FK); для C2C первой строкой `c2c_enabled()` — при `false` `None`, строки `ChannelPost` нет, к Bot API не обращаемся; `pick_local_channel`: только `active`, канал `TELEGRAM_LOCAL_CHANNEL_ID` или `TELEGRAM_CHANNEL_ID`; `autopost_local_listing` (флаг в админке, не бросает исключений — одобрение не ломается).
- `approve_listing` вызывает `autopost_local_listing` после записи и уведомления владельца; задача публикации ставится в `on_commit`, канал и статус перепроверяются при отправке (скрытое до отправки — `skipped not_active`).
- Пост: шаблон `BotText` `channel_local_listing` (`telegram_bot/0008` — флаг `autopost_local_listings` + строка шаблона): марка, модель, год, пробег, цена (`Decimal`, без float), тип цены, город, ссылка `/local/<id>`. Без телефона, имени, email и описания. Фото: главное `image` (после 1.10/8.4 — без EXIF, ≤1920), иначе миниатюра; `source_url` не отправляется.
- Админка `LocalListing`: колонка «Telegram» и действие «Опублікувати в Telegram-канал» по праву `telegram_bot.publish_channelpost` (модератору недоступно).
- Тесты: `telegram_bot/tests_channel_local.py` (36). Ручная мутационная проверка: 23 мутанта, 22 убиты; выжил эквивалентный (убрать `prefetch` фото у одного объявления — тот же один запрос).
- security-reviewer: критичных нет; «важно» исправлено — `make`/`model` свободный текст, антиспам проверяет только описание: объявление с контактом в марке/модели или с `has_contact_in_text` не публикуется (`skipped contact_in_text`). «Желательно» (тесты права группы «Адміністратори», лимита фото) — сделано.
- Решение (владелец поручил решать самому, 2026-12-19): антиспам при подаче и правке проверяет `make`, `model` и `description` (`CONTACT_CHECKED_FIELDS` в `local_listings/serializers.py`); при правке флаг `has_contact_in_text` считается по всему объявлению, в режиме `hard` ошибка — на поле с контактом. Тесты `TestAntispamMakeModel`, 5 мутантов убиты.
- `reports` (бан, скрытие по жалобе) не проверялись — это снятие поста, 5.3b.

## Задача 5.2 (как 5.2a): публикация лотов в Telegram-канал — только одобренное, без B2B-утечки, message_id (2026-12-18)
- Деление по примечанию задачи: 5.2a — публикация; обновление/удаление постов (sold, цена, удаление лота, «Опублікувати повторно», «Видалити з каналу», `edit/delete` в адаптере) — новая 5.2b (`docs/tasks/5.2b-channel-post-lifecycle.md`). Обе нужны только при `LOTS_ENABLED=true`.
- Модели (`telegram_bot/0006`): `ChannelPost` (FK `listing` и `local_listing` для 5.3, `SET_NULL`; `chat_id`, `message_id`, статус `queued/sending/posted/skipped/failed/deleted`, причина, `is_demo`; уникальность объект+канал в БД) и singleton `ChannelPublishingSettings` (`enabled`, `autopost_listings` выкл., `on_sold`). Проверка «ровно одна ссылка» ослаблена до «не обе»: после удаления объекта (`SET_NULL`) строка с `message_id` должна жить.
- `telegram_bot/channel.py`: `pick_channel` (retail → публичный; срочный выкуп и wholesale+срочный → только B2B-канал, нужен ещё `B2B_ENABLED`; пусто → `skipped no_b2b_channel`; wholesale без срочного → не публикуется; `sold` → нет), `request_publish` (защита от дублей, зависший `queued/sending` старше 30 мин ставится заново), `suppress_autopost()` для импорта, текст через `formatting.py`. Фото — только загруженное к нам (`VehicleImage.image`, файлом, ≤10 МБ); фото аукционов (`source_url`) в канал не уходят (Q8, режим `off`, пока 2.11 заморожена).
- `tasks.publish_to_channel(post_id)`: захват строки `queued→sending`, канал перепроверяется перед отправкой (лот стал оптовым — `skipped`), `rate_limit` из `TELEGRAM_CHANNEL_RATE_LIMIT` вместо `time.sleep`, `TelegramRetryAfter` → настоящий `retry`, сеть → `autoretry_for` с backoff, после исчерпания — `failed`. Старая `post_listing_to_channel` удалена.
- Сигнал: автопост только при флаге в админке и не для импорта/фикстур; ранний выход по `LOTS_ENABLED` сохранён. Админка: действие «Опублікувати в Telegram-канал» по отдельному праву `telegram_bot.publish_channelpost` (миграция `0007` даёт его группе «Адміністратори»; брокерам и модераторам — нет), колонка «Telegram», `ChannelPost` только для чтения.
- Тесты: `telegram_bot/tests_channel.py` (52), переписаны тесты старой задачи в `telegram_bot/tests.py`, `integrations/tests_telegram_liqpay.py`, `core/tests_module_flags.py`, `core/tests_c2c_flag.py` (вне списка «Файлы» задачи — они вызывали удалённую задачу). Ручная мутационная проверка: 34 мутанта, все убиты.
- security-reviewer: критичных нет; «важно» исправлены (отдельное право на публикацию вместо `change_listing`; зависший `queued` больше не блокирует публикацию навсегда), из «желательно» сделаны захват строки, тест `channel_changed`, лимит размера фото, устаревшие описания в `ARCHITECTURE.md` и `ci-cd.yml`. Оставлено для 5.2b: розничный пост, лот которого потом стал оптовым, остаётся в публичном канале (нужно удаление поста); `rate_limit` Celery считается на воркер (при нескольких воркерах — отдельная очередь).

## Задача 4.9: отписка одной ссылкой и история платежей (2026-12-15 — 2026-12-18)
- Письма: единственная точка отправки — `integrations/email.py::send_email`; добавлен необязательный `headers` сквозь очередь (`send_email_task(to, subject, body, headers=None)`, старые сообщения без него обрабатываются). Новый `notifications/email.py::send_user_email(user, kind, subject, text)`: отписываемый вид — пропуск при отписке, ссылка `/unsubscribe/<token>` в теле, `List-Unsubscribe` (ссылка на API, потому что POST RFC 8058 идёт на бэкенд) и `List-Unsubscribe-Post`; транзакционные виды — как есть. Реестр видов — `notifications/email_kinds.py`; токен — `notifications/tokens.py` (`signing`, соль `notifications.unsubscribe`, внутри только user_id и kind).
- Эндпоинт `GET/POST /api/v1/notifications/unsubscribe/<token>/` (без сессии и CSRF, throttle `unsubscribe`, одинаковый 400); модель `EmailUnsubscribe` (`notifications/0011`); экспорт «Мої дані» и обезличивание учитывают её.
- Токен в пути маскируется в `core/logging_filters.scrub` (логи, Outbox demo, FailedTask, мониторинг). nginx access-лог (путь с токеном) — вне задачи, см. вопросы владельцу.
- Хвост 4.3a закрыт: `warn_expiring_listings` шлёт письмо через `send_user_email` (вид `listing_expiring`, текст из `render_template` + ссылка на `/me/local-listings`) после установки флага; сбой почты не влияет на флаг и in-app.
- `GET /api/v1/payments/mine/` (`payments/0007` — индекс `user, -created_at`), 404 при `PAYMENTS_ENABLED=false`; фронт `/me/payments`, `/unsubscribe/<token>`, пункт меню «Платежі» по флагу.
- Письма по `saved_search` не добавлялись (их нет): вид только заведён в реестре.
- e2e: `frontend/e2e/unsubscribe-payments.spec.ts`, сид `E2E-PAY-*` в `e2e_seed`/`e2e_cleanup`. Спек не запускался (параллельный прогон другого стека); токен берётся через `docker exec ... manage.py shell`.
- Не сделано: сами письма по сохранённым поискам; HTML-вариант письма (в пайплайне только текст); `ENUM_NAME_OVERRIDES` для нового `status` в openapi.
- 2026-12-18, доводка: черновик автопилота-3 сверен с задачей, оставленного мутанта нет; ручная мутационная проверка 24 мутантов — все убиты (выживший `deleted_at` в `_can_receive` закрыт тестом). security-reviewer: критичных нет; «важно» исправлены — токен маскируется и в access-логе nginx (`map $uri $uri_log`), лимит `unsubscribe` действует только на недействительные ссылки (one-click POST почтовиков с одного IP не получает 429). Найдено e2e: `useParams` отдаёт сегмент закодированным (`:`→`%3A`), страница кодировала токен второй раз — исправлено `decodeURIComponent`.
- Решения владельца (не делались): страница `/unsubscribe/<token>` по задаче сама шлёт POST — сканеры ссылок с JS (Safe Links) могут отписать без ведома; альтернатива — отписка по кнопке. Токен нельзя отозвать (бессрочный, без nonce) — записано в LAUNCH_CHECKLIST.
- Факт 2 сессии при оценке 1: первая (автопилот-3) остановлена на мутационной проверке, доводка и e2e — вторая.

## Сверка всех разборов и штурмов с кодом, 2026-12-15 (только документы)

- Отчёт: `docs/audit/42_REVIEW_STATUS_2026-12-15.md`. Проверено 430 пунктов: сделано 291, частично 16, закрыто флагом 17, висит 52, ждёт владельца 48, отклонено или устарело 6.
- Бэкенд: ВОЛНА-1 — 97,7% (остаток внешний: 2.20, 7.5, 9.55), ВОЛНА-2 — 66,2% (остаток — код), весь план с этапами 9–12 — 56,1%. Метод и числа — в отчёте.
- `ROADMAP.md`: 10.4 закрыта, 10.26 — ◐; новые строки 9.59, 10.31–10.34, 11.16, 11.17, 13.27, 13.28; вопросы владельцу — отдельным разделом. Критический путь не менялся.
- До открытия C2C закрыть 10.26 и 10.32. Код не менялся, тесты не запускались; CI `main` на `c0bb834` зелёный.

## Задачи 10.26, 10.32, бэкап и логи nginx (2026-12-15)
- 10.26: загрузка, удаление и смена главного фото, а также PATCH объявления работают под `select_for_update` строки объявления: владелец, статус и лимит перепроверяются после обработки картинок. Раньше PATCH сохранял весь объект и мог вернуть `active` поверх `pending`/`blocked` (находка ревью). `oidc/logout/` — только POST с CSRF, отвечает `redirect_url`. Тесты гонок — `local_listings/tests_photo_races.py` (PostgreSQL).
- 10.32: `TelegramLinkToken.issue()` хранит SHA-256, сырой токен только в ссылке; колонка `token` осталась пустой (nullable), её удаление — решение владельца. Привязка и подтверждение телефона закрыты для заблокированных и ожидающих удаления (`LINKABLE_ACCOUNT`), порядок блокировок user → token. Отзыв с контактами — 400 при любом `ANTISPAM_MODE`; детектор контактов уточнён в обе стороны («сигнал працює» — не контакт, `067.123.45.67` и `@nick` — контакт), это влияет и на объявления, и на сообщения. E12 — `messaging/tests.py::TestImportDialogAccess`.
- Бэкап: контейнер был unhealthy, потому что `loop.sh` ждал только следующее 03:30 — при выключенном компьютере окно терялось (с 20.11 по 15.12 копий не было). Теперь пропущенное окно догоняется, сбой повторяется через 30 минут. E2e-стек писал дампы по расписанию в тот же `./backups` — там `BACKUP_TIME=off`. Дамп создан и восстановлен во временную базу (`backup-verify.sh`). На Windows для `backup-verify.sh` нужен настоящий `python3` в PATH и `IMAGE_TAG=local`, если остался старый `.deploy/current_tag`.
- nginx: кроме обезличенного лога писался второй, из `nginx.conf` образа, — с полным IP, query (`?search=<телефон>`) и User-Agent. Убирается при старте, проверка — раздел 8 `test_cloudflare_realip.sh`. На сервере старые логи Docker после обновления стоит очистить.
- `launch_check` в dev: 20 ошибок, все — данные владельца или `.env` сервера, кодом не закрываются.

## Задача 4.1: платежи LiqPay — остаток после 1.15/6.7 (2026-12-15)
- Ядро (подпись, сумма с сервера, sandbox, `applied_at`, флаги) было сделано в 1.15/6.7 — проверено тестами, не переделывалось.
- Backend: `Payment.reverted_at`/`effect_snapshot` (`payments/0006`), `revert_payment_effect` для TOP/RENEW/BUMP/legacy unlock (один раз, BUMP — только если `bumped_at` не перебит новой оплатой, частичный возврат — пометка `partial_refund`); `GET /payments/config/` и `/payments/<order_id>/` (только автор); `result_url` = `/me/local-listings?payment=<order_id>`.
- «Ціни підтверджено»: `PromotionTariff.is_confirmed` (`local_listings/0022`), `ensure_tariff_payable` по фактическому режиму провайдера (503 «Ціни ще не підтверджено»), `is_demo` в `/local/tariffs/`, админка — подтверждение с аудитом, смена цены сбрасывает флаг, удаление запрещено, править может только superuser/admin; `launch_check` сообщает о неподтверждённых тарифах продвижения.
- Данные: `local_listings/0023` — цены 25/79/199 только поверх старых сидовых; `renew_30`=0 не применён (CheckConstraint `price > 0`, RENEW неактивен) — вопрос владельцу.
- Фискализация: `payments/fiscal.py`, `FISCAL_MODE=off`, вызов через `on_commit` после применения.
- Фронт: `PromoteModal` (sandbox-баннер по конфигу, «Оплата тимчасово недоступна», «Ціна орієнтовна», пустые тарифы, известные тексты 503), плашка статуса платежа с опросом; e2e `c2c-promotion.spec.ts` с тестовыми e2e-ключами (LiqPay не вызывается) на отдельном объявлении `[E2E] Mazda CX-5 promo`.
- Ревью безопасности: критичных нет, 2 «важно» (режим sandbox по провайдеру, блокировка строки объявления) и 6 желательных исправлены.
- Известное поведение: `/ua` берёт каталог через Next data cache (`revalidate: 60`, `lib/server-api.ts`), купленный ТОП появляется в каталоге с задержкой до 60 с (кабинет и API — сразу). Допустимо; `revalidateTag` после промо — отдельная задача при необходимости.

## Задача 4.6: сделки — гонки и правила переходов (2026-12-15)
- `deals/services.py`: `ALLOWED_TRANSITIONS` (confirmed/cancelled финальные), блокировки `select_for_update` в порядке «объявление → сделка» в propose/confirm/cancel; propose только по `active` или скрытому одобренному; confirm — 400 «Оголошення вже продано» при `sold` или существующей confirmed; прочие `proposed` отменяются (`cancel_reason=sold_to_other`), «Продано поза сайтом» отменяет открытые сделки (`sold_elsewhere`), уведомления типом `deal_cancelled`.
- Миграция `deals/0003`: поле `cancel_reason`, частичные `UniqueConstraint` (одна confirmed на объявление; listing+buyer среди неотменённых), data-шаг для дублей confirmed (`duplicate_fix`).
- `listing_id` в сериализаторе (мусор 400; чужое и несуществующее одинаково 404), админка только для чтения + экшен «Скасувати угоду» (право change), фронт `/me/deals` перечитывает список после ошибки.
- Ревью безопасности: «важно» (права экшена, перебор listing_id) и желательные (гонка ручного «Продано», тест гонки) исправлены. Тесты `deals` на Postgres (гонки) — 99 OK; мутации на каждое правило красные. E2E `c2c-deals.spec.ts` (3 сценария), сид: 3 объявления `LcDeal*` и диалоги.
- Владельцу: отзывы на сделки, отменённые как дубли (`duplicate_fix`), по-прежнему входят в рейтинг продавца — нужно ли исключать (рейтинг задача не меняла).

## Задача 4.4: поиск, фильтры, избранное, сохранённые поиски, индексы (2026-12-12)

- Каталог `/ua`: `LocalListingQuerySerializer` (числа, choices, `ordering` из белого списка, `price_currency` UAH/USD/EUR) — мусор → 400 `{"поле": [...]}` вместо 500; единая `apply_local_listing_filters` для каталога и сохранённых поисков (`_apply_filters` удалена). Цена: аннотация `price_uah` по последним курсам `get_exchange_rates()` (`Decimal`), границы переводятся в UAH, без курса — вне ценового фильтра и последним в сортировке (WARNING), в ответе `price_currency_rates_date`. **Отступление от 6.7:** фильтр и сортировка по живому курсу, а не по сохранённому `price_usd` (поле осталось в ответе); голый `price_min/max` теперь в UAH.
- Сохранённые поиски: `filters` валидируются тем же сериализатором (не dict, мусор, размер > `SAVED_SEARCH_MAX_FILTERS_BYTES` → 400, неизвестные ключи отбрасываются), лимит `SAVED_SEARCH_MAX_PER_USER`, пагинация, `GET /saved-searches/config/`; задача — по `moderated_at` (05-Q1/B7), с учётом `expires_at`, битый поиск пропускается с логом, `SAVED_SEARCH_MAX_ITEMS`, ошибка Telegram в лог.
- Избранное: входной сериализатор (мусор → 400, нет объекта → 404), добавить можно только активное неистёкшее (лот — по правилам каталога), иначе 404 без записи; `status/` без оракула существования; список с пагинацией, невидимое → `unavailable: true` без полей; DELETE по query-string; `CheckConstraint fav_exactly_one_target` (`favorites/0002` сначала удаляет нарушающие строки с логом — FK CASCADE, в норме их нет; reverse no-op); метрика `favorite_added`. Найдено e2e на PostgreSQL: `image_url` отдавал `ImageFieldFile` → 500 при объявлении с фото (старый баг, тест + фикс).
- Индексы: `local_listings/0021` `(status, -created_at)` и `mileage_km`, `listings/0007` `(channel, -created_at)`, `shipments/0003` `status`; `city` покрыт индексом FK, `ll_region_idx` совпадает с автоиндексом FK `region` (не удалялся). `EXPLAIN` на PostgreSQL 16, 50 001 строка: выдача по умолчанию и `ordering=-created_at` — `Index Scan using ll_status_created_idx` (Limit 20, без Sort); `mileage_max=1000` — `BitmapAnd(ll_mileage_idx, ll_status_idx)`; `price_max` — `ll_status_created_idx` + Filter по `CASE … price_uah` (индекс по `price` не используется, как и ожидалось; при проблеме на объёмах — хранимая колонка, 9.11).
- Фронт: `lib/labels.ts` (единые справочники, в фильтре все значения формы), фильтры синхронизируются с URL на «назад/вперёд», `page=abc` → 1, сокращённая пагинация по `count`, выбор валюты и «за курсом НБУ на <дата>», 400 → «Некоректні параметри фільтра» + «Скинути фільтри»; «Зберегти пошук» только при реальных фильтрах, текст частоты из `config/`; заглушка недоступного в `/me/favorites`. e2e `c2c-search-favorites.spec.ts` (13 тестов P33–P35); `seo.spec` sitemap-тест исключает весь диапазон id `lifecycle` (удалённый `LcDelete` пропадал из `my-listings`, но жил в кэше sitemap).
- Ревью безопасности: критичных нет, 1 «важно» (рассылка присылала истёкшие) и 3 недочёта исправлены; гонка лимита сохранённых поисков (count → insert) оставлена — риск низкий. `openapi.yaml` перегенерирован против PostgreSQL.
- Проверки: backend 3762 — падают только 2 известных Windows-теста; `makemigrations --check` чист; tsc и build чисты; полный e2e chromium 606 passed / 77 skipped / 1 failed (sitemap, исправлен и перепроверен прогоном `c2c-lifecycle` + `seo` + `c2c-search-favorites`).

## Задача 4.5b: жалобы и уведомления модерации (2026-12-12)

- `local_listings/moderation_notify.py`: новое `pending` (создание, существенная правка, фото) и новая жалоба — in-app модераторам (`moderate_locallisting`, superuser), Telegram — одной сводкой за `MODERATION_DIGEST_MINUTES` (15, 0 = сразу); всё через `on_commit`, ошибки в лог. Скрытие по жалобе — форма причины, `block_listing(source=report)`, владельцу in-app/Telegram/email с причиной (одно уведомление на объявление при нескольких жалобах), автору жалобы — `report_reviewed` без деталей.
- 05-Q15/C3: пустые `except` → `logger.exception`; 05-Q16: гонка двойной жалобы → 400; 05-Q18: `ban_reported_user` проверяет `moderate_locallisting`; у не-superuser форма жалобы в админке целиком readonly (статус — только actions). `PendingLocalListingProxy` перенесён в `models.py`; `reports/0003` (обратимая) даёт «Модератори»/«Адміністратори» view/change `Report`; `notifications/0010` — 4 типа.
- Тесты: 22 новых (`reports/tests.py`, `local_listings/tests_moderation_notify.py`), мутации красные. Ревью безопасности: 1 «важно» (редактируемая форма жалобы) и мелочи исправлены.
- Проверки: backend 3684 — только 2 известных Windows-теста; полный e2e chromium 594 passed / 77 skipped (миграции на PostgreSQL применились). Хвосты: шаблоны уведомлений 4.5b не засеяны в БД (работают запасные тексты `defaults.py`), 13-S11 и 05-Q20 отдельно не делались, `openapi.yaml` (нужен PostgreSQL, схема API не менялась).

## Задача 4.3b: жизненный цикл объявлений, фронт и Playwright (2026-12-12)

- Кабинет `/me/local-listings`: «Приховати»/«Показати знову», бесплатное «Продовжити безкоштовно» (по `can_renew`, платная модалка убрана), «Продано поза сайтом» с опросом «Де продали?» (варианты из API, «Пропустити»), плашка `blocked` с причиной без действий, удаление с подтверждением.
- `/local/[id]`: `force-dynamic`, сначала запрос с cookie владельца (`serverGetAuthed`, `no-store`), затем анонимный; плашка статуса только владельцу, модератору — «Перегляд модератора», `deleted` → 404, непубличные — `noindex`; страница «Продано»: без телефона/«Написати»/скарги, «Схожі оголошення», `noindex` только при `sold_noindex` (закрывает 10-Q8, 10-Q18).
- e2e: новый `c2c-lifecycle.spec.ts` (~13 тестов, роль `lifecycle` — отдельный `lifecycle@e2e.test` с 12 `[E2E] Lifecycle …`, чтобы не сдвигать списки других спеков); `seo.spec` sitemap-тест устойчив к кэшу sitemap (600 с) и параллельным мутациям — объявления `lifecycle` исключены, остальное сверяется с каталогом до и после.
- Найдено при прогоне: `e2e_cleanup` падал на `PROTECT` у `Deal`/`Report` (4.3a) — теперь удаляет сделки и жалобы e2e-объявлений первыми; `users/tests_e2e_seed.py` обновлён (7 пользователей, 16 объявлений, все статусы).
- Проверки: tsc, build, eslint чисты; полный e2e chromium 593 passed / 1 failed (sitemap-тест, исправлен и перепроверен прогоном `c2c-lifecycle` + `seo`); backend — только 2 известных Windows-теста. Ревью безопасности: критичных и важных нет, мелочи исправлены.
- Хвосты: сценарий «подано → схвалено → в каталоге» (P29) через UI не покрыт — нет e2e-модератора; `PromoteModal` ещё знает тип `renew` (бэкенд его не отдаёт).

## Задача 4.3a: жизненный цикл объявлений, бэкенд (2026-12-12)

- Статусы `blocked` (отдельно от `hidden`) и `deleted` (мягкое удаление), `Deal.listing`/`Report.listing` → `PROTECT`; срок идёт от одобрения (`approve_listing`), бесплатное продление `POST /local/listings/<pk>/renew/`, `GET /local/sold-where-options/`, опрос «Де продали?» (`SoldWhereOption`), `sold_at`/`sold_channel`/`sold_noindex` в detail, ремодерация active/expired/hidden и фото (B1, B2, B10, B11), `block_listing`/`unblock_listing` с аудитом и проверкой права в сервисе, бан пользователя → `blocked(user_ban)` с возвратом только своих, напоминания за N дней и в день окончания, RENEW деактивирован, статус в админке только для чтения.
- Решения: пороги и noindex-срок — поля `SiteSettings` (пусто = значение из .env); срок по умолчанию 60 (решение владельца); `moderated_at` пуст ⇔ контент не одобрен (на этом держится `hidden → active`); owner не правит и не меняет фото у `blocked` (иначе после разблокировки вернулся бы неодобренный контент); каталог пропускает `expires_at IS NULL` (staff-вставка).
- Не сделано (хвосты): email-канал напоминаний (`send_user_email` — 4.9, пока in-app + Telegram через шаблоны 4.7); `openapi.yaml` (нужен PostgreSQL); data-миграция «очистить `expires_at` у pending» намеренно пропущена (необратимо, функционально не нужна: срок перезаписывается при одобрении, pending в каталог не попадает); `sold_channel=on_site` в сервисе сделки — 4.6; кнопки блокировки в UI/жалобы — 4.5b; фронт и Playwright — 4.3b.
- Ревью безопасности (2 раунда): 3 «критично» (sold + правка публиковала непроверенный текст, hidden→sold без модерации, `confirm_deal` продавал blocked/deleted) и 4 «важно» (скрытие по жалобе через `block_listing(source=report)`, data-миграция `0020_backfill_moderation_marks` — обнуление `moderated_at` у неодобренного и hidden→blocked для модераторских скрытий/бана, `_unblock` → ACTIVE только при `moderated_at`) исправлены; мелочи (промо истёкшего, избранное чужих скрытых, `select_for_update` сделки) тоже. Тесты `tests_lifecycle.py` + `tests_lifecycle_security.py`.
- Проверки: backend 3662 — падают только 2 известных Windows-теста; полный e2e chromium 579 passed / 77 skipped. e2e `uploads.spec`/`photo-processing.spec` перенесены на pending-объявление Camry: правка фото active теперь отправляет на модерацию (B2) и ломала общий seed для `pii-leaks`.
- Data-миграция 0020 меняет данные необратимо (reverse = noop) — разрешено оркестратором в автономном режиме: прод-данных нет, C2C-подача закрыта флагом. Владельцу: перед включением ВОЛНЫ-2 на сервере с данными сделать бэкап до `migrate`.
- Хвосты → 4.3a-2/смежные: email-канал напоминаний (нет `send_user_email` из 4.9), `openapi.yaml` (нужен PostgreSQL), кнопки блокировки в админке и жалобы (4.5b), кэш `/local/[id]` revalidate 60 отдаёт снятое до минуты (10-Q18 → 4.3b).

## Задача 12.4: общий анонимный лимит SSR (2026-12-12)

- Дефект подтверждён тестом: при `NUM_PROXIES=1` запросы SSR без XFF делят счётчик `anon` по `REMOTE_ADDR` контейнера фронта (429 на 61-м). Плюс найдено: DRF `UserRateThrottle` для анонима тоже ключует по IP (300/час) - исключение сделано в обоих default-классах.
- `core/throttles.py`: `InternalSsrAnonRateThrottle`, `InternalSsrUserRateThrottle` (аноним с верным ключом не считается; залогиненный считается по user id), `hmac.compare_digest` по байтам, ключ < 32 символов исключения не даёт. `settings.INTERNAL_SSR_KEY` (в тестах обнулён), `launch_check`: пусто - предупреждение, < 32 - ошибка (значение в сообщения не попадает).
- Frontend: `internalHeaders()` в `lib/config.server.ts` (server-only), добавлен ко всем fetch к `INTERNAL_API_URL`; заголовок уходит только если `INTERNAL_API_URL` задан. nginx: `proxy_set_header X-Internal-SSR-Key "";` в `proxy-common.conf`. Compose (frontend), шаблоны env, README, LAUNCH_CHECKLIST.
- Тесты `core/tests_ssr_throttle.py` (30), мутации (compare, длина, user-ветка, nginx, классы в settings) красные. Backend core/pricing/users/content/landings 1199 OK; tsc и build чисты, ключа в `.next/static` нет.
- Ревью безопасности: 2 «важно» исправлены — лимит страниц в nginx (`zone=pages`, `NGINX_PAGES_RATE`, дефолт 10r/s, burst 60, статика `/_next/static|image` и файлы по расширению не лимитируются; в e2e-стеке 1000r/s) и `LocalListingListCreateView` на `InternalSsr*`; мелочи: вырезание заголовка в `/healthz` (`server-redirect`) с тестом, WARNING в `launch_check` при внешнем `INTERNAL_API_URL`, `monitoring_views` определяет SSR по ключу. `tests_ssr_throttle` — 46 тестов.
- Проверки: backend 3547 — падают только 2 известных Windows-теста `test_entrypoint_refuses_debug_*`; полный e2e chromium 579 passed / 77 skipped (nginx с новой зоной поднялся, SSR работает). Отдельного Playwright-теста на ключ нет (из браузера его не проверить — обход закрыт тестами Django и nginx-конфига).
- Владельцу на проде: задать `INTERNAL_SSR_KEY` (≥32 символа, одинаковый у backend и frontend) — пункт в `LAUNCH_CHECKLIST`; при необходимости подстроить `NGINX_PAGES_RATE`. Локальный `.env.e2e` дополнен случайным тестовым ключом.

## Задача 12.1: JSON-LD `Car`/`Offer` (2026-12-12)

- `frontend/lib/jsonld-core.ts`: `buildVehicleOfferLd`, `buildCarLd`, маппинг наличия (in_stock/active → InStock, sold → OutOfStock, in_transit → PreOrder), фильтр VIN (17 символов без I/O/Q); обёртки в `lib/jsonld.ts`; разметка на `/local/[id]`, `/listings/[id]`, `/prigon/[slug]`.
- Решения (приняты в сессии, записаны в файле задачи): лендинг — `Car` без `Offer` и цены (цена расчёта → 12.2, демо-ставки до 2.19); VIN только у retail-лота и только валидный; ПДн продавца, город/регион, `lot_number`, фото лотов не выводятся; `/local/[id]` вне active/sold или при выключенном C2C — 404 (как `generateMetadata`).
- Проверки: backend 3501 тест — падают только 2 известных Windows-теста `test_entrypoint_refuses_debug_*`; tsc и build чисты; `seo.spec` 65 passed / 7 skipped (тесты `/listings` пропущены: `LOTS_ENABLED=false` в ВОЛНЕ-1); мутации ядра ловятся. Ревью безопасности: критичных и важных нет.
- Хвосты (мелочи ревью): e2e wholesale-404 брать лот через `dealer`, а не `seller`; в `e2e_seed` VIN retail-лота 16 символов — позитивная ветка VIN только в unit; sold → OutOfStock на странице не покрыт e2e. Для e2e установлен Chromium Playwright (не был установлен).
## Задача 2.19: правило розмитнення готово к ответу брокера (2026-12-10)
- Новый флаг `CustomsCalcRule.customs_value_includes_auction_fees` (по умолчанию выкл. = прежние цифры): миграция `pricing/0014`, админка (поле и колонка), `DefaultRule`, `_RULE_FIELDS` → снимок `Calculation`; в `calculate_landed_cost` сборы аукциона добавляются в таможенную стоимость только при флаге (пошлина, ПДВ и база пенсионного «митна вартість» растут вместе с ней, логистика нет).
- Тесты `pricing/tests_correctness.py::BrokerRuleReadinessTests` (4): эталонные лоты GMC 2015 / Ford 2013 при offset 0 и 1 — коэффициент и акциз из ставки в снимке, разница = один год × ставка × об'єм/100; флаг вкл/выкл; сохранение в админке без «Звірено». Мутации (убрать учёт сборов, убрать поле из снимка, убрать offset) — тесты красные.
- Значения правила не менялись: `age_offset_years` и флаг сборов владелец ставит в админке по ответу брокера (LAUNCH_CHECKLIST, «Правило розмитнення»). Playwright из задачи не добавлялся: UI не менялся, акциз в форме уже согласован с API тестами 2.5/2.6.

## Задача 13.14: кабинет по флагам и ролям (2026-12-10) — код готов, e2e на стеке не гонялись, security-review ✓
- `lib/sections.ts`: в `SectionFlags` добавлены `shipmentsEnabled`, `b2bEnabled`; в `SectionUser` — `is_verified_dealer`. Плитки кабинета: `/me/shipments` (shipments), `/b2b` (b2b И verified dealer; admin-роль без верификации плитку не видит), `/dealers/apply` (dealers И залогиненный не-verified), `/me/favorites` только при `lots || c2cSocial`. `flagsFrom(c2c, lots, dealers, shipments, b2b)`, `flagsFromSettings` читает новые поля.
- Прокидка флагов: серверный `app/me/page.tsx` берёт `getSiteSettings()` (тот же кэш 60 с, что у layout; новых запросов из браузера нет) и передаёт пропс `modules` в клиентский `MeDashboard`. Файл `page.tsx` и `Footer.stories.tsx` (новые обязательные поля флагов) вне списка файлов задачи, правки минимальные.
- Серверные права не менялись: `requireModule`, `users/permissions.py`, API. UI только прячет.
- `EmptyState`: в кабинете пустых блоков нет (плитки статичны), новых секций не выдумывал.
- `orphans.spec.ts`: `/me/shipments` убран из allowlist («allowlist не устарел» зелёный), 5 unit на плитки; 24/24. Мутации: снять роль у `/b2b` -> красный, снять `shipmentsEnabled` -> 2 красных, откат.
- `roles.spec.ts`: 5 e2e (buyer/dealer; 404 на `/b2b` при выключенном модуле) + `test.fixme('13.14-B2B ...')` (позитив нужен стек с B2B_ENABLED=true).
- Security-review: критичных/важных нет; мелочи исправлены: favorites по c2cSocial, roles.spec без if, прямые заходы /me/shipments и /dealers/apply → 404; расхождение: плитка /b2b скрыта от admin-роли без верификации, а страница/API admin пускают — вопрос владельцу.
- e2e на стеке (2026-12-10, chromium, 14 спек: roles, cabinet, orphans, legal, trust, texts, home, register, trust-pages, landing, module-flags, mobile, mobile-action-bar, test-1): 142 passed, 1 failed -> исправлен тест: прямой заход `/me/shipments` даёт HTTP 200 со страницей 404 (стрим из `app/me/loading.tsx`, как в `module-flags.spec`), проверка по заголовку «Сторінку не знайдено»; повтор roles+cabinet+module-flags: 40 passed, 0 failed, 6 fixme.
- Не проверено: плитки глазами; позитив `/b2b` для дилера (нужен стек с B2B_ENABLED=true); firefox/webkit.

---

## Задача 13.13: футер колонками (2026-12-10) ✓
- `lib/sections.ts`: у пункта поля `footerColumn` (`buyers|sellers|dealers|company`) и `footerOrder`; `footerColumns(sections)` отдаёт непустые колонки; флаг `dealersEnabled` (`flagsFrom(..., dealers = false)`, `flagsFromSettings`). Новые пункты подвала: «Калькулятор» (всегда), «Каталог Україна» (c2c), `/sell` «Подати оголошення» (c2c, как в sitemap), `/dealers/apply` «Стати дилером» (`dealers_enabled`). Тексты подписей — `lib/labels.ts`.
- `components/layout/FooterView.tsx` (презентационный, для Storybook) + `Footer.tsx` (данные). Колонки: Покупцям (Пригон, Калькулятор, Каталог, Як працює, FAQ) / Продавцям / Дилерам / Компанія (Про нас + реквизиты, строки только непустые; testid `footer-requisites` сохранён) / Telegram (бот, канал в `MetricClickZone telegram_click`). Юр. ссылки — нижней строкой; на < sm колонки в один столбец. testid: `footer-link-<id>` (старые `footer-link-prigon`/`-about` те же), `footer-col-<id>`, `footer-telegram-bot|channel`.
- Решение: страница «Правила» отдельной нет; `/rules` («Правила розміщення») остался в юр. строке (e2e требует ровно одну ссылку). Telegram убран из строки реквизитов в колонку (legal.spec обновлён).
- `orphans.spec.ts`: `/sell` и `/dealers/apply` убраны из allowlist («allowlist не устарел» зелёный), 5 unit на `footerColumns`; 19/19. Мутация: `dealersEnabled` -> `() => true` -> 4 красных, откат.
- e2e на стеке (2026-12-10, `scripts/e2e-run.sh`, chromium): legal, trust, texts, home, register, trust-pages, landing, module-flags, orphans, cabinet, mobile, mobile-action-bar — 125 passed, 0 failed, 13 skipped (все `test.fixme` с ID, к 13.11/13.13 не относятся). Тест клика Telegram молча пропускался (в `e2e_seed` нет бота) — переделан: бот, иначе засеянный канал; без обоих — `fixme 13.13-TG`; повторный прогон trust+legal: 26 passed, тест telegram_click ok.
- Не проверено: подвал глазами на десктопе и мобильном, a11y/контраст stories (только build-storybook); остальные браузеры (firefox/webkit) и `@mobile`-проекты не гонялись.

---

## Задача 13.11: единые «видимые разделы» и тест на сирот (2026-12-10) — код готов, e2e на стеке не гонялся
- `frontend/lib/sections.ts`: чистая `visibleSections(flags, user, content)` + `sectionsFor(sections, place)`; модель: id, href, label, места (`header|mobile|footer|home|cabinet`), условия (`c2cEnabled`, `c2cSocial`, `lotsEnabled`, роль, лендинги / ImportStep+FaqItem / about_text). При `lots_enabled` появился «Лоти» -> `/listings` в шапке и бургере.
- Подключено: `Header` (+ `MobileNav` получает те же ссылки; `getNavLinks` удалён), `Footer`, `app/page.tsx` (карточка каталога, «Детальніше»), `MeDashboard` (плитки). Тексты, порядок, классы, testid не менялись. `app/layout.tsx` (вне списка файлов задачи) передаёт в `Header` проп `lotsEnabled` из `getSiteSettings()`, иначе клиентской шапке негде взять флаг.
- Не перенесено на модель (поведение не менять): hero и CTA «Порахувати»/«Калькулятор» (безусловные), юр. ссылки футера, колокольчики и счётчики шапки (`c2c.social`), `importHref` карточки «Імпорт» (логика с якорем), `PopularModels`.
- `e2e/orphans.spec.ts` (14 unit-тестов без браузера: `--project=chromium --no-deps`): сироты по исходникам (`href`, `router.push`, `redirect`, `href` из sections.ts; ссылка из собственного файла страницы не считается) + allowlist с причинами + проверка, что allowlist не устарел; `visibleSections` по каждому флагу/роли/месту. Известные сироты в allowlist: `/sell` (13.12/13.13), `/dealers/apply` и `/me/shipments` (13.14), письма `/verify-email`, `/password-reset/confirm`.
- Проверено: eslint 0 errors (34 warnings старые), `tsc --noEmit` чисто, `next build --webpack` ок (turbopack через junction на node_modules не работает), orphans.spec 14/14; мутации: ссылка `/about` убрана -> красный; условие `lots` инвертировано -> красный; оба откатаны.
- e2e на стеке: `module-flags`, `home`, `cabinet` и др. — зелёные (прогон в разделе 13.13); `test-1.spec.ts` не гонялся. Не проверено: «Лоти» в шапке при `lots_enabled` в браузере не смотрели; `module-flags.spec.ts` не дополнен кейсом про «Лоти» (покрыто unit).

---

## Задачи 13.7–13.9 (2026-11-29) — код готов, e2e не запускались
- 13.7: в блоке шагов «Детальніше» -> `/how-it-works` только при опубликованных `ImportStep` (метрика `home_cta_steps`); H2 «Пригон авто з аукціонів США: як це працює» и «Скільки коштує розмитнення авто з США: що входить у розрахунок» (без Copart/IAAI, решение 11.1); default description в `layout.tsx` без «маркетплейс».
- 13.8: карточка каталога: C2C on -> `/ua`; off и есть `telegram_bot_username` -> ссылка на бота (`telegram_click`); бота нет -> карточки нет. Зоны метрик `home_cta_directions` теперь на отдельных карточках (без двойного счёта).
- 13.9: `/sell` (выгоды, 3 шага, срок из `listing_moderation_hours`, CTA `/local/new` только при posting on, иначе бот или без блока); в sitemap при C2C. Вариант «через менеджера» — после 13.15.

## Задачи 13.2–13.6 (2026-11-29) — код готов, e2e не запускались

- 13.2: `Калькулятор` убран из `getNavLinks` (десктоп), в бургере — отдельный пункт; `home.spec.ts` (1 видимая ссылка на 1280 px), `test-1.spec.ts` обновлён.
- 13.3: карточка «Імпорт» -> `/prigon` / `/how-it-works` / `#how-heading`; «Відкрити калькулятор» — текстовая ссылка (в `main` <= 2 ссылок).
- 13.4: фраза про трекинг только при `settings.shipments_enabled`; тест в `module-flags.spec.ts`.
- 13.5: «Тестові тарифи» убраны из hero и футера; на лендинге у цифр — `demo_banner.text` из админки (`getDemoNoteText`), запасная фраза «Розрахунок орієнтовний; точну суму підтвердить менеджер». Дефолт `DEFAULT_DEMO_BANNER_TEXT` в бэкенде не менялся.
- 13.6: шапка без `flex-wrap`; «Увійти/Реєстрація» и иконки сповіщень/повідомлень на < sm — в бургере (с счётчиком); `@mobile` тесты 360/375.
- Проверки: eslint 0 errors; tsc — только известный шум (TS2307, stories).

---

## Задача 13.1: Метрики «до» для главной (2026-11-29) — код готов

- `metrics`: ключи `home_visit`, `home_cta_{hero,directions,models,cost,steps}`, `telegram_click` (миграция 0004), все в `PUBLIC_KEYS`. Недельный отчёт: «Візити головної», `головна: заявка / візит` (при 0 визитов «—»), блок «Кліки на головній».
- Фронт: `HomeVisitTracker` (один POST на вкладку), `MetricClickZone` (обёртка `display: contents`, считает только клики по `<a>`) вокруг hero, направлений, моделей, блока стоимости и ссылок Telegram в `Footer`. `home_cta_steps` в whitelist есть, но в блоке «Як це працює» ссылок нет — не подключён.
- Тесты: `manage.py test metrics` 82 OK; мутация (убран `HOME_VISIT` из `PUBLIC_KEYS`) -> 2 красных, откат. `metrics.spec.ts` расширен (не запускался).
- **Окно «до»: дата начала фиксируется при выкатке на прод (прода пока нет) — вписать сюда: ____. Две недели без видимых правок главной.**

---

## Передача 2026-11-22

- PR #73 слит в `main`; PR #74 (редизайн) слит в `roadmap-2-16b`, но не в `main` — нужен PR `roadmap-2-16b` → `main` (сливает владелец).
- Dev-стек: `C2C_PUBLIC_POSTING_ENABLED=true` в dev-`.env`, 10 `[DEMO]` объявлений (`seed_demo_listings`), фронт пересобран из PR #74.
- Открытые вопросы владельцу: 11.1 (5 вопросов), 2.19, 2.20, 10.11, 10.14, 10.27 (предложения в ANSWERS/чат), дизельный гибрид и PHEV.
- Не разбиралось: контейнер `backup` в dev unhealthy. Диск C почти полный — сжать vhdx Docker.
- Добавлен этап 12 (AEO, `ROADMAP.md`). Следующий шаг: этап 12 или ответы по 11.1.

## Задача 11.16: палитра «Графіт і лайм» (2026-11-21)

- `frontend/app/globals.css`: токены light и `.dark` в гамме графит/лайм, новый `--link` (#3F6212, `text-link`); ссылки-текст на токенах переведены с `text-primary` на `text-link` (20 файлов), hero главной — плоский `bg-header`. Контраст пересчитан скриптом, таблица и раздел «Палітра Графіт і лайм» в `docs/design/DESIGN_SYSTEM.md`; непрошедших нет. e2e `home.spec.ts`: `not.toHaveClass(/bg-accent/)`. Коммит e8d8c09.
- Контраст после смены фона: `text-slate-500` → `text-muted-foreground` (39 файлов, axe ронял 9 страниц) — 6cfefef.
- Остаток хардкода переведён на токены (54 файла, ~760 вхождений: публичные и auth-страницы, кабинет `/me`, объявления, брокерские заявки, формы). Остался 0. Звёзды рейтинга — графит ★/☆ (жёлтый на белом не проходил контраст). e2e `c2c-submission-limits`: `/text-destructive/`. Тёмную тему теперь можно включать после axe-прогона в `.dark`.

## Задача 11.15: Storybook и визуальные тесты (2026-11-21)

- Совместимость подтверждена: `storybook`, `@storybook/nextjs-vite`, `@storybook/addon-a11y`, `@storybook/addon-docs` 10.6.8 и `vite` 8.3.8 (exact, devDependencies) с Next 16.4.6, React 19.3.1, Tailwind 4. `build-storybook` проходит, 8 проверенных stories (в т.ч. LeadForm, CalcBreakdown, Sheet) рендерятся без ошибок и без сетевых запросов.
- Конфиг: `frontend/.storybook/{main,preview}.ts` (кэш Vite в `node_modules/.cache`, т.е. на диске D). `preview.ts` подключает `app/globals.css`, глобально подменяет `fetch` фейком (`stories/fixtures/site.ts`), `parameters.a11y.test = 'error'`. Шрифт Manrope (next/font/google) в Storybook не подключён: нужна сеть при сборке, работает fallback `--font-sans` (system-ui); метрики текста чуть отличаются от сайта. Нарушения a11y как ошибки сработают при прогоне через vitest-аддон (не ставили); сейчас они видны в панели a11y.
- Stories: 11 `components/shadcn/*` (button, badge, card, input, label, select, separator, sheet, skeleton, tabs, textarea), `local/LocalListingCard`, `calculator/CalcBreakdown`, `leads/LeadForm`, `ui/EmptyState`, `ui/ErrorState`. Фикстуры без ПДн: `frontend/stories/fixtures/`.
- Скрипты `npm run storybook` / `build-storybook`; `storybook-static/` в `.gitignore` и `globalIgnores` eslint. CI: шаг «Build Storybook» в frontend-джобе (сборка ~8 с).
- Замеры: `node_modules` 558 591 КБ -> 656 408 КБ (+~98 МБ); `build-storybook` ~8 с локально; `next build` ~15 с. Время скриншот-прогона в CI пока не замерено (снимков нет).
- Визуальные тесты: `e2e/visual.spec.ts` (главная, /calculator, /ua; Chromium, `maxDiffPixelRatio` 0.02, маски карточек/дат) оформлен как `test.fixme('11.15-VIS → ...')`: базовые снимки с Windows не коммитим (иной рендер, CI на Linux покраснеет). Как снять: убрать `.fixme`, на Linux (CI или контейнер `mcr.microsoft.com/playwright`) со стеком e2e по CLAUDE.md выполнить `npx playwright test visual.spec.ts --project=chromium --update-snapshots`, закоммитить `e2e/visual.spec.ts-snapshots/*-chromium-linux.png`; затем два прогона подряд и проверка мутацией (цвет кнопки). Лендинг, карточка и форма заявки в снимки не включены (нужны сид-данные) - добавить при съёмке.
- Не проверено: `npm audit` без `--omit=dev` показывает 11 moderate (minimatch в dev-цепочке Storybook); CI проверяет `--omit=dev` (0).

## Задача 11.14b: каталог /ua, карточка объявления, форма заявки (2026-11-21)

- `/ua`: карточки на `Card` (фото 4:3 без CLS, цена крупно, параметры с иконками lucide), фильтры на `Card`/`Input`/`Button` (нативные `select` сохранены), пагинация и пустые/ошибочные состояния на токенах. Карточка `/local/[id]`: галерея, цена 4xl, характеристики сеткой `dl` с иконками, блок продавца и контактов, кнопки на `Button`. `LeadForm`/`LeadSuccess` на `Input`/`Label`/`Textarea`/`Button`, ошибки с иконкой и текстом. Общие `ui/*` (Badge, EmptyState, ErrorState, Skeleton, Modal, ConfirmDialog, FlashMessage, CookieBanner/Settings/SettingsLink, MobileActionBar, FallbackContact, EmailNotVerified) и вспомогательные (SaveSearch, WriteSeller, Report, Heart, ScamWarning, SellerBlock, GuestPhoneReveal, CityAutocomplete) на токенах. Общие классы полей: `components/local/field-classes.ts`.
- Исправлено: `EmptyState` давал контраст ~2.9:1 (`text-slate-400`) -> `text-muted-foreground`.
- UX-правки: «+ Подати оголошення» -> иконка Plus; эмодзи (🚗, 🔍, ✅, ⚠, ▲▼) -> иконки lucide; сердечко и кнопка закрытия Modal/Flash — lucide; кнопки «Поскаржитися»/«Написати продавцю» с иконкой; текст рейтинга-звёзд заменён иконкой Star + число.
- Тёмная тема НЕ включена: остаётся 53 файла с `slate/blue/gray` (было 80 до 11.14): страницы `/listings`, `/me/*`, `/login`, `/register`, `/local/new|edit`, юр. страницы, `/about`, `/b2b`, брокерские `leads/*`, `LocalListingForm`, `PromoteModal`, `PhotoUploadBlock` и др. Список и решение — в `docs/design/DESIGN_SYSTEM.md`.
- Проверки: lint 0 errors (34 прежних предупреждения), `tsc --noEmit` чисто, `npm run build` ок. Playwright не запускался (прогонит оркестратор).

## Задача 11.14a: редизайн главной, лендинга, калькулятора (2026-11-21)

- Главная, `/prigon` и `/prigon/[slug]`, калькулятор переведены на токены и `Card`/`Button`/`Input`/`Label`/`Badge`/`Skeleton`, иконки lucide. Общие `LeadCta`, `DemoBanner`, `CalcNotes`, `Spinner`, `Breadcrumbs` тоже на токенах. Тексты, testid, aria, h1, JSON-LD, метаданные не менялись; `<select>` калькулятора остался нативным (e2e `selectOption`).
- UX-правки: эмодзи-флаги -> иконки lucide; ⚠ в демо-баннере -> иконка; в итоге калькулятора добавлен бейдж «Орієнтовно» при `is_estimate`.
- Проверки: lint 0 errors, tsc чисто; `npm run build` собирает страницы, но падает на проверке версии Next (16.4.4, SecurityFatalError) — не из-за кода. e2e не запускался (после 11.14b).

## Задача 11.13: дизайн-система (2026-11-21)

- shadcn/ui (`frontend/components.json`, алиас `ui` -> `@/components/shadcn`): 11 компонентов, `cn` в `lib/utils.ts`; `components/ui/` не тронут. Правки сгенерированного: `min-h-*` вместо `h-*`, сплошной `ring-ring`.
- Токены OKLCH в `app/globals.css` (`:root`, `.dark` не включена, `color-scheme: light`), Manrope через `next/font/google` (latin+cyrillic, `--font-sans`), lucide-react со `strokeWidth` 2 (`ICON_STROKE`). Header/Footer/MobileNav на токенах; старые `--bg/--surface/...` удалены (использований не было). Фокус 10.28 через `--ring`, `forced-colors`, светлая обводка на тёмных блоках.
- Контраст посчитан скриптом, пары и значения в `docs/design/DESIGN_SYSTEM.md`, непрошедших нет. Зависимости зафиксированы точно.
- Проверки: `npm run lint` 0 ошибок (34 прежних предупреждения), `tsc --noEmit` чисто, `npm run build` ок (с `NEXT_PUBLIC_API_URL`/`SITE_URL`). Ручной просмотр в браузере и Playwright — в 11.14.

---

## Решения владельца и правки 2026-11-20

- Решения владельца записаны в `docs/ANSWERS.md` (этап 10) и `docs/LAUNCH_CHECKLIST.md`.
- 10.21 закрыта (`0a076e6`).
- Акциз гибрида по пп. 215.3.5-1 ПКУ (формула ДВС, миграция `pricing/0013`) и полная сумма с растаможкой брокеру в Telegram/письме/списке (`7545dfa`).
- Удаление фото `rejected`/`sold` через `LOCAL_LISTING_PHOTO_PURGE_DAYS` (30): ежедневная задача `purge_closed_listing_photos`, команда `purge_listing_photos` (dry-run, `--apply`); правка отклонённого объявления без фото даёт 400 «Завантажте фото заново». Правки не закоммичены на момент записи.
- Открытые вопросы брокеру: дизельный гибрид (модель не различает тип ДВС), PHEV считается как электромобиль, а по закону, вероятно, по формуле ДВС (LAUNCH_CHECKLIST 4.1).

## Демо-объявления C2C (2026-11-20) ✓

- `python manage.py seed_demo_listings --photos-dir PATH [--clear]`: 10 объявлений `[DEMO]` от `demo-seller@demo.test` (подтверждённый телефон, случайный пароль), по 2 фото через `sanitize_image`/`make_thumbnail`. Только при `DEMO_SEED_ALLOWED=true`; повтор не плодит дубли; `--clear` удаляет только `[DEMO]`. Фото (Wikimedia Commons, CC BY-SA) в репо не лежат. Тесты: `local_listings/tests_demo_seed.py`.

## Задача 10.21 — уборка (2026-11-20) ✓

- Удалён `nginx/nginx.conf` (не подключён ни одним compose/CI/скриптом; решение владельца); комментарий в `core/uploads.py` указывает на `nginx/templates/locations.conf.template`. `nginx;C` в репозитории и рабочей папке не найден; `kompas.html` оставлен (личный файл, не в git: `.git/info/exclude`, `.dockerignore`) — решение за владельцем.
- В `docs/archive/` (+ README) перенесены `00_AUDIT`, `AUDIT_SUMMARY`, `PRODUCTION_ROADMAP`, `EC2_CREDITS_ROADMAP`, `prompts/01`, `prompts/02`; ссылки в ARCHITECTURE, ROADMAP, audit/STATUS, DEPLOY_EC2_CHECKLIST поправлены. `docs/audit/*` не переносились: на них ссылаются ~90 задач.
- `.env.example`: в начале блок «Мінімум для запуску» (имена из `REQUIRED_VARS`, без дублей).

## Задача 10.25 — подача объявления: вход, кнопка и срок, телефон, капча (2026-11-20) ✓

- `/login` и `/register` с `next=/local/new`: пояснение «Щоб подати оголошення, увійдіть або зареєструйтесь. Реєстрація безкоштовна.» (`ListingSubmitNotice`), `next` сохраняется в ссылках вход↔регистрация.
- Форма: кнопка «Надіслати на модерацію», срок из `SiteSettings.listing_moderation_hours` (миграция 0006, AddField; пусто — срока нет), подсказка телефона про подтверждённый Telegram и `/unlink`, фокус на первую ошибку.
- Нижняя панель карточки: «Подзвонити» у гостя ставит фокус на блок капчи. `/sellers/[id]` проверена: ПДн нет, 404 API; добавлена в axe (`a11y.spec.ts`).
- Схема API: `site-settings` + `listing_moderation_hours` (`openapi.yaml` не регенерирован, нужен PostgreSQL). Playwright не запускался.

## Задача 10.24 — каталог /ua на мобильном (2026-11-20) ✓

- `LocalListingFilters`: до 768 px свёрнут за кнопкой «Фільтри (N)» (`aria-expanded`), счётчик — `countActiveFilters` (`lib/local-filters.ts`, без `page`/`ordering`). Карточка: «≈ $N» по `price_usd` (`formatUsd`, не для USD). Пустой результат — `EmptyState` + «Скинути фільтри» (только при фильтрах) + «Порахувати пригон з США».
- API: `price_usd` в списке/детали/кабинете (только чтение); `openapi.yaml` правлен вручную (3 схемы) — перегенерировать против PostgreSQL. Сид: `[E2E] Renault Duster` в UAH с `price_usd`. Тест `local_listings/tests_price_usd.py`; e2e `catalog-mobile.spec.ts` написан, не запускался.

## Задача 10.23 — телефон объявления = подтверждённый номер, /unlink сбрасывает (2026-11-20) ✓

- `local_listings/phone.py`: create/PATCH подставляют `verified_phone` владельца (клиентский игнорируется; модератор правит с номером владельца); без номера уход в `pending` -> 400 с подсказкой. Исключения: staff (засев) и `PHONE_VERIFICATION_REQUIRED=false`.
- Показ (`/contact/`, кабинет): только подтверждённый номер, иначе `null`; журнал показов и троттлинг не менялись. `unlink_telegram` (сайт, `/unlink`, блокировка бота) сбрасывает `verified_phone`/`phone_verified_at`; данные объявлений остаются.
- Ревью: `launch_check` ERROR при `C2C_ENABLED=true` и `PHONE_VERIFICATION_REQUIRED=false` (пункт 18a чек-листа); перепривязка Telegram A->B сбрасывает подтверждение телефона; исключение из требования - только admin/суперпользователь (модератор и брокер с `is_staff` не исключены; e2e-сид пишет объявления в БД напрямую, API подачи не использует). В e2e-сиде у объявлений seller теперь показывается его подтверждённый номер, комментарий в `mobile-action-bar.spec.ts` про +380671112233 устарел.
- Форма `LocalListingForm`: поле только для чтения при подтверждённом номере. Миграций нет; схема API по полям не менялась. Тесты `local_listings/tests_verified_phone.py`.

## Задача 10.22 — сохранённые поиски: filters, устойчивая рассылка, без потерь (2026-11-20) ✓

- `local_listings/filters.py`: `apply_listing_filters` (тело фильтра каталога, поведение прежнее) и `clean_filter_params` (белый список ключей, `_int`/`_decimal`, choices, NUL); сериализатор использует его для POST/PATCH (400). Старые битые записи не удаляются: рассылка пропускает их с WARNING (id).
- `saved_searches/tasks.py`: отбор по `Coalesce(moderated_at, created_at)`; 10 отдельных уведомлений + одно «і ще N» со ссылкой `/local?<filters>`; курсор `last_notified_at` = дата публикации самого нового учтённого (потерь между запусками нет); сбой одной записи не обрывает цикл. Миграций нет, схема API не менялась.
- `saved_searches/tests.py` (17 тестов), мутации проверены. Ограничение: повторное одобрение после правки обновляет `moderated_at`, поиск может прислать объявление ещё раз.

## Задача 10.20 (часть) — launch_check требует BACKUP_HEARTBEAT_URL (2026-11-20) ◐

- `core/launch.py`: `BACKUP_HEARTBEAT_URL` (источник env, как у соседей) в `REQUIRED_VARS`; пусто/заглушка = ERROR с подсказкой, `http://` = ERROR, `https://` = OK. В вывод идёт только хост, не путь (там может быть токен). Settings не менялись: переменную читает только `backup.sh`.
- Тесты `BackupHeartbeatTests` (пусто, http, https без полного URL); три мутации дают красные тесты. Осталось по 10.20: алерт на срок TLS после домена.

## Задача 10.30 — ревью безопасности, исправления «желательно» (2026-11-20) ✓

- Аудит `security-reviewer`: критичного и важного нет; IDOR заявок/брокера, `/media/`+`private_media`, импорт КАТОТТГ, Telegram-группа, XSS `/sellers/[id]`, `safeNext` — все «ок».
- Тест 409 для чужого брокера на `/qualification/`; `import_katottg`: не-UTF-8 и длинный `region_name` -> `CommandError` (со строкой); `_journal_safe`: ссылки/ники -> «не вказано», телефон = 7+ цифр с разделителями («Mazda 3 2019» проходит; старый тест `1 2 3 4 5` заменён на 7 цифр, `</b>` в городе теперь тоже «не вказано» из-за `/`).
- `e2e/safe-next.spec.ts` (4 вредных `next`) не запускался. Решения владельца (удалить `nginx/nginx.conf`; фото при `rejected`/`archived`) — в LAUNCH_CHECKLIST. Мутации проверены, ruff/tsc/lint чисто.

## Задача 10.29 — советы «як перевірити авто», аудит ссылок на закрытые разделы (2026-11-20) ✓

- `SiteSettings.listing_check_tips` (миграция 0005, AddField; админка «Довіра»; белый список API). Компонент `ListingCheckTips` на карточке C2C: блок только при непустом поле; под ним `PartnerVinLink` (виден лишь при заданном `CARVERTICAL_PARTNER_URL`), `/vin-check` не открывался. `[E2E]` советы в `e2e_seed`.
- Аудит: шапка, бургер, подвал, sitemap, robots, JSON-LD и бот уже закрыты флагами; бот при `LOTS_ENABLED=false` не даёт ссылок. Исправлено: `/me/leads` «Переглянути лот» только при `lots_enabled`.
- Тесты: Django (site_settings +4, бот +2, мутации проверены); `e2e/check-tips.spec.ts` не запускался. Схема API изменилась (новое поле) — **openapi.yaml перегенерирует оркестратор**.

## Задача 10.28 — axe на всех публичных страницах, ошибки регистрации у полей (2026-11-20) ✓

- `e2e/a11y.spec.ts`: одна таблица `PUBLIC_PAGES` (17 страниц: главная, калькулятор, how-it-works, /prigon и лендинг `e2e-toyota-camry`, about, privacy/terms/rules/refund/cookies, /ua, карточка C2C, login, register, password-reset, 404), порог 0 serious/critical. Отдельной `/faq` нет (FAQ внутри how-it-works).
- Контраст: подпись «Останнє оновлення» на юр. страницах `slate-400` -> `slate-500` (`LegalPage.tsx`); остальные цвета юр. страниц (`slate-500+`, `blue-600`) проходят 4.5:1.
- Регистрация: `lib/form-errors.ts` (`splitFieldErrors`, `focusFirstInvalid`); 400 по `first_name/email/phone/password/password2` -> текст у поля, `aria-invalid`, `aria-describedby`, фокус на первом; остальное (капча, detail) — общий alert, тексты прежние. `autocomplete` given-name/email/tel/new-password, `inputmode`, `text-base`. Login и password-reset: `autocomplete`/`inputmode`/16px.
- e2e (не запускались): 2 теста в `register.spec.ts` (email занят -> фокус/aria; атрибуты и 16px); axe-таблица. Backend не менялся. tsc и lint чисто (0 errors).

## Задача 10.12 — LeadForm: два шага, фокус на ошибке (2026-11-20) ✓

- Шаг 1: имя, телефон, способ связи (+ник), согласия, кнопка «Надіслати». Шаг 2 — блок «Додати деталі (необов'язково)» (`aria-expanded`, `hidden`): email, бюджет, «коли», місто, коментар. Одна заявка, один `Idempotency-Key`, события 10.15 без изменений. Серверные поля уже необязательны, backend не менялся.
- `components/leads/LeadCta.tsx`: кнопка «Залишити заявку» у итога `CalcBreakdown` и (десктоп) на лендинге: скролл + фокус на `#lead-name`, ничего не отправляет.
- Кнопка отправки остаётся неактивной только по техническим причинам (нет согласия партнёру, нет данных партнёра, капча не готова); причина — видимый `lead-submit-hint`, связан `aria-describedby`. Ошибки имени/телефона/согласия показываются по клику.
- Первая ошибка (клиентская и серверная 400): `aria-invalid` на всех полях, фокус + `scrollIntoView`; ошибка в шаге 2 раскрывает блок. Поля 16px (`text-base`), `autocomplete` name/tel/email/address-level2, `inputmode` tel/email/decimal.
- e2e (не запускались): `lead.spec.ts` (+4 теста и `@mobile` font-size), правки `lead.spec`/`analytics.spec`. Проверки: tsc, lint (0 errors, 33 прежних warnings), ruff.

## Задача 10.17 — удобство калькулятора (2026-11-20) ✓

- Форма `/calculator`: цена, объём и год пустые с `placeholder` («Наприклад, …»), без `EXAMPLE`; `noValidate` + `validateForm` (украинские тексты как на сервере, фокус на первом ошибочном поле). Для электро/PHEV объём не обязателен, нужна батарея.
- Сервер: `engine_cc` необязателен в сериализаторе (для ДВС/hybrid без него или 0 — 400 «Вкажіть об'єм двигуна (см³).»), украинские `error_messages` цены, года, топлива. Схема API изменилась (`engine_cc` не required) — **openapi.yaml перегенерирует оркестратор**.
- Названия: `auction_location_uk`, `us_port_uk` (`UsLandRoute`), `us_port_uk`, `eu_port_uk` (`OceanFreightRate`), миграция 0012 (AddField). `seed_rates` заполняет только пустые и только однозначные (Х'юстон, Балтімор, Нью-Джерсі, Клайпеда, Гданськ, Каліфорнія…); `general` остаётся «General».
- Деньги: `lib/format.ts` (`formatNumber/formatUsd/formatUah`, `uk-UA`) в `CalcBreakdown`, `LandingCalc` (0 знаков, как раньше), карточках брокера, `/me/calculations`, `/me/leads`.
- Гибрид: сид HEV — одна строка 5 €/100 см³ на любой объём (у бензина порог 3000); вопрос владельцу в LAUNCH_CHECKLIST. Задача 9.51 про сборы аукционов, не про акциз.
- e2e: хелпер `e2e/helpers/calc-form.ts`, вставлен в 15 спеков; новый блок в `calculator-config.spec.ts`; `landing.spec.ts` ждёт пустое поле. Не запускались.
- Проверки: `test pricing landings` 398 OK, `makemigrations --check`, ruff, tsc, lint (0 errors) чисто.

## Задача 10.18 — шапка и мобильные мелочи (2026-11-20) ✓

- Шапка: primary-кнопка «Порахувати» (`data-testid="header-primary-cta"`) -> `/calculator`; «Реєстрація» — обычная ссылка рядом с «Увійти» (в бургере и так была ссылкой).
- Зоны нажатия `min-h-11` (44 px): шапка, бургер (`w-11 h-11`), пункты меню, ссылки подвала и кнопка cookie, пагинация `/ua`.
- `lib/plural.ts`: `pluralUk` (`Intl.PluralRules('uk')`) и `listingsCount`; применено в `LocalCatalogGrid`. Остальные места («Активних оголошень: N») — родительный после двоеточия, склонение не нужно. Unit-тестов фронта в проекте нет; helper проверен в node (1 one, 2 few, 5 many, 21 one).
- Названия: «Каталог Україна» (`CATALOG_LABEL`) вместо «Оголошення по Україні» в подвале, заглушке, главной, OG-карточке; услуга — `LANDING_INDEX_LABEL`/`SERVICE_LABEL` в заголовках `/prigon`. e2e-строки обновлены.
- Подвал: реквизиты — `<ul>` с разделителем только между существующими пунктами.
- Демо-баннеры НЕ убраны (решение владельца, после 2.19): места — LAUNCH_CHECKLIST 34a. Playwright написан, не запускался.

## Задача 10.16 — устойчивость API (2026-11-20) ✓

- `core.middleware.NulByteQueryMiddleware`: NUL (`%00`/` `) в query любого запроса -> 400 (PG такое роняет в 500; SQLite нет, тест на уровне кода).
- `core/throttles.py` `FailOpenScopedRateThrottle` на заявке и калькуляторе: кэш недоступен -> запрос пропущен, `warning` без ПДн, алерт владельцу раз в час на контейнер (файл-маркер в tmp, не Redis). Решение оркестратора, допущение в LAUNCH_CHECKLIST «Redis».
- Ревью: `cache_errors()` ловит и `django_redis.ConnectionInterrupted` (в проде DefaultClient кидает его, а не redis-ошибку); капча без Redis -> 503 вместо 500 (не fail-open, фронт показывает запасной контакт). Осталось: NUL в пути URL и теле запроса не обрабатывается (только query); алертов до числа контейнеров в час.
- Фронт: `serverGet` с `AbortSignal.timeout(5 с)`; fetch с `signal` Next не мемоизует, поэтому дедуп через `React.cache`; `getSiteSettings` с единым revalidate. Клиент: `lib/site-settings-client.ts` (один запрос, TTL 60 с, `force` для повтора).
- Тесты: `core/tests_api_resilience.py`, `leads/tests_resilience.py`, `pricing/tests_resilience.py`; мутации красные. Playwright (один запрос на /calculator) написан, не запускался. openapi.yaml не менялся.

## Задача 10.19 — запасной получатель заявок (2026-11-20) ✓

- `LeadNotificationSettings.backup_telegram_chat_id` (тот же валидатор, миграция `leads/0013` — только AddField), `notify.backup_chat_id()`.
- `leads/tasks.py`: отправка вынесена в `_send_one`; основной не принял после всех попыток или не задан → то же сообщение в запасной (одна попытка, без `self.retry`). Видно в заявке: `sent` + `telegram_error=via_backup:<код>` / `via_backup:no_primary`; оба упали → `failed`, `backup_failed:<код>`. Запасной = основной → одна отправка; нет токена/Telegram выключен → `skipped`, запасной не пробуем.
- Журнал партнёра (2.15) — отдельная группа `LEAD_JOURNAL_CHAT_ID`, не затронут: записи по заявке одна. Логи: только `lead_id` и код ошибки.
- Ревью: тесты не-eager (запасной только после последнего Celery-повтора основного; RetryAfter на запасном не повторяется); `LeadNotificationSettingsAdmin` — правка только superuser (тест 403 для staff с правом change); при `via_backup:` владельцу один алерт на окно `LEAD_UNANSWERED_ALERT_COOLDOWN_MINUTES` через `_send_failed_task_alert` (только `public_id` и код, при недоставке ключ откатывается); help_text про возможный дубль при таймауте после доставки.
- Осталось: запасной без основного в `launch_check` по-прежнему ERROR (основной обязателен по замыслу).
- `launch_check`: запасной не задан → WARNING. Тесты: `leads/tests_backup_recipient.py`, `core/tests_launch_check.py`.

## Задача 10.15 — события воронки lead_form_start и lead_submit_error (2026-11-20) ✓

- `MetricKey` + `PUBLIC_KEYS` (белый список, неизвестный ключ — 400), миграция `metrics/0003_funnel_event_keys`. Только ключ-счётчик, без класса ошибки и ПДн; серверный `DailyMetric`, согласие на аналитику не нужно (как `mobile_bar_click`).
- `LeadForm`: `lead_form_start` — один раз на первый ввод (`onInput` формы, флаг сбрасывается вместе с ключом идемпотентности после успеха); `lead_submit_error` — в каждом `catch` отправки (4xx/5xx/сеть).
- Недельный отчёт: «Початок заповнення форми», «Помилки відправки заявки», конверсия «старт форми → заявка» (`—` без стартов). Конверсия считает все заявки периода, включая пришедшие не через форму.
- Тесты: `manage.py test metrics leads` 454 OK; мутации (ключ из белого списка, формула конверсии) — красные. ruff, tsc, lint без ошибок. Playwright `frontend/e2e/lead-funnel-events.spec.ts` написан, не запускался.

---

## ⏸ ТОЧКА ОСТАНОВКИ (2026-10-28) — откуда продолжать

- Прогон 2026-10-27…28 (ветка `finish-site`): **6.3a/6.3b, 6.4, 2.13, 2.16a/2.16b, 6.5, 7.1 (◐: Let's Encrypt и Cloudflare — только на сервере), 3.5, 7.3, 7.4** — по коммиту на задачу, ревью безопасности по каждой с правами/ПДн/контейнерами, полный e2e на чистом стеке, CI последнего коммита `be2739d` зелёный.
- Остановка: по просьбе владельца после 7.4.
- **ВОЛНА-1 по коду закрыта (2026-11-03, 7.7a).** Дальше: владелец — `docs/LAUNCH_CHECKLIST.md` сверху вниз (VPS и автодеплой 7.5, Let's Encrypt 7.1, ключи, реквизиты, тексты, `launch_check` = 0) и открытие MVP; Claude — ВОЛНА-2 с 1.13 или 6.8 [РОСТ] (LCP). Ранее: по ROADMAP после 5.5 (2.17, 3.4a, 5.5 сделаны 2026-11-03; 7.7a сессия 2 — после всех задач аудита) (1.15 сделана 2026-10-29, ждёт проверки `security-reviewer`; 1.16, 1.17 и 1.18 сделаны 2026-11-02) (7.7a — ◐ сессия 1 сделана 2026-10-28; сессия 2: Lighthouse и финальный прогон после 1.15–5.5) (7.5 — ◐ 2026-10-28: деплой проверен локально, реальный VPS — на сервере), затем 1.15, 1.16, 1.17, 1.18, 2.17, 3.4a, 5.5 (решение владельца 2026-10-27).
- Dev-стек: работает без бота (`--scale bot=0`, на dev настоящий токен). При следующей пересборке backend не стартует с `DEBUG=true` без `ALLOW_DEBUG_ON_PUBLIC_HOST=true` в `.env` (правило 7.2, ослаблять отказались). В `.env`/`.env.e2e` добавлен `REDIS_PASSWORD` (7.3).
- Нестабильная группа e2e (каждый полный прогон, зелёная на перепрогоне): `lead.spec.ts` (157–367), `metrics.spec.ts:33` (429), `mobile.spec.ts:73,151` — похоже на троттлинг калькулятора при полном прогоне; стоит отдельной задачей.
- Предыдущая остановка (2026-10-26): Прогон локального оркестратора 2026-10-23…26 (ветка `finish-site`, PR #38 в `main`): задачи **2.8, 3.1, 3.2a, 3.4a, 2.12, 3.4b, 5.1, 5.4** (2026-10-23…25), затем **6.7, 6.1, 6.2** (2026-10-26) — по коммиту на задачу, ревью `security-reviewer` для 6.7 и 6.2 (критичного и важного нет), полный бэкенд, полный e2e на чистом стеке, `openapi.yaml` против PostgreSQL.
- Перед продолжением: проверить зелёный CI последнего коммита; Docker Desktop запущен; в рабочем дереве лежит чужой неотслеживаемый `docs/audit/SECURITY_AUDIT_2026-10-25.md` (аудит другой сессии: 78 находок, 4 критичных) — не коммичен, решение за владельцем.
- Ловушки, найденные 2026-10-26: в `proxy.ts` (Next 16) `Location` только через `NextResponse.redirect(request.nextUrl.clone())` — строка с относительным путём даёт `Invalid URL` и 500 на всех закрытых страницах; `loading.tsx` над страницей с `notFound()` даёт 200 вместо 404 (корневой и `local/[id]` удалены); `e2e_seed` не сбрасывает заявки, поэтому `broker.spec.ts` проходит только на чистом стеке (повтор полного прогона — с `down -v`); в Git Bash `docker compose exec … /tmp/…` требует `MSYS_NO_PATHCONV=1`; корневой `app/layout.tsx` — `force-dynamic` (флаги C2C для шапки), WebKit медленнее гидратирует — форму входа в e2e заполнять через `fillLogin` с повтором; то же для `sessionStorage`, который пишет `AttributionCapture` после гидратации (`attribution.spec.ts:79` упал в CI 9a4daff — сначала дождаться записи).
- Порядок для каждой задачи (по опыту прогона): реализация → ревью безопасности → правки → только потом полный e2e на чистом стеке. Локальные e2e-падения `lead.spec.ts`, `metrics.spec.ts:33`, `mobile.spec.ts:26` — троттлинг 429, проходят после FLUSHALL; Firefox на Windows иногда падает на `browserContext.close` (в CI проходит). `test_entrypoint_refuses_debug_for_gunicorn` падает только локально на Windows.
- Для владельца (сводка, подробности — в разделах задач ниже и `docs/LAUNCH_CHECKLIST.md`):
  - Аудит 2026-10-25, критичное: обновить `next` (16.2.9 — уязвимости оптимизатора изображений, `npm audit`); отозвать токен бота, лежащий в истории git (известно с промта 01); подделка callback LiqPay и сумма от клиента — задача 4.1 (платежи выключены флагом).
  - 2.8: создание лота — broker+admin (ревью 1.2b предлагало только admin); ссылка «Переглянути лот» в `/me/leads`.
  - 3.1/3.4a: успешные e2e админки под `fixme` — нужен суперпользователь `admin@e2e.test` в `e2e_seed`.
  - 3.2a: `vin-prefill` при сбое NHTSA — 503 (раньше 200 с `error`); `CARVERTICAL_PARTNER_URL` из партнёрской программы.
  - 3.4b: 503 checkout пишется в лог как ERROR (Sentry); 5.4: удалять ли неиспользуемый `telegram_bot/middleware.py`.
  - 2.12: подтвердить `LEAD_NOTIFY_RETRY_MINUTES=10`, `LEAD_NOTIFY_MAX_ATTEMPTS=5`, задать адрес резервного email брокера.
  - Webhook бота (`TELEGRAM_UPDATES_MODE=webhook`) — только после HTTPS (7.1), секрет 32+ символов.
  - 6.7: каталог Украины фильтруется/сортируется в USD — нужны свежие курсы в админке; в «засеве» не-staff не может удалить своё объявление через API (решить к ВОЛНЕ-2); нужен ли CI-прогон второго e2e-стека в режиме «засев»/«выключено»; в локальном `.env` dev-стека добавить `C2C_ENABLED=true`, иначе раздел Украины — «Скоро».
  - 6.2: при 503 checkout пользователь видит общий текст «Сервіс тимчасово недоступний» (раньше «Оплата тимчасово недоступна» из 3.4b) — по правилу 6.2 текст 5xx не показывается; если нужен особый текст, сделать 503 → 4xx-код или отдельную ветку в `getErrorMessage`.

---

## EC2 за кредиты: блоки 0–6 (2026-11-16, план — `docs/EC2_CREDITS_ROADMAP.md`)

- **Блок 0 (10.3):** коммит `feff9ea` в `finish-site` — `publicMedia()` в серверных выборках, заглушка фото через state, `ssr.spec.ts` «10.3» (мутации: `backend:8000` в HTML и 804 запроса за 3 с). CI на `feff9ea` на момент записи шёл (Secrets, Frontend, Infra lint, Dependency audit — зелёные; Backend и E2E — в процессе). Проверить в начале блока 2.
- **Блок 1 (7.5, часть):** на `i-017e7dfd9fced32f5` выполнен `scripts/server-setup.sh`: Docker 29.10.0, Compose v5.7.1, пользователь `deploy` (вход тем же ключом), ufw 22/80/443, swap 2 ГБ, `vm.swappiness=10`, автообновления. Deploy key `autoforyou-ec2 (read-only)` добавлен в GitHub; `~deploy/autoforyou` — клон `finish-site` на `feff9ea`. Диск 38 ГБ, занято 4,7 ГБ.
- Отпечаток сервера для будущего секрета `SSH_HOST_FINGERPRINT`: `SHA256:TRf4cDE2bRwbNXpfuyx/SyY+w/rMlcOY6dVScVgWRrs`.
- Ловушка: `ssh` из Git Bash не читает `autoforyou-ec2.pem` («error in libcrypto», CRLF в конце файла) — работать через `C:\Windows\System32\OpenSSH\ssh.exe`.
- **Блок 2:** три бакета в `eu-central-1` с суффиксом `piats1` (`autoforyou-media-…`, `-private-…`, `-backup-…`): все без публичного доступа, SSE AES256, у бэкапов versioning. IAM `autoforyou-app-s3` (Get/Put/Delete + ListBucket — для 404 вместо 403 при `file_overwrite=False`) и `autoforyou-backup-s3` (только префикс `autoforyou/`). Ключи созданы и записаны сразу в `.env` на сервере, в чат не выводились. С сервера проверено: свой бакет — запись/чтение/удаление, чужой — отказ, публичный GET — 403. Ловушка: `aws.exe` на Windows отдаёт CRLF → к секрету прилип `\r` (`SignatureDoesNotMatch`).
- **Блок 3:** `.env` из `.env.example` сгенерирован на сервере (`TLS_MODE=off`, `AUTH_COOKIE_SECURE=false`, сайт по `http://<EIP>`, C2C и платежи выключены, `PHONE_LOG_IP_SALT`). `BACKUP_ENCRYPTION_PASSPHRASE` сгенерирован на сервере — **владельцу: заменить своим или сохранить вне сервера**. `./deploy.sh --build` → `feff9ea`. Смоук: `/healthz`, `/`, `/calculator`, `/privacy`, `/terms`, `/how-it-works`, `/sitemap.xml`, `/admin/login/` — 200; `/api/v1/local/listings/` — 404; `/ua` — «Оголошення по Україні — незабаром». `launch_check`: 11 ошибок, все — данные владельца (реквизиты `SiteSettings`, партнёр, версия документов, `TELEGRAM_BROKER_CHAT_ID`, `BROKER_NOTIFY_EMAIL`), не код. `createsuperuser` не делался — пароль вводит владелец. `import_vehicle_catalog` в коде нет; `import_katottg` требует CSV владельца.
- **Найдено и исправлено:** `15274b4` — подписанные URL S3 шли на глобальный хост, новый бакет вне `us-east-1` отвечал 400 (фото не открывались); `8ab3624` — `backup.sh`/`backup-verify.sh`/`restore.sh` звали compose без `IMAGE_TAG` (`:local`): verify падал, бэкап собирал лишний образ. После `8ab3624` на сервере: фото с `…s3.eu-central-1…` → `/_next/image` 200 `image/jpeg` (**10.3 подтверждён на сервере**), образа `:local` нет.
- **Блок 4:** `./deploy.sh --pull --build` → `8ab3624` (бэкап перед деплоем сделан сам); `--rollback` → `feff9ea`, смоук 200; `--rollback` → `8ab3624`, смоук 200.
- **Блок 5 (6.8 ☑):** Lighthouse 12 mobile, системный Chrome headless с `--disable-features=HttpsUpgrades,…` (иначе `NO_FCP`: Chrome идёт на :443). `/` LCP 1228/2284/1222 мс, `/calculator` 1225/1073/943 мс, CLS 0, perf 97–100. Без HTTPS/HTTP2 — на домене не хуже. `/prigon/…` — лендингов на свежей базе нет.
- **Блок 6:** `backup.sh --now` → зашифрованная копия в S3; `backup-verify.sh --from-remote` — «Проверка пройдена» (через `sudo`: каталог `backups` создан контейнером от root, у `deploy` нет sudo). Учения: celery_worker остановлен — `/healthz` 200 (сторож нужен), старт — `1 node online`; backend остановлен — `/` и `/calculator` 200 из кэша, `/healthz` не отвечает за 15 с; старт — 200; рестарт db — первый `/healthz` 503 (устаревшее соединение), далее 200; бот без токена отключается сам; `redis-cli LLEN celery` без пароля работает (`REDISCLI_AUTH`). Алерт на диск — `7ef8c7f`. Не проверено: оповещения Healthchecks.io/UptimeRobot (аккаунты владельца).
- **Память под нагрузкой (LAUNCH_CHECKLIST 7.11):** `hey` 4×15 с по 20 соединений на `/`, `/calculator`, API курсов, `/how-it-works` (SSR ~40–50 rps на 2 vCPU). `./scripts/check-memory.sh` — exit 0, OOM нет: backend 191/640 МБ (30%), celery_worker 293/512 (57%), **celery_beat 189/256 (74%) — ближе всех к порогу 85%**, frontend 64/512, db 36/768, redis 4/192, nginx 4/128. Swap 2 ГБ не задействован. Лимиты compose те же, что для CX23 4 ГБ: в сумме контейнеры заняли ~0,8 ГБ.
- **Найдено при сверке ROADMAP:** `init-letsencrypt.sh`, `update-cloudflare-ips.sh`, `test-backend.sh` лежали в git без бита исполнения — на сервере `Permission denied` (блок 7 и `deploy.sh` с `CLOUDFLARE_PROXY=true`). Исправлено `3de025a`, в `check-infra.sh lf` добавлена проверка.
- **Блок 7, HTTPS без домена:** `DOMAIN=63-180-126-91.sslip.io`, `TLS_MODE=letsencrypt`, `AUTH_COOKIE_SECURE=true`, `HSTS_MAX_AGE=3600` (временный стенд; на боевом домене — значение из шаблона), `./deploy.sh --build` → `3de025a`. `init-letsencrypt.sh` сначала упал: `lib-image-tag.sh` с `[[ =~ ]]` подключался из `/bin/sh` (dash) — регрессия `8ab3624`, исправлено `65d4ff0` (POSIX + тест из dash, мутация в ubuntu ловится). Staging-сертификат выдан, затем боевой: Let's Encrypt YE1 до 2027-02-14. Проверено: `http://` → 301 на `https://`, HSTS, CSP, X-Frame-Options, Permissions-Policy, HTTP/2 (с сервера), cookie `Secure`, смоук 200, `/api/v1/local/listings/` 404, sitemap на `https://`. Lighthouse по HTTPS: `/` LCP 1068/1653/1367 мс, `/calculator` ~1060 мс, perf 99–100. Сайт: `https://63-180-126-91.sslip.io`. SSH в SG переведён на новый IP владельца (старый удалён).
- Полный бэкенд: 3204 теста, падают только 2 известных Windows-only (`test_entrypoint_refuses_debug_*`).
- Заметки: кэш сборки Docker на сервере 3,4 ГБ, `deploy.sh` его не чистит (`docker builder prune` вручную или задача). Сервер после сессии — остановить (`aws ec2 stop-instances --instance-ids i-017e7dfd9fced32f5`), по слову владельца. Ключ `claude-deploy` с `IAMFullAccess` — деактивировать после работ.

## Задача 10.13: дубли заявок (2026-11-20) — ЗАВЕРШЕНО (e2e написаны, не запускались; security-reviewer — за оркестратором)

- `Idempotency-Key` (UUID, невалидный игнорируется): тот же ключ и телефон → `200` + `Idempotent-Replay: true`, без записи, уведомления, журнала и метрики; тот же ключ с другим телефоном → `409` без `public_id` и ПДн. Поиск по ключу стоит до капчи (токен одноразовый). Гонка: уникальный индекс + `IntegrityError` → первая заявка.
- Тот же телефон в окне `LEAD_DUPLICATE_WINDOW_MINUTES` (`.env`, 60; 0 — выкл.; ровно N минут назад уже вне окна) → новая заявка с `duplicate_of` на корневую (цепочка не растёт). Брокеру уведомление с пометкой «🔁 Повтор заявки AFY-…» (Telegram, письмо без ПДн, in-app), в журнал партнёра запись с той же пометкой (это передача ПДн, согласие `partner_transfer` пишется как у обычной заявки), метрика `lead_created` не растёт, `metrics.reports.unanswered_leads` повторы не считает. Публичный ответ повтора прежний, без данных первой.
- Миграция `leads/0012` — только AddField (`idempotency_key` unique nullable, `duplicate_of` FK SET_NULL) и индекс `lead_phone_created_idx`. `CORS_ALLOW_HEADERS` + `idempotency-key`. Логи — только `public_id`.
- Клиент: ключ в `useRef` (создаётся при первой валидной отправке, не меняется при ошибках, сбрасывается после успеха и 409), `inFlightRef` от двойного вызова в один тик. Бейдж «Повтор AFY-…» в списке и карточке брокера, колонка и фильтр «Повтор» в админке.
- Тесты: `leads/tests_duplicates.py` (37), мутации (метрика, 409, «без ответа», пометка журнала, граница окна, пометка письма) ловятся. Playwright `frontend/e2e/lead-duplicates.spec.ts` (5), не запускался.
- Осталось (из ревью): тест гонки мокает `IntegrityError`, без реального уникального индекса (нужен `TransactionTestCase`); `find_phone_duplicate` без блокировки (две параллельные заявки с одним телефоном и разными ключами оба могут стать «корнем»); при повторе с тем же ключом правки полей формы теряются (возвращается первая заявка как есть).
- E2E: `broker.spec.ts` «мобильный список» искал сидовую заявку на первой странице; после появления заявок из других спек её вытесняла пагинация, теперь поиск по имени, как в соседних тестах (проверка ширины не ослаблена).
- Для владельца: окно 60 мин стартовое, подтвердить после пилота; `openapi.yaml` перегенерировать против PostgreSQL (не сделано здесь).

## Задача 10.10: лендинги без «тонкого контента» (2026-11-20) — ЗАВЕРШЕНО (e2e написаны, не запускались)

- Порог: `LandingSettings.min_text_chars` (умолчание 600, min 100, допущение — ждёт владельца, 600-1000). Длина = `intro + description + included_text` после `strip` (`services.unique_text_length`). Условия публикации в одном месте — `ModelLandingPage.publication_error()` (позначка, расчёт, текст); `clean()` проверяет текст только при переходе в «опубликовано» (сверка с БД), `publish_selected` вызывает тот же метод. Опубликованные короткие не трогаются.
- `launch_check`: `check_landing_content` — WARNING «Тонкий контент на N …: slug…», OK, молчит без лендингов.
- API: `fuel_type` (название), `engine_cc`, `battery_capacity_kwh`, новое `generation`, `faq` (активные, без позначки, по `order`) — пустое не отдаётся. Модель `LandingFaqItem` (inline в админке). Миграция `landings/0002_thin_content_faq.py` (только добавление). Кэш расчёта не менялся, версия `v2` прежняя.
- Фронт: `ModelFacts`, `ModelFaq` (`<details>`), `faqLd` (`buildFaqLd` в `jsonld-core.ts`); e2e в `landing.spec.ts` (Camry с FAQ, Accord без), сид обновлён.
- Тесты: landings/core/users зелёные; мутации (снять порог, отдавать пустое) ловятся. `openapi.yaml` не менялся: деталь лендинга в схеме без полей.

## Задача 10.8: доверие (2026-11-20) — ЗАВЕРШЕНО (10.8a + 10.8b; e2e написаны, не запускались)

- Бэкенд: `SiteSettings.about_text`, `lead_response_hours` (null, min 1), `lead_next_steps`; миграция `site_settings/0004_trust_fields.py` (3 AddField); публичный API, админка «Довіра»; тесты `site_settings/tests_trust.py` (мутация: поле убрано из `fields` — 4 теста красные). Сид e2e: `partner_name`, `about_text`, `lead_response_hours=4`, `lead_next_steps` с `[E2E]`.
- Фронт: `ContactList` в `FallbackContact.tsx` (контакты без кнопки), блок `lead-partner-info` в `LeadForm`, срок и `lead-next-steps` в `LeadSuccess` (до 6 шагов, текст без HTML), `partnerPhrase()` в подвале и `/how-it-works`, `/about` (`force-dynamic`, `notFound()` при пустом), ссылка «Про нас» в подвале и sitemap только при тексте. Ссылка на `/how-it-works` скрыта в `CalculatorHowWeCount` (клиентский запрос), `/prigon`, `/prigon/[slug]`; ссылка на `/prigon` в `how-it-works` — только при непустом списке.
- e2e: `frontend/e2e/trust.spec.ts`; пустые состояния — `test.fixme('TRUST-1 → 10.8')`. Открыто: `openapi.yaml` не регенерирован (только против PostgreSQL), фразы про партнёра на `/prigon*` остались безымянными.

## Задача 10.5: «Мінімум до запуску» в LAUNCH_CHECKLIST (2026-11-20) — ЗАВЕРШЕНО (только документация)

- `docs/LAUNCH_CHECKLIST.md`: в начале раздел «Мінімум до запуску» — 38 пунктов (сервер/домен/HTTPS, `.env`, деплой, админка, тарифы, `launch_check`, смоук), каждый со ссылкой на раздел; задача — `docs/tasks/10.5-launch-checklist-minimum.md`.
- Закрыто: отзыв и перевыпуск токена бота (разделы 0, «Секреты», 8), вопрос Q1, `NEXT_PUBLIC_DEMO_MODE`. Объединены дубли: pre-commit и gitleaks, `PHONE_LOG_IP_SALT`, `TELEGRAM_UPDATES_MODE`, `NEXT_PUBLIC_*`, проверка `E2E_SEED_ALLOWED` и ролей. Пункты, которые ловит `launch_check`, помечены «(launch_check)».
- Под «Після запуску» перенесены регулярные обязанности (7.12) и открытые решения (8); пункт про `access_log` nginx (ПДн) оставлен до запуска (7.1). Помечено «перевірити»: токен на сервере, `next` после аудита 2026-10-25, `OPENDATABOT_API_KEY`.

## Задача 10.9: ссылки на лендинги (2026-11-20) — ЗАВЕРШЕНО (e2e написаны, не запускались)

- Новое: `components/landing/PopularModels.tsx` (общий для `/how-it-works` и главной, `limit`, `showAll`), `SimilarModels.tsx`, `components/ui/Breadcrumbs.tsx` (`<nav aria-label>` + `<ol>`, последняя крошка `span aria-current="page"`, те же `crumbs`, что в `breadcrumbLd`). В `lib/landings.ts`: `POPULAR_LANDINGS_LIMIT`/`SIMILAR_LANDINGS_LIMIT` (6/6, допущение), `hasLandings()`, `similarLandings()` (та же марка без учёта регистра, затем порядок API, без текущей).
- `layout.tsx` считает `hasLandings` и передаёт в `Header` -> `getNavLinks(user, c2c, hasLandings)`; подвал показывает `/how-it-works`, `/prigon`, FAQ каждый по своему условию. При `getLandingList() === null` или `[]` блоков и пунктов нет, страницы не падают (build без backend).
- Главная: title «AUTOforYOU — пригон авто з США під ключ», h1 «Пригон авто з США під ключ в Україну», новое description (<=160). Блок «Популярні моделі» + «Усі моделі» под «Як це працює». Крошки на `/prigon` и `/prigon/[slug]`, «Схожі моделі» на лендинге.
- Проверки: `npx tsc --noEmit` чисто, `npm run lint` 0 ошибок. e2e: `landing.spec.ts` (шапка, подвал, бургер, главная, крошки vs JSON-LD, схожі), `seo.spec.ts` (пригон в SEO главной), обновлён h1 в `home/ssr/mobile.spec.ts`; `test.fixme('LAND-2 …')` для пустого справочника. Ручная проверка пустого справочника и `npm run build` не выполнялись.
- Открыто: в e2e-сиде один опубликованный лендинг, поэтому «Схожі моделі» проверяются условно (блока нет); кеш SSR 60 с — после публикации пункт появляется не сразу.

## Задача 10.7: тупики перед заявкой (2026-11-20) — ЗАВЕРШЕНО (e2e не запускался)

- Новый `frontend/components/ui/FallbackContact.tsx`: контакты из `SiteSettings` (телефон `tel:`, `manager_contact`, email `mailto:`, бот/канал t.me), без контактов — честный текст `fallback-no-contact`; кнопка «Спробувати ще раз» (disabled + `aria-busy` при повторе). Хук `useFallbackSettings` грузит настройки только при входе в тупик.
- `LeadForm`: настройки грузятся функцией с защитой от параллельных запросов; при пустом партнёре/сбое — «Заявки онлайн тимчасово недоступні» + контакт + повтор без перезагрузки; 503 при отправке показывает тот же блок.
- `calculator/page.tsx`: «не завантажився» и «не налаштовано» (`calc-not-configured` сохранён) — контакт + повтор `pricingApi.options()` (счётчик попыток); `calc-errors.ts`: `showContact` только для 422 и 5xx/сети (не для 400/429), контакт под текстом ошибки.
- `launch_check`: текст ошибки партнёра дополнен; тест проверяет код выхода и OK-ветку; мутация (убрать проверку `partner_name`) — тест красный. `LandingCalc` тупика не имеет (расчёт обязателен).
- Проверки: `tsc` чисто, `npm run lint` 0 ошибок, `manage.py test core` 280 OK, `ruff` чисто. Playwright: `e2e/dead-ends.spec.ts` (новый), правки `lead.spec.ts`, `calculator-config.spec.ts` — не запускались; мутации e2e не прогонялись.
- Осталось владельцу: заполнить контакты и партнёра в «Налаштування сайту» (LAUNCH_CHECKLIST).

## Задача 10.6: заявка не теряется молча (2026-11-19) — ЗАВЕРШЕНО (кроме пункта «осталось»)

- Недоставленная заявка (после исчерпания попыток) дублируется владельцу в `FAILED_TASK_ALERT_CHAT_ID` / `_EMAIL` через `core.tasks._send_failed_task_alert` (`leads/notify.py`: `alert_owner_undelivered`, текст — только `public_id` и ссылка в админку). Сбой канала не роняет `resend_undelivered_leads` и не снимает `undelivered_alerted_at`; канал не настроен — `logger.warning`.
- `metrics.reports.unanswered_leads()` — единое определение «без ответа» (`first_response_at` пусто, статус `new`; порог включительно). Задача `leads.tasks.alert_unanswered_leads` (`ResilientTask`, beat `_crontab(minute=5)`, `expire_seconds=3300`): алерт с двумя числами и ссылкой на список, без id и ПДн; дедуп `cache.add` по хэшу (счётчики + набор id), откат ключа при недоставке. Строки «Без відповіді > N год» в `render_report`.
- `.env`: `LEAD_UNANSWERED_WARN_HOURS` (2), `LEAD_UNANSWERED_CRITICAL_HOURS` (24), `LEAD_UNANSWERED_ALERT_COOLDOWN_MINUTES` (360). Миграций нет.
- Тесты: `leads/tests_alerts.py` (17), `metrics/tests_report.py` (+1). Мутации проверены: снятие вызова владельцу, ПДн в тексте, границы `<=`, статус spam, снятие дедупа, откат ключа, хэш набора id, порог в отчёте.
- Правки по ревью безопасности: (1) недоставка алерта владельцу больше не теряется: признак «владелец знает» — ключ кэша на заявку, при неудаче в оба канала ключа нет, следующий прогон (10 мин) повторяет, в лог — предупреждение с pk; (2) `alert_admins_undelivered` изолирован try/except, досыл `notify_broker_new_lead.delay` ставится всегда; (3) один сводный алерт владельцу на прогон (список `public_id`, ссылка на список), не более 50 заявок и только метки за последние сутки; (4) строки отчёта подписаны «Без відповіді зараз > N год» (срез на момент отчёта).
- Осталось (из ревью): ключ дедупа `alert_unanswered_leads` включает набор id, поэтому при уменьшении набора (часть заявок отвечена) придёт повторный алерт с меньшими числами — оставлено как есть.
- Серверная защита от двойного клика закрыта задачей 10.13 (см. раздел ниже). Для владельца: задать `FAILED_TASK_ALERT_*` на проде, подтвердить пороги 2/24 ч после пилота (`docs/LAUNCH_CHECKLIST.md`).

## Задача 2.18: «Clean» в калькуляторе и таблицы buyer fee (2026-11-19) — ЗАВЕРШЕНО

- Причина — данные dev-БД, не код: до засева `check_fee_tables` давал 461 расхождение (код 1); после `seed_auction_fees --update` код 0, `title_types` = any/clean/salvage. Дыры в `build_form_options` нет.
- `pricing/tests_fee_options.py` (11 тестов): `clean` в `title_types` при тире и без, 400 на неизвестный тип, buyer fee Copart public/secured/clean на $1400, $5840, стыке диапазонов и $20000 из CSV, gate $79/$95 из CSV. `e2e_seed` вызывает `seed_auction_fees --update`. e2e в `calculator-config.spec.ts`: выбор «Чистий», справочник без clean.
- Проверки: backend полный 3265 тестов, упали только 2 известных Windows-флейка entrypoint; `tsc` чисто; e2e `calculator-config.spec.ts` 27 passed (после правки: «Тип титулу» в свёрнутом `<details>` «Параметри збору аукціону»). Мутации: фильтр clean, gate по титулу, 6% вместо таблицы (последняя ловится только тестом $20000).
- Открыто: default `title_type` = salvage (`FORM_DEFAULTS` в `pricing/views.py`, вне файлов задачи); `member_type=broker` по умолчанию — таблицы broker в CSV нет, считается baseline ($100 до $1666, затем 6%, титул any), поэтому в форме buyer fee clean и salvage одинаков; IAAI broker/clean в CSV нет. Вопросы владельцу — в `docs/LAUNCH_CHECKLIST.md`.
- `npm run build` локально падает: Next 16.4.4 блокирует сборку как уязвимую (SecurityFatalError); чинят dependabot PR #70/#67 (next 16.4.6) — решение владельца.
- Заметки: Playwright не читает `.env.e2e` — `E2E_PASSWORD` надо передавать в окружение; `scripts/e2e-run.sh` поднимает dev обратно с `--scale bot=0`.

## Задача 10.1: полная сумма «РАЗОМ» в USD (2026-11-19) — ЗАВЕРШЕНО (кроме пунктов «осталось»)

- Новое поле `total_usd_full = total_uah / usd_to_uah` (Decimal, 2 знака, курс из того же RateSnapshot) в `LandedCostBreakdown`/`breakdown`; `total_usd` и колонки не менялись, миграций нет. Лендинг: `total_usd_full` в `calculation`, списке и `lead_calculation_snapshot`; `build_calculation_snapshot` несёт его из `breakdown` (None у старых). UI: `total_usd_full ?? total_usd` в `CalcBreakdown`, `LandingCalc`, бюджет `/prigon/[slug]`, `BrokerLeadCard`, `/me/calculations`, админки лендингов и заявок.
- Проверки: `manage.py test pricing landings leads` 686 OK; `tsc --noEmit` чисто; мутация `total_usd_full = total_usd` — 3 новых теста красные. e2e дописаны (`landing`, `calculator-config`, `calculator-ua-delivery`), не запускались.
- Осталось: `security-reviewer` (денежная задача); `openapi.yaml` не регенерирован (контейнер backend на старом образе, нужен rebuild + spectacular против PostgreSQL); прогон e2e; Telegram/email брокеру (`leads/notify.py`) всё ещё показывает старую сумму `Lead.total_usd` — вопрос владельцу.

## Задача 8.6 (часть 2 из 2): доверие к продавцу — фронт (2026-11-09)

- Бейдж «✓ Перевірений дилер» (по `seller_type=dealer` из API, сервер отдаёт его только верифицированным) на карточке, странице объявления и странице продавца; выбора типа в форме подачи нет, верифицированному дилеру — строка «Ви публікуєте як перевірений дилер».
- `components/trust/SellerBlock.tsx`: «на сайті з березня 2026» (`memberSinceLabel` в `lib/labels.ts`), число активных объявлений, ссылка «Усі оголошення продавця» → `/sellers/<id>`. Страница `app/sellers/[id]/page.tsx` (SSR, `force-dynamic`, `noindex`, закрыта при выключенном C2C; состояния загрузки/пусто/«Продавця не знайдено»/ошибка; `?page=` сверх числа страниц → первая), клиент `api/sellers.ts`.
- `components/trust/ScamWarningBanner.tsx`: текст `prepayment_warning_text` из `/site-settings/` (пусто — скрыт), ссылка «Правила безпечної угоди» → `/rules`; на странице объявления у блока контакта, в окне первого сообщения, в диалоге о частном объявлении над полем ввода.
- e2e: `c2c-seller-trust.spec.ts` (8 тестов; мутация «баннер при пустом тексте» ловится); в `e2e_seed` добавлено активное объявление верифицированного дилера (Ford Focus), `tests_e2e_seed` обновлён (мутация ловится).
- Ревью безопасности: критичного нет; «важно» исправлено — проверка HTML искала `@e2e.test`, который есть в подвале, теперь ищутся email и оба телефона продавца; из желательного — canonical только с id из ответа сервера, `?page=` сверх числа страниц.
- Проверки: tsc и build чистые; Playwright `c2c-seller-trust`, `c2c-messaging`, `mobile-action-bar`, `seo`, `channel-badge`, `c2c-listing-form`, `c2c-reports`, `catalog`, `pii-leaks`, `states`, `a11y`, `c2c-submission-limits`, `phone-verify`, `mobile` — зелёные.

## Задача 8.6 (часть 1 из 2): доверие к продавцу — бэкенд (2026-11-09)

- Тип продавца определяет сервер: при создании `dealer` только у `is_verified_dealer`, присланный `seller_type` игнорируется (не 400, как было в 05-Q22), PATCH его не меняет; в публичных ответах «дилер» — только пока владелец верифицирован (отзыв роли сразу убирает метку со всех объявлений). Data-миграция `0015`: «дилер» у неверифицированных владельцев → `private`.
- Деталь объявления: `seller_id`, `seller_member_since` («YYYY-MM»), `seller_active_listings_count` (подзапрос в `_base_queryset`, без N+1). `GET /api/v1/local/sellers/<id>/` (AllowAny): имя через `public_display_name`, «на сайті з», дилер, счётчики, до 10 отзывов (`author_name` через хелпер), активные объявления с пагинацией; 404 — нет пользователя, неактивен/удалён, нет ни объявлений, ни отзывов.
- `ListingPriceHistory` + `record_price_change` (первая запись при создании, новая — только при реальном изменении цены/валюты, сравнение Decimal); в API не отдаётся, в админке inline только чтение. `SiteSettings.prepayment_warning_text` (черновик по умолчанию, пусто = баннер скрыт) в публичном `site-settings`.
- Не сделано (часть 2): бейдж «Перевірений дилер», `SellerBlock`, страница `/sellers/<id>`, `ScamWarningBanner` в трёх местах, удаление селектора типа из формы, `c2c-seller-trust.spec.ts`.
- Ревью безопасности: критичного нет; «важно» исправлено — одинаковый 404 на странице продавца для любой причины (перебор id не отличает удалённых/забаненных), текст отзыва с контактами публично не показывается, тест PATCH проверяет код ответа, тест data-миграции; из желательного — `seller_type` только чтение в админке, история цены при правке в админке. Импорт из Telegram-каналов и непроверенный текст отзывов — в `docs/BUGS_FOUND.md`.
- Тесты: `tests_seller_trust.py` 15 (мутации: «дилер» после отзыва верификации, скрытие отзыва с контактами — ловятся); полный backend 3193 — кроме 2 известных Windows-тестов упал старый тест 05-Q22 (ожидал 400 на «дилер»), переписан под новое правило; фронт не менялся.

## Задача 8.5: лимиты подачи, антиспам, запрещённый контент, «не в розшуку» (2026-11-09, обе части за одну сессию)

- Бэкенд: длина описания `LOCAL_LISTING_DESCRIPTION_MAX` (создание и правка, `description_max` в `/local/config/`); антиспам — правило `email`, ключевые слова мессенджеров только целым словом («потужний», «ватсапп», «stg:» не срабатывают), ошибка называет тип контакта; лимит подачи `listing_create` (час) и `listing_create_daily` (сутки) только на POST, staff не ограничен, 429 «Забагато нових оголошень. Спробуйте пізніше» с `Retry-After`; `legal_confirmed`/`legal_confirmed_at` (миграция `0014`), без отметки — 400, при правке не требуется, в админке только чтение.
- Фронт: счётчик «N / max» у описания (красный сверх лимита), второй чекбокс «Авто не в розшуку, не в заставі, документи в наявності» со ссылкой на `/rules#forbidden`, кнопка неактивна без обеих отметок или при длинном описании; в `/rules` три новых пункта (`ПРОВЕРИТЬ С ЮРИСТОМ`), email в пункте о контактах.
- e2e: `c2c-submission-limits.spec.ts`; хелперы подачи отмечают оба чекбокса, тесты «пустая форма» сначала ставят отметки (иначе кнопка неактивна).
- Попутный баг, исправлен (в файлах задачи): форма подачи на любой 429 показывала общий текст «Забагато спроб…» вместо причины сервера; теперь выводит `detail`. Проверено мутацией: без фикса e2e «ліміт: 429» падал.
- Тесты: `tests_submission.py` 14 (мутации: граница слова мессенджеров, проверка `legal_confirmed` — ловятся); полный backend 3178 — кроме 2 известных Windows-тестов упал `users` `test_verified_dealer_gets_201` (payload без новой отметки, исправлен), шаблоны `.env` OK; tsc и build чистые; Playwright 13 спек (`c2c-submission-limits`, `phone-verify`, `a11y`, `mobile`, `c2c-listing-form`, `city-search`, `photo-processing` и др.) — 218 passed + повтор 18 passed после фикса 429.

## Задача 4.10 (часть 2 из 2): подача только с подтверждённым телефоном (2026-11-09)

- `PhoneVerifiedForPosting` на `POST /api/v1/local/listings/`: без `phone_verified_at` → 403 `{"code": "phone_not_verified"}`; staff/admin не блокируются (засев); флаг `PHONE_VERIFICATION_REQUIRED` (по умолчанию true, в тестовых настройках false — правило проверяет `local_listings/tests_phone_required.py`).
- Фронт: `components/PhoneVerifyTelegram.tsx` — шаг «Підтвердіть телефон» вместо формы новой подачи (ссылка на бота из `/telegram/link-token/`, «Я поділився контактом — перевірити» перечитывает профиль); 403 `phone_not_verified` от сервера тоже показывает шаг; статус телефона на `/me/telegram`.
- e2e: `phone-verify.spec.ts` (бот на стенде не настроен — ссылка и профиль подменяются `page.route`; путь через бота — Django-тесты); в `e2e_seed` телефоны buyer и seller подтверждены, dealer — нет.
- Не сделано (записано в `docs/BUGS_FOUND.md`): токен привязки хранится без хэша, `/unlink` не снимает подтверждение.
- Тесты: `tests_phone_required.py` 6 (мутация «пропускать всех» ловится); полный backend 3164 — после правки шаблонов `.env` падают только 2 известных Windows-теста, `users` 445 OK после правки сида; tsc и build чистые; Playwright `phone-verify`, `a11y`, `c2c-flag`, `c2c-listing-form`, `city-search`, `mobile`, `photo-processing`, `private-pages`, `seo`, `states` — 201 passed. Ревью безопасности — по части 1; часть 2 добавляет только проверку права на подачу.

## Задача 4.10 (часть 1 из 2): подтверждение телефона контактом Telegram — бэкенд (2026-11-08)

- `CustomUser.verified_phone` (E.164, уникален) и `phone_verified_at` (миграция `users/0024`); поле профиля `phone` по-прежнему правит сам пользователь и для доверия не используется. Профиль отдаёт `phone_verified` и `verified_phone` (только чтение); обезличивание очищает оба поля, выгрузка «Мої дані» их включает.
- `telegram_bot/phone_verify.py`: `normalize_e164`, `mask_phone`, интерфейс `PhoneVerifier`, `TelegramContactVerifier` (только собственный контакт: `contact.user_id == from_user.id`; только чат, уже привязанный к активному аккаунту одноразовым токеном 5.4; номер, подтверждённый на другом аккаунте, — отказ, гонка ловится unique), `SmsVerifier` → `NotConfigured`.
- Бот: после успешной привязки (`/start link_…`) просит «Поділитися контактом» (`request_contact`), обработчик контакта отвечает текстами `BotText` `phone_*`; в лог — только результат, без номера и id.
- Не сделано (часть 2): 403 `phone_not_verified` при подаче объявления (с исключением staff), шаг «Підтвердіть телефон» в форме и статус в кабинете, `phone-verify.spec.ts`; хэширование токена привязки и счётчик попыток (`TELEGRAM_LINK_MAX_ATTEMPTS`) — сейчас токен 5.4 хранится как UUID. Обязательность не включена, чтобы подача не сломалась без фронта.
- Ревью безопасности: критичного нет; «важно» исправлено — тесты на удалённого пользователя и гонку unique, проверка кода PATCH профиля, в админке пользователя видны `verified_phone`/`phone_verified_at` и есть действие «Скинути підтвердження телефону»; из желательного — контакт принимается только в личном чате. Открыто для владельца: сбрасывать ли подтверждение при `/unlink`, учитывать ли `is_banned` и период отмены удаления.
- Тесты: `telegram_bot/tests_phone.py` 19 (мутация «убрать проверку своего контакта» ловится), три старых теста привязки обновлены под второе сообщение бота, миграция `telegram_bot/0004` с текстами `phone_*`; полный backend 3158, падают только 2 известных Windows-теста. Фронт не менялся.

## Задача 8.4: фото объявлений — ресайз, миниатюры, минимум фото (2026-11-08)

- `core/uploads.py`: `sanitize_image(..., max_side=)` (после `exif_transpose`, без увеличения, формат сохраняется) и `make_thumbnail`. Ресайз только у фото объявлений; трекинг, лоты и админка — как раньше.
- `LocalListingImage.thumbnail` (миграция `0013`, `local_listings/thumbs/`, uuid, без EXIF). Загрузка готовит оригинал и миниатюру для всех файлов до записи (всё или ничего, при откате оба файла удаляются). Сигнал `post_delete` удаляет оба файла после коммита; отсутствующий файл — не ошибка.
- Минимум `LOCAL_LISTING_MIN_PHOTOS` (1): `approve_listing` → `ListingNotReadyError`, действие админки «Одобрити» показывает причину и не меняет статус; фильтр «Достатньо фото» в админке и очереди; удаление ниже минимума → 400; `/local/config/` — `min_photos`, кабинет — `photos_count`. В тестовых настройках минимум 0 (прежние тесты одобряют объявления без фото), правило проверяет `tests_photos.py` с `override_settings`.
- Фронт: карточка каталога берёт `thumbnail`; подсказка «мінімум N» у блока фото, жёлтая плашка в кабинете и на странице редактирования, новое объявление без фото не отправляется («Додайте щонайменше N фото»).
- Команда `regenerate_listing_photos [--dry-run] [--batch N] [--resize-originals]` (идемпотентна, битые — в отчёт без удаления, старый оригинал удаляется после записи нового).
- e2e `city-search` прикладывает фото к подаче (иначе форма не отправляется). Админ-экшен без фото проверяется Django-тестом, не Playwright.
- Тесты: `local_listings/tests_photos.py` 23 (мутации: проверка минимума в `approve_listing`, ресайз при загрузке — ловятся); полный backend 3140, падают только 2 известных Windows-теста; tsc и build чистые; Playwright `photo-processing`, `c2c-listing-form`, `city-search`, `uploads`, `states`, `cabinet`, `c2c-flag`, `integrations-adapters` — 84 passed. Ревью безопасности не требуется (риск обычный, проверки 1.10 не менялись).

## Задача 8.2: населённые пункты КАТОТТГ и поиск города (2026-11-08, обе части за одну сессию)

- Модель: `Region.katottg/is_active`, `City.katottg/category/district_name/hromada_name/search_name/is_major/is_active`, индексы `search_name` и (`region`, `is_major`); миграция `0012` заполняет `search_name` и ставит `is_major` существующим городам (id не меняются).
- `local_listings/places.py` — `normalize_place_name` (регистр, апострофы, дефисы, пробелы). Команда `import_katottg --file [--dry-run] [--deactivate-missing]`: CSV нормализованного формата (колонки — в docstring команды), сопоставление по коду, старые записи — по (область, имя) с сохранением id, одноимённым — slug с хвостом кода, `--deactivate-missing` не трогает пункты с объявлениями. `seed_regions` без дублей и с `is_major`; `entrypoint.sh` импортирует только при `KATOTTG_FILE`. Фикстура `fixtures/katottg_sample.csv` — синтетическая, реальный реестр в репо нет.
- API: `GET /api/v1/local/cities/?q=&region=&limit=` (AllowAny, лимит `city_search`, начало слова выше вхождения, крупные выше, только активные, без кодов); `/regions/<id>/cities/` без `q` — только крупные, с `q` — поиск; `/local/config/` отдаёт `city_search_min_chars` и `city_search_limit`. Новый выбор неактивного пункта — 400, старые объявления открываются. Админка: поиск по коду, фильтры, `autocomplete_fields` у объявления.
- Фронт (часть 2): `CityAutocomplete` (combobox/listbox ARIA, debounce, отмена устаревших запросов, «Пошук…», «Нічого не знайдено», ошибка сети; лимиты из `/local/config/`). Форма подачи: один пункт поиском, область подставляется сама, без выбора — «Оберіть населений пункт зі списку» и запроса нет; селект области убран. Фильтр `/ua`: область — селект, пункт — поиск в её пределах. Черновик нижней части компонента написал Gemini, верх (состояние, debounce, отмена) и исправления — вручную.
- Playwright `city-search.spec.ts`: клавиши ↓/Enter и создание объявления, «Нічого не знайдено» без отправки, короткий запрос не уходит, чужая область через API — 400, выбор касанием в фильтре. **`test.fixme` для mobile-safari**: в эмуляции WebKit тап по подсказке нестабилен (3 попытки исправить: pointerdown, click с задержкой blur, pointerup); в mobile-chrome проходит — нужна проверка на реальном iPhone. `c2c-listing-form` и `states` обновлены под новую форму.
- Не сделано: конвертер реального файла реестра в CSV формата команды (когда владелец положит файл).
- Тесты: `local_listings/tests_places.py` 28 (мутации: фильтр `is_active` в поиске, сопоставление старых городов по имени — ловятся); полный backend 3117, падают только 2 известных Windows-теста; e2e `c2c-listing-form`, `c2c-flag`, `states`, `c2c-messaging` — 62 passed. Ревью безопасности не требуется (справочник, риск обычный).

## Задача 6.6: нижняя панель действий на мобильной карточке (2026-11-08)

- `MobileActionBar` (`< md`, fixed, safe-area, над баннером cookie через `--cookie-banner-h`, прячется при фокусе в поле ввода, z-40 ниже модалок, сам добавляет нижний отступ). На карточке C2C (active, не владелец; у вошедшего — только когда признак владельца уже загружен): «Подзвонити» и «Написати».
- Один источник правды: хук `lib/usePhoneReveal.ts` (вошедший — GET сразу, гость — раскрывает ту же капчу 4.5a в блоке страницы, второй капчи нет; защита от двойного тапа; ошибка прокручивает к блоку). «Написати» в панели нажимает тот же `WriteSellerButton` на странице (модалка не рендерится внутри fixed-панели). Клик — `mobile_bar_click` (8.7, только `{key}`) и `trackEvent` только с согласием, считаются лишь кнопки панели.
- Ветка «карточка лота» не делалась: каталог заморожен (2.8), пункт 6.6 «при разморозке».
- Ревью безопасности: критичного нет; «важно» (модалка внутри панели, клики диалога в метрике) исправлено; из желательного — панель не видна владельцу до загрузки признака, двойной тап, проверка тела счётчика в e2e.
- Заодно: `c2c-phone.spec.ts` (4.5a) падал в CI — полный прогон меняет номер сид-объявления (`c2c-listing-form`) и создаёт другие «Skoda Octavia»; спеки берут объявление по маркеру сида и текущий номер из кабинета продавца.
- Тесты: tsc и `npm run build` чистые; Playwright `mobile-action-bar` (mobile-chrome, mobile-safari, десктоп) вместе с `c2c-listing-form`, `c2c-phone`, `c2c-flag`, `c2c-messaging`, `c2c-reports`, `a11y`, `uploads` — 70 passed. Backend не менялся (полный прогон — в 4.13).

## Задача 4.13: жалобы — лимит, email, без перечисления объявлений (2026-11-08)

- B8: `ReportCreateView` — `IsAuthenticated` + `IsEmailVerified`, лимит `reports` (`THROTTLE_REPORTS_RATE`, 10/hour) с текстом «Забагато скарг, спробуйте пізніше.» (текст из 4.5 «шаг 13»; в файле 4.13 для e2e был «Забагато запитів…» — оставлен серверный); комментарий не длиннее `REPORT_COMMENT_MAX_LENGTH` (1000).
- B9: жалоба только на ACTIVE-объявление; несуществующее и любое не-ACTIVE — один и тот же 404 «Оголошення не знайдено.»; на своё — 400. `reported_user` от клиента не принимается (нарушитель — владелец, админка берёт его из `listing.owner`); жалоба на пользователя без объявления больше невозможна (тест засева в `core/tests_c2c_flag.py` обновлён).
- Матрица прав: `report-create` — своё 400, чужое 201, pending 404. Ревью безопасности: критичного и важного нет; из желательного — тест «1000 символов → 201», `listing` в схеме ответа. Гонка двойной жалобы (IntegrityError → 500) остаётся задаче 4.5b; мёртвый `reportedUserId` в `ReportButton.tsx` не трогал (файл задачи запрещает).
- Тесты: `reports` 17, мутации (фильтр ACTIVE, лимит комментария) ловятся; Playwright `c2c-reports.spec.ts` (успех, 429 — мок, 404 одинаковы). Полный backend 3089, падают только 2 известных Windows-теста; e2e `c2c-reports` 3/3 и `c2c-phone` 5/5 зелёные.

## Задача 4.5a: показ телефона гостю, журнал показов (2026-11-08)

- Гость: `POST /api/v1/local/listings/<pk>/contact/` после капчи (точка `guest_phone`). Порядок: соль → суточный лимит гостя → honeypot/капча → объявление active (иначе 404) → журнал и номер. Пустая `PHONE_LOG_IP_SALT` или `CAPTCHA_PROVIDER=off` → гостю 503 без номера. Аноним на GET — по-прежнему 401; вошедший — GET (или POST без капчи).
- Лимиты: `contact` (час) + новый `contact_daily` (60/day) на аккаунт; гостю `contact_guest` (10/day). Ключ гостя — HMAC-SHA256(соль, IP), слот занимается атомарно (`cache.add`+`incr`) и возвращается при отказе капчи/404; anon-лимит этого эндпоинта тоже по хэшу. 429 — «Ліміт переглядів телефонів на сьогодні вичерпано».
- `ContactView` (user/null, is_guest, ip_hash, listing, created_at): без номера, user-agent и IP. Вошедший — дедупликация за час, гость — запись на каждый показ. Аномалия ≥ `CONTACT_VIEW_ALERT_THRESHOLD` разных объявлений за сутки → одно in-app `contact_anomaly` модераторам (id + маска email или 8 символов хэша, без телефонов, без Telegram). Админка «Перегляди телефонів» — только чтение, `moderate_locallisting`/superuser, колонка «за добу». Очистка `cleanup_contact_views` (beat 04:30, `CONTACT_VIEW_RETENTION_DAYS`=90). `launch_check`: соль пустая при открытом C2C — WARNING (ERROR для ВОЛНЫ-2 — 7.7b), равна `SECRET_KEY` — ERROR.
- Фронт: гость жмёт «Показати телефон» → капча → «Показати номер»; ошибки текстом сервера. `e2e_seed` даёт active-объявлению номер; `c2c-flag.spec.ts` — гость видит кнопку, а не «Увійдіть…».
- Ревью безопасности: критичного нет; «важно» (неатомарный лимит гостя) исправлено; из желательного — anon-лимит по хэшу, 503 при выключенной капче, тесты XFF при `NUM_PROXIES=0` и «429 без проверки капчи».
- Отклонения: реальный 429 гостя и журнал в админке проверяют Django-тесты, а не Playwright (на e2e-стеке лимиты сняты `E2E_RELAX_THROTTLES`, роли модератора в storageState нет); в e2e 429 — мок ответа. С порогом 30 и лимитом гостя 10/day аномалия по гостю не срабатывает — порог для гостей отдельной настройкой не вводил.
- Для 6.4 (политика): фраза «факт перегляду телефону (без номера; для гостя — хеш IP) зберігається `CONTACT_VIEW_RETENTION_DAYS` днів для захисту від спаму».
- Тесты: backend 3080, падают только 2 известных Windows-теста (`test_entrypoint_refuses_debug_*`); `local_listings/tests_contact.py` 41 тест, мутации (возврат слота, дедупликация) ловятся; tsc и `npm run build` чистые; Playwright `c2c-phone` 5/5, `c2c-flag`, `uploads`, `c2c-messaging` зелёные. Gemini на ревью троттлинга не ответил за 3 минуты — ревью сделал security-reviewer.

## Задача 4.7: переписка и уведомления (2026-11-07)

- Переписка: антиспам `hard` → 400 `{"text": [...]}` и на старте, и на ответе (`messaging/exceptions.py`); ответы — свой лимит `messages_reply` (120/hour); двойной клик «Написати» → существующий диалог; ответ закрыт, если объявление не active/pending или удалено (403 «Діалог закрито»), собеседник удалён → 400 «Користувач видалений». Список диалогов — постоянное число запросов (аннотации, prefetch), пагинация; переписка — последние `MESSAGES_PAGE_SIZE`, ранние по `?before=<id>`.
- «Входящие» (E3): инициатор читает чужие сообщения, остальные (продавец, брокеры) — только сообщения инициатора; ответы коллеги-брокера не помечаются и не раздувают счётчик.
- Уведомления: `notifications.services.notify` — in-app в транзакции, Telegram после коммита, ошибки в лог без текста; удалённым/неактивным не шлётся. Тексты — `NotificationTemplate` в админке (data-миграция с прежними формулировками без email), подстановка только известных `{ключей}`, битый шаблон → запасной текст и ERROR. Список пагинирован, индекс `(user, is_read)`, `mark-read` → `{"marked": n}`, мусорный id → 400.
- Фронт: «Показати ще» у диалогов и уведомлений, «Завантажити раніші» в переписке, ошибки видимы (429, антиспам под полем, «Немає доступу до цієї розмови»); правки `authz.spec.ts`, `states.spec.ts` под пагинацию.
- Ревью безопасности: критичного нет; «важно» исправлено (входящие брокера, закрытие по всем статусам, прямой тест `notify` удалённому), из желательного — `?before=` без 500, обрезка заголовка, гонка при другом ограничении.
- Проверки: backend 3039 тестов — после правки 6 тестов старого формата (`users/tests.py`: пагинация списка диалогов и Telegram после коммита) падают только 2 Windows-теста `test_entrypoint_refuses_debug_*`; `tsc`, `npm run build` чистые; Playwright `c2c-messaging` 12/12 (1 `fixme`: ANTISPAM_MODE=hard — отдельный стек), `states` + `authz` зелёные после правки ожиданий (новый текст «Немає доступу до цієї розмови»; `states.spec.ts` редактирование теперь мокает `my-listings/<pk>/` — регресс 4.2, закрыт здесь). `openapi.yaml` перегенерирован против PostgreSQL. Факт: 1 сессия (оценка 2).
- Для владельца: шлём ли `{preview}` (начало сообщения) в Telegram и всем брокерам — сейчас да, как было; закрывать ли диалог по снятому импортному лоту (лоты заморожены, не проверяется); E12 (матрица прав импортных диалогов) — отдельной строкой не добавлена.

## Задача 4.2: форма объявления (2026-11-07)

- Бэкенд: `GET /api/v1/local/my-listings/<pk>/` (владелец или модератор, с телефоном; чужим 404), `GET /api/v1/local/config/` (лимиты фото и объявлений, `posting_open`). PATCH не затирает телефон (непустой, `+380XXXXXXXXX`/`0XXXXXXXXX`), ремодерация — только при реальном изменении `make/model/year/price/currency/description` (`is_substantive_change`). Лимит активных — в `validate()` (`non_field_errors`), 0 = без лимита, не действует на admin/модератора/внутренний staff, действует на брокера.
- Фронт: редактирование грузит `my-listings/<pk>/` и шлёт только изменённые поля; чужой видит «Оголошення не знайдено або ви не власник»; все ошибки ответа видны (поле, общий блок, 429); ошибка фото — на экране успеха со ссылкой «Додати фото»; лимиты фото и тип файла — из `/local/config/` (новый `components/local/photo-limits.ts`); год — текущий + 1; `ReportButton` показывает текст сервера; атрибуция (2.14) уходит при создании; при `posting_open=false` — сообщение вместо формы.
- Ревью безопасности: критичного нет; «важно» исправлено — брокер больше не обходит лимит, `currency` стала существенным полем, тесты прав owner-эндпоинта (модератор 200, брокер/staff 404) + строки в матрице прав и счётчике C2C-маршрутов.
- Проверки: backend 3011 тестов, падают только 2 Windows-теста `test_entrypoint_refuses_debug_*` (3 реестровых падения исправлены и перепроверены); `tsc`, `npm run build` чистые; Playwright `c2c-listing-form` + `c2c-flag`: 20 прошли, 0 упали, 2 `fixme` (ANTISPAM_MODE=hard — отдельный стек; повторная жалоба). `openapi.yaml` перегенерирован против PostgreSQL. Факт: 1 сессия (оценка 2).
- Для владельца: считать ли `contact_phone` существенным полем (смена телефона после одобрения без ремодерации — схема «одобрили и подменили»); журналировать ли просмотр модератором чужого телефона через `my-listings/<pk>/`.

## Задача 1.13: журнал аудита и блокировки пользователей (2026-11-07)

- Приложение `audit`: `AuditLog` только на добавление (`save`/`delete`/`queryset.update`/`delete` бросают `ImmutableAuditLog`), `audit.services.log_action` в той же транзакции, IP — только HMAC. Пишут: блокировка/разблокировка, назначение/снятие ролей, `approve_listing`/`reject_listing`, экшены жалоб. Журнал в админке видят только admin-роль (с `is_staff`) и superuser; add/change/delete нет никому; публичного API нет.
- `users.UserBlock` (история, одна активная блокировка — частичный `UniqueConstraint`, причина не пустая — `CheckConstraint`, `user` — `PROTECT`) + data-миграция для уже забаненных. `block_user`/`unblock_user` вместо `ban_user`/`unban_user`; staff, суперпользователя и себя блокировать нельзя; объявления скрывает `_hide_listings_of` (в 4.3 — `blocked`).
- Договорённость с 1.8: обезличивание не удаляет `UserBlock` и строку пользователя; хеш email для защиты от повторной регистрации — в 1.8. Разблокировка обезличенного не возвращает `is_active`.
- Экшены админки требуют право `change` и причину (промежуточная форма `users/templates/admin/action_reason.html`). Вход заблокированного с верным паролем: «Акаунт заблоковано. Зверніться до підтримки» (`code=account_blocked`), с неверным — общий ответ и столько же хешей пароля (тайминг).
- Ревью безопасности: критичного нет; «важно» исправлено — тайминг входа, гонка «одобрение после блокировки» (`select_for_update` и сверка статуса в `approve_listing`/`reject_listing`). Вне раздела «Файлы» по необходимости: `users/views.py` (`code` в 401), `frontend/lib/auth-context.tsx` (текст), `.env.docker.example`.
- Проверки: backend 2990 тестов, падают только 2 Windows-теста `test_entrypoint_refuses_debug_*`; `tsc`, `npm run build` чистые; Playwright `moderation-audit` (chromium): 2 прошли, 3 `fixme`. Факт: 1 сессия (оценка 2).
- Для владельца: (1) e2e с admin и заблокированным — `fixme`, нужны `admin@e2e.test` и `blocked@e2e.test` в `e2e_seed` (как 3.1/3.4a); (2) у группы «Адміністратори» нет `change_customuser`, поэтому блокирует пока только superuser — выдать право миграцией или оставить так; (3) желательно из ревью: отдельный ключ HMAC для IP вместо `SECRET_KEY`, триггер PostgreSQL против UPDATE журнала.

## Обзор проекта 2026-11-11 (недостатки и задачи)

- 8 субагентов по областям, 74 находки, после слияния — 30 задач: этап 10 в `ROADMAP.md`, отчёт `docs/audit/41_REVIEW_2026-11-11.md`.
- Главное: итог калькулятора в USD занижен (10.1), CI красный (10.2), фото объявлений не грузятся (10.3), ветка не слита в `main` (10.4).
- Код не менялся. Нужны решения владельца: формула итога в USD и заморозка новых C2C-задач до пилота с брокером.

## Задача 9.50: визиты лендингов и отчёт о воронке (2026-11-06)

- Ключ `landing_visit`: один POST за вкладку на `/prigon/[slug]`, без cookie.
- `metrics/reports.py`, команда `weekly_funnel_report` (`--days`, `--dry-run`), beat по понедельникам в 09:00, Telegram (`FUNNEL_REPORT_CHAT_ID`) и email (`FUNNEL_REPORT_EMAIL`).
- В отчёте только счётчики, порогов в коде нет: репозиторий публичный. Депозит и выкуп — события журнала за период, не когорта.
- Ревью безопасности (2026-11-07): источник с длинным рядом цифр в отчёте показывается как «(приховано)»: `clean_attribution` пропускает цифры, а это может быть телефон. Telegram — доставка «хотя бы раз», копия содержит только счётчики.
- Проверки 2026-11-07: backend 2941 тест (2 падают только на Windows, `test_entrypoint_refuses_debug_*`), `tsc` и `npm run build` чистые, Playwright `metrics` 4 из 4. Факт: 2 сессии.
- Для владельца: заполнить две переменные (`docs/LAUNCH_CHECKLIST.md`).

## Задача 9.51: точность сборов аукционов (2026-11-06) — ◐

- Сетки Copart (public и licensed до 25 авто в год) и IAA (public) сняты со страниц аукционов в `pricing/data/*.csv` (`source_url`, `checked_at`); сид читает CSV. Расхождения закрыты: Copart environmental $15, IAA service fee $105 с 01.10.2026, новый title handling $20 (IAA), virtual bid по цене и титулу (берём Live Bid, он дороже).
- `AuctionFixedFee`: `bid_min`/`bid_max` (границы с копейками), тип `title_handling`; чистый калькулятор подбирает сбор по ставке, разбивка и снимок получили `title_handling`. Старые расчёты читаются.
- «Ставки аукциона станом на <дата>» и красная пометка, если сверка старше 90 дней; список «що не входить» из `CalculatorSettings` под результатом и на лендинге.
- `check_fee_tables` (только чтение, код 1 при расхождении) и `seed_auction_fees --update` (закрывает старые, ничего не удаляет). На работающей БД `--update` нужен один раз.
- Остаток: диапазон «від–до»; Copart broker, IAA licensed и IAA EH&S — baseline. Вопросы владельцу — в отчёте сессии.

## Задача 6.8: LCP на мобильном, баннер cookie (2026-11-07) — ◐

- Замер: Lighthouse 12.8.2, mobile, simulated throttling, e2e-стек в Docker на Windows, по 3 прогона, медиана LCP (мс). Отчёты в scratchpad, не в репозитории.

| Страница | До | После | LCP-элемент до → после |
|---|---|---|---|
| `/calculator` | 2764 | 2236 | текст баннера → h1 |
| `/prigon/e2e-toyota-camry` | 2898 | 2219 | текст баннера → h1 |
| `/` | 2471 (2221–2582) | 2561 (2545–2600) | h1 → h1 |

- Причина на `/calculator` и `/prigon`: абзац баннера (`text-sm`, после гидратации) был самым большим текстом первого экрана. Правка: `text-xs sm:text-sm` у абзаца баннера (текст, логика согласия и Consent Mode не менялись); теперь баннер меньше h1 и LCP-кандидатом не становится. CLS 0–0,0005.
- Не достигнуто: на `/` LCP-элемент h1 (баннер ни при чём), значение 2,2–2,6 с в пределах разброса замера, медиана около цели. Причину в самой главной не исследовал. `/ua` не мерился (замер зависает).
- Автотест вклада баннера в LCP не добавлен: без throttling кандидат LCP в баннере в Playwright не воспроизводится (проверено мутацией: возврат `text-sm` тест не краснил), поэтому пустой тест не оставлен. Добавлен тест «site-settings недоступен: банер показывается и работает».
- Осталось: подтвердить LCP на реальном сервере (пункт в LAUNCH_CHECKLIST), разобраться с `/`.

## Задача 9.47: сетевой предохранитель в воркерах --parallel (2026-11-07)

- Причина: при spawn (Windows, macOS) воркер стартует без патча `socket` родителя, при fork он наследовал его. Правка: установка предохранителя вынесена в `install_network_guard()` (идемпотентно), её вызывает основной процесс и хук `process_setup` у `GuardedParallelTestSuite`; `IsolatedDiscoverRunner.parallel_test_suite` указывает на него.
- `tblib==3.2.2` добавлен в `requirements.txt` (единственный файл зависимостей: его же ставят CI, `pip-audit -r requirements.txt` и Docker-образ; пакет без зависимостей). Без `tblib` Django не передаёт traceback исключений из воркеров.
- Тест `tests/test_parallel_guard.py` запускает отдельный процесс `manage.py test tests.probe_parallel_guard --parallel 2` с принудительным spawn; зонд доказывает, что он в воркере (`multiprocessing.parent_process()`) и что соединение заблокировано. Мутации (убрать хук, убрать установку, убрать `parallel_test_suite`) делают тест красным.
- Локально на Windows `--parallel 4` работает (spawn): `core` + `tests` 274 теста OK, полный прогон — см. отчёт. На Linux (fork) в CI проверка идёт через тот же тест (spawn принудительно), отдельный `--parallel` прогон в CI не добавлялся.

## Задача 9.58: scripts/e2e-run и флаг E2E_RELAX_THROTTLES (2026-11-07)

- `scripts/e2e-run.sh` (+ `.ps1`, запускает Git Bash): сверка ключей `.env.e2e` с шаблоном (печатаются только имена), `docker compose down` без `-v`, подъём e2e-стека, FLUSHALL, seed, Playwright с аргументами, затем всегда cleanup и возврат dev-стека; код возврата = код Playwright. Shell-тест сверки в `check-infra.sh` (`shell-tests`).
- `E2E_RELAX_THROTTLES` (`core/throttle_relax.py`): ослабляет лимиты DRF до 100000/час только при `E2E_SEED_ALLOWED=true`; `client_errors` (реальный 429 в `error-monitoring.spec.ts`) и блокировка входа `LOGIN_*` не затрагиваются. В `.env.e2e.example` один флаг вместо 12 `THROTTLE_*_RATE`; в боевых шаблонах выключен; `launch_check` на проде = ошибка.
- Локальный `.env.e2e` старше шаблона теперь падает с понятным списком недостающих ключей (гипотеза M13 о причине 429).
- Обкатка 2026-11-07: первый запуск остановился с кодом 2 и списком недостающих ключей `B2B_ENABLED, OIDC_ENABLED`: локальная копия `.env.e2e` действительно устарела (подтверждение гипотезы M13); после дописывания ключей `@smoke` на chromium: 35 passed, код 0; `lead`, `metrics`, `mobile` на всех проектах: 74 passed, 1 skipped, 1 failed (`lead.spec.ts:219`, `page.goto` timeout 30 с на холодном старте, не 429; при повторе 8 passed). После каждого прогона dev-стек поднят заново.
- По ревью безопасности: `E2E_SEED_ALLOWED` для флага сравнивается строго `true`, как в `e2e_seed`; `launch_check` на проде ругается и на `E2E_SEED_ALLOWED=true`; подключение флага в `settings.py` проверено тестом в отдельном процессе. `launch_check` запускается только вручную: на сервере его нужно выполнять перед открытием (пункт чек-листа).
- Предложение правки `CLAUDE.md` (раздел E2E: запуск через `scripts/e2e-run.ps1`) в отчёте, файл не менялся без согласия владельца.

## Задача 9.57: пилот Telegram-каналов (2026-11-07) — ◐

- `LocalListing.source_channel` (имя канала без `@`, формат Telegram: латиница, цифры, `_`, 5–32 символа, первая буква; нормализация `@`; проверка `\Z`, не `$`). Править может superuser и admin с правом изменения, модератор — только чтение. Публичный API отдаёт поле только на чтение, создать и изменить через API нельзя.
- Бейдж `ChannelBadge` на карточке и странице объявления: ссылка собирается из проверенного имени на фиксированный хост `t.me`, `rel="nofollow noopener noreferrer"`; чужие хосты, `javascript:` и некорректные имена ссылку не дают (`lib/channel.ts`, проверено без браузера). ПДн продавца не выводятся.
- Команда `channel_report [--days 14]`: заявки по `Lead.utm.source = tg_<канал>` (регистр не важен) и число активных объявлений канала; только счётчики. Визиты с канала в базе не хранятся, смотреть в аналитике. `leads/funnel.py` (9.50) не менялся.
- Миграция только добавляет поле. `openapi.yaml` перегенерирован на PostgreSQL, в коммите только строки `source_channel`.
- Для владельца: согласие каналов, условия, абзац в `rules`, метка источника, отбор каналов (пункт в LAUNCH_CHECKLIST).

## Задача 9.54: JSON-LD и текст /calculator (2026-11-07) — ◐

- `lib/jsonld-core.ts` (чистые функции, проверяются без браузера) и `lib/jsonld.ts` (привязка к `SITE_NAME`/`SiteSettings`), серверный компонент `components/seo/JsonLd.tsx`. Главная: `Organization` + `WebSite`; `BreadcrumbList` на `/prigon`, `/prigon/[slug]`, `/calculator` (через layout), `/how-it-works` (только опубликованная).
- Контакты и название юрлица только из настроек сайта; пустые не выводятся; ЄДРПОУ не выводится; `<`, `>`, `&`, U+2028/2029 экранируются; `sameAs` только http(s). CSP (`script-src 'self' 'unsafe-inline'`) не нарушается, проверено в e2e.
- `/calculator`: блок «Як рахуємо» без цифр, ссылки на `/prigon` и `/how-it-works`; `/how-it-works` → `/prigon`, `/prigon` → калькулятор. `noindex` остаётся, в sitemap страницы нет, canonical без query.
- Осталось: снять `noindex` и добавить в sitemap после сверки ставок с брокером; `Vehicle` + `Offer` с 9.9.

## Задача 9.56: «email завжди» и письмо брокеру без ПДн (2026-11-07)

- `LeadNotificationSettings.email_always` (админка, по умолчанию выключено): письмо брокеру уходит и при доставленном Telegram. Дубли исключает идемпотентность `notify_broker_email` по `email_status`; заявка не считается недоставленной, если дошёл один канал (досыл её не берёт).
- Письмо без ПДн: `notify.email_context()` обнуляет имя, телефон, email, контакт в мессенджере, комментарий, referrer, page_url; источник = UTM или только домен referrer. Шаблон из админки вернуть эти поля не может. Миграция 0011 заменяет сохранённый дефолтный текст из 0010 на безличный, изменённые владельцем тексты не трогает.
- Outbox и логи: тема и тело без ПДн, в логах только `lead_id` и класс ошибки. Тесты `leads/tests_email_always.py`; обновлены тесты 2.12, ждавшие ПДн в письме.
- Для владельца: включить галочку после настройки SMTP; контакты клиента в письме не приходят (вход в кабинет по ссылке).

## Задача 9.55: runbook и сторож для Celery и бэкапа (2026-11-06) — ◐ (код готов; учения на сервере — владелец)

- В ROADMAP добавлены строки 9.49–9.58 (этап 9). Коммерческие условия в репозиторий не вносятся: он публичный.
- `core.tasks.send_celery_heartbeat` раз в 5 минут пингует `CELERY_HEARTBEAT_URL` (пусто = выключено; `expires` 240 с, чтобы при мёртвом worker пинги не копились; в лог только тип ошибки). `docker/backup/backup.sh` пингует `BACKUP_HEARTBEAT_URL` после успеха, в образе бэкапа добавлен `curl`.
- `CELERY_HEARTBEAT_URL` обязателен в `launch_check` (группа «Моніторинг»), пункт в LAUNCH_CHECKLIST, новый `docs/RUNBOOK.md`.
- Мутации: без `raise_for_status`, с `exc` в логе, без `InvalidURL`, без `|| err` в `backup.sh` — тесты красные, код восстановлен.
- 2026-11-07: алерт на рост `FailedTask` — `core.tasks.alert_failed_task_growth` раз в 10 минут: порог и окно из `.env` (`FAILED_TASK_ALERT_*`), Telegram и/или email, в тексте только счётчик и имена задач, дедупликация кэшем (набор задач × пауза), сбой канала не роняет задачу и снимает ключ. Тесты `core/tests_failed_task_alert.py`.
- Осталось: команды runbook на настоящем VPS не прогонялись (учения в конце файла).

## Задача 7.7a, сессия 2: Lighthouse и финальный прогон ВОЛНЫ-1 (2026-11-03) — ЗАВЕРШЕНО

- **Lighthouse 12.8.2, mobile (simulated throttling), локальный e2e-стек Docker на Windows** (цель эталона O6: LCP < 2,5 с):

  | Страница | Perf | A11y | BP | SEO | LCP | CLS | TBT |
  |---|---|---|---|---|---|---|---|
  | `/` | 97 | 100 | 100 | 100 | 2,53 с | 0 | 60 мс |
  | `/calculator` | 96 | 100 | 100 | 66 | 2,74 с | 0,002 | 50 мс |
  | `/prigon/e2e-toyota-camry` | 95 | 100 | 100 | 91 | 2,87 с | 0 | 50 мс |
  | `/ua` (C2C, на проде выключен) | 96 | 100 | не измерено (PROTOCOL_TIMEOUT, 2 попытки) | 100 | 2,71 с | 0 | 80 мс |

  LCP чуть выше цели; на `/calculator` и `/prigon` LCP-элемент — текст баннера cookie (`CookieBanner.tsx:69`, рендерится после гидратации). По правилу задачи не чинится здесь: новая задача **6.8 [РОСТ]** (`docs/tasks/6.8-lcp-mobile.md`). Цифры локального Docker на Windows пессимистичны — повторить замер на сервере.
  SEO: `/calculator` 66 — намеренный `noindex` (демо-ставки, `app/calculator/layout.tsx`), в LAUNCH_CHECKLIST добавлен пункт о снятии после проверки ставок. `/prigon` 91 («нет meta description») — ложное: Next 16 отдаёт метаданные браузерам потоком, Googlebot получает `description` и `index, follow` в `<head>` (проверено curl с UA Googlebot).
- **Финальный прогон:** backend 2779 тестов (sqlite; 2 известных Windows-падения `test_prod_settings`, нужен bash), PostgreSQL — CI; `ruff` чисто; `makemigrations --check` — нет изменений; `check --deploy` на прод-переменных — только W005/W021 (HSTS subdomains/preload выключены намеренно по 7.1, флаги владельца), прочее — нет Redis/Turnstile в окружении проверки; `openapi.yaml` = генерация на PostgreSQL e2e-стека (0 строк разницы); фронт: `tsc` ок, `build` ок, `lint` 0 ошибок (36 предупреждений); `scripts/check-infra.sh` 6/6.
- **Playwright** (чистый e2e-стек, все проекты, desktop + mobile, `@smoke`, `security-headers`): **518 passed, 0 failed, 69 skipped** (fixme/tls/браузерные пропуски), 11,1 мин, без перепрогона. TLS-стенд, страницы 503, backup → restore → verify — зелёные в CI (run на 3fc4870).
- Локально на Windows `scripts/restore.sh` и `backup-verify.sh` не запускаются (нужен `python3` для имени compose-проекта) — на Linux-сервере и в CI работают; бэкап локально создан.
- Ловушка: Playwright из Git Bash требует `E2E_PASSWORD` в окружении (тот же, что в `.env.e2e` для `e2e_seed`).

## Задача 7.1, сессия 2: закрытие остатка — эхо-тест Cloudflare, ручная CSP, повторное ревью (2026-11-03) — ЗАВЕРШЕНО

- Проверено CI (run 41652650710, коммит 4616c0a): `nginx -t` по всем `TLS_MODE`, полный Playwright с CSP (включая `security-headers.spec.ts`), страницы 503 при остановленных frontend/backend, `ADMIN_ALLOWED_IPS`, TLS-стенд `selfsigned` (HSTS без preload, 301 на https). Локально `nginx -t` для 4 режимов после правок — успешно.
- Ручной проход CSP (dev-стек, строгий режим, не Report-Only): `/`, `/calculator` (расчёт 201, форма заявки), `/how-it-works`, `/prigon`, `/login`, `/ua` — нарушений в консоли нет, все запросы на свой origin. Опубликованных `/prigon/<slug>` на dev-стеке нет (покрыто e2e в CI).
- Новый `scripts/tests/test_cloudflare_realip.sh` (Docker: настоящий nginx из шаблонов + эхо-backend): CF-диапазон → IP из `CF-Connecting-IP`; чужой источник → заголовок игнорируется; без файла диапазонов и с посторонней строкой → nginx не стартует; CF + `TRUSTED_PROXY_IPS` → не стартует; цепочка через балансировщик без CF → подставленный префикс XFF отброшен. 23 проверки, мутации (запрет сочетания, цепочка XFF у frontend, real_ip_header, доверие всем) красные. Шаг в CI (infra-lint).
- Ревью `security-reviewer`: критичного нет. Исправлено «важно»: (1) при `CLOUDFLARE_PROXY=true` `CF-Connecting-IP` принимался и от адресов `TRUSTED_PROXY_IPS` — теперь `set_real_ip_from` только диапазоны Cloudflare, сочетание с `TRUSTED_PROXY_IPS` — ошибка старта; (2) фальшиво-зелёные проверки цепочки XFF в новом тесте. «Желательно»: frontend получал XFF дважды и с префиксом клиента — теперь `$remote_addr`, как у API (фронт XFF не читает — проверено ревьюером); предупреждение при `CLOUDFLARE_PROXY=true` и `TLS_MODE=off`; комментарий `NUM_PROXIES` (всегда 1 за nginx).
- `nginx/cloudflare-ips.conf` — в `.gitignore` (создаётся на сервере `deploy.sh`); LAUNCH_CHECKLIST: обновление диапазонов раз в месяц (было расхождение «квартал/месяц»).
- Осталось владельцу (LAUNCH_CHECKLIST, не код): реальный Let's Encrypt (`scripts/init-letsencrypt.sh`), ssllabs, включение Cloudflare.

## Задача 5.5: Telegram — привязка, повторы уведомлений, секрет webhook (F9, F10, F12) (2026-11-03) — ЗАВЕРШЕНО

- F12 и F9 уже были исправлены в 5.1/3.4b (сверено): `hmac.compare_digest`, пустой секрет → 503, неверный/нет заголовка → 403; привязка в `atomic` + `select_for_update(of=('self',))`, условное погашение токена, занятый `telegram_id` → «вже прив'язано», `IntegrityError` в savepoint. Добавлены регрессионные тесты: гонка одним токеном на PostgreSQL (`skipUnless`, 139 OK на временном Postgres), webhook без/с неверным секретом в `tests/test_authz_matrix.py`.
- F10: `send_notification` на `ResilientTask`, `retry_backoff=60`, `retry_backoff_max=900`, 3 повтора; сеть (`TelegramNetworkError`) и 5xx (`TelegramServerError`, правка `telegram_bot/provider.py` вне списка) → `ConnectionError` → повтор; `TelegramRetryAfter` → `retry(countdown=min(retry_after+1, 600))` вне блока `except` (без `__context__` с chat_id), на последней попытке `ConnectionError('TelegramRetryAfter')` → `FailedTask`; в `FailedTask`, health и логах нет текста и `telegram_id` (тест на реальном `apply` без мока `retry`). Без токена — `not_configured` без повторов. Заявки брокеру (2.12) идут своим путём, не затронуты.
- Ревью безопасности: 3 «важно» (утечка текста/chat_id через `MaxRetriesExceededError`, фальшивые тесты, слишком короткие паузы повторов) и 3 недочёта исправлены.
- Известное ограничение: при `acks_late` и падении воркера после отправки возможен дубль уведомления.
- Вне раздела «Файлы»: `telegram_bot/provider.py` (5xx → повтор), `task_ledger/tests.py` (тест 8.9 «acks_late только у ResilientTask» брал `send_notification` как пример чужой задачи — заменена на `flush_expired_tokens`).
- Проверки: полный backend 2779 (единственное новое падение — этот тест 8.9, исправлен, `task_ledger` OK; 2 известных Windows-падения), ruff и makemigrations чистые.
- e2e на чистом стеке: 516 passed, 69 skipped, 2 failed — `broker.spec.ts:153` @mobile (mobile-chrome/safari): фикстурная заявка не на первой странице списка брокера, потому что спеки заявок перед полным набором прогонялись отдельно ещё раз и добавили заявки; при одиночном проходе (прогоны 2.17 и 3.4a, CI) тест зелёный. Ловушка: тест зависит от числа заявок брокера. Попутно: экспорт переменных `.env.e2e` в shell перекрывает `.env` при `docker compose up` dev-стека (backend 503, redis AuthenticationError) — поднимать dev-стек из чистого окружения.

## Задача 3.4a, сессия 2: закрытие находок аудита A1–A15 (2026-11-03) — ЗАВЕРШЕНО

- Сверено и уже было (с тестами): A1 (`extend_schema` на `CalculateView`), A2 (real без `EMAIL_HOST` — не налаштовано; добавлены тесты на dummy-бекенд), A4 (`NBU_RETRYABLE` в задаче и команде).
- Доделано: A3 — повторы письма в settings (`EMAIL_RETRY_BACKOFF`=60, `EMAIL_RETRY_BACKOFF_MAX`=900, `EMAIL_MAX_RETRIES`=6, в шаблонах `.env`), тест повтора на `SMTPException`; A5 — заглушками считаются и `*.example`, `*.local`, `.invalid`, `.localhost`; A6 — тело в `OutboxMessage` через `scrub(mask_secrets())`, ссылки подтверждения/сброса без `uid`/`token` (тест на настоящих ссылках `users/emails.py`); A7 — НБУ/демо не перезаписывают курс `source='manual'`, правка курса в админке ставит `manual`.
- Сделано: A8 — `email_sent` в 201 регистрации (почта настроена, `SITE_URL` задан, не demo; одинаково для нового и занятого email — тест сравнивает ответы целиком), фронт регистрации не пишет «надіслали» при `false`; A9 — пропуск письма в воркере → `record_error('email')` + WARNING; A10 — пустой `NBU_API_URL` → адрес по умолчанию; A11 — давность по самой старой из USD/UAH и USD/EUR; A12 — `fetch_and_save_rates` атомарно и возвращает только изменённые курсы («Курс оновлено 0»); A13 — `exchange_rate_info` — чистая функция в `pricing/calculator.py`; A14 — `_redact` = `scrub(mask_secrets())`; A15 — `assertNotIn` в тестах маскировки.
- Вне раздела «Файлы»: `users/serializers.py`, `frontend/app/register/page.tsx`, `docs/LAUNCH_CHECKLIST.md`, `users/tests_email_verify.py`. `openapi.yaml` (PostgreSQL): `email_sent` в ответе регистрации.
- Ревью безопасности: критичных и важных нет; 5 недочётов (тексты demo, точность `email_sent`, сила тестов A6/A8, ручной курс через админку) исправлены.
- Отдельно (коммит d97feab): `kombu==5.6.2` — kombu 5.7 требует redis-py ≥ 6.1, celery_worker на свежей сборке падал `VersionMismatch` (e2e в CI 2026-11-03).
- Факт 2 сессии из 2 (1-я — 2026-10-25).

## Задача 2.17: тиры сборов, дата расчёта, фильтр цены, санитайзер FailedTask (E9, E10, E11, B6) (2026-11-03) — ЗАВЕРШЕНО

- E9: `AuctionFeeTier.clean()` отклоняет пересечение `bid_min..bid_max` (границы включительные, как в `lookup_tier`; `bid_max` пусто = ∞) при том же auction/member/payment/title и пересекающемся периоде, саму запись исключает; «Діапазон перетинається з існуючим тиром». Уже существующие пересечения — system check `pricing.W001` только при `manage.py check --database default` (обычный `check` в БД не ходит). В LAUNCH_CHECKLIST §4.1.
- E10: `calculation_date` позже `timezone.localdate()` → 400 «Дата не може бути в майбутньому»; во view дата по умолчанию тоже `timezone.localdate()`.
- E11: `task_ledger/sanitize.py` — по умолчанию маска (`<str:N>`, `<int>`, `<list:N>`…), открыто только аргументы из `SAFE_ARG_NAMES` (id) и только если значение — число/строка из цифр/UUID; позиционные args получают имена из сигнатуры задачи (`signals._param_names`). `safe_error`: обрезка `DETAIL:` (IntegrityError PG) + `scrub(mask_secrets())`. Старые записи FailedTask с открытыми строками удаляются по `FAILED_TASK_RETENTION_DAYS`.
- B6: валидация цены уже была в HEAD (`_decimal`), добавлены тесты на `abc`, `1e999`, `--`, `NaN`, `±Infinity` → 400 с ключом параметра.
- Вне раздела «Файлы»: `task_ledger/signals.py` (имена аргументов для E11), `pricing/apps.py` (system check), `pricing/tests_correctness.py` (расчёт через view на вчера/завтра), `frontend/e2e/calc-audit.spec.ts` (новый).
- Ревью безопасности: «важно» — текст ошибки в FailedTask (токены/VIN) и ложнозелёный e2e — исправлены; недочёты 3, 4, 6, 7, 8 исправлены, 9 — в чек-листе.
- Проверки: полный backend 2738 (после правки check — 914 OK в pricing/integrations/task_ledger/local_listings/core; 2 известных Windows-падения `test_entrypoint_refuses_debug_*`), ruff и makemigrations чистые; e2e на чистом стеке 516 passed, 69 skipped, 0 failed; calc-audit 5/5.

## Задача 1.18: сиды при старте контейнера (E1, E2) (2026-11-02) — ЗАВЕРШЕНО (локальный e2e не запускался, проверено CI)

- `seed_rates`, `seed_auction_fees`, `seed_regions` (все из `docker/entrypoint.sh`): засев только при пустой таблице, иначе «пропущено, справочник не пуст»; `--force` досоздаёт недостающее без `get_or_create` по `valid_from` и печатает созданное.
- E1: демо-курс только при пустой `ExchangeRate`, `NBU_MODE=demo` или `--force`. Пустая база (первый запуск, e2e) заполняется как раньше; новых env нет.
- Тесты `pricing.tests.TestSeedStartupSafety` (12, с мутациями); `pricing`, `local_listings`, `core` зелёные, ruff чисто. Ручной досев: `docker compose exec backend python manage.py seed_rates --force`.

## Задача 1.17: аккаунты — отзыв сессий, регистр email, лимиты, права в админке (D1–D9) (2026-11-02) — ЗАВЕРШЕНО

- D1: `CustomUser.set_password`/`set_unusable_password` для существующего pk → `save()` вызывает `revoke_all_sessions` в той же транзакции (админка, `changepassword`, API, анонимизация; явные вызовы из views убраны — сдвиг ровно один); пересчёт хэша при входе (`check_password`/`acheck_password`) сессии не отзывает.
- D2: email в нижнем регистре (`create_user`, `save`, сериализаторы), `get_by_natural_key` — `iexact`, `UniqueConstraint(Lower('email'))`; миграция `0020` при дублях падает со списком id и подсказкой (ничего не сливает).
- D3: `validate_password(user=…)`; D7: `UA_PHONE_VALIDATOR` в регистрации (пустой допустим; на фронте — подсказка `+380XXXXXXXXX`).
- D4: `users/throttles.py` — лимит по HMAC адреса, раздельные счётчики «сброс» и «вже є акаунт», `THROTTLE_PASSWORD_RESET_EMAIL_RATE=3/hour`; сверх лимита ответ нейтральный, письма нет (компромисс — в LAUNCH_CHECKLIST).
- D5: `_TESTING` = `argv[1:2] == ['test']`; D9: предохранитель ловит `connect_ex` и `sendto`.
- D6: поля прав readonly для не-superuser; `has_change_permission` = False для staff/superuser-объекта, если редактор не superuser (закрыт обход через форму пароля и смену email).
- D8: частичный `UniqueConstraint` pending-заявки дилера (`0021`, при дублях — стоп со списком), второй POST → 409.
- Ревью `security-reviewer`: критичного нет; 2 «важно» (обход D6 через `user_change_password`/email, падение 0021 на дублях) и недочёты исправлены. Не делалось: устаревший `session_version` при `save()` без `update_fields` у старого объекта (было до 1.17).
- Проверки: полный backend 2706 тестов — только 2 известных Windows-падения; users+core на PostgreSQL 18.4 (вкл. поток-тест D8); мутации по каждому D; `makemigrations --check` чисто; `tsc`, `npm run build` чисто; e2e на чистом стеке (account-hardening, register-flow, password, auth*, login-limit): 52 passed, 1 skipped (fixme P10). `openapi.yaml` против PostgreSQL (pattern телефона).
- E2E «админ сменил пароль» меняет пароль через `docker exec … manage.py shell` (нет суперпользователя в `e2e_seed`); имя проекта — `E2E_COMPOSE_PROJECT`.

## Задача 1.16: обновление уязвимых зависимостей (C1, C3, C4, C5) (2026-11-02) — ЗАВЕРШЕНО (Docker-стек и Playwright не запускались)

- Версии (из реестров PyPI/npm): next и eslint-config-next 16.2.9 -> 16.4.4; Django 6.0.6 -> 6.0.9; djangorestframework 3.17.1 -> 3.18.3; Pillow 12.2.0 -> 13.0.0 (мажор; 12.3.0 не закрывал все записи, pip-audit требовал 13.0.0); PyJWT 2.13.0 -> 2.15.1. SimpleJWT 5.5.1 (последняя) и остальные пакеты уязвимостей не имели. Транзитивно: sharp 0.34.5 -> 0.35.5, postcss (внутри next) 8.5.23; `npm audit fix` без --force поднял source-map-js, baseline-browser-mapping и остальное в пределах диапазонов (package.json не менялся, кроме next/eslint-config-next).
- pip-audit 2.10.1 ДО: 93 записи в 4 пакетах (Pillow 12.2.0 - 64, PyJWT 2.13.0 - 15, Django 6.0.6 - 9, DRF 3.17.1 - 5; pip-audit не печатает severity). ПОСЛЕ: No known vulnerabilities found.
- npm audit --omit=dev ДО: 6 (1 critical - next, 4 high - next/postcss/sharp/source-map-js, 1 moderate). ПОСЛЕ: found 0 vulnerabilities (`--audit-level=high` код 0).
- Совместимость: правок кода не потребовалось. Pillow 13 убрал Python 3.10, `ImageCms.product_name/info`, `ExifTags.IFD.Makernote`, `Image._show` - в проекте не используются (`core/uploads.py` использует Image/ImageOps/ImageFile/UnidentifiedImageError). Конфиг `images` в `next.config` менять не пришлось: `npm run build` проходит.
- `npm run build` (NEXT_PUBLIC_API_URL/SITE_URL=http://localhost) и `npx tsc --noEmit` чисто; `npm run lint` - 0 ошибок, 36 предупреждений (react-hooks, не от обновления). `makemigrations --check --dry-run` - без изменений. `check --deploy` на прод-настройках: предупреждений безопасности (security.W*) нет; остались только drf_spectacular.W001 про type hints в messaging/serializers.py (не от обновления); `docs/openapi.yaml` не перегенерирован (против PostgreSQL не запускалось; схема от обновления DRF/Django не должна меняться, CI проверит).
- Регрессионные тесты: JWT-просроченный/мусорный cookie, ротация refresh с blacklist, загрузка не-изображения с `.jpg` (400) и снятие EXIF/GPS (201) уже были (`users/tests.py`, `tests/test_uploads.py`, `local_listings/tests.py`) - не дублировались. Добавлен `users.tests::test_forged_signature_cookie_on_protected_is_401` (access, подписанный чужим ключом -> 401).
- Прогон: полный backend 2653 теста, красные только 2 известных Windows-падения `tests.test_prod_settings.DjangoStartupTests.test_entrypoint_refuses_debug_*`. `--parallel` на этом наборе падает с `cannot pickle 'traceback'` (маскирует падения) - гонять последовательно.
- CI: у джобы `dependency-audit` снят `continue-on-error`, она добавлена в `needs` джобы `deploy` (`.github/workflows/ci-cd.yml`).
- Не сделано: Playwright smoke (`/_next/image` с внешним хостом, загрузка фото) - e2e-стек запускает владелец; образы frontend/backend нужно пересобрать (`docker compose build`).

- Проверено основной сессией (2026-11-02): стек пересобран через `deploy.sh` (новые next/Django), Playwright полный набор 509 passed / 0 failed; `/_next/image?url=<внешний хост>` и `url=http://169.254.169.254/` → 400 (не проксируется); `openapi.yaml`, сгенерированный против PostgreSQL, совпадает с закоммиченным.

## Задача 1.15: LiqPay, срочное закрытие находок аудита F1–F6, F12, F14 (2026-10-29) — ЗАВЕРШЕНО

- Финальные проверки (2026-10-29): ревью `security-reviewer` — критичного нет, «важно» (прод-шаблон `LIQPAY_SANDBOX=true` фактически оставлял F6 открытым) и 5 «желательно» исправлены; backend 2605 тестов (2 известных Windows-падения `test_prod_settings`); e2e на чистом стеке через `deploy.sh` — 509 passed, 0 failed; `openapi.yaml` перегенерирован против PostgreSQL (изменились только описания платёжных эндпоинтов).
- CI на PostgreSQL поймал то, чего нет на sqlite: `select_for_update().select_related(<nullable FK>)` → «FOR UPDATE cannot be applied to the nullable side of an outer join» (27 ошибок, на проде падал бы каждый callback). Исправлено `select_for_update(of=('self',))` в `payments/services.py`; платёжные тесты теперь прогоняются и локально на временном Postgres 18. Заодно 4 класса каталога в `local_listings/tests.py` чистят LocMem-кэш в `setUp` (счётчики троттлинга от предыдущих классов давали 429 в совместном прогоне).

- F1: `LiqPayNotConfigured` в `payments/liqpay_client.py` (`decode_callback` при пустом/плейсхолдерном приватном ключе) и в `LiqPayProvider.decode_callback` (режим off, нет ключей). «Настроено» считает один `provider.is_configured()` (checkout, promote, callback); view отвечает 503 до БД (ранний 503 из 6.7 сохранён) и на `LiqPayNotConfigured` из decode.
- F2: legacy checkout закрыт `PAYMENTS_LEGACY_CHECKOUT_ENABLED=false` (404, `Payment` не создаётся; тоже требует `PAYMENTS_ENABLED`). При включении: листинг только свой (чужой = 404), цена из `payments.services.legacy_price_for` (сейчас цен нет -> любой `purpose` = 400), `amount/currency/server_url/result_url` из тела игнорируются (сериализатор их не читает). `Payment.unlock_listing()` требует `listing.seller == payment.user` и статус `in_transit`.
- F3: callback в `transaction.atomic()` + `select_for_update` по `order_id`. `COMPLETED` конечный (допустим только `reversed`), `REVERSED` конечный. Эффект — `payments.services.apply_payment_effect` (под `select_for_update`, однократно по `Payment.applied_at`). Миграции: `0004_payment_applied_at` (схема), `0005_backfill_applied_at` (completed -> `applied_at = updated_at`; у `Payment` есть `updated_at auto_now`, это момент последней записи, т.е. не раньше смены статуса; обратная операция noop, данные не удаляются).
- F4: `amount` (`Decimal`), `currency`, `action == 'pay'` сверяются с `Payment`; расхождение или отсутствие поля -> `failed`, `liqpay_raw` сохранён, WARNING без `order_id`, ответ 200, эффекта нет. У уже `completed` платежа расхождение только логируется.
- F5: `build_liqpay_urls(order_id)` строит `server_url` и `result_url` (`{SITE_URL}/me`) только из `SITE_URL`; в promote и legacy checkout.
- F6: выбран вариант «дефолт `LIQPAY_SANDBOX=false`» без `ImproperlyConfigured`. Статус `sandbox` -> `completed` только при `LIQPAY_SANDBOX=true`, иначе `failed` + WARNING (`LiqPayProvider.map_status`). Проверка ограничивается настройкой, а не `LIQPAY_MODE=sandbox`: режим `sandbox` с `LIQPAY_SANDBOX=false` даст checkout с `sandbox=1`, а callback отклонит (безопасная сторона; в шаблонах и чек-листе сказано задавать оба согласованно). e2e-стек: `.env.e2e.example` уже имеет явный `LIQPAY_SANDBOX=true` и пустые ключи (платежей нет), правка не нужна.
- F12: `hmac.compare_digest` уже стоял в `decode_callback` (6.7/06-S10); закрыто тестами.
- Ответы callback: неверная подпись/формат -> 400 `{"detail": "invalid"}`; неизвестный `order_id` -> 200 `{"ok": false}`; `order_id` и причина в тело не попадают.
- `launch_check`: ошибка при `PAYMENTS_LEGACY_CHECKOUT_ENABLED=true` на проде, предупреждение при `LIQPAY_SANDBOX=true` и включённых платежах. Шаблоны `.env.example`, `.env.docker.example`: `PAYMENTS_LEGACY_CHECKOUT_ENABLED=false`, комментарии про `LIQPAY_SANDBOX`/`SITE_URL`. LAUNCH_CHECKLIST раздел 2.6 обновлён (раздел 0 с аудитом C2 уже содержал ссылку); в `docs/tasks/4.1-liqpay-hardening.md` пометка «ядро сделано в 1.15».
- Тесты: новый `payments/tests_liqpay_security.py`; переписаны `payments/tests.py`, `payments/tests_flags.py`, `tests/test_e2e.py::TestLiqPayPaymentFlow` (теперь через promote, цена с сервера), `local_listings/tests.py` (callback с `action`, `LIQPAY_SANDBOX=True`), `core/tests_launch_check.py`. Тестовый блок `core/settings.py` задаёт `LIQPAY_SANDBOX=False`, `PAYMENTS_LEGACY_CHECKOUT_ENABLED=False` (тесты не зависят от локального `.env`).
- Прогон: полный 2594 теста, красные только 2 старых `tests.test_prod_settings.DjangoStartupTests.test_entrypoint_refuses_debug_*` (падают и без правок 1.15, entrypoint/окружение); 23 мутации красные, ruff и `makemigrations --check` чисто. Дополнительно поправлены `tests/test_authz_matrix.py` (checkout теперь 404 всем) и `users/tests.py` (тело 400 callback).
- Отклонения: тесты безопасности вынесены в новый файл вместо `payments/tests.py`; параллельный callback проверяется потоками только на PostgreSQL (на sqlite — последовательный повтор), мутация «убрать `select_for_update`» на sqlite не ловится; `docs/openapi.yaml` не перегенерирован (нужен PostgreSQL — действие владельца: `DATABASE_URL=postgresql://… python manage.py spectacular --file openapi.yaml`).
- Ревью `security-reviewer` 1.15: критичного нет; исправлено: прод-шаблон `LIQPAY_SANDBOX=false`, `launch_check` ERROR при бойовых ключах в режиме sandbox (на проде), `sandbox`-статус по реально выбранному режиму провайдера (не по сырому флагу), legacy checkout с серверным `order_id` и `ChoiceField(purpose)`, placeholder `change[_-]?me.*`, тесты сумм (99.0, '99.00', 99.99, 99.98), комментарии шаблонов.
- Осталось для 4.1: откат эффекта при `reversed`, `GET /payments/<order_id>/`, `/payments/config/`, фронт, `is_confirmed`, фискализация, Playwright.

---

## Задача SSO-1: вход через Keycloak (SSO) с учётками AD (2026-10-28) — ЗАВЕРШЕНО (ветка `feat/sso-keycloak` от `finish-site`)

- Сделано: `OidcIdentity` (миграция 0019), `users/oidc.py` (PKCE S256, обмен code через httpx, id_token RS256 через PyJWT + `PyJWKClient`, aud/iss/azp/exp/nonce), `users/oidc_views.py` (`oidc/start|callback|logout`, подписанная cookie `afy_oidc` 600 с), `link_oidc_user`, `AuthConfigView.oidc_*`, флаг `OIDC_ENABLED` (выключен = 404), nginx-лимит на start/callback, `docker-compose.sso.yml`, кнопка «Увійти через SSO» и тексты `sso_error`, выход через logout Keycloak по метке `afy_sso`, `e2e_seed` создаёт `ad_alice@corp.example.test` при `OIDC_ENABLED`, сценарий `frontend/e2e/sso.spec.ts` (`E2E_SSO=1`). Новая зависимость `cryptography` (бэкенд RS256 для PyJWT, не OIDC-библиотека).
- Отступления от файла задачи: `httpx` вместо `requests` (так весь проект); маршруты регистрируются всегда, а 404 при выключенном флаге отдаёт view (флаг читается на запрос, иначе `override_settings` в тестах не работает); «sub привязан к другому пользователю» по правилу «сначала sub» означает вход в того, к кому привязан, — отказ проверяется для гонки привязки и для «пользователь уже привязан к другому sub».
- Ревью security-reviewer: критичного нет; **важное исправлено** — аккаунт с неподтверждённым email и паролем по SSO не привязывается (иначе зарегистрированный на чужой адрес аккаунт достался бы владельцу адреса вместе с паролем злоумышленника); решение 6 сужено: `is_email_verified=True` ставится только аккаунту без пароля. Желательное исправлено: SSO-logout отзывает refresh, `error` из Keycloak чистится перед логом, DRF-лимит на start, `MultipleObjectsReturned` в команде, тесты `next`/троттлинга. Не сделано (желательное, решение владельца): требовать https в `OIDC_*` на проде; logout по GET (logout-CSRF, вред мал).
- Проверено: 46 тестов `users/tests_oidc.py` + мутации (22, все убиты); вживую на стеке Users & Roles (AD) + `docker-compose.sso.yml`: вход ad_alice по логину и по email, единый вход (сессия Keycloak жива → формы нет), `ad_disabled` и неверный пароль не пускают, `demo_user` без аккаунта → `no_account`, выход ведёт на logout Keycloak. `openapi.yaml` перегенерирован против PostgreSQL (+3 пути).
- Dev `.env`: `DEBUG=false` (backend падал по кругу из-за правила 7.2), `TLS_MODE=off` (как в `.env.docker.example`, иначе редирект на https), `OIDC_CLIENT_SECRET=dev-only-autoforyou-secret`. Пользователи `ad_alice`/`ad_bob@corp.example.test` (buyer, без пароля) созданы в dev-БД.
- Ловушка: nginx-зона `auth` (≈10 входов/мин с IP) срабатывает на подряд идущих e2e-прогонах SSO — ответ JSON 429, не страница.

---

## Задача 7.7a, сессия 1 из 2: шаблоны, тест полноты, launch_check, чек-лист (2026-10-28) — ◐ (сессия 2 после 1.15–5.5)

- Закрыто: 12-C1, 12-C2 (`NEXT_PUBLIC_DEMO_MODE` нигде нет, тест это проверяет), 12-C8, 12-C9. `.env.example` (прод: `ANTISPAM_MODE=hard`, `C2C_ENABLED=false`, `PAYMENTS_ENABLED=false`, Turnstile-ключи пусты), `.env.docker.example` (dev: `soft`, `C2C_ENABLED=true`), новый `frontend/.env.example` (+ `!.env.example` в `frontend/.gitignore`). Добавлены ANTISPAM_MODE, THROTTLE_*, LOCAL_LISTING_*, SELLER_BADGE_THRESHOLD, MEM_LIMIT_*, MEM_ALERT_PERCENT, BACKUP_*, C2C_SEED_THRESHOLD и др.
- `core/launch.py` (REQUIRED_VARS, значения шаблонов, проверки), `manage.py launch_check` (только SELECT; ошибка = код 1; `--wave 2` -> «задача 7.7b»; `--seed-threshold`), `core/tests_launch_check.py` (71 тест, плохое/хорошее на проверку, CaptureQueriesContext, 10 мутаций красные), `core/tests_env_templates.py` (29 тестов: код -> шаблоны, фронт -> шаблон, значения, секреты, пути и заголовки чек-листа; мутации шаблонов/чек-листа красные).
- `scripts/check-memory.sh` + `scripts/tests/test_check_memory.sh` (19 проверок в ubuntu:24.04, 2 мутации красные), шаг в infra-lint, shellcheck 0.9 чисто.
- LAUNCH_CHECKLIST: раздел 2.11, 7.13 (launch_check), check-memory в 7.11/7.12, раздел 8 (открытые решения), исправлен NUM_PROXIES=1 для Cloudflare; сервер копирует `.env.example`.
- Отклонения: `payments.services.unconfirmed_tariffs()` ещё нет (4.1) — используются `is_verified`/`confirmed_by_broker` тарифов; ошибка только при PAYMENTS_ENABLED. Флага «показ телефона гостям» нет — предупреждение капчи общее. SENTRY_DSN и копия BACKUP_S3_* считаются обязательными (ошибка) — подтвердить. Тест полноты в `core/tests_env_templates.py` (в core уже есть tests.py).
- Найдено вне файлов задачи: `deploy.sh:109`, `DEPLOY_NOTES.md:49,182`, `README.md:39` советуют `cp .env.docker.example .env` для сервера, а прод-шаблон теперь `.env.example` — привести к одному (новая мелкая задача). Локальный `db.sqlite3` не мигрирован (launch_check на нём падает без таблиц — не баг).
- Сессия 2: Lighthouse (главная, /calculator, /prigon/<slug>), финальный прогон (sqlite+Postgres, ruff, check --deploy, openapi, lint/tsc/build, Playwright, CI), запись в PROGRESS.

## Задача 7.5: деплой под любой VPS и CI deploy-джоба (2026-10-28) — ◐ (локальный стек проверен; реальный VPS и GitHub environment `production` — только на сервере; следующая: 7.7a)

- Закрыто: 12-Q1, 12-Q2, 12-Q11, 12-C4, 12-C7, 12-S11, часть 12-Q9; аудит C11, C5 (CI-часть), C2 (CI-часть).
- `deploy.sh` переписан: `.env` (или `DEPLOY_ENV_FILE`) читается как данные (без `source`), `--env-file` во всех вызовах compose, стандартные `COMPOSE_FILE`/`COMPOSE_PROJECT_NAME`; проверки (SECRET_KEY, пароли, DEBUG, CORS, DOMAIN в ALLOWED_HOSTS, https SITE_URL при TLS_MODE≠off, `<заглушки>` в URL); платформа по `uname -m` -> `DOCKER_DEFAULT_PLATFORM`; `--pull`, `--build`, `--skip-backup`, `--rollback`, `--smoke-e2e`; бэкап перед деплоем (пропуск, если БД ещё нет) и печать пути к дампу; `IMAGE_TAG=<git sha>`, `.deploy/current_tag`/`previous_tag` (в `.gitignore`); `up --wait` по core-сервисам, затем `up -d` для остальных (bot без токена завершается кодом 0); smoke `/healthz` и `/` через `curl --resolve ...:127.0.0.1` (не зависит от DNS/Cloudflare; для `external` допустим редирект); автооткат на предыдущий тег; предупреждение о замороженных флагах; `update-cloudflare-ips.sh` при `CLOUDFLARE_PROXY=true`.
- `docker-compose.yml`: `image: autoforyou-backend|frontend|backup:${IMAGE_TAG:-local}`; `build` только у `backend`, bot/celery_* берут тот же образ (проверено `up --no-start` в отдельном проекте: сборка идёт один раз).
- `scripts/server-setup.sh` (Docker из официального репозитория, deploy в группе docker, ufw, unattended-upgrades, swap при пустом `swapon --show`, `vm.swappiness`); `scripts/tests/test_deploy.sh` (заглушки docker/curl/uname/git; 70+ проверок, мутации проверены); `DEPLOY_NOTES.md` переписан; `.env*.example`: `COMPOSE_PROJECT_NAME`, `IMAGE_TAG`; LAUNCH_CHECKLIST: «Сервер и деплой».
- CI: `permissions: contents: read`; все actions по SHA; ruff 0.15.22; Postgres 18.4; джоба `infra-lint` (shellcheck, LF, compose config, тесты бэкапа и деплоя; заменила `backup-scripts`); `dependency-audit` (`continue-on-error` до 1.16); e2e поднимает стек через `./deploy.sh --build --skip-backup`; шаг «backend остановлен»; джоба «Deploy» (`vars.DEPLOY_ENABLED`, `workflow_dispatch`, проверка Secrets/Variables, `fingerprint`, post-deploy smoke по `vars.SITE_URL`); `.github/dependabot.yml`.
- `frontend/e2e/smoke.spec.ts` + проект `smoke` в `playwright.config.ts` (без логина; `auth-smoke.spec.ts` не затрагивается). Факт по коду: при остановленном backend главная рендерится (serverGet возвращает null), `/calculator` показывает «Не вдалося завантажити калькулятор» (без кнопки «Спробувати ще раз»); проверки подстроены под это.
- Решение (C2): gitleaks остаётся сканом рабочего дерева; историю не сканируем (токен из коммита `a47169c` отозван, шум без пользы).
- Ревью безопасности (правки): `EXPECTED_SHA` из CI (`github.sha`) сверяется с HEAD после `--pull`; `environment: production`, `needs` + secrets-scan и infra-lint, dispatch только с `main`; строгий разбор `.env` (формы `KEY = v`, `KEY: v`, `export` — ошибка с номером строки; ключи проверок берутся только из файла; запрещены BASH_ENV, PATH, GIT_* и т.п.); `*` в ALLOWED_HOSTS запрещён, `.example.test` покрывает поддомены; `curl -k` только для selfsigned и временного сертификата letsencrypt; теги из `.deploy/` проверяются, каталог 700; `server-setup.sh` берёт порты SSH из `sshd -T` (allow до enable); `pip-audit==2.10.1`; при `E2E_ALLOW_REMOTE=1` Playwright запускает только проект smoke.
- Проверено на локальном Docker (e2e-стек через `DEPLOY_ENV_FILE=.env.e2e COMPOSE_FILE=… ./deploy.sh --build --skip-backup`, TLS_MODE=off): первый деплой (тег 16281cf, все healthy, smoke); полный Playwright 508 passed / 1 failed → на перепрогоне зелёный (`smoke.spec.ts:62`, таймаут `goto('/ua')` по `load` — все `goto` в smoke переведены на `domcontentloaded`); `@backend-down` при остановленном backend — 2 passed; намеренно сломанный релиз (`raise` в `core/urls.py`) → backend unhealthy → автоматический откат на предыдущий тег, код 1, предупреждение про миграции; повторный деплой (aaaaaaa → 16281cf) — код 0.
- Найдено повторным деплоем и исправлено: nginx резолвит `backend`/`frontend` один раз при старте, у пересозданных контейнеров новые IP → `/` отдаёт 503 → откат на каждом релизе. `deploy.sh` после `up` делает `nginx -s reload` (тест в `test_deploy.sh`, мутация краснеет). Шире (для 7.1, вне файлов задачи): `resolver 127.0.0.11` + переменная в `proxy_pass`, и `proxy_connect_timeout 60s` — первый запрос к остановленному backend висит ~38 с, поэтому тест калькулятора `@backend-down` ждёт до 90 с.
- Локально на Windows: `COMPOSE_FILE` с `:` требует `COMPOSE_PATH_SEPARATOR=:`; в локальный `.env.e2e` дописаны недостающие ключи из `.env.e2e.example` (DOMAIN, TLS_MODE, флаги модулей) — deploy.sh требует DOMAIN.
- Ревью безопасности: критичного нет; 6 «важно» и 7 «желательно» исправлены (EXPECTED_SHA = коммит, прошедший CI; `environment: production`; строгий парсер `.env` и значения проверок только из файла; SSH-порт из `sshd -T` до `ufw enable`; pip-audit закреплён, C5 частично — блокирующей делает 1.16; отпечаток с сервера, не ssh-keyscan; запрет опасных ключей, `*` в ALLOWED_HOSTS, `curl -k` только selfsigned, проверка тегов, needs secrets-scan/infra-lint, remote-режим Playwright — только smoke).
- Backend полностью: 2455 тестов, 2 падения `tests/test_prod_settings.py` (bash `docker/entrypoint.sh` под Windows — известный локальный эффект, в CI зелёные; 7.5 их не касается).
- НЕ проверено: реальный VPS (`server-setup.sh` на чистой ВМ, Let's Encrypt, `external`), джоба Deploy по SSH и environment на GitHub, ARM-сервер (только мок `uname`).

## Задача 7.4: бэкапы Postgres и проверка восстановления (2026-10-28) — ЗАВЕРШЕНО (Docker-стек и e2e не запускались; следующая: 7.5)

- Закрыто: 12-S6. Сервис `backup` в `docker-compose.yml` (образ `docker/backup/Dockerfile` на `postgres:18.4-alpine` + aws-cli, gnupg, tzdata): `loop.sh` ждёт `BACKUP_TIME` (03:30, `BACKUP_TZ=Europe/Kyiv`), `backup.sh` делает `pg_dump -Fc -Z 6` во временный файл, `pg_restore --list`, `mv`, `.sha256`, архив `media`/`private_media` (каждый, только если свой S3-bucket не задан), локальная ротация 7/4/3 (`rotate.sh plan`, только после успешного нового дампа), метка `.last_success`. Права 600/700, каталог `BACKUP_DIR` (по умолчанию `./backups`, в `.gitignore` и `.dockerignore`). Секреты передаются через переменные окружения compose явным списком (не `env_file: .env`), в лог не попадают.
- Копия вне сервера: если задан `BACKUP_S3_BUCKET` — gpg AES256 (`BACKUP_ENCRYPTION_PASSPHRASE`) до отправки, `aws s3 --endpoint-url` (R2: регион `auto`, `AWS_*_CHECKSUM_*=when_required`), ротация там же. Без passphrase: код 1, «шифрование не настроено», в хранилище ничего не уходит.
- Скрипты хоста: `scripts/backup.sh --now`; `scripts/restore.sh <файл> [--media архив] [--yes]` (файл обязателен, умолчаний нет; подтверждение вводом имени проекта; проверка `.sha256`; архив медиа проверяется на пути вне `media/`, `private_media/`; стоп backend/celery/bot, страховочный `pre-restore_*.dump`, `pg_restore --clean --if-exists --no-owner`, `up --wait`, `manage.py check`); `scripts/backup-verify.sh [--file | --from-remote]` (временный контейнер Postgres на tmpfs, `migrate --check`, счётчики таблиц, метка `.last_verify` только при успехе).
- Healthcheck сервиса: `unhealthy`, если `.last_success` старше 26 ч (без метки — отсчёт от старта контейнера).
- Проверено вручную (`docker run`, временные контейнеры/тома, всё удалено): дамп тестовой БД, 2 строки в `users_customuser` -> бэкап -> удаление строк -> `restore-inner.sh` -> 2 строки вернулись; отправка в эмуляцию S3 (moto, MinIO недоступен: образы не публикуются), шифрование, листинг, `fetch-remote.sh` -> `pg_restore` в чистую БД (2 строки), неверная passphrase -> код 1; мусор вместо дампа -> «база не тронута»; права 600/700 в Linux-контейнере; healthcheck healthy/unhealthy (`touch -t`); `loop.sh` (неверный `BACKUP_TIME` -> код 2, расчёт ожидания 21 ч до 03:30 по Киеву, выход по SIGTERM). `scripts/tests/test_backup_rotation.sh`: 40 дней при 7/4/3 (ожидание считается независимо GNU date), неудачный pg_dump ничего не удаляет, S3 без passphrase; мутации (воскресенье в rotate, удаление до дампа) краснеют. shellcheck (koalaman/shellcheck) без замечаний, CRLF нет, `docker compose config` и `build backup` без ошибок.
- НЕ проверено (нужен стек): `restore.sh` и `backup-verify.sh` целиком через compose, `migrate --check` против временной БД, CI-шаг «Backup, restore, verify (7.4)» в e2e-джобе и джоба `backup-scripts` (написаны, в CI ещё не запускались), реальный Cloudflare R2.
- CI: джоба `backup-scripts` (shellcheck, LF, тест ротации); в e2e-джобе после сида шаг «Backup, restore, verify (7.4)»: пользователь -> бэкап -> удаление -> restore -> пользователь на месте; verify из файла и из эмуляции S3 (moto), неверная passphrase -> отказ без метки, bucket без passphrase -> отказ, healthcheck fresh/stale.
- Решения по ходу: (1) архивируется и `private_media` (там ПДн: фото трекинга), а не только `media`, как в файле задачи; (2) контейнер `backup` работает от root (читает private_media владельца 10001, пишет 600/700), с `no-new-privileges`; с хоста каталог бэкапов читают через `sudo`, скрипты это подсказывают; (3) добавлены `healthcheck.sh`, `restore-inner.sh`, `fetch-remote.sh` сверх списка файлов; (4) MinIO в CI заменён на moto (образы MinIO больше не публикуются).
- Файлы: `docker/backup/*` (Dockerfile, backup/rotate/loop/healthcheck/restore-inner/fetch-remote), `scripts/backup.sh`, `scripts/restore.sh`, `scripts/backup-verify.sh`, `scripts/tests/test_backup_rotation.sh`, `docker-compose.yml`, `.github/workflows/ci-cd.yml`, `.env.example`, `.env.docker.example`, `DEPLOY_NOTES.md` (Часть 1 и откат БД), `docs/LAUNCH_CHECKLIST.md` (2.10, 7.12). Новые `*.sh` добавлены в индекс с режимом 755 (`git add --chmod=+x`), остальное не в индексе, коммита нет.
- Правки после ревью безопасности 7.4: `pg_restore --single-transaction` (усечённый дамп оставляет БД нетронутой, без флага таблица опустела - проверено), verify во внутренней сети `afy-verify-*` и `migrate --check` голым `docker run` без env_file, trap EXIT INT TERM, CR в CI-файле убран, тесты отправки (только `*.gpg`, нет секретов в логе, метка не обновляется при ошибке; мутациями подтверждены), проверка симлинков/хардлинков в архиве медиа и `--no-same-owner --no-overwrite-dir`, sha256 считается заново (предупреждение без `.sha256`), `--no-symkey-cache`, `cap_drop: ALL` + `DAC_READ_SEARCH` + `read_only` (HOME=/tmp), последний архив медиа не удаляется без нового, CI проверяет текст ошибки расшифровки, в LAUNCH_CHECKLIST пункт про Object Lock/versioning (удалённая ротация требует права удаления у ключа).
- Для владельца: куда хранить копии вне сервера (R2 по умолчанию; свой аккаунт и бакет), где держать `BACKUP_ENCRYPTION_PASSPHRASE` (менеджер паролей вне сервера), срок хранения копий и текст в политике (юрист/бухгалтер), раз в месяц `./scripts/backup-verify.sh --from-remote`, один раз проверить на реальном R2.

---

## Задача 7.3: контейнеры (non-root, .dockerignore, healthchecks, /healthz) (2026-10-28) — ЗАВЕРШЕНО (Docker-стек и e2e не запускались; следующая: 7.4)

- Закрыто: 12-S5, 12-S4, 12-Q4, 12-Q5, 12-Q6, 12-Q7, часть 12-Q9/12-C10, 12-S12/12-Q10 (Redis), аудит C6, C8, C9, C12, C13. `NEXT_PUBLIC_DEMO_MODE` — закрыт задачей 2.6 (переменной нет).
- Backend-образ: пользователь `app` (10001), `COPY --chown`, `USER app`; `private_media` в образе не создаётся (C6). Frontend: `output: 'standalone'`, `USER node`, `node server.js`, `init: true`. Образ frontend 171 МБ -> 62 МБ (`docker image inspect`, Size), в `node_modules` 10 пакетов вместо полного дерева.
- Образы закреплены: `python:3.12.16-slim`, `node:20.20-alpine`, `redis:7.4-alpine`, `nginx:1.31-alpine`, `postgres:18.4-alpine` (передать 7.5 для CI).
- `.dockerignore` / `frontend/.dockerignore`: добавлены `.claude`, `pgdata`, `*.sql`, `private_media`, `.env.*`, `.coverage`, `test-results` и др. Мутация проверена на реальном дереве: без строк `pgdata/ *.sql dump.sql private_media/ .env.* .coverage` в образе появились dump.sql, pgdata, private_media, .env.e2e, .coverage; с ними — нет.
- Корневой `Dockerfile` удалён (`git rm`; ссылок не было).
- `GET /healthz` (`core/health.py`, `core/urls.py`): БД `SELECT 1`, кэш при заданном `REDIS_URL`; 503 без текста исключений; `no-store`; без троттлинга. Тесты: `core/tests_healthz.py` (7 шт., мутация `require_GET` -> красный). Имя `core/tests/test_healthz.py` из задачи невозможно: в `core` уже есть модуль `tests.py`.
- ALLOWED_HOSTS для healthcheck: backend шлёт `Host` = первый хост из `ALLOWED_HOSTS` и `X-Forwarded-Proto: https` (без 301 при пустом `TLS_MODE`); nginx — `Host: $DOMAIN`. В список `backend` добавлять не нужно. nginx: `location = /healthz` в `locations.conf.template` и отдельно в `server-redirect.conf.template` (при TLS на :80 без редиректа).
- Healthchecks: db, redis (`redis-cli ping`), backend (`/healthz`), frontend (`/health`, `app/health/route.ts`), nginx (wget `/healthz`), celery_worker (`inspect ping`, интервал 60 с), celery_beat и bot (`/proc/1/cmdline` содержит `beat` / `run_bot`; у beat с DatabaseScheduler другого способа нет). Порядок: worker/beat/bot ждут `backend: service_healthy`, nginx — backend и frontend healthy.
- Тома старого стека (создавались от root): новый одноразовый сервис `volume_init` (nginx-образ от root) меняет владельца `media`, `private_media`, `static` на 10001 только у чужих файлов и завершается; backend ждёт `service_completed_successfully`. Тома не удаляются. Отдельный шаг в `deploy.sh` не нужен (7.5 — только учесть сервис).
- Redis: `--requirepass` (`REDIS_PASSWORD`), `REDISCLI_AUTH` внутри контейнера (healthcheck и `exec redis redis-cli FLUSHALL` из e2e работают), volume `redis_data` + `appendonly`, `maxmemory` 128mb + `volatile-lru` (очередь Celery без TTL не вытесняется). Кэш и брокер по-прежнему в одной БД `/0` (раздельные БД требуют правки `core/settings.py`, вне файлов задачи).
- Gunicorn: `GUNICORN_TIMEOUT` (120), `--graceful-timeout 30`, `GUNICORN_MAX_REQUESTS` (1000), jitter 100, `--worker-tmp-dir /dev/shm`, воркеров по умолчанию 2. `CELERY_CONCURRENCY` (2). `mem_limit`/`memswap_limit` у всех сервисов через `MEM_LIMIT_*` (db 768m, redis 192m, backend 640m, worker 512m, beat 256m, bot 256m, frontend 512m, nginx 128m) — ПРОВЕРИТЬ замером под нагрузкой (`docker stats`, OOMKilled).
- Фронт (хвосты 6.4): умолчания `http://localhost` убраны из `Dockerfile.frontend` и compose (`${NEXT_PUBLIC_API_URL:?...}`); сборка без аргументов падает (проверено). `INTERNAL_API_URL` вынесен в `lib/config.server.ts` с `import 'server-only'` (пакет `server-only` в `package.json`). Защита сразу нашла утечку: клиентский `C2CProvider` тянул серверный `lib/c2c.ts`; клиентобезопасная часть вынесена в `lib/c2c-flags.ts`.
- CI (`.github/workflows/ci-cd.yml`): REDIS_PASSWORD/REDIS_URL в `.env.e2e`, проверка падения `compose config` без паролей и `NEXT_PUBLIC_*`, проверка образа backend (C6) и `id -u`, `up --wait` вместо ожидания, проверка NOAUTH. Сборка arm64 (`buildx`) не сделана: вынесена в 7.3b (при желании).
- Проверки: ruff чисто; `makemigrations --check` без изменений; `tsc`, `lint` (0 ошибок), `next build` OK; `docker compose config` dev и e2e OK; `nginx -t` для 4 режимов TLS на nginx 1.31; `docker run id` -> app/10001 и node/1000; контейнер frontend отвечает `/health`.
- Правки по ревью безопасности 7.3: код backend (`COPY . .` без chown) и frontend (без `--chown`) принадлежит root и read-only для app/node, писать можно только в `staticfiles`, `media`, `private_media` и `.next/cache` (`touch /app/core/x` -> Permission denied; collectstatic, `check`, импорт celery, `run_bot --help` от app работают; ключ DEBUG-разработчика пишется в `/tmp/.dev_secret_key` через `DEV_SECRET_KEY_FILE`). Node 22: `node:22.23-alpine` во всех стадиях и `node-version: "22"` в CI; `npm ci`, `next build`, `/health` в образе работают. CI: приманки `dump.sql .dev_secret_key .coverage pgdata private_media .claude`, проверка `/app/.env`, запись в `/app/core` запрещена; мутация по каждой строке `.dockerignore` (`.env`, `private_media/`, `pgdata/`, `.coverage`) краснеет. Redis NOAUTH: exit 0 только на `AuthenticationError` + положительный контроль. `volume_init`: `chown -h`. `/healthz`: `limit_req` 30r/m, burst 10, loopback без лимита; `require_safe` (HEAD 200) + тест.
- DEBUG на dev-стеке: правило «DEBUG без флага для localhost» откатано (в `.env.example` DOMAIN=localhost и TLS_MODE=off, а nginx с default_server пропускает `Host: localhost` извне). `docker/entrypoint.sh` как раньше: `DEBUG=true` для gunicorn только с `ALLOW_DEBUG_ON_PUBLIC_HOST=true`. Владельцу в локальный dev `.env` добавить `ALLOW_DEBUG_ON_PUBLIC_HOST=true` (пояснение в `.env.example`; в LAUNCH_CHECKLIST не вносится). Тесты: отказ для `DEBUG=true DOMAIN=localhost TLS_MODE=off` и `check_debug_hosts` для `['*']` и `['203.0.113.5']` (мутации проверены).
- Известный риск: пароль Redis виден в `docker inspect` (и `--requirepass`, и env `REDIS_PASSWORD`/`REDIS_URL` у всех контейнеров). Конфиг-файл из `sh -c` не помог бы: пароль остаётся в env. Полное решение — Docker secrets (отдельная задача).
- Для владельца: в локальный `.env` добавить `REDIS_PASSWORD` и новый `REDIS_URL`, в `.env.e2e` — пересоздать из `.env.e2e.example` (иначе compose не стартует); в `.env.docker.example` пароль БД теперь пустой. Первый запуск на старых томах — `docker compose up -d --build` (volume_init отработает сам).

---

## Задача 3.5: аналитика GA4 и Cloudflare Web Analytics (2026-10-28) — ЗАВЕРШЕНО (e2e и Docker-стек не запускались)

- Бэкенд: `core/analytics.py` (проверка формата ID, маска), `GA4_MEASUREMENT_ID`, `CLOUDFLARE_ANALYTICS_TOKEN` в `.env.example`/settings (в тестах обнуляются), объект `analytics` в публичном `/api/v1/site-settings/` (не кэшируется, только валидные непустые ID), строки `ga4` и `cloudflare_analytics` в реестре интеграций (ID замаскирован). Пиксели Meta/TikTok не делались (Рост, 9.29).
- CSP: `nginx/docker-entrypoint.d/15-afy-nginx-setup.sh` сам добавляет домены GA4 и Cloudflare WA в script-src/connect-src только при ID правильного формата (битое значение = доменов нет); переменные проброшены в nginx через `docker-compose.yml`. CI: шаг «nginx -t for every TLS_MODE» проверяет наличие доменов при ID, отсутствие без ID и при ID `G-"><script>`.
- Фронт: `lib/analytics/` (интерфейс `AnalyticsProvider`, `ga4.ts`, `cloudflare.ts`, `events.ts`, `trackEvent` с белым списком параметров — только `source`), `components/analytics/AnalyticsLoader.tsx` в layout (читает `analytics` клиентским запросом, подписан на `subscribeConsent`). Скрипты вставляются через DOM, а не `next/script`: тот не умеет выгружать скрипт при отзыве согласия. Отзыв: скрипт убран, `ga-disable-<ID>=true`, cookie `_ga*` удалены, `dataLayer` очищен. Cloudflare грузится без согласия, cookie не создаёт.
- События после успешного ответа: `calculator_calculate`, `lead_submit` (GA4 `generate_lead`), `sign_up`, `phone_reveal`, `listing_submit`. Тексты баннера и `/cookies` строятся по заданным ID.
- Тесты: Django `site_settings` + `integrations` 340 OK; ruff чисто; `makemigrations --check` без изменений; `tsc`, `lint` (новых предупреждений нет), `npm run build` зелёные. `frontend/e2e/analytics.spec.ts` написан (9 сценариев, `bypassCSP`), не запускался. openapi.yaml не менялся (схема site-settings без тела).

## Задача 7.1: HTTPS, HSTS, CSP и заголовки безопасности (2026-10-28) — ЧАСТИЧНО (◐), e2e и Docker-стек не запускались

- nginx собирается из `nginx/templates/*.template` скриптом `nginx/docker-entrypoint.d/15-afy-nginx-setup.sh` (envsubst по белому списку; подключён через `entrypoint` в compose, не зависит от бита исполнения). Режимы `TLS_MODE`: `off`, `external` (:80, `X-Forwarded-Proto` балансировщика только http/https), `selfsigned`, `letsencrypt` (:443, 301 с :80, ACME-challenge, внутренний хост `nginx` отдаёт только `/media/` по http ради OG-картинок 6.3b). Валидация всех значений из `.env` (CSP-источники, IP, rate, размер), ошибка = nginx не стартует.
- Заголовки на всех location через include (`nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy` с сохранением `no-referrer` от Next на `/password-reset`, `Permissions-Policy`, CSP/Report-Only, HSTS только по https и по флагам). Дубли от Django/Next скрыты `proxy_hide_header`. CSP: вариант по умолчанию из задачи (`'unsafe-inline'`, без nonce, страницы остаются статическими). `/media/`: CSP `default-src 'none'; sandbox`.
- Страница `50x.html` (украинский, без JS и внешних ресурсов) с кодом 503, JSON для `/api/` (413, 429, 503), `/admin/` по `ADMIN_ALLOWED_IPS`, `limit_req` на токен/регистрацию и только `/admin/login/`, gzip, `Connection` только при Upgrade, `server_tokens off`, `CLOUDFLARE_PROXY` + `scripts/update-cloudflare-ips.sh` (файла диапазонов нет: нужен запуск при деплое). `certbot` (профиль `letsencrypt`, renew каждые 12 ч), `scripts/init-letsencrypt.sh`, тома `letsencrypt` и `certbot_www`.
- Django: `core/security_settings.py` (`build_security_settings`, `csrf_origins_from_site`), HSTS preload/subdomains по флагам (01-S18), `CSRF_TRUSTED_ORIGINS` из `DOMAIN`/`SITE_URL`. e2e-стек: `TLS_MODE=off`, `NGINX_AUTH_RATE=6000r/m` вместо sed-подмены. CI: nginx -t по режимам, шаги 50x/JSON и TLS-стенд (проект `tls`), не запускались.
- Проверено: `core.tests_security_headers` (21), `core tests users` 968 тестов, падают 2 (`test_entrypoint_refuses_debug_for_gunicorn` - `bash` на Windows, не связан с 7.1; port-тест исправлен под 443); tsc, lint (0 ошибок), `npm run build`, ruff, makemigrations --check; `nginx -t` для 4 режимов через `docker run` и живой прогон в одном контейнере (301, HSTS только https, 429 JSON на 12-й запрос, 413 JSON, 503-страница и JSON, `/media/` CSP).
- Правки по ревью безопасности (7 важных + 5 желательных): Django не редиректит в режимах selfsigned/letsencrypt/external (SSR без XFP), пустой `TLS_MODE` в Django сохраняет прежнее поведение (compose передаёт `${TLS_MODE:-}`), `AUTH_COOKIE_SECURE=false` при TLS-режиме - ошибка старта; скрипт nginx: `set -eu`, отказ от значений с переводом строки, `*_EXTRA` только `https://host[:port]`, Turnstile в CSP автоматически, `TRUSTED_PROXY_IPS` (geo по `$realip_remote_addr`, X-Forwarded-Proto и real_ip только от них; `external` без них и без Cloudflare не стартует), внутренний хост только для частных сетей, www -> основной домен (301), проверка `DOMAIN` в `init-letsencrypt.sh`; CI: шаг ADMIN_ALLOWED_IPS (403/не 403) и `AUTH_COOKIE_SECURE=true` на TLS-стенде (не запускались). nginx -t после правок НЕ запускался (по просьбе координатора); скрипт проверен локально через `sh` и `envsubst` на валидацию и рендер.
- Осталось: e2e `security-headers.spec.ts` (написан, не запускался; 429-тест — `test.fixme`), ручной проход CSP в браузере (`/`, `/calculator`, `/login`, форма заявки), реальный Let's Encrypt, эхо-тест Cloudflare, ревью `security-reviewer`, `nginx/cloudflare-ips.conf` (коммитить после проверки или в `.gitignore`), финальная сверка `.env`-шаблонов (7.7).

## Задача 6.5: доступность и скорость (2026-10-28) — ЗАВЕРШЕНО (e2e не запускался)

- Сделано: `components/ui/Modal.tsx` (role=dialog, aria-modal, aria-labelledby, Esc, клик по подложке, фокус внутрь и возврат на источник, Tab-ловушка) - на нём PromoteModal, ReportButton, WriteSellerButton, SaveSearchButton, «продано», ConfirmDialog; подписи с `useId` (login, register, фильтры /ua и /listings, форма объявления); `role=alert`, `aria-invalid/describedby` (форма объявления, калькулятор); звёзды `radiogroup`; `aria-hidden` у эмодзи (в `MeDashboard.tsx`: иконки меню вынесены туда из `me/page.tsx`); `:focus-visible` в `globals.css`; `alt` «Фото N з M»; `lib/useVisibleInterval.ts` (Header 30 с, тред 15 с, пауза на скрытой вкладке); `FileThumb` с `revokeObjectURL`; `DealCard` на уровне модуля; `lib/format.ts`; главная на `serverGet`; контраст футера и блока «Україна — незабаром», подчёркнутые ссылки в тексте login/register.
- Исходный список нарушений до правок (шаг 1) не фиксировался: e2e запрещён; локальный axe после первых правок нашёл только `color-contrast` (футер, блок на главной) и `link-in-text-block` - исправлено, повторный axe по `next start` на /, /login, /register, /calculator, /ua - 0 serious/critical.
- `priority` у `next/image` в Next 16 устарел - у первой карточки `loading="eager"` + `fetchPriority="high"`. На главной изображений нет.
- Проверки: `tsc` чисто, `lint` 0 ошибок (предупреждения старые), `build` проходит, `ruff` чисто. Бэкенд не менялся. Не запущены: `e2e/a11y.spec.ts` (axe на /me, /local/new, Modal, фокус, опрос, deals) и мобильные проекты.
- Остаток: прогнать `a11y.spec.ts` на стеке; таймаут `serverGet` (`lib/server-api.ts`); Lighthouse - 7.7.

---

## Задача 6.3a: SEO — sitemap, canonical, robots, noindex (2026-10-26) — ЗАВЕРШЕНО
- `lib/site.ts` (SITE_URL, absoluteUrl) и `lib/seo.ts` (buildMetadata, hasFilters, truncateDescription): единственное место базового URL и сборки openGraph/twitter (openGraph страницы заменяет layout целиком).
- `sitemap.ts`: обход всех страниц API (потолок `SITEMAP_MAX_URLS`, 45000), лоты (slug-URL) только при LOTS_ENABLED, `/ua` и `/local/*` только при C2C, `/calculator` убран, ошибка API логируется (`console.error`).
- `robots.ts`: `/me$`, `/me/`, `/b2b$`, `/b2b/`, `/dealers/`, `/local/new`, `/local/*/edit`; `/media/` не закрыт. `/listings` закрыт только пока LOTS выключен.
- noindex: layouts `/b2b`, `/dealers`, `/local/new`, `/local/[id]/edit`; `/ua` и `/listings` — canonical на базовый путь, с фильтрами noindex,follow.
- Лот: канонический slug-URL, 308 для `/listings/<id>` и мусорного хвоста; юр. страницы без двойного суффикса, с description; `/local/[id]`: canonical, цена `uk-UA`, description ≤160.
- Тесты: `frontend/e2e/seo.spec.ts` (новый), `ssr.spec.ts` (точные `<loc>`). E2E не запускались. OG-картинки — см. 6.3b ниже.

## Задача 6.3b: OG/Twitter-картинки (2026-10-26) — ЗАВЕРШЕНО
- `app/opengraph-image.tsx` (бренд-карточка без цифр, покрывает все сегменты без своей), `calculator/`, `listings/[id]/`, `local/[id]/opengraph-image.tsx`; общий код — `lib/og-card.tsx` (ImageResponse рендерится в буфер: при сбое генерации/API отдаётся бренд-карточка 200). Шрифт — `frontend/assets/NotoSans-{Regular,Bold}.ttf` (SIL OFL 1.1, лицензия `assets/OFL.txt`), кириллица с Ї Є І Ґ, из сети в рантайме ничего не грузится.
- Лот: режим фото Q8 = `off` — карточка без фото, внешнее фото Copart/IAAI из og:image убрано. `shareable_images` (2.11) в коде нет, режимы `partner`/`auction` не реализованы (добавить вместе с 2.11). Объявление `/local/[id]`: карточка с первым фото (только `/media/` своего API, jpeg/png ≤4 МБ), без фото — без него.
- Закрытое не раскрывается: C2C выкл. → картинка и метаданные `/local/*` без данных (404), LOTS выкл. → то же для лотов; статусы кроме `active`/`sold`, неизвестный id — 404. `revalidate = 60`, бренд-карточка — статика.
- Тесты: блок «OG: теги и картинки превью» в `e2e/seo.spec.ts` (E2E не запускались). Проверено руками: `npm run build`, `next start`, теги `/` и `/calculator`, `/opengraph-image` 200 image/png, `/local/5/opengraph-image` 404 без backend.
- Для владельца: посмотреть превью в Telegram/Facebook Debugger и глазами проверить украинские буквы; логотип и `twitter:site` — по LAUNCH_CHECKLIST.

## Задача 6.2: единые состояния загрузки, пустоты и ошибки; откат оптимистичных изменений; серверный редирект гостя (2026-10-26, локальный оркестратор) — ЗАВЕРШЕНО

- Сделано: `components/ui/{LoadingState,EmptyState,ErrorState,ConfirmDialog}.tsx`, `Spinner` с `role="status"`; `lib/errors.ts` `getErrorMessage` (сеть/401/403/404/429/5xx — фиксированные тексты, 400 — первое сообщение из `detail`/`non_field_errors`/поля; текст 5xx не показывается). 08-Q6/09-Q18 — девять страниц `/me/*` различают загрузку, ошибку с повтором и пусто; 08-Q7 — мутации меняют UI только после успеха сервера, при ошибке сообщение; 08-Q18 — `ConfirmDialog` вместо `confirm/alert` (grep по `app/me` = 0); 08-Q20 — `LoadingState` вместо `return null`; 10-Q7 — ошибки регионов, `/local/[id]/edit` 404/403, `/local/new`, `PromoteModal` (пустые тарифы, ошибка, только при `payments_enabled`; кнопка «Продовжити» тоже под флагом). `loading.tsx` — `/ua`, `/calculator`. `not-found.tsx` — ссылка «На головну». 08-S7 — `frontend/proxy.ts`: гость без `has_session=1` на `/me*`, `/local/new`, `/local/:id/edit` → 307 на `/login?next=…` (`next` проходит `safeNext`); `/b2b` и `/dealers/apply` в матчер не входят (заморожены 2.8, гость получает 404).
- e2e: `states.spec.ts` (404, 500/обрыв сети на 6 страницах с повтором, пустые состояния, откат «прочитати все» и удаления поиска, `ConfirmDialog`, C2C-ошибки, кнопки продвижения по `payments_enabled`, редирект гостя для путей матчера и сохранение query); снят `fixme` в `private-pages.spec.ts`; обновлены `auth-cookie` (гостя отсекает proxy), `authz` (текст ErrorState «Не знайдено»), `integrations-adapters` (503 — общий текст), `module-flags` (`/me/shipments` под buyer).
- Проверки: `tsc`, `lint` (0 ошибок), `npm run build` чисто; бэкенд не менялся. Полный e2e: 348 passed, 51 skipped, 14 упавших — 11 из-за 429 зелёные на повторе после FLUSHALL, 3 теста `broker.spec.ts` падали из-за данных предыдущего прогона (стек не пересоздавался); на чистом стеке `broker`, `states`, `private-pages`, `module-flags`: 89 passed, 3 skipped. Мутация `lib/errors.ts` (без ветки 5xx) — 10 тестов красные; мутация `proxy.ts` доказательно не проведена (на момент прогона тесты уже падали из-за `Invalid URL`), покрытие — точные ассерты 307 и `Location` в `private-pages`/`states`.
- Ревью безопасности (`security-reviewer`): критичного и важного нет; исправлено — `has_session === '1'` как на клиенте. Открытого редиректа нет (`next` из pathname, `safeNext` на `/login`).
- Не сделано: `loading.tsx` для главной и `/local/[id]` — под ним `notFound()` отдаёт 200 (ловушка Next), удалены; R3.1 (показ loading при навигации) — `test.fixme`, Link префетчит маршрут; ошибки серверной загрузки `/ua`, `/calculator`, `/local/<id>` в e2e не проверяются (`page.route` не перехватывает запросы Next к backend); ветка `payments_enabled=false` в e2e пропускается (стек с `PAYMENTS_ENABLED=true`), покрыта Django-тестами 6.7; состояния `/me/{profile,security,data,leads}` не трогались (нет в задаче).

---

## Задача 6.1: мобильная версия — навигация, переписка, формы (2026-10-26, локальный оркестратор) — ЗАВЕРШЕНО

- Сделано: 08-Q4 — бургер `components/layout/MobileNav.tsx` (`aria-expanded`/`aria-controls`, закрытие по Esc, повторному нажатию, клику по ссылке и смене пути); ссылки шапки и бургера из одного `getNavLinks(user, c2c)` (пункт «Каталог Україна» по флагу 6.7); на < `sm` скрыты «Перекупам UA», имя и «Вийти» в шапке (они в меню). 08-Q5 — `/me/messages` на мобильном показывает список или тред, кнопка «← Діалоги». 09-Q15 — разбивка калькулятора в `overflow-x-auto`. 10-Q9 — сетки формы объявления `grid-cols-1 sm:…`, шапка `/ua` с переносом, кнопки фото видны без hover на тач-экранах (`aria-label="Видалити фото"`).
- e2e (`mobile.spec.ts`): оживлён `fixme` 08-Q4 (3 теста бургера), 23-P43 — нет горизонтального скролла на 375 px (`/`, `/calculator`, `/login`, `/register`, `/ua`, `/me`), `/me/messages`, меню buyer; 23-P44 — калькулятор, кнопка удаления фото, пустая форма объявления (`validity.valueMissing`, без POST). `/listings` из проверки исключён: лоты выключены (2.8), 404.
- Проверки: `tsc`, `lint` (0 ошибок), `npm run build` чисто; бэкенд не менялся. e2e полный на чистом стеке: 317 passed, 49 skipped, 15 упавших — 11 из-за 429 зелёные на повторе, 2 теста 23-P43 исправлены (`/listings` 404 при `LOTS_ENABLED=false`; на `/me` ожидание email вместо h1); `mobile.spec.ts` ×2 повтора в mobile-chrome и mobile-safari: 83 passed. Мутация (подпись бургера) — 3 теста бургера красные.
- Не сделано: пунктов B2B и лотов в шапке нет (заморожены 2.8) — при появлении добавить в `getNavLinks`; ручной обход 360 px по всем страницам не делался (покрыт список e2e).

---

## Задача 6.7: флаги C2C_ENABLED / C2C_PUBLIC_POSTING_ENABLED / PAYMENTS_ENABLED (2026-10-26, локальный оркестратор) — ЗАВЕРШЕНО

- Сделано (бэкенд): `core/c2c.py` — единственная точка чтения трёх флагов (по умолчанию `false`; тест запрещает прямое чтение в приложениях); `C2CFlagMiddleware` в `core/middleware.py` — 404 до аутентификации по одной константе префиксов (`local/`, `deals/`, `messages/`, `saved-searches/`, `payments/`), callback LiqPay в `C2C_OPEN_PATHS`; режим «засев» (раздел on, подача off) закрывает `messages/`, `deals/`, `saved-searches/`, `promote`, избранное и жалобы по C2C. `CanPostLocalListing` (`local_listings/permissions.py`) на создании/правке/удалении объявления и фото, `vin-prefill` — проверка в `get()`; `contact` — только авторизованному. 05-Q4: нечисловые и слишком большие `price_*`/`year_*` → 400; 05-Q3: поле `price_usd` (миграция 0009 с backfill по `ExchangeRate`), фильтр и сортировка по нему. Три Celery-задачи — ранний возврат `{'skipped': 'c2c_disabled'}`. Платежи: `PAYMENTS_ENABLED=false` → 404 на checkout и promote без создания `Payment`; callback без ключа / `LIQPAY_MODE=off` → 503 без БД, `hmac.compare_digest`, неверная подпись → 400, ответ не отражает `order_id`. `site-settings` отдаёт три флага (не кэшируются).
- Сделано (фронт): `lib/c2c.ts`, `C2CProvider`, `C2CGate`, `ComingSoon`; `layout.tsx` с проверкой флага и noindex в `/ua`, `/local`, `/local/new`, `/local/[id]/edit`, `/me/{local-listings,deals,saved-searches,messages}`; скрытие пунктов шапки, главной, `/me`, подвала, пустого избранного, чата и опроса непрочитанных; в засеве — кнопки «Написати», «В обране», «Поскаржитися», «Зберегти пошук», «Подати оголошення», промо; гостю — «Увійдіть, щоб побачити телефон»; фильтр цены в $; `sitemap.ts`/`robots.ts` по флагу. Корневой `app/layout.tsx` стал `force-dynamic` (флаги нужны шапке на каждый запрос).
- e2e: стек e2e — режим ВОЛНЫ-2 (три флага `true` в `.env.e2e.example`, иначе старые спеки подачи/переписки ломаются); `c2c-flag.spec.ts` читает режим из `site-settings` и пропускает чужие блоки. `mobile.spec.ts`: из-за динамического layout WebKit сбрасывал введённый до гидратации email — заполнение формы входа через `fillLogin` с повтором.
- Проверки (после правок ревью): бэкенд SQLite 523 + 847 + 956 (падают только известный Windows-тест `test_entrypoint_refuses_debug_for_gunicorn` и `users…test_liqpay_callback_ignores_cookie_and_csrf` — исправлен, 35/35 OK); `makemigrations --check`, `ruff`, `tsc`, `npm run build` чисто. e2e полный на чистом стеке: 294 passed, 51 skipped, 10 упавших — 9 из-за 429 зелёные на повторе, `mobile.spec.ts:39` (WebKit) исправлен, mobile ×3 повтора: 43 passed. `c2c-flag.spec.ts` в режиме «засев»: 21 passed / 19 skipped; «выключено»: 25 passed / 15 skipped. `openapi.yaml` против PostgreSQL (503 у callback). Мутации ключевых тестов красные.
- Ревью безопасности (`security-reviewer`): критичного и важного нет; исправлено желательное — границы чисел в фильтрах (тест + мутация), без отражения `order_id`, пометка «только dev» у `C2C_ENABLED=true` в `.env.example`, в LAUNCH_CHECKLIST «не включать `PAYMENTS_ENABLED` до 4.1».
- Не сделано: бургер-меню нет (6.1), пункт для него появится там; `GET payments/config/` в проекте нет; схема `site-settings` в `openapi.yaml` без описания ответа (было и раньше); публикации C2C в канал нет — 5.3 обязана вызвать `c2c_enabled()`; режимы «засев»/«выключено» в CI не гоняются (только локально, второй стек).
- Для владельца: каталог Украины фильтруется и сортируется в USD — без свежих курсов в админке (UAH→USD или USD→UAH) объявления выпадают из фильтра по цене; в засеве обычный пользователь не может удалить своё объявление через API (403) — сейчас владельцы объявлений только staff, решить к ВОЛНЕ-2; нужен ли CI-прогон второго e2e-стека в режиме «засев»; в локальном `.env` dev-стека добавить `C2C_ENABLED=true` (и при желании `C2C_PUBLIC_POSTING_ENABLED=true`), иначе после пересборки раздел Украины будет «Скоро».

---

## Задача 2.12: надёжность доставки заявки брокеру (2026-10-25, локальный оркестратор) — ЗАВЕРШЕНО

- Проверки (оркестратор, 2026-10-25, после правок ревью): бэкенд SQLite 2102 (падает только `test_entrypoint_refuses_debug_for_gunicorn`, Windows); e2e полный набор на чистом стеке: 280 passed, 24 skipped, 0 failed; миграции и `check` на PostgreSQL OK; задачи `notify_broker_*` в воркере отрабатывают без ошибок (`skipped_not_configured`, адрес брокера в e2e не задан).

- Резервный email: если Telegram не настроен, выключен или ушёл в `failed`, Celery-задача `leads.tasks.notify_broker_email` (ResilientTask, в аргументах только `lead_id`) шлёт письмо через `integrations.email.send_email(..., sync=True)` внутри воркера, поэтому ответ API не зависит от почты, а итог `sent`/`failed`/`skipped_not_configured` честно пишется в заявку. Нескольким адресам письмо уходит каждому; `sent`, если принято хотя бы одним. Прямого `send_mail` в `leads/` нет (тест-страж).
- Адреса: `LeadNotificationSettings.broker_emails` (по одному в строке, валидация), иначе `BROKER_NOTIFY_EMAIL`. Тема и текст — `email_subject_template`, `email_body_template` (те же плейсхолдеры, без HTML, значения как есть, переводы строк в теме заменяются пробелом). Дефолты на украинском — data-миграция `leads/0010`.
- `Lead`: `email_status`, `email_sent_at`, `email_error` (имя класса ошибки), `notify_attempts`, `last_notify_attempt_at`, `undelivered_alerted_at`. Попытка считается в конце круга, если ни один канал не `sent` и не оба `skipped` (ненастроенные каналы досыл не крутят). Колонка и фильтр `email_status` в `LeadAdmin`; действие «Надіслати брокеру повторно» с `force` повторяет Telegram и email; баннер «Жоден канал сповіщення брокера не налаштовано».
- `resend_undelivered_leads` (beat, период `LEAD_NOTIFY_RETRY_MINUTES`, лимит `LEAD_NOTIFY_MAX_ATTEMPTS`): `select_for_update(skip_locked)` + отметка времени попытки при захвате, повтор через `notify_broker_new_lead` (Telegram, затем email). После лимита каждому админу (роль admin со staff, суперпользователь) одно `Notification(lead_undelivered)` со ссылкой в админку и строка в лог только с `lead_id`.
- Журнал-группа (2.15) уже имеет независимый досыл `resend_journal` (без ПДн, идемпотентно по `journal_message_id`); здесь добавлены тесты независимости каналов. Окончательные падения регистрирует 8.9 (`ResilientTask`).
- Миграции: leads 0009 (поля, подпись `NotifyStatus.SKIPPED` теперь «Канал не налаштовано»), 0010 (шаблоны), notifications 0004. Тесты `leads/tests_delivery.py` (45), мутации (отключение письма, очистки темы, лимитов, ролей админов, идемпотентности, захвата в досыле и др.) — красные; без теста остаётся только защита от гонки двух воркеров при предупреждении админов (атомарный `update` в `resend_undelivered_leads`, последовательно не воспроизводится).
- Проверки: leads integrations telegram_bot task_ledger users core tests — 1506 тестов, падает только `test_entrypoint_refuses_debug_for_gunicorn` (Windows); ruff и `makemigrations --check` чисто. `openapi.yaml` не менялся (API не затронут). Фронт не затронут.
- e2e (не запускались): затронуты спеки, создающие заявку (`lead.spec.ts` и др. по форме заявки): после коммита заявки теперь запускается задача письма. В e2e-стеке SMTP идёт в Mailpit; пока в настройках нет адресов брокера, письмо не уходит (`skipped_not_configured`), поведение тестов не меняется. Если e2e-тест считает письма в Mailpit или задаёт `BROKER_NOTIFY_EMAIL`, проверить при ближайшем прогоне.
- Ревью `security-reviewer` (критичного нет): тема письма по умолчанию без имени клиента (только `{id}`); зависший `sending` в досыле считается попыткой и сбрасывается в `pending`, после лимита админы получают предупреждение; действие «Надіслати брокеру повторно» — не больше 20 заявок за раз; при частичной доставке `email_error=partial:<класс>`. Тесты 52, мутации красные.
- Для владельца: админка «Налаштування сповіщень про заявки» — адреса резервного email, при желании тема и текст; `.env`: `BROKER_NOTIFY_EMAIL`, `LEAD_NOTIFY_RETRY_MINUTES` (10), `LEAD_NOTIFY_MAX_ATTEMPTS` (5) — значения по умолчанию подтвердить; SMTP из 3.4a. Проверка: тестовая заявка → Telegram; затем выключить Telegram → пришло только письмо. Не открывать заявки, пока не настроен хотя бы один канал.

---

## Задача 5.4: тексты бота в админке, меню команд, привязка, set_webhook (2026-10-25) — ЗАВЕРШЕНО

- Проверки (оркестратор, 2026-10-25, после правок ревью): бэкенд SQLite 486 + 847 + 922 (падает только `test_entrypoint_refuses_debug_for_gunicorn`, Windows); миграции telegram_bot 0001–0003 и `check` на PostgreSQL OK; `openapi.yaml` против PostgreSQL (link-token теперь POST); e2e полный набор: 287 passed, 25 skipped, 9 упавших из-за 429 зелёные на повторе; `telegram.spec.ts:49` искал любую ссылку `t.me` и находил ссылку на канал в футере — локатор сужен до ссылки привязки (`start=link_`), перепрогон telegram + test-1: 16 passed, 1 fixme.

- Сделано: модель `BotText` (миграции 0002 схема + 0003 данные, откат data-миграции - noop) и реестр `telegram_bot/texts.py` (22 ключа: ответы бота, кнопки, `cmd_*`, шаблоны поста канала, `link_token_note`, напоминания Q9 `listing_expiring/expires_today/expired`); `get_text` с кэшем (сброс по post_save/post_delete), нет ключа - дефолт + warning. Валидация в админке: плейсхолдеры только из списка ключа (без `.attr`/формата), теги только `b i u s a code pre`, парные, голые `< > &` запрещены. Значения подставляются через `esc`; все ответы бота идут с `parse_mode='HTML'`. `/unlink` + общая `unlink_telegram()` (сайт, бот, заблокированный бот); `set_bot_commands` и меню при старте `run_bot` (сбой меню не останавливает бота); `set_webhook` (через `webhook_setup.build_webhook_config(url)`, без секрета/не-https - `CommandError`, `--delete` убран), `unset_webhook --drop-pending`; link-token только `POST` + throttle `telegram_link`, `configured/bot_username`, не настроен - токен не создаётся, прежние токены гасятся; админка токенов только чтение с маской; `send_notification`: Forbidden -> отвязка и `reason: blocked`, BadRequest не повторяется; страница `/me/telegram` (имя бота и срок из ответа, сообщение «не налаштований», 429).
- Файлы: `telegram_bot/{texts,bot_commands,models,admin,handlers,formatting,tasks,views,dispatcher,middleware,webhook_setup,tests}.py`, `telegram_bot/migrations/0002-0003`, `telegram_bot/management/commands/{set_bot_commands,set_webhook,unset_webhook,run_bot}.py`, `integrations/tasks.py`, `core/settings.py`, `.env.example`, `tests/test_authz_matrix.py` (строка link-token get->post), `frontend/app/me/telegram/page.tsx`, `frontend/e2e/telegram.spec.ts`.
- Проверки: telegram_bot users core 477 OK; integrations tests 846 (падает только `test_entrypoint_refuses_debug_for_gunicorn`, Windows; authz-матрица исправлена и зелёная); остальные приложения 535 + 387 OK; ruff, `makemigrations --check`, `tsc`, `npm run build` чисто. Мутации (12) красные.
- Ревью безопасности 5.4 (`security-reviewer`, критичного нет), исправлено (тест + мутация у каждого): валидатор Telegram-HTML проверяет атрибуты (`a` - только литеральный `https://` href без плейсхолдеров; `pre/code` - только `class=language-...`), запрещает комментарии, DOCTYPE, PI, CDATA, лишние сущности (разрешены `lt gt amp quot` и корректные числовые), вложенный `<a>`; длины: `cmd_*` 3-256, `btn_*` до 64; отвязка при блокировке бота только если `telegram_id` не сменился; `TELEGRAM_BOT_USERNAME` по `^[A-Za-z0-9_]{5,32}$`; дефолты в миграции 0003 заморожены копией. Вопрос владельцу: удалять ли `telegram_bot/middleware.py` (отключён от диспетчера, файл и его тесты оставлены).
- Не сделано: ключи постов `channel_local_listing` и `channel_sold_mark` (их добавят 5.2/5.3, дефолт-фолбэк уже работает); `openapi.yaml` не регенерирован (нужен Postgres) - link-token теперь POST с полями `configured/bot_username`; Playwright не запускался (Docker), сценарий «привязанный пользователь» - `test.fixme` (нет фикстуры с telegram_id); `middleware.py` отключён от диспетчера, файл не удалён.
- Для владельца: `.env` `TELEGRAM_BOT_USERNAME` (без `@`), `TELEGRAM_WEBHOOK_SECRET`; админка «Тексти Telegram-бота» - тексты можно править; после запуска бота `python manage.py set_bot_commands` (или перезапуск `bot`).

---

## Задача 5.1: Надёжный webhook (2026-10-25) — ЗАВЕРШЕНО

- Проверки (оркестратор, 2026-10-25, после правок ревью): бэкенд SQLite 424 + 846 + 922 (падает только `test_entrypoint_refuses_debug_for_gunicorn`, Windows); `check` на PostgreSQL без ошибок; сервис `bot` e2e-стека с пустым токеном — `Exited (0)`, токена в логе нет; e2e полный набор: 284 passed, 24 skipped, 9 упавших из-за 429 зелёные после FLUSHALL и повтора. `openapi.yaml` не менялся.

- Сделано: `telegram_bot/formatting.py` (`esc`, `listing_card_html`) - `/latest` и пост канала экранируют `make/model/цену/валюту/статус` (07-S3); привязка Telegram в `handlers.py` атомарна (`transaction.atomic` + `select_for_update` + условное `update(used=True)`), занятый Telegram даёт ответ «уже прив'язано до іншого акаунту», свой же - «уже прив'язано до вашого акаунту», `IntegrityError` ловится и откатывает погашение токена (07-Q1, 07-S4); webhook: 400 на невалидный JSON/нет целого `update_id`, дедупликация `cache.add('tg:update:<id>', TTL)` (при недоступном кэше обрабатывает как новый), исключение хендлера - `logger.exception` с `update_id` и типом апдейта и ответ 200 (07-Q6); `TELEGRAM_UPDATES_MODE=polling|webhook` (`run_bot`, общий код `telegram_bot/webhook_setup.py`: ставит webhook на `SITE_URL/api/v1/telegram/webhook/` и выходит с кодом 0, без секрета или не-https - `CommandError`, webhook не трогает; polling - `delete_webhook(drop_pending_updates=False)`) (20-G4, 07-Q9); `compare_digest` уже был (3.4b); базовый класс тестов `TelegramUpdateTestCase` чистит кэш `Update` и кэш дедупликации, плюс тест-страховка (23-D4).
- Файлы: `telegram_bot/{formatting,webhook_setup,handlers,tasks,views,tests}.py`, `telegram_bot/management/commands/run_bot.py`, `core/settings.py` (+ блок `_TESTING`), `.env.example`, `.env.docker.example`, `docker/bot_entrypoint.sh` (строка лога режима, LF), `docker-compose.yml` (комментарий). Миграций нет, API не менялся: `openapi.yaml` регенерировать не нужно.
- Проверки: telegram_bot users integrations core tests - 1267 (падает только `test_entrypoint_refuses_debug_for_gunicorn`, Windows); остальные приложения 577 + 345 OK; ruff и `makemigrations --check` чисто; 13 мутаций (экранирование, taken, already, условное погашение, дедупликация, перехват исключений, PII в логе, проверка update_id, drop_pending, режим, https, cleanup кэша) - тесты красные.
- Ревью 5.1 (критичного нет), желательное исправлено (тест + мутация у каждого): в лог исключения хендлера идут только `update_id`, тип апдейта и класс ошибки (без traceback и текста, там бывали `telegram_id` и текст сообщения); секрет webhook для `run_bot` - 32-256 символов `A-Za-z0-9_-` (в e2e/CI секрет пустой, короткого нет); `strip()` токена и секрета при чтении в `core/settings.py`; ключ дедупликации `tg:update:<bot_id>:<update_id>` (bot_id - часть токена до `:`); тест polling без RuntimeWarning.
- Известное ограничение: ключ дедупликации ставится до обработки, поэтому при убийстве воркера посреди хендлера повтор Telegram будет отброшен (привязка аккаунта не ломается: транзакция откатывается, пользователь может запросить ссылку заново).
- Время ответа webhook: хендлеры синхронные и короткие, замера > 5 с нет; перенос в Celery не делался.
- Для владельца: `.env` `TELEGRAM_UPDATES_MODE` (`polling` по умолчанию; `webhook` только после HTTPS из 7.1, нужны `SITE_URL=https://...` и `TELEGRAM_WEBHOOK_SECRET`); после смены токена бота - новый секрет и перезапуск `bot`; проверить руками `docker compose up bot` с пустым токеном (выход с кодом 0) и в режиме `webhook` строку «Webhook установлен» и что `docker compose restart bot` webhook не снимает (Docker в сессии не запускался).
- Не сделано (по задаче): `set_webhook`/`unset_webhook` (5.4), тексты бота в админке (5.4), учёт проглоченных исключений в `task_ledger` (Н-44) - пока только лог.

---

## Задача 3.4b: LiqPay + Telegram под общий интерфейс (2026-10-25, локальный оркестратор) — ЗАВЕРШЕНО

- Проверки (оркестратор, 2026-10-25, после правок ревью): бэкенд SQLite 2169 (падает только `test_entrypoint_refuses_debug_for_gunicorn`, Windows); `check` на PostgreSQL без ошибок; `openapi.yaml` против PostgreSQL (+503 у checkout, описание `LIQPAY_MODE`); e2e полный набор: 282 passed, 24 skipped, после FLUSHALL и повтора остались 2 падения в Firefox `calculator-partner-link.spec.ts` — `browserContext.close: Protocol error` (сбой Firefox при закрытии контекста на Windows, ассерты прошли; спек 3.4b не трогала, в CI проходил). `integrations-adapters.spec.ts` зелёный.

- Проверки: `payments local_listings telegram_bot integrations leads tests core` + полный бэкенд (см. ниже в отчёте сессии); ruff чисто; `makemigrations --check` без изменений; фронт `npx tsc --noEmit` и `npm run lint` (0 ошибок). Docker/e2e не запускались, коммита нет.
- LiqPay: `payments/providers.py` (`PaymentProvider`, `LiqPayProvider`, `get_payment_provider()`, `unavailable_response()`). `LIQPAY_MODE=auto|real|sandbox|off` (в `integrations/base.py` для `liqpay` допустимо `sandbox`, а не `demo`; `manage.py check` E001 учитывает). auto: ключи не плейсхолдеры -> по `LIQPAY_SANDBOX`; sandbox -> `sandbox=1`, real -> `sandbox=0` независимо от `LIQPAY_SANDBOX`. Checkout продвижения и общий checkout без ключей/при `off`/невалидном режиме -> 503 `{'detail': 'Оплата тимчасово недоступна', 'configured': false}`, `Payment` не создаётся (проверка после валидации входа). `PromoteModal` уже выводит `detail` - фронт не менялся. Callback переведён на `provider.decode_callback`/`map_status` без изменения логики (тесты подписи и идемпотентности `tests/test_e2e.py` зелёные без правки ожиданий); `LiqPayClient.from_settings` из вью убран (в клиенте убран дубль чтения `os.environ`). Адаптер `PAYMENTS_ENABLED` не читает; на странице статуса LiqPay показывает «Платежі: вимкнено/увімкнено» (значение флага, пока 4.1 его не завела - `false`). Фискализация в реестр не добавлена (это 4.1).
- Telegram: `telegram_bot/provider.py` (`TelegramProvider`, `RealTelegramProvider`, `DemoTelegramProvider`, `DisabledTelegramProvider`, `get_telegram_provider()`, `telegram_configured()`, `telegram_real_ready()`, `SendResult`). Единственное место `Bot(token=`: тест-grep `NoDirectBotSourceTests`. Через адаптер: `integrations.tasks.send_notification` (имя и сигнатура те же, `autoretry_for` сохранён), автопост `telegram_bot/tasks.py` (ранний выход по `LOTS_ENABLED` сохранён), webhook-view, команды `run_bot`/`set_webhook`/`unset_webhook`, `telegram_bot/sender.py` (заявки брокеру 2.2/2.12 и журнал - тонкая обёртка), проверки токена в `leads/*` заменены на `telegram_configured()`. Demo пишет в `OutboxMessage` (текст в лог не идёт), `message_id` = pk записи. Без токена `send_notification` -> `{'sent': False, 'reason': 'not_configured'}` (раньше `'no token'`), автопост -> `reason: 'not_configured'`.
- Схема БД: `integrations/0005_integrationhealth_skipped_count` (причина: счётчик пропусков «не налаштовано» должен быть виден админу на странице статуса, 07-C5; только добавление поля). Статус Telegram: отдельные строки токен/username/канал/B2B-канал/секрет webhook/режим, примечание «webhook или polling».
- Админка: кнопки «Перевірити конфігурацію» (LiqPay, без запросов к API) и «Перевірити бота» (`getMe`+`getWebhookInfo`, токен в сообщение не попадает) - POST, только superuser.
- Тесты: `integrations/tests_telegram_liqpay.py` (новый), дополнены `payments/tests.py`, `local_listings/tests.py`; обновлены под новое поведение: `telegram_bot/tests.py` (`reason`, `RunBot._run()`), `leads/tests_notify.py` (имя логгера `telegram_bot.provider`), `tests/test_authz_matrix.py` и `TestPromoteEndpoint`/`TestCheckoutValidation` (нужны LiqPay-ключи, иначе 503), удалён `NotAppliedNoteTests` (заметка «режим ще не застосовується» больше не нужна). Мутации (4, каждая красная, откат): убрать 503-проверку, `is_sandbox` всегда True, убрать `record_skip`, demo без `write_outbox`.
- Не сделано (границы): 06-S1 (отказ callback при пустом ключе), сверка суммы, сумма и `result_url`/`server_url` от клиента, баннер SANDBOX в `PromoteModal` - 4.1; тексты бота и `set_webhook` без секрета - 5.4; правила публикации в канал - 5.2/5.3; `openapi.yaml` не регенерирован (нужен, см. ниже); `frontend/e2e/integrations-adapters.spec.ts` дополнен (блок «Просування: оплата LiqPay»; кнопки LiqPay/бота в обход-тесте), но не запускался.
- Для владельца: `.env`: `LIQPAY_MODE` (`auto`; `sandbox` для тестовых ключей, `real` для боевых), `LIQPAY_PUBLIC_KEY`/`LIQPAY_PRIVATE_KEY`, `LIQPAY_SANDBOX`; `TELEGRAM_MODE` (`auto`), `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME`, `TELEGRAM_CHANNEL_ID`, `TELEGRAM_B2B_CHANNEL_ID`, `TELEGRAM_WEBHOOK_SECRET`. Проверка: админка -> «Статус інтеграцій» -> «Перевірити конфігурацію» (LiqPay) и «Перевірити бота» (имя бота и адрес webhook). Без ключей LiqPay кнопки оплаты продвижения показывают «Оплата тимчасово недоступна» - это ожидаемо, пока платежи не настроены.
- Ревью безопасности 3.4b (исправлено, у каждого пункта тест и мутация): в demo-Outbox для заявок брокеру пишется только маркер `lead #<id>` без имени и телефона (`demo_body`); `delete_account` удаляет `OutboxMessage` telegram по `telegram_id` до его обнуления; `integrations.E002` (demo при `DEBUG=False`) распространён на Telegram (в `.env.e2e.example`, `docker-compose.e2e.yml`, CI `TELEGRAM_MODE=demo` не используется); для LiqPay sandbox на проде подсказка «LIQPAY_MODE=real»; `LIQPAY_MODE=real` с ключом `sandbox_...` = ошибка конфигурации, sandbox с боевым ключом = предупреждение в статусе; тесты маскировки webhook-URL (query и секрет в пути); секрет webhook сравнивается через `hmac.compare_digest`.
- Для владельца (вопрос): 503 от checkout без ключей логируется Django как ERROR (`django.request`); при подключённом Sentry это событие на каждую попытку оплаты. Оставить или фильтровать (4.1/7.6)?
- Известное: 503 от checkout логируется Django как ERROR (`django.request`), при подключённом Sentry это будет событие на каждую попытку оплаты без ключей; если шумно - решать в 4.1/7.6.

## Задача 3.4a: НБУ + SMTP под общий интерфейс, асинхронные письма (2026-10-25, локальный оркестратор) — ЗАВЕРШЕНО

- Проверки (оркестратор, 2026-10-25): бэкенд SQLite 2043 (падает только `test_entrypoint_refuses_debug_for_gunicorn`, Windows); после правок аудита A2–A4/A15 перепрогон pricing/integrations/users (772 OK) и core/tests/leads/local_listings/task_ledger/payments/site_settings (990, то же единственное Windows-падение); e2e полный набор на чистом стеке: 280 passed, 24 skipped, 9 упавших из-за 429 зелёные на повторе; `openapi.yaml` против PostgreSQL (+503 у `password-reset` и `verify-email/resend`), калькулятор в схеме на месте. `implementer` первой волны завис на фоновом прогоне и был остановлен, проверки сделаны заново.

- НБУ: `pricing/rates_provider.py` (`ExchangeRateProvider.fetch(date) -> list[RateQuote]`, `NbuRateProvider` с `NBU_API_URL` и общим таймаутом, `DemoRateProvider` 41.50 / 0.92 с `source='demo'`, `get_rate_provider()` по `NBU_MODE`). `pricing/nbu.py`: `fetch_and_save_rates` через провайдер, `refresh_rates` (+ сброс кэша) - единая точка задачи, команды и кнопки. Пустой ответ и не-JSON -> `RatesUnavailable`, `record_error('nbu')`, задача ретраит (`autoretry_for=(URLError, RatesUnavailable)`); демо не затирает `nbu`/`manual` курс на ту же дату. `seed_rates` берёт курс из `DemoRateProvider`. Поле `ExchangeRate.source` и `RateSource` уже были (2.6) - миграции в `pricing` нет.
- Калькулятор: в ответе `exchange_rate_source` (`demo`, если демо любой из двух курсов), `exchange_rate_stale`, `exchange_rate_warning` (курс старше `EXCHANGE_RATE_MAX_AGE_DAYS`=3 относительно даты расчёта). Демо-пометка берётся из механизма 2.6 (`is_demo`) и пропадает после загрузки `nbu`.
- Почта: `integrations/email.py` (`EmailProvider`, `send_email(to, subject, body, sync=False)`, `deliver_email`, `email_configured`). Режимы: auto (smtp + `EMAIL_HOST` + `DEFAULT_FROM_EMAIL`) / real (любой не-консольный бекенд, в тестах locmem) / demo (console + `OutboxMessage`) / off. Отправитель всегда `DEFAULT_FROM_EMAIL`, дефолт пустой. Отправка - `integrations.tasks.send_email_task` на `ResilientTask`, `EMAIL_TIMEOUT` (10) в соединении. `send_email` не бросает: возвращает `configured`/`queued`. Ошибка SMTP -> `record_error('email')` и лог без адреса (адреса вычищаются regexp-ом, исключение пробрасывается обезличенным для Celery и учёта 8.9).
- Через сервис переведены: `users/emails.py` (1.6/1.7/1.8), `users/services.py::_notify`, `local_listings/services.py::_notify_owner`. Подтверждение (`verify-email/resend`) и сброс пароля при «не настроено» отвечают 503 `{'detail': 'Відправка листів тимчасово не налаштована, зверніться до підтримки', 'configured': false}`; регистрация не падает.
- `OutboxMessage` + миграция `integrations/0004_outboxmessage` (причина: показать админу и e2e, что демо отправил бы; только добавление), админка только чтение, `write_outbox` держит `DEMO_OUTBOX_KEEP`=200 последних. Для Telegram (3.4b) используется тот же `write_outbox('telegram', ...)`.
- Админка: на «Статус інтеграцій» кнопки «Оновити курс НБУ» и «Надіслати тестовий лист» (POST, право `view_integrationhealth`, результат - сообщение админки без секретов); статусы `nbu` и `email` строятся адаптерами.
- Тестовые settings: `EMAIL_MODE='real'`, `DEFAULT_FROM_EMAIL='noreply@example.test'` (locmem), `NBU_API_URL`, `EXCHANGE_RATE_MAX_AGE_DAYS`, `EMAIL_TIMEOUT`, `DEMO_OUTBOX_KEEP` - блок `if _TESTING`.
- Тесты: `pricing/tests_rates_provider.py` (24), `integrations/tests_email.py` (35); обновлены 4 теста под новый путь мока/режим. Мутации (12, каждая красная, откат): запись ошибки, маскировка адреса, пустой ответ НБУ, граница давности, демо-перезапись, проверка 503 сброса, отправитель, таймаут, обрезка Outbox, источник демо, права обеих кнопок.
- Пропущено из-за заморозки 3.3: ничего из 3.4a от 3.3 не зависело. Не сделано (по разбиению): LiqPay, Telegram (3.4b), `frontend/e2e/integrations-adapters.spec.ts` (e2e не запускались по поручению), `openapi.yaml` (только 503 у `verify-email/resend` и `password-reset`: нужна регенерация против Postgres), фронт не менялся - формы сброса и повторной отправки подтверждения должны показывать `detail` из 503 (проверить).
- Ревью безопасности 3.4a (исправлено, у каждого пункта тест и мутация): декоратор `extend_schema` снова на `CalculateView` (функция `exchange_rate_info` вынесена выше; тест на summary в схеме); демо-письмо не пишет тело и адрес в stdout/лог (только тема), тело - в `OutboxMessage`; `EMAIL_MODE=demo` при `DEBUG=False` - ошибка `integrations.E002`; Outbox виден только superuser, `anonymize_user` удаляет записи по адресу; кнопки проверки - только superuser; задача сброса пароля на `ResilientTask` с прямой доставкой в воркере; `_notify` дилера - через `transaction.on_commit`; отправитель `localhost`/`example.*` = не настроено (e2e-шаблон теперь `noreply@e2e.test`, `.env.docker.example` - пусто); ответ НБУ: лимит 1 МБ, `parse_float=Decimal`, не конечный курс -> `RatesUnavailable`; тест порядка капча -> 400 раньше 503.
- Известные ограничения (не исправлялись): при `acks_late` возможен повторный лист, если воркер упал после отправки (дубль письма); в eager-режиме (`CELERY_TASK_ALWAYS_EAGER`, только dev/тесты) исчерпанные повторы доходят до вызывающего кода и гасятся в `send_email`.
- Аудит 2026-10-25, раздел A: закрыты A2, A3, A4, A15; A1, A5–A7 закрыты ревью; недочёты A8–A14 — в бэклог.
- Для владельца: (1) в `.env` прода задать `EMAIL_BACKEND=…smtp…`, `EMAIL_HOST`, `EMAIL_HOST_USER/PASSWORD`, `DEFAULT_FROM_EMAIL` (свой домен) - иначе сброс пароля и подтверждение email отвечают 503; (2) `.env.e2e` и `.env.e2e.example` дополнены `NBU_MODE=demo` (почта в e2e остаётся `auto`: SMTP в Mailpit, `EMAIL_MODE=demo` туда ставить нельзя - письма перестанут доходить до Mailpit), в dev-`.env` без SMTP поставить `EMAIL_MODE=demo`, иначе сброс пароля будет 503; (3) воркер Celery обязателен для писем; (4) после выкладки нажать «Оновити курс НБУ» и убедиться, что строки курса получили источник `nbu`.

---

## Задача 3.2a: NHTSA-декодер, запрет заглушки на проде, партнёрская ссылка carVertical (2026-10-23, локальный оркестратор) — ЗАВЕРШЕНО

- Проверки (оркестратор, после правок ревью, 2026-10-25): бэкенд SQLite 1969 (падает только `test_entrypoint_refuses_debug_for_gunicorn`, Windows); e2e полный набор на чистом стеке 307: 276 passed, 23 skipped, 8 упавших из-за 429 зелёные после FLUSHALL и повтора; мутация фильтра `https://` в `PartnerVinLink` роняет `calculator-partner-link.spec.ts`; `openapi.yaml` перегенерирован против PostgreSQL (+503 у декодера). `site-settings` в схеме не описан с 1.12 (`APIView` без `extend_schema`) — флаги и `carvertical_partner_url` в `openapi.yaml` не видны.
- `integrations/validators.py` (VIN `^[A-HJ-NPR-Z0-9]{17}$`, fullmatch) и `integrations/services.py::decode_vin(vin)` - единая точка для `VinDecodeView` и `VinPrefillView`: невалидный VIN - 400 без сети; кэш `VinReport` через `get_or_create` (два запроса - одна запись); сбой сети/HTTP/JSON - 503 с общим текстом, кэша нет, ошибка в `IntegrationHealth` (через `BaseProvider.call`); `ErrorCode != 0` (в т.ч. `0,8`) - 200 `valid: false`, не кэшируется. `NHTSAVinDecodeProvider` теперь `BaseProvider` (`VIN_DECODE_MODE`: off - 503 `configured:false`, demo - без сети и без кэша). Сегмент URL экранирован `quote`. `_mask` в providers.py заменён на `mask_secrets` (закрывает хвост 3.1).
- Заглушка: `get_vin_provider()` отдаёт `StubVinProvider` только при `DEBUG=True` или `VIN_REPORT_MODE=demo`, иначе `{configured:false, message:'Звіт за VIN не налаштовано'}` без make/model/accidents, без обращений к другим провайдерам и без чтения старого stub-кэша.
- Флаг `VIN_REPORTS_ENABLED=false` (`core/modules.py`, ключ `vin_reports`): `VinReportView` и `RegistryReportView` отвечают 404 всем (включая anon и staff, проверка в `initial()` до аутентификации). `VIN_REPORT_MODE` и `OPENDATABOT_MODE` по умолчанию `off`. В статусе интеграций оба - «Вимкнено (заморожено...)», `needs_attention` не срабатывает.
- `CARVERTICAL_PARTNER_URL` (settings, `.env*.example`); отдаётся публичным `/api/v1/site-settings/` (`carvertical_partner_url`, не из кэша; только `https://`, плейсхолдер/пусто - ''), плюс `vin_reports_enabled`. Фронт: `components/calculator/PartnerVinLink.tsx` в `app/calculator/page.tsx`, `rel="sponsored noopener noreferrer"`, пометка «партнерське посилання», при пустом URL блока нет. SEO-страницы 2.16 подключат тот же компонент.
- `send_notification`: `autoretry_for=RETRYABLE_EXCEPTIONS`.
- Тесты: `NhtsaDecodeTests`, `StubVinProviderGatingTests`, `VinReportsFlagTests`, `VinValidatorTests`, `SendNotificationRetryTests`, `CarverticalPartnerUrlTests`, 4 в `TestVinPrefill`; `nhtsa_response` в `tests/factories.py`. Мутации (7, каждая красная, откат): флаг в mixin, кэш при `valid`, гейт заглушки, regex VIN, `autoretry_for`, проверка https (первый прогон выжил - добавлен тест plain http). Playwright `frontend/e2e/calculator-partner-link.spec.ts` написан (ответ site-settings подменяется в браузере), НЕ запускался.
- Проверки: бэкенд (integrations local_listings core tests pricing site_settings) 1088, падает только `test_entrypoint_refuses_debug_for_gunicorn` (Windows); ruff, `makemigrations --check`, `tsc`, `lint` (0 ошибок) чисто. Миграций нет.
- Ревью безопасности (`security-reviewer`): критичного нет. Исправлено с тестами и мутациями: throttle `expensive` на `VinPrefillView`; `get_opendatabot_provider()` при `OPENDATABOT_MODE=off` не делает платный вызов (реестр - 503 `configured:false`, не кэшируется); чтение кэша NHTSA только для `valid=true`; форма ответа NHTSA проверяется (иначе 503); `VinReportView` валидирует VIN через `is_valid_vin`; точный URL в тесте экранирования; негативные e2e ждут ответ site-settings.
- Не сделано (заморожено): `build_vin_report`, `get_registry_report`, TTL-кэш реестров, очистка `raw`/`owners`, индексы `RegistryReport`, real-carVertical, BidFax, `/vin-check`. Вне списка файлов: `site_settings/serializers.py|views.py|tests.py`, `tests/factories.py`, `frontend/lib/types.ts`, e2e-спека, `.env.e2e.example`.
- openapi.yaml: НУЖНА регенерация против PostgreSQL (новые поля site-settings, 503 у decode/vin-prefill). Затронуты e2e: `module-flags.spec.ts` (decode 400), `calculator-*.spec.ts` (новый блок), новая `calculator-partner-link.spec.ts`.

### Для владельца
- `.env`: `CARVERTICAL_PARTNER_URL` (ссылка из партнёрской программы carVertical; пусто - ссылки нет). `VIN_REPORTS_ENABLED`, `VIN_REPORT_MODE`, `OPENDATABOT_MODE` не трогать (false/off).
- Вопрос: `vin-prefill` при сбое NHTSA теперь 503 вместо 200 с `error` - оставить (форма покажет общее сообщение) или вернуть 200? Поведение: при недоступности NHTSA `vin-prefill` теперь 503 (раньше 200 с `error`), форма покажет «Не вдалося отримати дані VIN».
- В таблице статуса колонка «Налаштовано» для замороженных пишет «Не налаштовано» (шаблон не менялся), причина в соседней колонке - «заморожено».

## Задача 3.1: каркас адаптеров и страница статуса интеграций (2026-10-23, локальный оркестратор) — ЗАВЕРШЕНО

- `integrations/base.py`: `is_placeholder`, `resolve_mode` (auto/real/demo/off), `ProviderStatus`, `BaseProvider` (`wrap_response` всегда отдаёт `configured`/`demo`, в off и real без ключа данных нет; `call` ловит только `RETRYABLE_EXCEPTIONS`, `ExternalNetworkBlocked` не глотает), `mask_secrets` (отрезает query URL, `apikey=`, значения секретных настроек), `record_success`/`record_error`, `http_timeout()`. Хелпера из 1.1 для переиспользования не было (в `providers.py` свой `_mask`, файл не тронут) - `mask_secrets` написан здесь, 3.2 переведёт `_mask` на него.
- `integrations/registry.py`: `register_provider(...)` (дубль -> `ImproperlyConfigured`), 8 базовых ключей, статус по `settings` без сети и БД; сбой статус-функции не ломает страницу. Остальные (captcha, monitoring, storage, analytics, pixel_*) регистрируют свои задачи.
- Модель `IntegrationHealth` (миграция 0003; причина - админу нужны время последнего успеха/ошибки, из `settings` не вычислить). В админке только чтение.
- `/admin/integrations/status/` (право `integrations.view_integrationhealth`: staff без права - 403, обычный пользователь и аноним - 302 на вход); ссылка на главной админки с пометкой «потрібна увага» (real без ключа или ошибка за 24 ч). Подключено через обёртку `admin.site.get_urls`/`admin.site.index` в `integrations/admin.py` (`core/urls.py` не менялся).
- System checks: `integrations.E001` (опечатка в `*_MODE`), `W001` (real без ключа), `W002` (demo при `DEBUG=False`).
- Настройки: 8 `*_MODE`, `INTEGRATIONS_HTTP_TIMEOUT`, `CARVERTICAL_API_KEY` (в блоке `_TESTING` обнулены). `.env.example`: ключи LiqPay/Opendatabot/Apify пустые (03-C1), добавлены `*_MODE=auto`; в `.env.docker.example` добавлены `*_MODE`.
- Тесты: 43 новых в `integrations/tests.py` (всего 157 в приложении). Мутации (шесть): плейсхолдер-regex, перехват `ExternalNetworkBlocked`, маскировка секретов, права add/страницы, условия W001/W002, правило auto - каждая роняла тест, откат выполнен.
- Playwright `frontend/e2e/integrations-status.spec.ts`: обход (buyer -> вход в админку) активен, успех - `test.fixme`: `e2e_seed` не создаёт суперпользователя (staff@e2e.test без прав). Запуск e2e не выполнялся.
- Ревью безопасности: критичного нет. Исправлено: `mask_secrets` теперь режет токен Telegram в пути, пароль в DSN, заголовки (`Authorization`, `X-API-Key`, `api-key=`), JSON-поля `api_key/token/secret/password`, пароли из `DATABASES`; ссылка на статус в индексе админки покрыта тестом на право; `INTEGRATIONS_HTTP_TIMEOUT` при мусоре или <=0 откатывается на 10; в статусе LiqPay/Telegram пометка «режим ще не застосовується кодом (задачі 3.2–3.4)»; плейсхолдеры `test/dummy/placeholder/none/null/todo` (префикс `sandbox_` не трогали). Не сделано: перевод `providers._mask` на `mask_secrets` - в 3.2.
- Не сделано (по границам задачи): перевод провайдеров на адаптеры - 3.2–3.4; `openapi.yaml` не меняется (API не затронут).
- Проверки (оркестратор, после правок ревью): бэкенд SQLite 1935 (падает только `test_entrypoint_refuses_debug_for_gunicorn`, Windows); e2e полный набор на чистом стеке 301: 278 passed, 23 skipped, 8 упавших из-за 429 зелёные после FLUSHALL и повтора; миграция 0003 и `check` на PostgreSQL e2e-стека OK.

### Для владельца
- Успешный e2e админа стоит под `fixme`, пока в `e2e_seed` нет суперпользователя.
- Нужно решение: в `e2e_seed` добавить суперпользователя `admin@e2e.test` (файл вне раздела «Файлы» 3.1), после чего снять `fixme`.
- Прод: `*_MODE` оставить `auto`; после запуска открыть админку -> «Статус інтеграцій» и выполнить `manage.py check` (без `integrations.W00*`). Подробности - `docs/LAUNCH_CHECKLIST.md` п. 2.5.

## Задача 2.8: заморозка модулей и закрытие создания (2026-10-23, локальный оркестратор) — ЗАВЕРШЕНО

- Флаги `LOTS_ENABLED`, `B2B_ENABLED`, `DEALERS_ENABLED`, `SHIPMENTS_ENABLED`, `LEGACY_CARS_API_ENABLED` (из env, по умолчанию false; в тестах модули true). Чтение — `core/modules.py::module_enabled`. `core/middleware.py::ModuleFlagMiddleware` (список `FROZEN_ROUTES`, 404 любому методу и пользователю, включая staff; `/vehicles/<vin>/decode|report|registry/` не заморожены). 6.7 добавляет `C2CFlagMiddleware` в тот же файл. `cars.urls` подключаются в `core/urls.py` только при `LEGACY_CARS_API_ENABLED`; `cars/` не менялся.
- Избранное по лотам при `LOTS_ENABLED=false` — 404, в списке скрыто; сигнал `telegram_bot/signals.py` — ранний выход (5.2 обязана сохранить); `import_lot`, `upload_lot_photos` — `CommandError`. `site-settings` отдаёт четыре флага (не из кэша).
- 04-S1: `POST /listings/create/` — `IsBrokerOrAdmin`; чужой `calculation` — 400 (admin может любой); дубль vehicle+channel — 400; `is_express_buyout` только admin (закрывает пункт ревью 1.2b про express/Telegram). 04-S2/13-S5: `vehicles` видны по `Exists(Listing)` (аноним/buyer/broker/moderator — retail; дилер + wholesale при B2B; admin — всё). 04-Q1/Q8: `ListingFilterSerializer` (400 на max_price и choices), и для B2B-доски. Wholesale не отдаётся и при `B2B_ENABLED=false`.
- Фронт: ссылки на замороженные модули убраны, `notFound()` через `requireModule` в layout `listings`, `b2b`, `dealers`, `me/shipments`; sitemap без лотов; robots с `Disallow`; главная без блока лотов. E2E: `module-flags.spec.ts`; старые спеки переведены/`test.fixme`.
- Ревью безопасности (`security-reviewer`): критичного нет; 5 «важно» исправлены с тестами и мутациями: `/latest` бота и `post_listing_to_channel` молчат при `LOTS_ENABLED=false`; `POST /messages/start/` с лотом — 404 при выключенном модуле и для чужого wholesale; `POST /leads/` с `listing_id` при выключенных лотах — та же ошибка поля; брокер не может создать retail на машину с wholesale-объявлением (400, иначе VIN раскрывался бы через `vehicles`); тест полноты `FROZEN_ROUTES` сверяет явный список из 13 путей. Не исправлено (желательно): `UniqueConstraint(vehicle, channel)` (сейчас дубль ловит `exists()`, гонка возможна) и wholesale в избранном при `B2B_ENABLED=false` — при разморозке (04-S5).
- `/me/shipments`: страница даёт экран 404 с `noindex`, но HTTP 200 — `app/me/loading.tsx` начинает стрим раньше вложенного layout (документация Next, streaming.md «The HTTP contract»). Данные закрыты: `/api/v1/auth/me/shipments/` → 404. Спека проверяет именно это.
- `frontend/e2e/test-1.spec.ts:36`: ассерт ссылки «Пригін/аукціон» → `/listings` заменён на «ссылки нет» (цель задачи — убрать ссылку; файл не переименован).
- Проверки: бэкенд SQLite 1876 (падает только `test_entrypoint_refuses_debug_for_gunicorn`, Windows); `tsc`, `lint` (0 ошибок), `build` OK; e2e полный набор на чистом стеке с флагами false — 298, после повтора упавших из-за 429 падал только `/me/shipments` (исправлено выше, перепрогон спеки); `openapi.yaml` перегенерирован против PostgreSQL (ушли `/api/calculate/`, `/api/list/`). `git diff -- cars/` пуст.

### Для владельца
- Создание лота (`POST /listings/create/`, модуль заморожен): сделано broker + admin по основному разделу задачи, `is_express_buyout` — только admin; ревью 1.2b предлагало только admin. Если нужно строго admin — правка одной строки в `listings/views.py`.
- `app/me/leads/page.tsx:68` — ссылка «Переглянути лот» на `/listings/…` (такие заявки создаются только со страницы лота, сейчас закрытой); убрать при 2.9 или раньше по решению.
- Прод `.env`: `LOTS_ENABLED`, `B2B_ENABLED`, `DEALERS_ENABLED`, `SHIPMENTS_ENABLED`, `LEGACY_CARS_API_ENABLED` = false (см. `docs/LAUNCH_CHECKLIST.md`).

## Задача 2.7: доставка по Украине и услуги брокера в расчёте (2026-10-20, облачная сессия) — ЗАВЕРШЕНО

- Модели (миграция 0009, только создание таблиц): `UaDeliveryRate` (город/зона, `eu_port` пусто = с любого порта, `cost_usd` или `quote_on_request`, `sort_order`) и `BrokerServiceFee` (`title`, `FeeMode` `fixed` по умолчанию / `percent`, `amount_usd` или `percent` 0…100, `sort_order`). `CheckConstraint`: сумма или «уточнюйте»; режим соответствует полям; суммы ≥ 0. Обе — `DateRangeModel`, участвуют в `is_verified`/демо из 2.6. Админка: даты, фильтр «Діють зараз», порядок по `sort_order`, action «Позначити перевіреними». Кэш и сигналы.
- Калькулятор (чистые функции, без БД): `pick_ua_delivery`, `ua_delivery_cost`, `broker_services_for` (процент — только от цены покупки на аукционе, `ROUND_CEILING` до цента), `public_extra_options`. Доставка и услуги прибавляются к `total_usd` и (× курс) к `total_uah` **после** растаможки, таможенная база не меняется. В разбивке: `ua_delivery_usd`, `ua_delivery_pending`, `broker_services`, `broker_services_total_usd`, `broker_services_pending`. Нет тарифа / «уточнюйте» / город не выбран — pending, не 422.
- API: `ua_delivery_rate` (id) в `POST /calculate/`; несуществующая, недействующая или с другого порта ЄС — 400 на поле (одинаковый текст). `rates_snapshot`: `ua_delivery_cost_usd`, `broker_services` (режим, процент, база, сумма), id в `meta`. `/rates/`: гостям `ua_delivery_rates` (id, город, порт, «ціна за запитом») и `broker_service_fees` (id, название) без сумм (Q11); broker/admin — с суммами.
- Фронт: select «Доставка по Україні (місто)» из `/rates/` (первый пункт «Не обрано — уточнити в менеджера», город фильтруется по порту ЄС), строки «Доставка по Україні» и каждой услуги или «уточнюється менеджером», даты «Курс НБУ на …» и «Тарифи на …». Карточка заявки брокера (`BrokerLeadCard`) показывает список услуг текстом, а не `[object Object]`.
- Сид: реальных сумм нет, таблицы по умолчанию пусты. Для e2e — демо-строки `[E2E] Київ` ($300), `[E2E] Ужгород` (за запитом), `[E2E] Послуги брокера` ($500) только в `e2e_seed` (неперевірені), `e2e_cleanup` их удаляет.
- Проверки: бэкенд SQLite 1751 OK (skipped=2) — полный прогон до правок по ревью; после них `pricing`, `users`, `tests` перепрогнаны; PostgreSQL 16 (pricing, users, tests.test_e2e) OK; ruff, `tsc`, `lint` (0 ошибок), `build` OK; `openapi.yaml` перегенерирован против PostgreSQL. Мутационная проверка: 9 мутаций — 8 поймано сразу, выжившая (`quote_on_request` при заполненной сумме) закрыта новым тестом; ограничение модели с `gte` пропускало NULL — поймано тестом, исправлено. E2E (chromium, тот же локальный стек, не docker compose): `calculator-ua-delivery.spec.ts` (новый) + `calculator-config`, `catalog`, `calculator-ev`, `lead` — 62 passed.
- Ревью безопасности (субагент по `security-reviewer`): критичного и важного нет; желательные исправлены: валидаторы и ограничения сумм/процента, `[object Object]` в карточке брокера, очистка e2e-строк. Не исправлено: при двух услугах с одинаковым названием React предупредит о дубле ключа (в разбивке нет id).

### Для владельца
- Админка → «Доставка по Україні»: города/зоны, цена или «Уточнюйте», даты; «Послуги брокера»: статьи, режим «Фіксована сума» или «Відсоток від ціни на аукціоні», значения подтверждает брокер (Q6). Пока таблицы пусты, в расчёте «уточнюється менеджером». После проверки — «Позначити перевіреними».

---

## Задача 2.6: калькулятор — справочники из API, демо по данным, честные ошибки (2026-10-20, облачная сессия) — ЗАВЕРШЕНО

- Модели (миграции 0007 — схема, 0008 — данные; данные не удаляются): `is_verified` («Перевірено власником», default `False`) у всех тарифов через `DateRangeModel` (и у `CustomsCalcRule`), `ExchangeRate.source` (`RateSource`: `nbu`/`manual`/`demo`; сид пишет `demo`, `pricing/nbu.py` — `nbu`), у `eu_port` фрахта и доставки ЄС→UA сняты choices (02-C4). `CalculatorSettings` (pk=1): предупреждение под результатом, заголовок и текст демо-баннера, пометка «Орієнтовний розрахунок» — на украинском, правятся в админке, кэш `pricing:calculator_settings` с инвалидацией сигналом.
- `pricing/calculator.py` (чистые функции): `build_form_options` (аукционы, локации → порты США, порты США → порты ЕС только при наличии фрахта **и** доставки, топливо с `requires_battery`, member/payment/title с дефолтами, `is_configured`), `selection_is_demo`, `catalog_is_demo`, `applied_rates`.
- `GET /rates/` (Q11): всем `options`, `is_demo`, `demo_banner` без сумм; полная сетка — только broker и admin-роль/superuser (не голый `is_staff`: его получает модератор, находка ревью). `POST /calculate/`: scope `calculator` (`THROTTLE_CALCULATOR_RATE`, 30/hour), любая ошибка → `logger.exception('calculate failed')` + `{'error':'internal_error'}` 500, 422 — `{'error':'not_configured','missing_count'}` (+ `missing` для broker/admin), в ответе `is_demo`, `applied_rates`, `warning`/`estimate_note`/`demo_banner` из настроек; `is_demo` и в `rates_snapshot`. Дефолты member/payment/title — один источник `FORM_DEFAULTS` во view (02-C11). `eu_port` — `CharField`, неизвестный порт → 422. Удалён `ActiveRatesSerializer`.
- Очистка (02-S2): `purge_anonymous_calculations` (beat 03:45) удаляет анонимные расчёты старше `ANON_CALCULATION_TTL_DAYS` (30), кроме связанных с `Lead`/`Listing`. Хук `pricing/hooks.py::on_calculation_saved` через `transaction.on_commit` только на 201; с 8.7 пишет `metrics.record_metric('calculation')`.
- Админка: `is_verified` в списке (редактируется), фильтр, action «Позначити перевіреними» (право change, сброс кэша), `messages.info` «Неперевірених діючих тарифів: N»; курс — колонка и фильтр «Джерело»; «Налаштування калькулятора».
- Фронт: форма строится из `/rates/` (литералов `<option>` нет), скелетон, «Калькулятор ще не налаштовано» при пустых справочниках, порт ЄС фильтруется по порту США, поле батареи по `requires_battery`, параметры тарифа аукциона в раскрывающемся блоке (09-C5). `DemoBanner` — пропсы `show/title/text`, `NEXT_PUBLIC_DEMO_MODE` удалён из кода. Подписи «Мито N%», «ПДВ N%», «Пенсійний збір N%» из `applied_rates` (проценты из Decimal-строки без `parseFloat`), разбивка на украинском. `lib/calc-errors.ts`: 400 — под полями, 422 — «не налаштовано» (список недостающего человеческим языком только для broker/admin), 429, 500/сеть — общее. Со страницы лота в калькулятор уходят только `engine_cc`, `fuel_type`, `year`, `auction`, `listing` — цена пустая с подсказкой (09-Q3); при прямом входе остаётся прежний пример (10000/2000/2020).
- Проверки: бэкенд SQLite 1726 OK (skipped=2); PostgreSQL 16 (pricing, tests, leads) 928 OK; ruff чисто; `tsc`, `lint` (0 ошибок, новых предупреждений нет), `build` OK; `openapi.yaml` перегенерирован против PostgreSQL. Мутационная проверка: 11 мутаций бэкенда и 1 фронта (баннер всегда виден) — все пойманы. E2E (chromium): `calculator-config.spec.ts` (новый), `catalog.spec.ts`, `calculator-ev.spec.ts` — 30 passed; `lead`, `lead-journal`, `attribution`, `auth-cookie`, `home` — 63 passed. **Не в docker compose**: стек Django `runserver` + `next start` + Node-прокси вместо nginx, PostgreSQL; браузер — headless_shell 1194 под именем 1228 (в облаке нет нужной версии). Тест «лот → калькулятор» проверяет страницу калькулятора по query-ссылке, сама кнопка на лоте — только `tsc`.
- Ревью безопасности (инструкция `security-reviewer`, субагент): критичного нет; «важно» — модератор (`is_staff`) видел сетку и `missing` → исправлено, тест модератора добавлен; «желательно» исправлены: action с `permissions=['change']`, `has_add_permission` настроек через `super()`.
- Не сделано / для владельца:
  - 04-C2 (общий справочник портов с `shipments`) не делался — модуль вне задачи.
  - Ревью (желательно): `POST /calculate/` отдаёт гостю разбивку и `applied_rates` — перебором маршрутов можно восстановить цены (ограничено 30/час). Q11 касается только `/rates/`; **владельцу**: подтвердить, что разбивка гостю допустима.
  - Ревью (желательно, вне задачи): `leads/serializers.py` позволяет привязать к своей заявке чужой анонимный `Calculation` по id — стоит закрыть в задаче по заявкам.
  - Курсы, внесённые до 2.6, получили `source=manual`; если это тестовые — пометить `demo` или удалить (LAUNCH_CHECKLIST 4.1).
  - Подпись «Тестові тарифи» в футере и на главной остаётся (задача 6.4).

### Для владельца
- Админка → все тарифы: проверить значения и отметить «Перевірено власником» (action «Позначити перевіреними»); после этого и курса НБУ демо-баннер исчезнет сам.
- Админка → «Налаштування калькулятора»: тексты предупреждения, баннера и пометки.
- `.env`: `THROTTLE_CALCULATOR_RATE`, `ANON_CALCULATION_TTL_DAYS`; `NEXT_PUBLIC_DEMO_MODE` больше не нужен.

---

## Задача 2.5: корректность расчёта — подбор тарифов, периоды, курс, EV/PHEV, правило растаможки (2026-10-20, облачная сессия) — ЗАВЕРШЕНО

- `pricing/calculator.py` (без Django/ORM): `RateCatalog`, `SelectedRates`, `select_rates` (тарифы, фиксированные сборы, маршруты, курс, акциз, правило, брекеты; не найденное — `missing`, формат 422 прежний), `lookup_tier`/`lookup_fixed_fees` (вместо `_lookup_*` из view; тесты переведены), `pick_exchange_rate` (максимальная дата `<=` даты расчёта, «из будущего» — 422, 02-Q5), `pick_pension_bracket`. При пересечении периодов побеждает самый поздний `valid_from`, затем больший `pk` (02-Q4). `calculate_landed_cost(inputs, rates, pension_brackets, rule)`: брекет и база пенсионного сбора по правилу (02-Q2), `customs_value_includes_eu_to_ua` (02-Q7), возрастной коэффициент из правила (02-C6). `CalculateView` — только каталог из кэша → `select_rates` → расчёт → снимок (02-Q6).
- Модели: `DateRangeModel.clean()` (`valid_to >= valid_from`, пересечения периодов по ключу модели) и `CheckConstraint` на всех тарифах; `CustomsCalcRule` (`PensionBase`, базы, флаг доставки ЄС→UA, коэффициенты, `confirmed_by_broker`/`confirmed_at`, `note` «ПЕРЕВІРИТИ…»). Миграции: 0005 (модель + проверка существующих данных перед constraint — при нарушении миграция останавливается со списком id, данные не меняются), 0006 (правило по умолчанию, `valid_from=2000-01-01`, а не дата миграции — иначе расчёты на прошлые даты стали бы 422). Кэш и сигналы для правила, `seed_rates` создаёт правило.
- API: `battery_capacity_kwh` — Decimal 0…300, обязателен и > 0 для electric/phev (400 на поле), для ДВС обнуляется; EV без `ev_excise_eur_per_kwh` → 422. Ответ: `rules_confirmed`, `exchange_rate_date` (фактическая дата курса), `rates_validity_date`, `rates_updated_on` (максимум `valid_from` применённых ставок); снимок: даты курсов, правило, `rates_updated_on`; `inputs_snapshot`: Decimal строкой, даты ISO, `None` как `None` (02-Q9). Ошибка расчёта — JSON 500 без деталей. Админка: «Правило розмитнення» (отметку «Звірено з брокером» ставит только admin-роль), снимок `Calculation` только для просмотра, удаляет только суперпользователь (02-S4). `__str__` тира без `float` (02-Q15).
- Фронт: PHEV в списке, поле «Ємність батареї (кВт·год)» (видно и обязательно только для electric/phev), числовые поля формы — строки (пустое не уходит как `0`, баг из 0.3), под итогом «Орієнтовний розрахунок» (или «Розрахунок орієнтовний» после подтверждения), «Ставки оновлено: <дата>», «Курс НБУ на <дата>».
- Проверки: бэкенд SQLite 1689 OK (skipped=2); PostgreSQL (pricing, tests) 656 OK; суммы `tests/test_e2e.py` на сид-тарифах не изменились; `openapi.yaml` перегенерирован против PostgreSQL; ruff, tsc, lint (0 ошибок), build OK. Мутационная проверка: 28 мутаций бэкенда — поймано 27 (одна избыточная ветка `isoformat` удалена), мутация фронта (возврат `Number(e.target.value)`) — e2e красный. E2E `calculator-ev.spec.ts` 6/6 и `lead.spec.ts` (заявка после расчёта) — 40 passed с setup-проектом (локальный стек). Ревью `security-reviewer`: критичного и важного нет; желательные 1–4 исправлены (JSON 500 на ошибку расчёта, тест соответствия `PensionBase` константам, `age_coeff_min <= max`, удаление снимка и «Звірено» — только админ).
- Не сделано / для 2.6 и владельца:
  - Ревью (желательно): `calculate_landed_cost` дописывает выбранную ставку брекета в переданный снимок (`rates.pension_fund_rate`, `meta`) — вреда нет (снимок создаётся на запрос), но это не строго «чистая функция»; страница калькулятора показывает ответ 422 как JSON с именами моделей — это честные ошибки задачи 2.6.
  - 02-Q14 (диапазон `calculation_date` — настройка) не сделан: сериализатор принимает любую дату, курс «из будущего» не берётся. Отдельной модели прожиточного минимума нет: пороги — данные брекетов с датами (LAUNCH_CHECKLIST 4.1).
  - **Владельцу (Q5)**: значения правила по умолчанию повторяют прежние формулы (брекет по «ціна аукціону × курс», база — «повна вартість до збору», митна вартість без доставки ЄС→UA, коэффициент 1…15 без зсуву) — подтвердить с брокером и поставить «Звірено з брокером»; у ставок акциза EV/PHEV должна быть ставка за кВт·ч. Кто из брокеров даёт письменное подтверждение формул — вопрос из файла задачи остаётся.

---

## Задача 2.14: источник визита first-touch у регистрации и объявления (2026-10-20, облачная сессия) — ЗАВЕРШЕНО

- `core/attribution.py: clean_attribution` — одна функция на заявку (2.1, `leads.validators` её реэкспортирует), регистрацию и объявление: UTM по whitelist и шаблону, реферер — только `http(s)://host[:port]` (без пути, query, fragment и логина/пароля), страница — только путь своего сайта; управляющие символы (`\x00` и т.п., на PostgreSQL давали бы 500) → пусто; никогда не бросает.
- Поля (`editable=False`): `CustomUser.first_touch_utm/referrer/entry_url` (миграция users 0018 + право `users.view_attribution`, data-часть выдаёт его группе «Адміністратори»), `LocalListing.utm/referrer/entry_page_url` (миграция local_listings 0008). Пишутся только при регистрации и создании объявления (`attribution` — write-only JSON, мусор/`null` тихо отбрасываются), PATCH профиля и редактирование объявления их не меняют.
- Админка: блок «Джерело візиту» только для чтения и только с правом (суперпользователь, «Адміністратори»); модератор (в т.ч. «Черга модерації») и брокер не видят. Выгрузка «Мої дані» содержит свой источник; обезличивание очищает `first_touch_*` и `referrer`/`entry_page_url` объявлений (UTM без ПДн остаётся).
- Фронт: `register/page.tsx` отправляет `attribution` из `lib/attribution.ts`, пустой — не отправляется. Форму объявления подключает 4.2.
- Проверки: бэкенд SQLite 1647 OK (skipped=2); PostgreSQL (tests, users, local_listings, leads) 1206 OK, в т.ч. NUL-тест; `openapi.yaml` перегенерирован против PostgreSQL; ruff, tsc, lint (0 ошибок), build OK. Мутационная проверка: 21 мутация, поймано 20; выжила одна избыточная (`write_only` у `attribution` в объявлении — ответ создания и так его не содержит). E2E `attribution.spec.ts` 3/3 + `register-flow` 2/2 (локальный стек): UTM с калькулятора → тело регистрации → sessionStorage, не cookie → своя выгрузка; мусор в sessionStorage не мешает; без UTM поле не уходит. Ревью `security-reviewer`: критичного нет; 3 «важно» исправлены (NUL → 500 на PostgreSQL; `attribution: null` → 400; тест модератора/брокера без кодов ответа) и 2 «желательно» (логин/пароль в реферере; доступ admin-роли только через право).
- Для владельца: право «Може бачити джерело візиту» — только нужным людям; юрист — подтвердить хранение в `sessionStorage` без согласия на cookie (строка в политике есть с 1.12). В задаче упоминается `GET /auth/me/` — такого маршрута нет, проверен `GET /auth/profile/`.

---

## Задача 8.9: учёт упавших Celery-задач (2026-10-20, облачная сессия) — ЗАВЕРШЕНО

- Приложение `task_ledger`: модель `FailedTask` (миграция 0001, только создание таблицы; индекс `task_name, failed_at`), обработчик `task_failure` (подключается в `AppConfig.ready`): запись (имя, id, повторы, класс ошибки, ошибка после `scrub`, аргументы в безопасном виде, очередь) и `capture_message('Celery task failed: …')` с `extra` без аргументов и текста ошибки. Обработчик ничего не бросает: ошибки записи, мониторинга и даже странного `sender` только логируются (без аргументов).
- `sanitize.safe_repr`: int/bool/float/None как есть; короткая строка без пробелов (id, код заявки) — после `scrub`; длинная (>`FAILED_TASK_ARG_MAX_LEN`, 64) или с пробелами (тексты писем и сообщений, имена) — только `<str:длина>`; словари, списки, объекты — `<dict:3>`.
- `core/tasks.py: ResilientTask` (`autoretry_for` OSError/ConnectionError, backoff + jitter, `max_retries`/`acks_late` из `RESILIENT_TASK_MAX_RETRIES` (3) / `RESILIENT_TASK_ACKS_LATE` (true) — в файле задачи имена `CELERY_TASK_*`, но с префиксом `CELERY_` Celery применил бы их ко всем задачам, см. ревью). Подключён к `check_saved_searches`; четыре задачи со своими повторами не менялись, их окончательные неудачи тоже попадают в журнал. Ежедневная чистка `purge_failed_tasks` (04:10, `FAILED_TASK_RETENTION_DAYS`, 90). Админка «Невдалі завдання»: только просмотр, только admin-роль (модератор и брокер — 403), в списке нет аргументов.
- Проверки: бэкенд SQLite 1629 OK (skipped=2); PostgreSQL (task_ledger, tests) 550 OK; `openapi.yaml` не изменился; ruff чисто. Мутационная проверка: 24 мутации, все пойманы. Ловушка eager-режима: вложенные eager-повторы Celery 5 не эмулируют воркер, поэтому повторы проверены по частям (последняя попытка → одна запись; промежуточная → `retry`, записи нет). Ревью `security-reviewer`: **1 «критично» исправлено** (глобальный `task_acks_late` через префикс `CELERY_`), 2 «важно» (тексты сообщений в аргументах; тест админки без проверки значений) и 2 «желательно» (защита всего обработчика, тест без мока мониторинга) исправлены.
- Для владельца: раз в неделю смотреть «Невдалі завдання» в админке; подтвердить `RESILIENT_TASK_ACKS_LATE=true` (при падении воркера задача повторится — возможен дубль алерта сохранённого поиска) и срок хранения 90 дней. Действие «повторить» — задача 9.35.

---

## Задача 7.6: мониторинг ошибок (2026-10-20, облачная сессия) — ЗАВЕРШЕНО

- `core/monitoring.py` (адаптер, протокол Sentry: sentry.io или GlitchTip): `init_monitoring(component)` — пустой `SENTRY_DSN` → выключен без импорта SDK, невалидный → предупреждение без DSN, повтор — no-op, в тестах `.env`-DSN игнорируется; `send_default_pii=False`, без локальных переменных и тела запроса, интеграции Django/Celery/logging (ERROR — события, WARNING — крошки). `before_send` (и `before_send_transaction`): `scrub` для сообщений, исключений, контекста кадров, extra/tags/contexts, крошек, спанов; без cookies/data/env, заголовков Authorization/Cookie/X-CSRFToken/Referer/XFF, query везде (в т.ч. repr `WSGIRequest` из django.request), `user` — только `id`. `capture_message` — no-op при выключенном.
- Инициализация: web — `core/wsgi.py`/`asgi.py` после `get_wsgi_application()` (не в settings: команды и тесты не поднимают SDK); Celery — сигналы `worker_process_init`, `beat_init` (`core/celery.py`); бот — `run_bot`. `sentry-sdk[django,celery]==2.70.0`.
- `POST /api/v1/monitoring/client-errors/`: AllowAny, без аутентификации и CSRF, throttle `client_errors` (`THROTTLE_CLIENT_ERRORS_RATE`, 20/hour на IP), тело до 4 КБ (заголовок и поток), сериализатор (message ≤500, digest, path без query, component); `frontend-ssr` принимается только изнутри сети (без X-Forwarded-For). Ответ 204 и при выключенном мониторинге. `manage.py monitoring_test`. `core` добавлен в `INSTALLED_APPS` только ради команды (моделей нет).
- Фронт: `lib/reportError.ts` (fetch keepalive, без cookie, стека и query), `error.tsx` (отчёт, `Link` «На головну»), `global-error.tsx` (отчёт, inline-стили вместо недоступного `globals.css`), `instrumentation.ts` `onRequestError` → `INTERNAL_API_URL` (таймаут 3 с). DSN в бандле нет (проверено grep по `.next/static`).
- Проверки: бэкенд SQLite 1607 OK (skipped=2); PostgreSQL (tests, core, telegram_bot) 581 OK; `openapi.yaml` перегенерирован против PostgreSQL (+ client-errors); ruff, tsc, lint (0 ошибок), build OK. **Живая проверка**: локальный приёмник Sentry-envelope + настоящий SDK — 3 события (log.error, logger.exception, capture_message) дошли, в них нет email, телефонов, токенов, паролей из аргументов, `user` пуст. Настоящий sentry.io/GlitchTip не подключался (нет аккаунта). Мутационная проверка: 32 мутации, все пойманы. E2E `error-monitoring.spec.ts`: отчёт со страницы сайта → 204, мусор → 400, GET → 405, поток → 429 (локальный стек); сценарий «ошибка рендера → error.tsx шлёт отчёт» — `test.fixme` → 7.6b (в e2e-стеке нет способа вызвать ошибку рендера без тестовой страницы). Ревью `security-reviewer`: критичного нет; 2 «важно» исправлены (query через repr запроса в extra/крошках; транзакции мимо фильтра), желательные 3, 5, 6, 8 исправлены.
- Для владельца:
  - Создать проект в sentry.io (бесплатно) или GlitchTip, `SENTRY_DSN` в `.env`, затем `docker compose exec backend python manage.py monitoring_test`; включить алерты и Data Scrubber в проекте.
  - Реестра статусов интеграций (3.1) ещё нет — статус мониторинга в админке появится с ним.
  - Остаточный риск (ревью, желательно): все SSR-отчёты Next идут с одного IP контейнера и делят лимит 20/час; общего дневного потолка событий нет — квоту Sentry можно выжечь ротацией IP. Решить при 7.5 (отдельный лимит/секрет для SSR, лимит в самом Sentry).

---

## Задача 7.2: прод-настройки Django, хранилища, логи без ПДн (2026-10-20, облачная сессия) — ЗАВЕРШЕНО

- `core/secret_key.py`: фиксированного ключа больше нет. При `DEBUG=true` без ключа он создаётся один раз в `.dev_secret_key` (0600, в `.gitignore`/`.dockerignore`; каталог только для чтения — ключ в памяти с предупреждением), в тестах — случайный. При `DEBUG=false` пустой, короче 50 символов или с маркерами заглушек (`REPLACE`, `local-docker-dev`, `django-insecure`, `not-for-production`, `e2e-only`, `your-`) — `ImproperlyConfigured`. `DEBUG=true` с публичным хостом в `ALLOWED_HOSTS`, `SITE_URL`, `CSRF_TRUSTED_ORIGINS` или `CORS_ALLOWED_ORIGINS` — ошибка старта (обход `ALLOW_DEBUG_ON_PUBLIC_HOST=true`); `docker/entrypoint.sh` не запускает gunicorn с `DEBUG=true`. Пустой `ALLOWED_HOSTS` при `DEBUG=false` — ошибка старта (01-Q9). Celery eager — флаг `CELERY_EAGER` (01-C13).
- `core/storage_settings.py: build_storage_settings` → `STORAGES` (01-C1): медиа в S3/R2, статика локальная, `MEDIA_ROOT` всегда; `MEDIA_URL` — `S3_CUSTOM_DOMAIN`, для R2 без домена — подписанные URL storage, шаблон amazonaws только для AWS (12-C6). Приватные фото трекинга: подпись всегда (без CDN-домена), отдельный bucket `PRIVATE_S3_BUCKET_NAME`, предупреждение при CDN-домене без него.
- `core/logging_filters.py`: `scrub` (email, телефоны UA/международные и `%2B`, секреты в query/JSON, Cookie/Authorization/Bearer, голые JWT, имена в JSON) и `PiiScrubFilter` (форматирует запись, маскирует и traceback), `RequestPathFilter` (django.request/django.server без query и без объекта запроса). `LOGGING`: stdout, `LOG_LEVEL`, фильтры на handler'е; Celery не перехватывает корневой логгер. gunicorn access-лог `%(U)s` без query и IP; nginx `log_format main_anon` (`$uri`, IP с обнулённым октетом); compose `x-logging` (`LOG_MAX_SIZE`, `LOG_MAX_FILES`) у всех сервисов. `integrations/tasks.py` без `telegram_id` в логе. Дефолты `SITE_URL=http://localhost`, `DEFAULT_FROM_EMAIL=noreply@localhost` (+ предупреждение на проде). `flushexpiredtokens` в расписании уже был (1.7), покрыт тестом.
- Попутно: Swagger/Redoc/схема только admin-роли (`API_DOCS_PUBLIC`, 01-S15, строки в матрице 1.11); `next/image` — только хост медиа бэкенда и `NEXT_PUBLIC_IMAGE_HOSTS` (build-arg), без `*.amazonaws.com`, `*.cloudfront.net`, хостов аукционов (08-C8, 08-S10).
- Тесты: `tests/test_prod_settings.py` (38; старт Django в subprocess, хранилища без сети, фильтры, entrypoint) — у `core` уже есть модуль `core/tests.py`, поэтому не `core/tests/`. `check --deploy` (23-D106) — `skip` до 7.1. E2E `image-hosts.spec.ts`: обход (чужие хосты → 400) зелёный; успех — `test.fixme` → 7.5: в e2e-стеке медиа на localhost, а Next 16 запрещает оптимизатору локальные IP независимо от списка (так было и до задачи).
- Проверки: бэкенд SQLite 1582 OK (skipped=2); PostgreSQL (tests, core, integrations, users) 945 OK; `openapi.yaml` не изменился; ruff чисто; tsc/lint/build OK; `nginx -t` в `nginx:alpine` OK и формат лога проверен запросом (`127.0.0.0`, путь без query); `docker compose config` — logging у всех сервисов. Мутационная проверка: 28 мутаций, все пойманы. S3/R2 вживую не проверены (нет бакета; MinIO в облаке не поднимал). Ревью `security-reviewer`: критичного нет; 4 «важно» исправлены (обход проверки DEBUG через Host: localhost; Cookie/sessionid/JWT мимо `scrub`; Celery перехватывал root-логгер без фильтра; приватные файлы в публичном bucket), 3 «желательно» исправлены (маркеры e2e-ключа, `%2B`-телефон и имена в JSON, тест `RequestPathFilter`); `error_log` nginx с IP — описан в LAUNCH_CHECKLIST.
- Для владельца:
  - **Локальный `.env` (docker) со старым ключом `local-docker-dev-…-REPLACE…` больше не стартует** — задать сгенерированный `SECRET_KEY`; то же для `.env.e2e` (в шаблоне ключ теперь пустой, CI генерирует свой).
  - При S3/R2 с публичным доменом — задать `PRIVATE_S3_BUCKET_NAME` (отдельный бакет без публичного доступа) и `NEXT_PUBLIC_IMAGE_HOSTS`. Если фото лотов не переносятся (`LOT_PHOTO_ALLOWED_HOSTS` пуст), их CDN-хосты нужно внести в `NEXT_PUBLIC_IMAGE_HOSTS`, иначе фото лотов в каталоге не покажутся.
  - Swagger `/api/docs/` теперь только для админа; открыть всем — `API_DOCS_PUBLIC=true`.

---

## Задача 1.8: профиль, выгрузка данных, удаление аккаунта с обезличиванием (2026-10-20, облачная сессия) — ЗАВЕРШЕНО

- Модель: `CustomUser.deletion_scheduled_at`, `deleted_at` (миграция users 0017, только добавление полей).
- API: `DELETE /auth/profile/` `{password}` → 202 `deletion_scheduled_for` (неверный/пустой пароль 400, суперпользователь 400, лимит `password_reset`); сразу снимаются активные и pending объявления (`hidden`), `revoke_all_sessions`, cookie очищены, письмо «Видалення акаунту заплановано» со ссылкой на `/me/data`. `POST /auth/profile/cancel-deletion/` (объявления остаются снятыми). `GET /auth/me/export/` — JSON-вложение `autoforyou-data-<дата>.json`, throttle `data_export` (`THROTTLE_DATA_EXPORT_RATE`, 5/day), `no-store`. В профиле поле `deletion_scheduled_for`; телефон только `+380XXXXXXXXX` (пустой разрешён).
- `users/services.py: anonymize_user` (один сервис для Celery и админки): email → случайный `deleted-<uuid>@deleted.invalid`, имя/фамилия/телефон/Telegram стёрты, роль buyer, без staff/групп, неактивен, пароль непригоден, `deleted_at`; удалены партнёры, сохранённые поиски, избранное, уведомления, токены Telegram, заявки дилера; объявления → `hidden` без телефона, описания и фото (файлы удаляются после коммита); расчёты и контейнеры отвязаны; импортные диалоги бывшего брокера переданы другому брокеру/админу; `ConsentRecord` не удаляются, `user` обнуляется явным UPDATE в обход неизменяемого менеджера. Сделки, отзывы, переписка, жалобы, платежи остаются — вторая сторона видит «Користувач видалений». `leads/services.py: anonymize_user_leads` — имя «Користувач видалений», телефон/email/ник/комментарий стёрты, `user=None`; `public_id`, партнёрские поля, атрибуция, журналы, UTM остаются. Письмо «Акаунт видалено» на старый адрес (ошибка SMTP не мешает).
- Celery beat `users.tasks.anonymize_due_accounts` (03:45): период — `SiteSettings.account_deletion_grace_days`; под блокировкой строки повторно проверяется, что удаление не отменено.
- `users/export.py: build_user_export` — разделы profile, consents, trusted_shops, dealer_applications, calculations, watched_shipments, leads, local_listings, imported_listings, favorites, saved_searches, notifications, conversations, deals, reviews_written/received, reports_filed, payments; контрагенты — только `public_display_name`, без `liqpay_raw` и служебных полей брокера.
- Админка пользователей: удаление запрещено (`has_delete_permission=False`, каскад 06-S11 невозможен), действие «Анонімізувати» (только суперпользователь, себя и других суперпользователей пропускает), фильтр «видалений».
- Фронт: `/me/profile` (правка имени, фамилии, телефона, ошибки полей), `/me/data` («Завантажити мої дані» через blob; удаление с паролем и «Я розумію, що це незворотно»; «Скасувати видалення»), баннер «Акаунт буде видалено <дата>» и пункты «Профіль», «Мої дані» в `/me`, одноразовое сообщение на главной после удаления. Ссылка в `privacy` §6 уже была (1.12).
- Проверки: бэкенд SQLite 1528 OK (skipped=1); PostgreSQL 16 — users, leads, tests, deals, messaging, local_listings, site_settings: 1206 OK; ruff чисто; `tsc`, `lint` (0 ошибок; 1 новое предупреждение `set-state-in-effect` в `FlashMessage`, как у соседних компонентов), `build` OK; `openapi.yaml` перегенерирован против PostgreSQL. Мутационная проверка: 31 мутация бэкенда и 1 мутация фронта (баннер) — все пойманы. E2E `account-data.spec.ts` 5/5 (chromium) — **не в docker compose**: в облаке собрать образы нельзя (прокси с собственным CA), прогон шёл на локальном стеке (runserver + `next start` + Node-прокси вместо nginx, PostgreSQL); прочие e2e-спеки не перепрогонялись. Ревью безопасности (инструкция `security-reviewer` через general-purpose агента): критичного нет; 2 «важно» исправлены (гонка отмены с задачей; занятие подменного email регистрацией срывало обезличивание) и 3 «желательно» (проверка суперпользователя под блокировкой, осмысленный тест матрицы cancel-deletion, тест пропуска второго суперпользователя).
- Для владельца:
  - Удаление сделок/платежей по сроку хранения не сделано: `data_retention_years` пуст до ответа бухгалтера, удаление затрагивает историю второй стороны (LAUNCH_CHECKLIST). Тогда — management-команда с dry-run.
  - Дата удаления считается от текущего `account_deletion_grace_days`: уменьшение периода в админке сдвинет уже запланированные удаления раньше даты из письма. Оставить так или фиксировать срок при запросе?
  - После обезличивания остаются (решение юриста/1.12): тексты сообщений удалённого, его отзывы и жалобы, заметки брокера в истории заявки, уведомления у других с display-именем, уже отправленные сообщения журнала в группе партнёра, `django_admin_log` с прежним email, объявления-лоты `listings.Listing` брокера (не снимаются). `ConsentRecord` после отвязки ни к кому не привязан — согласовать с юристом.
  - Суперпользователь удаляется только вручную (API и админка отказывают). В выгрузку попадает `review_notes` заявки дилера (пользователь и так видит его в статусе заявки).

---

## Задача 1.11: общий набор тестов авторизации (2026-10-20) — ЗАВЕРШЕНО

- `tests/test_authz_matrix.py`: матрица по всем API-эндпоинтам (аноним 401, чужой, владелец, роли, cookie без CSRF → 403 с положительным контролем; изоляция списков; снимок состояния после 403/404), тест полноты по `get_resolver()` (ловит новый view, пропущенный метод и безымянный маршрут под `api/`), `AdminRolesTests`, `InfraExposureTests`, `ErrorTextsNotLeakedTests`. ~350 тестов за ~10 с; мутационная проверка в нескольких приложениях.
- Исправлено по находкам: сделки (confirm/cancel/review) и диалоги — посторонний получает 404 вместо 400/403; общий текст ошибки вместо `str(exc)` в `pricing`, `integrations`, `payments` (LiqPay); миграция `users/0016` — права «Модератори»/«Адміністратори» на очередь модерации (`PendingLocalListingProxy`, без delete).
- `frontend/e2e/authz.spec.ts` 23/23; `docs/BACKEND_TESTS.md` — раздел «Безопасность, бриф §3» (36 пунктов, часть «ждёт задачу N»). Бэкенд 1471 тест (после обновления 5 ожиданий 403→404 в `users/tests.py` зелёный), Postgres-прогон матрицы зелёный. Ревью `security-reviewer`: 4 «важно» + 4 «желательно» исправлены.
- Для владельца: модератор через API может править и удалять чужое объявление (в админке delete нет) — оставить так? `pricing-rates` публичен (ждёт 2.6, Q8), сумма платежа от клиента (ждёт 4.1), создание `Listing` любым вошедшим (ждёт 2.8).

---

## Задача 1.10: безопасные загрузки (2026-10-20, Opus) — ЗАВЕРШЕНО

- `core/uploads.py`: тип по содержимому (Pillow, `formats=`), лимиты байт (до чтения) и пикселей (`UPLOAD_IMAGE_MAX_PIXELS` 25M, `MAX_IMAGE_PIXELS` при импорте), поворот по EXIF, пересохранение без EXIF/GPS/ICC/XMP/PNG-текста, имя `uuid.ext`. `SanitizedImageField` на фото C2C, авто и трекинга (очистка в `FieldFile.save`: API, админка, `advance_status`, `upload_lot_photos`, `e2e_seed`). Миграции `local_listings/0007`, `vehicles/0004`, `shipments/0002` — только смена класса поля.
- Загрузка фото C2C: throttle `THROTTLE_UPLOADS_RATE` (30/час), всё или ничего, файлы удаляются при откате.
- `upload_lot_photos`: allowlist `LOT_PHOTO_ALLOWED_HOSTS`, только https, проверка IP после резолва (private/loopback/link-local/CGNAT/reserved), до 3 редиректов, общий дедлайн 30 с, обрыв потока по лимиту. Остаточный риск: DNS-rebinding между проверкой и соединением (ограничен allowlist и https).
- Фото трекинга — приватное хранилище `PRIVATE_MEDIA_ROOT` (S3: `private/`, подписанные ссылки `PRIVATE_MEDIA_URL_EXPIRE` 300 с), отдача только `GET /api/v1/shipments/<pk>/events/<id>/photo/` (watcher, admin-роль, `view_trackingevent`) через `FileResponse` или `X-Accel-Redirect`. nginx: `nosniff`, `attachment` для не-картинок, `/media/tracking_photos/` 404, internal `/protected-media/`, том `private_media`.
- Команда `sanitize_existing_images` (по умолчанию план; `--apply`, `--delete-invalid`), перенос старых фото трекинга в приватное хранилище.
- Проверки: бэкенд 1110 OK, Postgres 591 OK, e2e `uploads`+`cabinet` 16 passed (X-Accel на реальном файле). Ревью `security-reviewer`: 1 «важно» + 6 «желательно» исправлены.
- Для владельца: заполнить `LOT_PHOTO_ALLOWED_HOSTS` (не `*.amazonaws.com`/`*.cloudfront.net`), на сервере запустить `sanitize_existing_images` (сначала без флагов) и включить `PRIVATE_MEDIA_USE_X_ACCEL`; в локальном `.env.e2e` — `PRIVATE_MEDIA_USE_X_ACCEL=true`, `THROTTLE_UPLOADS_RATE`. Хардкод «15» и «до 8 МБ» в `PhotoUploadBlock` — задача 4.2.

---

## Задача 1.9: ПДн в сериализаторах (2026-10-20) — ЗАВЕРШЕНО

- `users/display.py::public_display_name` — «Ім'я П.» (первое слово имени + инициал первого слова фамилии), «Користувач» при пустом имени, «Користувач видалений» по `deleted_at` (появится в 1.8). Email и его локальная часть контрагентам не отдаются.
- `deals`: `DealUserSerializer` `{id, display_name}`, `ReviewSerializer.author_name`, `listing-buyers` — владелец или admin-роль, остальным 404 (как несуществующий id); `SellerRatingView` 404 без активных объявлений; тексты уведомлений через хелпер. `messaging`: `ParticipantSerializer` `{id, display_name}`, `sender_name` и Telegram-подписи через хелпер. `local_listings`: `owner_name` через хелпер, поле `is_owner` (на фронте берётся авторизованным запросом из браузера — SSR-кэш 60 с без пользовательских данных).
- Фронт: типы и страницы `/me/deals`, `/me/local-listings`, `/me/messages` без email. `@extend_schema` для `listing-buyers`, `/deals/`, `conversations`; openapi через Postgres.
- Проверки: бэкенд 1024 OK; e2e `pii-leaks.spec.ts` (новый) и полный chromium-прогон зелёные. Ревью `security-reviewer`: критичного и важного нет, 5 «желательно» сделаны.
- Для владельца: нужен ли брокеру доступ к `listing-buyers` (сейчас нет). В 1.8 проставлять `deleted_at` при обезличивании.

---

## Задача 1.7: сброс и смена пароля, выход со всех устройств, бан (2026-10-20) — ЗАВЕРШЕНО

- API: `password-reset/` (throttle → honeypot и капча → без обращения к БД, письмо и поиск пользователя — в Celery-задаче; ответ всегда 200 одним текстом), `password-reset/confirm/` (uid + токен Django, `validate_password`), `password-change/` (текущий пароль, throttle), `token/logout-all/`.
- Сессии: `CustomUser.session_version` (миграция users 0015) + claim `sv` во всех токенах (`users/jwt.py`: `VersionedRefreshToken`, свои `TokenObtainPairSerializer`/`TokenRefreshSerializer`); `revoke_all_sessions` под `select_for_update` увеличивает версию и кладёт refresh в blacklist; `CookieJWTAuthentication` и refresh сверяют `sv` (токены без `sv` = версия 0). После смены пароля текущему устройству выдаются новые токены.
- Бан: `ban_user`/`unban_user` (отзыв сессий; суперпользователь не банится), в том числе из `reports/admin.py`; `is_banned` в админке только чтение, деактивация `is_active` отзывает сессии. Beat `users.tasks.flush_expired_tokens` (03:30).
- Фронт: «Забули пароль?», `/password-reset`, `/password-reset/confirm` (токен убирается из адреса, `Referrer-Policy: no-referrer`), `/me/security`, `logoutAll`. E2E-стек: Mailpit для писем.
- Проверки: бэкенд 996 OK; e2e `password`, `auth-cookie`, `register`, `private-pages` 57 passed. Ревью `security-reviewer`: 3 «важно» + 4 «желательно» исправлены.
- Для владельца: SMTP и `SITE_URL` (LAUNCH_CHECKLIST 2.4); локальный `.env.e2e` — добавить `THROTTLE_PASSWORD_RESET_RATE=2000/hour` (есть в `.env.e2e.example`); токены, выданные до деплоя 1.7, действуют до первого отзыва сессий.

---

## Задача 1.1: утечки секретов (2026-10-20) — ЗАВЕРШЕНО (код), действия владельца — ниже

- `integrations/providers.py`: Opendatabot, NHTSA, Apify при ошибке отдают общий текст и `error='service_unavailable'`, детали — в лог с маской `apikey=***`. `integrations/views.py`: ошибка провайдера → 503 без сохранения `RegistryReport`; кэш не отдаёт старые записи с `error` (`.exclude(payload__has_key='error')`).
- Ручная команда `purge_registry_errors` (по умолчанию dry-run, удаление только с `--confirm`) вместо data-миграции: необратимое удаление — решение владельца.
- `.gitleaks.toml` (allowlist только для тестовых фиктивных значений, docs и `*.example` сканируются), `.pre-commit-config.yaml` (gitleaks v8.21.2), CI-job `secrets-scan` (`gitleaks dir . --redact`). `.gitignore`: `.env.*` кроме `*.example`, `.claude/settings.local.json`, дампы `*.sql`/`*.dump`, ключи `*.pem`/`*.key`/`id_rsa*`; `.dockerignore`: `.claude/`. `LOGGING`: `httpx`/`httpcore` на WARNING. README — установка pre-commit.
- Проверки: бэкенд 945 OK; тесты на настоящий `httpx.HTTPStatusError` с ключом в URL. Ревью `security-reviewer`: 3 «важно» + 3 «желательно» исправлены. Gitleaks локально не запускался (нет образа) — проверить `pre-commit run --all-files` и первый прогон CI.
- Владелец: токен Telegram-бота был в истории публичного репозитория (`.claude/settings.local.json`, коммит a47169c; историю по Q1 не чистим). Владелец сообщил 2026-10-19, что токены перевыпущены — убедиться, что отозван именно токен бота AUTO_F_Y. Перевыпустить `OPENDATABOT_API_KEY`, если ключ работал в бою; `pre-commit install`; запустить `purge_registry_errors` (dry-run, затем `--confirm`); закрепить образ gitleaks по digest в CI.

---

## Задача 2.15: журнал заявок для партнёра, квалификация, атрибуция, CSV, воронка (2026-10-20) — ЗАВЕРШЕНО

- `Lead`: квалификация (`qualification`, четыре `q_*`), окно атрибуции `attribution_until` (`add_months`, последний день месяца), `journal_message_id`/`journal_sent_at`/`journal_sending_at`. Новые модели: `LeadJournalSettings` (порог 3 из 4, 8000 USD, 12 мес., `journal_retry_minutes`; меняет только superuser), `LeadPartnerStatusChange` и `LeadExportLog` — только добавление (`AppendOnlyQuerySet`, запрет save/delete). Миграции leads 0006–0008.
- Журнал в группу партнёра (`LEAD_JOURNAL_CHAT_ID`): белый список (AFY-ID, авто только из лота/расчёта, бюджет, город, время UTC), в свободных полях телефон/@ник/email → «не вказано»; `send_journal_task` с `self.retry` без ПДн, beat-задача `resend_journal` (каждые 5 мин, пакет 50, до 7 дней); отправка вне транзакции с меткой `journal_sending_at`, без дублей.
- API брокера: `POST /broker/leads/{id}/qualification/`, `GET /broker/leads/export.csv` (фильтры статус/период, потоковый, `csv_safe` с `lstrip`, throttle `lead_export` общий с админкой, аудит без поискового запроса). Админка: колонки/фильтры квалификации и статуса партнёра, CSV, воронка `/admin/leads/lead/funnel/` (право `view_funnel` у «Адміністратори»); правки через сервисы с проверкой владельца (брокер не меняет чужую заявку и в админке).
- Фронт: блок «Кваліфікація» в `BrokerLeadCard`, «Завантажити CSV» в `BrokerLeadList`. E2E `lead-journal.spec.ts` 3/3, `broker`+`lead` 41/41.
- Проверки: бэкенд 936 OK, ruff чисто. Ревью `security-reviewer`: 3 «важно» + 5 «желательно» исправлены. Квалификация и статус партнёра — POST (в задаче PATCH), как соседние эндпоинты 2.4.
- Для владельца: подтвердить пороги (3 из 4, 8000 USD, 12 мес.) с партнёром и договором; заполнить `LEAD_JOURNAL_CHAT_ID`; юрист — срок хранения `LeadExportLog` и окно атрибуции. В 1.8 не обезличивать `public_id`, `partner_name`, `journal_message_id`, `partner_status`, журналы и `attribution_until`.

---

## Задача 1.14: журнал согласий, версия документов, 18+, настройки cookie (2026-10-20) — ЗАВЕРШЕНО

- `ConsentRecord` (`users/models.py`, миграции users 0013–0014): тип документа (terms, privacy, dealer_processing, lead_processing, age_18, partner_transfer), способ, версия из `SiteSettings`, `partner_name`, `lead_public_id`; без IP, user-agent и текста чекбокса. Неизменяемость: `save()` повторно, `obj.delete()`, `QuerySet.update/bulk_update/delete` бросают `ImmutableError`; `SET_NULL` при удалении пользователя/заявки работает. Админка только чтение, только admin-роль.
- `users/consents.py::record_consents` в одной транзакции с регистрацией (terms, privacy, age_18), заявкой дилера (dealer_processing, age_18) и `create_lead` (lead_processing, partner_transfer). Поле 1.6 `is_adult` переименовано в `confirmed_age_18`; 18+ проверяется сервером. Миграция 0014 переносит согласия существующих заявок (идемпотентна).
- Фронт: `cookie_consent` — JSON `{level, version, ts}` (старые строки читаются), повторный запрос при новой версии и `reconsent_required`, `hasAnalyticsConsent()` false до повторного согласия; ссылка «Налаштування cookie» в футере; чекбокс 18+ на заявке дилера.
- `GET /api/v1/site-settings/` без DRF-throttle (кэш 5 мин, без ПДн; баннер запрашивает его на каждой странице). E2E-стек: лимиты nginx и DRF подняты только в `docker-compose.e2e.yml`/`.env.e2e.example` (боевые не менялись); `broker.spec.ts` и `auth-cookie.spec.ts` не зависят от порядка прогона.
- Проверки: бэкенд 888 OK, `consent.spec.ts` 19/19, связанные спеки зелёные на чистом стеке. Ревью `security-reviewer`: 4 «важно» + 4 «желательно» исправлены.
- Для владельца: юрист — формулировка и порог 18+, срок хранения журнала; заполнить `legal_docs_version` до запуска; выгрузка `ConsentRecord` — в задаче 1.8. `broker.spec.ts` требует чистого e2e-стека.

---

## Задача 2.4: кабинет брокера (2026-10-20) — ЗАВЕРШЕНО

- API `/api/v1/broker/leads/` (`leads/broker_urls.py`): список (фильтры `status`, `source`, `assigned_to=me`, `utm_source`, `search` по имени/телефону, `ordering`, пагинация 20, `new_count`), карточка `<id>/`, `<id>/status/`, `<id>/take/`, `<id>/partner-status/`. Доступ `IsBrokerOrAdmin`: аноним 401, buyer/dealer/moderator (даже staff) 403.
- Сервис: `take_lead` (select_for_update, чужая 409, повтор идемпотентен), `broker_change_status` (переход из `new` назначает брокера), `set_partner_status` (журнал `partner: old → new`), `_check_owner` — чужую взятую заявку меняет только назначенный брокер или admin-роль (решение при реализации, записано в файле задачи; можно ослабить). `force` через API недоступен.
- Сериализаторы: в списке минимум полей; `assigned_to`/`history[].changed_by` — `{id, name, email?}`, email только себе и admin-роли.
- Фронт: `/broker/leads`, `/broker/leads/[id]` (`BrokerLeadList`, `BrokerLeadCard`, `LeadStatusBadge`, `AccessDenied`), поиск не попадает в URL; ссылка «Заявки» в шапке (десктоп) и в `/me` по роли (косметика, доступ решает API). Telegram-кнопка и in-app ссылка ведут в кабинет.
- Проверки: бэкенд 860 OK, `tests_broker.py` 43; `broker.spec.ts` 16 passed (chromium, mobile-chrome, mobile-safari), XSS-нагрузки из `e2e_seed` выводятся текстом; openapi через Postgres. Ревью `security-reviewer`: 2 «важно» + 4 «желательно» исправлены.
- Для владельца: назначить роль broker сотрудникам; nginx — не логировать query `/api/v1/broker/` (LAUNCH_CHECKLIST); `e2e_cleanup` не удаляет `[E2E]`-заявки; DELETE заявки брокером даёт 405 (тесты DELETE — в 1.11).

---

## Задача 2.3: форма заявки и `/me/leads` (2026-10-20) — ЗАВЕРШЕНО

- `LeadForm` после расчёта (`CalcBreakdown`) и на странице лота (`ListingDetail`): капча, honeypot, предзаполнение из профиля, блок «Ще» (бюджет, «Коли потрібне авто», город), ошибки 400 под полями, общие тексты на 429/503/500/сеть. Экран успеха `LeadSuccess` с кодом AFY. `/me/leads` — список своих заявок, пустое состояние, гость → `/login`; пункт «Мої заявки» в `MeDashboard`.
- Атрибуция `lib/attribution.ts` + `AttributionCapture` в `app/layout.tsx`: только `sessionStorage`, UTM по белому списку и шаблону `[\p{L}\p{N}_.-]{1,100}` (то же на бэкенде в `clean_attribution`), реферер до origin, пути без query.
- Текст согласия партнёру — один источник: публичный `site-settings` отдаёт `partner_consent_text` из `PARTNER_CONSENT_TEMPLATE`, тот же текст сохраняется в заявку. При лоте `vehicle_label` формируется на сервере. `e2e_seed` заполняет `partner_name`.
- Проверки: `lead.spec.ts` + `legal.spec.ts` 42 passed (1 старый fixme), tsc/build чисто, бэкенд 817 OK (skipped=1). Ревью `security-reviewer`: 3 «важно» (2 ложно-зелёных e2e, расхождение текста согласия) + 4 «желательно» исправлены.
- Для владельца: ссылка «Як працює пригон?» (Н-30) появится со страницами доверия (2.13); настоящая Turnstile-капча с боевыми ключами не проверялась; `npm run lint` — 3 старые ошибки вне задачи.

---

## Задача 2.2: уведомление брокеру о заявке (2026-10-20) — ЗАВЕРШЕНО

- `notify_new_lead` → Celery-задача `leads.tasks.notify_broker_new_lead` (после коммита). Отправка через общий `telegram_bot/sender.py`; chat_id из админки «Налаштування сповіщень про заявки» (singleton, только числовой id) или `TELEGRAM_BROKER_CHAT_ID`; шаблон в админке, все значения `html.escape`, запрет `.`/`[`/`!`/`:` в плейсхолдерах, длина в UTF-16 (лимит 4096), кнопка «Відкрити заявку» только при https `SITE_URL`.
- Статусы доставки на `Lead`: `pending`/`sending`/`sent`/`skipped_not_configured`/`failed`; атомарный захват отправки (без дублей), повтор `self.retry` без объекта исключения (ПДн не уходят в backend). In-app уведомление `new_lead` активным брокерам, один раз на заявку (`broker_in_app_sent`).
- Админка: статус и время отправки, фильтр, действие «Надіслати брокеру повторно» (право `change`), предупреждение при ненастроенном Telegram. Настройки меняет только superuser.
- Миграции: leads 0003–0005, notifications 0003. Тесты `leads/tests_notify.py` (34), всего 814 OK (skipped=1). Ревью `security-reviewer`: 3 «важно» + 6 «желательно» исправлены.
- Для владельца: `TELEGRAM_BOT_TOKEN`, chat_id брокера/группы (бот в группе с правом писать), `SITE_URL=https://…`; выдать роль `broker` сотрудникам. Резервного email нет (Н-28) — не открывать заявки, пока доставка не проверена.

---

## Задача 2.1b: API заявки (2026-10-20) — ЗАВЕРШЕНО

- `POST /api/v1/leads/` (AllowAny) и `GET /api/v1/leads/mine/` (IsAuthenticated, пагинация 20, без ПДн и снимка, `spam` показывается как `rejected`). Порядок: тело-объект (иначе 400) → throttle `lead` (`THROTTLE_LEAD_RATE`) → honeypot `website` (правдоподобный 201 без записи) → 503 при пустом `partner_name` → капча `require_captcha(point='lead')` → поля → `create_lead`.
- Сериализатор: обязательные `consent` и `partner_consent`, нормализация телефона, тихая атрибуция, чужой/несуществующий расчёт и недоступный wholesale-лот дают одинаковый 400, сверка `source` с объектом, запрет управляющих символов. Ответ 201: `public_id`, `status`, `created_at` (без `id` и ПДн).
- `openapi.yaml` перегенерирован против Postgres (только добавления). `ENUM_NAME_OVERRIDES` для `LeadStatusEnum`, `LeadSourceEnum`, `SourceEnum`. `THROTTLE_LEAD_RATE` в `.env*.example`, пункты в `LAUNCH_CHECKLIST.md`.
- Тесты `leads/tests_api.py`: 201/400/401/403 CSRF/429 (без мока)/503, honeypot, порядок проверок, пагинация `mine/`, мутационная проверка. Ревью `security-reviewer`: 2 «важно» + 4 «желательно» исправлены. Всего 780 тестов OK (skipped=1).
- Решения владельца: (1) гостевой расчёт может приложить любой, кто знает его id (видны только суммы, без ПДн; закрыть — привязать к сессии/токену калькулятора); (2) ставка 5/час на IP считает и неудачные попытки — CGNAT и опечатки упрутся в 429; (3) принимать ли заявку на проданный лот (сейчас принимается); (4) referrer хранится без пути (задача говорила «хост и путь»).

---

## Задача 2.1a: приложение `leads` — модели, статусы, сервис, админка (2026-10-20) — ЗАВЕРШЕНО

- Модели `Lead`, `LeadStatusChange`, `LeadCounter`; TextChoices на уровне модуля (`LeadStatus` с `spam`, `PartnerStatus`, `LeadSource` calculator/listing/landing, `ContactMethod`, `NeededWhen`). `public_id` вида `AFY-ГГГГ-NNNN` (счётчик по году, `select_for_update`). CheckConstraint на `status`, `source`, `budget_usd >= 0`. Миграции 0001–0002 (0002 — права: «Брокери» и «Адміністратори» получают view/change заявок, без delete; модераторам ничего).
- `leads/validators.py`: `normalize_ua_phone` (E.164, 0 после 380 запрещён), `clean_attribution` (4 ключа UTM, URL без query/fragment, referrer только `scheme://netloc`).
- `leads/services.py`: `create_lead` (снимок расчёта, `partner_name` из `SiteSettings`, `PartnerNotConfigured` для 503 в 2.1b, чужой `Calculation` → `ValueError`), `change_status` + `ALLOWED_TRANSITIONS`, `first_response_at`, хуки `notify_new_lead`/`record_metric` через `on_commit` в try/except (лог только `lead_id`).
- `LeadAdmin`: «Джерело», фильтры, поиск, ПДн read-only, `assigned_to` только broker/admin, проверка перехода в `clean()`, чекбокс «Перевідкрити» (superuser/admin-роль, в журнал `force:`), добавление закрыто, удаление только superuser.
- Ревью `security-reviewer`: 6 «важно» + 4 «желательно» исправлены. Тесты: 731 OK (skipped=1 — параллельный `public_id` на SQLite, проверяется на Postgres в CI).
- Для владельца: подтвердить статус `spam`; текст согласия партнёру (`PARTNER_CONSENT_TEMPLATE` в `services.py`) — на юридическую вычитку; `leads.services.record_metric('lead_created')` с 8.7 пишет в `metrics` (ключ `lead`); согласие хранится на заявке до 1.14.

---

## Задача 1.12: настройки сайта и юридические документы (2026-10-14) — ЗАВЕРШЕНО

- Приложение `site_settings`: singleton `SiteSettings` (реквизиты владельца ПДн, контакты, `partner_name`/`partner_legal_name`, сроки, версия документов), админка без добавления/удаления, публичный `GET /api/v1/site-settings/` (белый список, кэш с инвалидацией в `signals.py`). Миграции 0001–0002.
- Фронт: `getSiteSettings()`, `LegalPage`, пять юр. страниц на нём (`force-dynamic`), переписанная политика, серверный подвал с реквизитами и дисклеймером партнёра. `e2e_seed` заполняет настройки.
- Ревью безопасности: исправлены сброс кэша вне веб-процесса, проверка прав в `changelist_view`, тесты границ модератора/брокера (`users/tests.py`), фильтр ссылки Telegram в подвале. Критичных не было.
- Тесты: полный прогон 682 OK до правок ревью, затем `site_settings users` 217 OK; мутации проверены.
- Не сделано: `openapi.yaml` (нужен Postgres); e2e «пустые настройки» — `test.fixme` (нужен e2e-переключатель настроек).
- Политика ссылается на `/me/data` и удаление аккаунта (1.8), заявку (2.1) — пункт в LAUNCH_CHECKLIST.
- Факт 1 сессия при оценке 2.

---

## Перепланирование 2.1 (2026-10-14)

- Решение владельца: 1.12 (SiteSettings, `partner_name`) выполняется перед 2.1; 2.1 разделена на 2.1a (модели, сервис, админка) и 2.1b (API, антиспам, openapi); выгрузка и обезличивание заявок перенесены в 1.8. Порядок ВОЛНЫ-1: … 1.6 → 1.12 → 2.1a → 2.1b → 2.2 → 2.3 → 2.4 → 1.14 → … Зависимости проверены скриптом: 56 позиций, нарушений нет.

---

## Задача 1.6: подтверждение email, Turnstile + honeypot (2026-10-14) — ЗАВЕРШЕНО

- Бэкенд: `users/tokens.py` (токен с `is_email_verified` и email, TTL `EMAIL_VERIFY_TTL_HOURS`), `users/emails.py` + шаблоны, `verify-email/`, `verify-email/resend/` (scope `verify_resend`), `auth/config/` (без секретов, `no-store`), `IsEmailVerified` на `POST /local/listings/`, начале диалога/сообщении, `dealers/apply/` (403 `email_not_verified`), data-миграция `0012_grandfather_email_verified`, 18+ (`is_adult`), одинаковый 201 на дубль email (01-S11), `users.E001/W002/E002` (system check капчи).
- `integrations/captcha.py`: Turnstile / honeypot (всегда) / off, `require_captcha(request, data, point=…)`; вход — капча после `CAPTCHA_LOGIN_AFTER_FAILURES` неудач (порядок: блокировка → капча → попытка). Honeypot `form_token` одноразовый (nonce, IP, TTL 1 ч).
- Фронт: `Captcha.tsx` (`resetKey`, `expired-callback`, сообщение о провале скрипта), «Перевірте пошту», `/verify-email`, баннер в `/me`, обработка 403 на формах.
- Ревью безопасности: исправлены тайминг-различие занятого email, многоразовый form_token, тестовые ключи Cloudflare на проде (E002), `assertRaises(Exception)`. Оставлено на 1.7: сброс пароля должен ставить `is_email_verified=True` и отзывать сессии (захват аккаунта до регистрации владельцем); желательное — проверка `hostname` в siteverify, пороги капчи по IP (password spraying), `Referrer-Policy` на `/verify-email`, имя honeypot-поля `website`.
- e2e: в стеке нет Mailpit — сценарии «письмо → ссылка» и «повторная ссылка» `test.fixme` (verify-captcha.spec.ts:70,72); нужна задача на mail-catcher в `docker-compose.e2e.yml`. Блокировка ставится на (MAX+1)-й попытке, капча проверяется раньше — спека login-limit шлёт её с токеном. auth-cookie.spec.ts:247 флейкает из-за общего аккаунта buyer и nginx `limit_req` (счётчик в памяти nginx, FLUSHALL не сбрасывает).
- Для 1.12: Turnstile (Cloudflare) обрабатывает IP посетителя. Для этапа 7: `challenges.cloudflare.com` в `script-src` и `frame-src`.
- `openapi.yaml` НЕ перегенерирован (нужен Postgres) — сделать отдельно.
- Факт 1 сессия при оценке 2.

---

## Задача 1.5: защита входа от перебора (2026-10-14) — ЗАВЕРШЕНО

- `users/lockout.py`: счётчик неудач и блокировка по sha256(email) в `django.cache` (`failure_count`, `is_locked`, `register_failure`, `reset`); в лог — хэш (12 симв.) и IP.
- `CookieTokenObtainView`: порядок throttle `login` → блокировка (429 + `Retry-After` + `retry_after` в теле) → пароль. 401 содержит `captcha_required` (порог `CAPTCHA_LOGIN_AFTER_FAILURES`=3). **Ждёт 1.6:** проверка капчи до пароля (`captcha_failed`) и её тесты.
- Scoped throttle `login`/`register`/`refresh`; `NUM_PROXIES` из `.env`; nginx: `X-Forwarded-For $remote_addr`, `limit_req` (20 r/min, burst 10 — мягче 10 r/min из задачи, чтобы не ронять e2e с одного IP) на `token/`, `register/`, `admin/login/`, `server_tokens off`.
- Админка: `LockoutAdminAuthenticationForm` (тот же счётчик, 01-S16). Предупреждение `users.W001` про LocMemCache вне DEBUG.
- Фронт: `login()` различает 429 («Забагато спроб. Спробуйте через N хв.»), 400/401, 5xx/сеть. Playwright: `login-limit.spec.ts`.
- Ревью безопасности: исправлены NFKC-обход в админке, HMAC вместо голого sha256, гонка (попытка занимается до проверки пароля), мёртвая проверка LocMemCache. Принято как есть: блокировка чужого аккаунта (в LAUNCH_CHECKLIST), 403/CSRF на входе показывается как «Сервіс тимчасово недоступний».
- Тесты: `users/tests_lockout.py` (19), мутации проверены.

---

## Задача 1.4: фронтенд на cookie-аутентификации (2026-10-14) — ЗАВЕРШЕНО

- `api/client.ts`: `credentials:'include'`, без `Authorization`; `Content-Type` только с телом (08-Q16); `X-CSRFToken` на POST/PUT/PATCH/DELETE и upload (`lib/csrf.ts`, при отсутствии cookie — `GET /auth/csrf/`). Refresh — single-flight в вкладке + `navigator.locks` между вкладками; «эпоха» сессии: 401 на запрос, ушедший до refresh, просто повторяется. Refresh 401 → один повтор → событие `auth:expired`; 429/5xx на refresh из сессии не выкидывают. 401 не редиректит, кидается `ApiError` со `status`.
- Метка сессии `has_session=1` (не httpOnly, без токена; `users/cookies.py`, `AUTH_COOKIE_HINT_NAME`): без неё фронт не зовёт profile/refresh — гость не тратит анонимный лимит (найдено ревью). Бэкенд ставит её вместе с refresh и удаляет в `clear_auth_cookies`.
- `lib/auth-context.tsx`: профиль по cookie, `login` → `POST token/` (400/401 → «Невірний email або пароль»), `logout` → `POST token/logout/` и полный переход на `/` только при 200/400, иначе сообщение «Не вдалося вийти» (ревью: при сбое сети cookie остаются). Одноразовая очистка старых `localStorage.access/refresh`. Удалены `Tokens`, `tokens`, `refreshToken`.
- `lib/use-require-auth.ts` + `lib/safe-next.ts`: 15 страниц (`app/me/**`, `b2b`, `local/new`, `local/[id]/edit`, `dealers/apply`) — один хук, `/login?next=<путь>`; `next` и ссылка уведомления — только путь сайта (не `//`, `/\`, без управляющих символов). `/login` в `Suspense`.
- `lib/server-api.ts::serverGetAuthed` — только cookie `access` (значение проверяется `^[\w.-]+$`), `cache:'no-store'`. Используется на `/me` (`app/me/page.tsx` — серверная обёртка с `force-dynamic` и меткой `data-ssr-auth`, кабинет — `MeDashboard.tsx`). После refresh клиент делает `router.refresh()`. **Следующий шаг — 2.9: B2B-лот на `serverGetAuthed`.**
- Бэкенд: `AUTH_TOKENS_IN_BODY=False`; `CSRF_COOKIE_SECURE = AUTH_COOKIE_SECURE` в прод-блоке + `ImproperlyConfigured` при `SECURE_SSL_REDIRECT` без `AUTH_COOKIE_SECURE`. Тесты: `test_token_body_has_no_tokens`, метка сессии; Bearer-тесты берут токен через `RefreshToken.for_user`.
- Тексты 11-S5: `/cookies` (таблица `access`/`refresh`/`has_session`/`csrftoken`/`cookie_consent`), `consent.ts`, `CookieBanner`, комментарии `WholesaleHint`, `server-api`.
- E2E: `auth.setup.ts` сохраняет cookie в storageState, `fixtures.api` берёт Bearer из cookie `access`; `auth.spec.ts`, `private-pages.spec.ts` (`?next=` и внешний `next` — из fixme в тесты) переписаны; новый `auth-cookie.spec.ts` (23-P8, 23-P3, 23-P4, 09-Q7, 08-S7, 11-S5, сбой выхода, утечка SSR, очистка старых токенов). 23-P4 сделан без отдельного стека с `JWT_ACCESS_MINUTES=1`: удаление cookie `access` = то, что делает браузер по Max-Age, время шапки — `page.clock`.
- `.env.e2e.example`: `AUTH_COOKIE_SECURE=false` (стенд по HTTP), `THROTTLE_ANON_RATE=2000/hour` — весь набор Playwright с одного IP выбирал 60/hour к мобильным проектам.
- Вне раздела «Файлы» (неизбежно для зелёного Playwright и ревью): `e2e/auth.setup.ts`, `fixtures.ts`, `auth.spec.ts`, `private-pages.spec.ts`, `auth-cookie-api.spec.ts` (комментарий), `users/cookies.py`, `users/views.py` (описание OpenAPI), `tests/test_e2e.py`, `.env.e2e.example`, `app/local/[id]/edit`, `app/dealers/apply`, `app/me/notifications` (safeNext).
- Проверки: backend 563 OK (+ users 138 OK после правок ревью); tsc и build чистые (`/me` — ƒ dynamic); eslint — новых ошибок нет (3 старые в `e2e/fixtures.ts`). **Весь Playwright: 127 passed / 4 skipped (fixme) / 0 failed.** Мутации Django: `AUTH_TOKENS_IN_BODY=True` и имя метки — красные. E2E-мутации отдельно не гонялись (пересборка образа); роль мутации сыграли прогоны на промежуточных сборках: без метки сессии — 429 и 13 красных, с гонкой в 23-P4 — красный.
- Ревью безопасности: «критично» — нет; три «важно» (лимит гостя, ложный выход при сбое, старые токены в localStorage) и желательные (обходы `next`, утечка SSR, защита флага Secure) исправлены.
- Серверный редирект `/me` без JS — решение владельца (2026-10-14): задача 6.2, `proxy.ts` по наличию cookie `has_session`, права проверяет API. Fixme в `private-pages.spec.ts` ссылается на 6.2. Тест на ссылку уведомления через `safeNext` — нет засева уведомлений, проверено только кодом.

---

## Задача 1.3: JWT в httpOnly-cookie + CSRF, бэкенд (2026-10-13) — ЗАВЕРШЕНО

- `users/authentication.py::CookieJWTAuthentication` — сначала Bearer (плохой → 401, как раньше), потом cookie `access`: CSRF на небезопасных методах, мусорная/протухшая cookie и забаненный пользователь → аноним (09-Q7). OpenAPI: `jwtAuth` ИЛИ `cookieAuth`.
- `users/cookies.py` — единое место флагов: `access` Path=/, `refresh` Path=/api/v1/auth/, HttpOnly, SameSite и Secure из `.env`. Views: login ставит cookie и меняет csrftoken; refresh/logout берут refresh из тела (без CSRF — переходный фронт) или из cookie (с CSRF); logout `AllowAny`, чужой refresh не отзывает (01-S13), нейтральные тексты; `GET /auth/csrf/`.
- Настройки: `CSRF_TRUSTED_ORIGINS`, `AUTH_COOKIE_*`, `JWT_ACCESS_MINUTES`/`JWT_REFRESH_DAYS`, `UPDATE_LAST_LOGIN`, `AUTH_TOKENS_IN_BODY=True` (выключить в 1.4). Шаблоны `.env.example`, `.env.docker.example`.
- Ревью безопасности: «критично» — нет; «важно» исправлено: login/refresh/logout принимают только JSON (login-CSRF через HTML-форму), `CORS_ALLOW_CREDENTIALS = not CORS_ALLOW_ALL_ORIGINS`. Желательное тоже: refresh удалённого пользователя 500 → 401, ротация csrftoken при входе, `AUTH_COOKIE_SAMESITE` только Lax/Strict.
- Тесты: 34 новых в `users/tests.py`; `test_logout_requires_auth` заменён на `test_logout_without_access_still_revokes` — контракт изменён задачей (logout `AllowAny`). Мутации (12 шт.) все красные. Backend 561 OK, tsc и build чистые, `openapi.yaml` перегенерирован против Postgres (ошибок генерации 130, было 131).
- **Не сделано:** живой прогон `frontend/e2e/auth-cookie-api.spec.ts` (2 теста, `--list` ок) — нужен e2e-стек, а это остановка dev-стека (только с «да» владельца).
- **Для 1.4 (переходный режим, найдено ревью):** «Вийти» на фронте только чистит localStorage — cookie живут (refresh 7 дней) и 15 минут любой POST фронта без Bearer получает 403 CSRF. В 1.4 «Вийти» должен вызывать `POST /api/v1/auth/token/logout/`.

---

## Задача 1.2b: is_staff → права по ролям (2026-10-13) — ЗАВЕРШЕНО

- `can_view_wholesale` (`is_verified_dealer` или `is_admin_role`) для B2B-доски и wholesale в списке/деталях; `shipments._visible_to` — admin видит все, остальные (в т.ч. broker) только свои (`watchers`); `LotImportView` — `IsAdminRole`. Профиль отдаёт read-only `is_admin_role`; фронт (`/b2b`, шапка) проверяет его вместо `is_staff`.
- Тесты 403/404 для broker и moderator по каждой точке; мутации (вернуть `is_staff`) красные. Тесты `shipments`, полагавшиеся на голый `is_staff`, переписаны под `make_admin_role`.
- Перечень остальных `is_staff`: `users/*`, `messaging/services.py:31`, `deals`, `local_listings/admin.py` — все безопасны (роль/суперпользователь), без изменений.
- Проверки: backend 526 OK, build и tsc чистые, весь Playwright 105 passed / 7 skipped / 0 failed. `openapi.yaml` — только `is_admin_role`.
- **Ревью безопасности (находки вне задачи, записаны в файлы задач 2.8 (п.1–2) и 4.7 (п.3) с пометкой «найдено ревью 1.2b»):** (1) `vehicles/views.py:12-25` — `VehicleListView/DetailView` AllowAny с `fields='__all__'`: VIN и лоты оптовых машин видны анониму в обход wholesale; (2) `listings/views.py:85` + `serializers.py:34-44` — `ListingCreateView` для любого вошедшего: IDOR по `vehicle`/`calculation`, `channel=wholesale`, `is_express_buyout` уходит в Telegram-канал; (3) `messaging/services.py:66` — диалог по wholesale-объявлению раскрывает его существование. Права модератора на «Черга модерації» перенесены в 4.5b.

---

## Задача 1.2: Роли и права по умолчанию (2026-10-13) — ЗАВЕРШЕНО

- `Role.BROKER`/`MODERATOR`, хелперы, `users/permissions.py`; регистрация игнорирует `role` (201, `buyer`; тесты для admin/dealer/broker/moderator). Миграции: `users/0009` (choices), `0010` (группы «Брокери»/«Модератори»/«Адміністратори», с reverse), `local_listings/0006` (право `moderate_locallisting`).
- Модерация — `has_perm` вместо `is_staff`; 05-Q22 (`seller_type=dealer` только верифицированным); импортные диалоги (06-S9) — только broker/admin.
- `DEFAULT_PERMISSION_CLASSES=IsAuthenticated`, явный `AllowAny`, `cars/` через `core/urls.py` (`git diff cars/` пуст). Тест-аудит `core/tests.py`.
- Админка: `status` заявки дилера только через actions (atomic), действия назначения/снятия ролей (идемпотентны). Журнал аудита (Н-8) — пока logger `audit`.
- Фронт: `/b2b` по `is_staff` (09-S2), типы и метки ролей, нет выбора роли в регистрации. `e2e_seed` + учётки `broker`, `fakeadmin`; `roles.spec.ts`.
- Ревью безопасности: `is_admin_role` = superuser или (`role=admin` и `is_staff`), миграция `users/0011` снимает самозваный admin; `revoke_role` убирает брокера из импортных диалогов; actions ролей только для superuser; модератору закрыты поля объявления (`status`, `promoted_until`…) в форме админки. Тесты: 503 OK (дважды), Playwright 103+ passed; `roles.spec` нашёл баг: вечный спиннер на `/b2b` без доступа — исправлен.
- **Ждёт решения владельца:** модератор/брокер получают `is_staff=True` и проходят проверки `is_staff` в `listings/permissions.py`, `listings/views.py`, `shipments/views.py`, `integrations/views.py` (LotImportView): видят B2B и контейнеры, могут запускать импорт лотов. Вне файлов задачи. Также: права на прокси «Черга модерації» (прокси объявлен в admin.py) и редактирование `is_staff`/`groups` в форме пользователя (сейчас только у superuser).
- Не сделано: проверка границ модератора на `SiteSettings` и `Lead` (моделей нет — 1.12, 2.1). `is_staff` остался в `listings/permissions.py`, `listings/views.py`, `shipments/views.py` (вне «Файлов» задачи).

---

## Задача 0.6b: боевой .env отделён от e2e-стека (2026-10-13) — ЗАВЕРШЕНО

- `docker-compose.e2e.yml`: `env_file: !override [.env.e2e]` (required) у `backend`, `bot`, `celery_worker`, `celery_beat`; у `db` порт наружу снят (`!reset []`), чтобы e2e-стек не конфликтовал с dev-стеком на 5433. `.env.e2e.example` — без ключей (провайдеры пустые, `E2E_SEED_ALLOWED=true`, `E2E_PASSWORD` — заглушка). `.env.e2e` в `.gitignore`.
- Запуск: `docker compose -p autoforyou-e2e --env-file .env.e2e -f docker-compose.yml -f docker-compose.e2e.yml …`. `--env-file` нужен, чтобы подстановка `${VAR}` тоже шла не из боевого `.env`.
- Проверка через `docker compose config`: у четырёх сервисов `TELEGRAM_BOT_TOKEN` пуст при непустом токене в боевом `.env`. Мутация без `!override`: в `backend` 38 переменных вместо 37 (подмешивается ключ только из боевого `.env`) — проверка ловит. Без `.env.e2e` Compose падает с «couldn't find env file … .env.e2e».
- CI, джоба `e2e`: `.env.e2e` из шаблона + случайные значения, переменная `DC` со всеми флагами во всех командах, шаг с фиктивным боевым `.env` и проверкой, что токена нет в контейнерах, `FLUSHALL` перед `e2e_seed`.
- Документы: `docs/TEST_CASES.md` (запуск, нет `.env.e2e`, ловушка 429 и `FLUSHALL`, проверка изоляции), ссылка в `docs/BACKEND_TESTS.md`.
- Тесты: backend 442 OK (код не менялся). **Живой e2e-прогон (владелец разрешил остановить dev-стек, 2026-10-13):** стек с override поднялся; `TELEGRAM_BOT_TOKEN` пуст в `backend` и `celery_worker` при непустом токене в боевом `.env` (`bot` в e2e-стеке не стартует — без токена выходит), `E2E_SEED_ALLOWED=true`. Два прогона подряд, перед каждым `FLUSHALL` + `e2e_seed`: 98 passed, 7 skipped, 0 failed, без 429 (1,3 мин). Затем e2e-стек удалён с томами, dev-стек поднят обратно (данные не трогались). CI-джоба локально не запускалась.
- Замечание: `RuntimeWarning: coroutine 'send_notification.<locals>._send' was never awaited` при прогоне тестов — не ошибка, разбор вписан в `docs/tasks/2.2`.
- **CLAUDE.md обновлён** по «да» владельца (приложения, правила тестов и e2e, ловушки, ссылка на BRIEF §5). RuntimeWarning про `send_notification._send` передан в `docs/tasks/2.2`.

---

## Задача 0.6a: Тестовые фабрики, дубли, документы (2026-10-13) — ЗАВЕРШЕНО (0.6b впереди)

- `tests/factories.py` (`make_user` — по умолчанию подтверждённый, `verified=False` — нет; `make_dealer`, `make_staff`, `auth_client`, `make_region_city`, `make_local_listing`, `make_vehicle`, `make_listing`) и `tests/test_factories.py` (3 теста). Без `factory_boy`. Локальных `_make_user`/`_auth_client` не осталось; две тонкие обёртки с особой сигнатурой: `_make_listing` в `local_listings/tests.py`, `make_listing` в `tests/test_favorites…`.
- Переведены: deals, listings, local_listings, reports, shipments, users, integrations, messaging, `tests/test_e2e.py`, `tests/test_favorites…`.
- Удалённые дубли (удалённый → покрывающий):
  - `test_register_without_consent_blocked` → `users.TestRegistrationConsent.test_register_without_consent_returns_400`;
  - `TestB2BGatingE2E` (8): anon/buyer/dealer/admin на b2b → `users.TestB2BGating`; wholesale-деталь buyer 404, retail, dealer → `listings.TestWholesaleListingDetailGating`; анонимный каталог → `users.TestWholesaleCatalogFilter.test_anonymous_sees_only_retail`;
  - `test_duplicate_application_rejected_with_409` → `users.TestDealerApplyAPI.test_duplicate_pending_returns_409`;
  - `TestRegistryThrottleE2E` (3) → `integrations.TestExpensiveEndpointThrottle.test_registry_throttle_deny_returns_429`, `TestRegistryRequiresAuth` (401 теперь ровно 401, у провайдера `assert_called_once`).
- Тесты: было 448, стало 442 (−13 дублей, +3 фабрики, +4 теста `users.TestUserModel` — прямые проверки менеджера и `__str__`, чтобы не упало покрытие `users/models.py`). Полный прогон до добавления 4 тестов: 438 OK; после — `users` 47 OK.
- Coverage: было TOTAL 8071/578 = 93%, стало 7969/582 = 93%. Единственное падение в продуктовом коде — `users/models.py` (95% → 90%: `create_superuser`, `__str__`); закрыто тестами `TestUserModel`, теперь 99%. Остальные продуктовые файлы без изменений.
- Документы: `docs/BACKEND_TESTS.md`, `docs/TEST_CASES.md` исправлены по 13-Q19/13-C3, числа фактические, добавлены разделы про фабрики, seed, изоляцию, E2E. Docstring `tests/test_e2e.py` исправлен.
- Не сделано (0.6b): правка CLAUDE.md, `docker-compose.e2e.yml`, `.env.e2e.example`, CI, шаг `FLUSHALL`, раздел про e2e-override в документах.
- **CLAUDE.md — ждёт решения владельца.** Текст предложения — в `docs/tasks/0.6-test-factories-docs.md`, раздел «Что добавить в CLAUDE.md». Файл не менялся.
- Playwright, `npm run build`, `tsc` не запускались: фронт и бэкенд-код не менялись.

---

## Разбор плана: порядок, план Б, e2e-окружение (2026-10-13) — docs

- ROADMAP: заявки поднялись: 1.2 → 1.3 → 1.4 → 1.5 → 1.6 → 2.1 → 2.2 → 2.3 → 2.4 → 1.12 → 1.14 → 2.15, остальной этап 1, 7.2, 7.6, 8.9 — после, до деплоя. Зависимости проверены скриптом, нарушений нет.
- Метка [МИНИМУМ] (план Б БП §9): 35 позиций, 61 сессия (с 2.8, 1.8, 1.11 — решение владельца 2026-10-13; было 32 / 55). Колонка «Факт» (0.1–0.5 — по 1 сессии), пункт о ней в `/next`.
- 0.6: добавлено отделение боевого `.env` от e2e-стека и сброс троттлинга (было в 7.3), оценка 1 → 2. 2.5: баг пустых `engine_cc`/`vehicle_year` → 0 (`frontend/app/calculator/page.tsx:65,80`).

---

## Задача 0.5: Базовые Playwright-сценарии (2026-10-13) — ЗАВЕРШЕНО

- Новые спеки: `auth` (23-P1, P3), `private-pages` (P2), `cabinet` (P5), `register-flow` (P6), `cookie-banner` (P7), `mobile` (`@mobile`). Код фронта и бэкенда не менялся, `e2e_seed` не менялся.
- 6 `test.fixme` с ID и задачей: 08-S2, 08-S7 (два), 10-S7 → 1.4; 08-Q6 → 6.2; 08-Q4 → 6.1. Список — в `docs/TEST_CASES.md`. 23-P4 не входит (08-Q1 → 1.4).
- Результат (чистый e2e-стек, `E2E_PASSWORD` случайный): 6 спеков — 50 passed / 7 skipped (fixme; мобильный запускается в двух проектах), 36 с; полный прогон — 98 passed / 7 skipped, 76 с. Django: 448 тестов OK.
- Мутации (код откачен): без `router.push('/me')` в логине — красные «вірний пароль» и «Вийти»; без редиректа в `me/page.tsx` — красный `/me → /login`; без сохранения выбора в `CookieBanner` — красные 4 теста cookie. Тест «невірний пароль» мутацией входа не затрагивается (так и задумано).
- **Ловушка:** на одном стеке много прогонов подряд упираются в троттлинг (429) на логин и расчёт: на мобильных падали «вхід» и «розрахунок». После `redis-cli FLUSHALL` или на свежем стеке (CI) всё зелёное.
- Для 23-P6 после задачи 1.6 сценарий обновить (18+, Turnstile, «Перевірте пошту»).
- Docker: у `backend`/`celery`/`bot` в `docker-compose.yml` `env_file: .env`, то есть e2e-стек без override возьмёт боевой `.env` с токенами. Для локального прогона использован override с `!override` на отдельный env-файл вне репозитория.

---

## Задача 0.4: Инфраструктура e2e (2026-10-13) — ЗАВЕРШЕНО

- Команды `users`: `e2e_seed` (только при `E2E_SEED_ALLOWED=true`, пароль из `E2E_PASSWORD`, идемпотентна) и `e2e_cleanup` (только `@e2e.test` и `[E2E]`). 5 новых тестов в `users/tests_e2e_seed.py`.
- Playwright: проекты `setup`, `chromium`, `firefox` (`@smoke`), `mobile-chrome`, `mobile-safari` (`@mobile`); белый список хоста `E2E_BASE_URL` (обход — `E2E_ALLOW_REMOTE=1`); `auth.setup.ts`, `fixtures.ts`, `auth-smoke.spec.ts`; storageState в `frontend/e2e/.auth/` (в .gitignore).
- CI: джоба `e2e` — seed, три браузера, cleanup `if: always()`. `.dockerignore`: добавлено `!frontend/e2e/fixtures/` (решение владельца), чтобы сид видел фото.
- Маркер `[E2E]` для `LocalListing` лежит в `description` (поля заголовка у модели нет).
- Схема БД не менялась.

---

## Задача 0.3: Фальшиво-зелёные тесты (2026-10-12) — ЗАВЕРШЕНО

- Исправлены 13-Q1…Q9 и 13-Q10 (часть). Новый хелпер `frontend/e2e/helpers/network.ts` (`expectNoRequest`). В `local_listings/tests.py` оба ассерта сужены до 401. Остальные правки — в `pricing`, `deals`, `tests/`.
- В `negative.spec.ts` у «порожня форма» `valueMissing` проверяется только у цены.
- **Находка (код не менялся):** `frontend/app/calculator/page.tsx:65,80` превращает пустые `engine_cc` и `vehicle_year` в 0 через `Number(...)`, `required` не срабатывает. Нужна отдельная задача.
- **Не подтверждено мутацией:** отдельно «только `required`» и «только страничная проверка» у регистрации.

| Тест | Мутация | Красный |
|---|---|---|
| регистрация «без згоди» | снят `required` и страничная проверка | да |
| калькулятор: 5 негативных тестов | `noValidate` на форме | да, все |
| `test_phone_not_in_list_response`, `TestContactEndpoint.test_phone_not_in_list` | `contact_phone` в сериализаторе списка | да, оба |
| `TestAuctionFeeBoundary` | `_lookup_tier`: `>=` -> `>` | да (`bid_max`, `below_min`, `selected_tier_fee_applied`) |
| `test_percent_fee_round_half_up` | `ROUND_HALF_UP` -> `ROUND_HALF_EVEN` | да |
| `test_task_does_not_duplicate_on_rerun` | ранний `return` в `check_saved_searches` | да |

---

## Задача 0.2: Изоляция тестов от внешнего мира (2026-10-12) — ЗАВЕРШЕНО

- `core/settings.py`: один флаг `_TESTING`; блок изоляции в конце — обнуление ключей OpenDataBot/Apify/LiqPay/SMTP/Telegram/Turnstile, locmem-почта, `LocMemCache`, eager-Celery с `memory://` даже при заданном `REDIS_URL`; `TEST_RUNNER`.
- `core/test_runner.py`: `IsolatedDiscoverRunner` — сетевой предохранитель (localhost и хост БД разрешены) и очистка кэша `Update.event_type` aiogram.
- `tests/base.py`: `CleanCacheTestCase`; на нём три класса с seed тарифов (seed в `setUpTestData`) и два класса кэша pricing. Тест 23-D3 в `pricing/tests.py`.
- Тесты 13-S9 переписаны на моки: VIN-отчёт и registry -> 200, Apify без токена -> 400 `{'error': 'VIN обязателен для импорта лота'}`. Колбэк LiqPay в `local_listings` подписан ключом из `override_settings`.
- Новые страховочные тесты: `tests/test_environment.py`.

---

## Задача 2.13: страницы «Як працює пригон» и FAQ (2026-10-27)

- Приложение `content` (`ImportStep`, `FaqItem`, миграция 0002 — неактивные черновики с пометкой [ПЕРЕВІРИТИ З БРОКЕРОМ: ...]); `clean()` не даёт включить запись с пометкой; админка только superuser/role=admin; кэш сбрасывается в post_save/post_delete.
- API: `GET /api/v1/content/how-it-works/`, `GET /api/v1/content/faq/?place=calculator` (AllowAny, без троттлинга). Фронт: `/how-it-works` (force-dynamic, noindex пока не опубликовано), `FaqBlock` (details, текст без HTML), `CalculatorFaq` (клиентский fetch), ссылки в подвале и sitemap по `published`.
- Тесты: `content.tests` (15, мутации красные); e2e `trust-pages.spec.ts` (не запускался; 1 test.fixme). openapi.yaml не обновлён (нужен PostgreSQL).
- Расхождение: кнопка «Залишити заявку» отдельно не сделана — форма заявки живёт только после расчёта, поэтому под кнопкой «Розрахувати вартість» подсказка.

## Задача 2.16a: страницы моделей «Пригон з США» — бэкенд (2026-10-27, ЧАСТИЧНО)

- Приложение `landings` (`ModelLandingPage`, singleton `LandingSettings.max_published`, миграция 0001). Админка только admin/superuser: список с итогом или «немає розрахунку (сторінка прихована)», действие «Опублікувати вибрані» (пропускает без расчёта и с пометкой `[ПЕРЕВІРИТИ`), предпросмотр расчёта, предупреждение о превышении `max_published`. `clean()` не даёт опубликовать без расчёта и с черновой пометкой.
- `landings/services.py`: `build_landing_calculation` = `select_rates` + `calculate_landed_cost` (формулы не тронуты), деньги строками, `is_estimate: true`, `rates_valid_from`; без активных ставок/полных входов - `None`. Дополнительное поле `calc_year` (год авто для акциза) сверх постановки: диапазон `year_from`/`year_to` не задаёт одну цифру.
- API: `GET /api/v1/landings/` и `/<slug>/` (AllowAny, без throttle и без кэша, без записи в БД и `Calculation`; 404 если не опубликована/нет расчёта/нет ставок). Сетка ставок (`rates_snapshot`) наружу не отдаётся. Маршруты внесены в `core/tests_c2c_flag.py` и `tests/test_authz_matrix.py`.
- Заявка: `landing_slug` (поле и `LeadSource.landing` уже были) - сервер сам считает по странице, пишет `calculation_snapshot` (входы, ставки, разбивка, дата ставок), суммы, `source=landing`, `entry_page_url=/prigon/<slug>`, `vehicle_label`; неизвестный/неопубликованный slug, а также slug вместе с `calculation_id`/`listing_id` - 400.
- `seed_landing_pages` (+ `--dry-run`, идемпотентна): из `landings/fixtures/landing_models.json` только 13 моделей из БП (раздел 3); тексты-заготовки с `[ПЕРЕВІРИТИ ЗІ ВЛАСНИКОМ ...]`, без цифр, цен нет, все черновики.
- Тесты: `landings.tests` (39), мутации (7) красные. Полный прогон затронутых приложений + core + authz_matrix: 1325 OK. e2e не запускался.
- Осталось было (2.16b) - сделано ниже.

## Задача 2.16b: страницы моделей - фронт (2026-10-28)

- `/prigon` (индекс) и `/prigon/[slug]` (force-dynamic, кэш запросов `LANDING_REVALIDATE_SECONDS`, `.env.example`), `lib/landings.ts` (различает 404 и недоступное API: 404 или честная `ErrorState`), `LandingCalc` (только отображение, дата ставок, «Орієнтовний розрахунок», срок, «що входить»), `LandingMobileBar` (липкая, `md:hidden`, скролл и фокус на форму), `loading.tsx`. Форма - существующий `LeadForm` (`source=landing`, `landing_slug`), добавлены `defaultBudgetUsd` (округлённый итог страницы) и строка «Авто: ...».
- SEO: `buildMetadata` (canonical, OG, noindex при 404/ошибке/пустом индексе), sitemap: `/prigon` и опубликованные страницы, при сбое API sitemap не падает. Блок «Популярні моделі» на «Як працює пригон» (из API, скрыт без страниц).
- `e2e_seed`: опубликованная `e2e-toyota-camry` (ставки из `seed_rates`) и черновик `e2e-draft`; `e2e_cleanup` их удаляет; `users.tests_e2e_seed` дополнен.
- e2e `frontend/e2e/landing.spec.ts` (7 тестов + 1 мобильный + `test.fixme LAND-1`) - НЕ запускался (по условию). Проверки: tsc, lint (0 ошибок), `npm run build`, ruff, makemigrations --check, `tests.test_e2e users.tests_e2e_seed landings` - 83 OK.
- Расхождения: ссылка на калькулятор передаёт engine_cc/fuel_type/year/auction/us_port, но не цену (страница калькулятора не читает `auction_price_usd`); `openapi.yaml` не перегенерирован (нужен PostgreSQL).

## Задача 6.4: тексты и контакты из настроек, украинский язык (2026-10-27)

Проверки: полный e2e на чистом стеке — новые тесты зелёные, падения только известные нестабильные (lead, metrics, mobile, password; на перепрогоне зелёные). Подвал кэширует настройки 60 с (было 300), тест подвала ждёт обновления кэша. openapi.yaml перегенерирован (PostgreSQL). Ревью безопасности: критично/важно нет. Хвосты «желательно» (для 7.3/7.5): умолчание `http://localhost` у NEXT_PUBLIC_API_URL/SITE_URL в Dockerfile.frontend и compose глушит защиту сборки; INTERNAL_API_URL вынести в `lib/config.server.ts` с `server-only`; тест site-settings на отсутствие значений-заглушек секретов. /me/shipments-тексты не проверены e2e (SHIPMENTS_ENABLED=false).

- `frontend/lib/config.ts` (`API_URL`, `INTERNAL_API_URL`, `SITE_URL`) — единственное место адресов; все fallback `localhost:8000`/`autoforyou.ua` заменены. `next build` без `NEXT_PUBLIC_API_URL`/`NEXT_PUBLIC_SITE_URL` падает с понятной ошибкой (проверено); в CI добавлен `NEXT_PUBLIC_SITE_URL` (`.github/workflows/ci-cd.yml`).
- `GET /api/v1/site-settings/` отдаёт `local_listing_max_active/expiry_days/max_photos/photo_max_size_mb`, `telegram_bot_username` (из окружения, вне кэша). Новой модели и миграций в `site_settings` нет; `contact менеджера` уже был в модели 1.12.
- Подвал: адрес, ссылка на бота; «Тестові тарифи» — по `is_demo` из `/pricing/rates/` (подвал и главная). Главная: `COST_ITEMS` без цифр и портов. `/rules`: лимит и срок из конфигурации. `/refund`: таблица из `/local/tariffs/` при `payments_enabled`, иначе «Платні послуги наразі недоступні…». `/me/shipments`: контакт менеджера из настроек. `/me/telegram`: «Посилання діє до HH:MM».
- Язык: `LANGUAGE_CODE='uk'`; переведены сообщения payments, listings.permissions, users (заявка), shipments, integrations; подписи фронта (Запчастини, Завантаження, Орієнтовне прибуття, Сповіщення, Електро); слоган «Перекупам UA» убран. `payments` verbose_name переведены (миграция 0003, только метки).
- Расхождение: на `/rules` при `PAYMENTS_ENABLED=true` текст про продление без слова «безкоштовне» (иначе противоречит платным тарифам); `LISTING_FREE_RENEWALS` в проекте нет, число продлений не выводится.
- Тесты: `site_settings.tests.PublicConfigTests` (9), `users.tests.UkrainianMessagesTests` (4); мутации (LANGUAGE_CODE, `public_config`) краснеют. e2e `frontend/e2e/texts.spec.ts`; `telegram.spec.ts` обновлён под «діє до HH:MM».

---

## Задача 0.1: Воспроизводимая локальная среда (2026-10-12) — ЗАВЕРШЕНО

- `.gitattributes`: LF для `*.sh`, `docker/*`, `Dockerfile*`, `nginx/*.conf` (12-Q14). Индекс уже был с LF, CRLF был только в рабочих копиях `docker/entrypoint.sh`, `deploy.sh`, `Dockerfile` — пересозданы через checkout.
- `Dockerfile.backend`: `sed -i 's/\r$//'` перед `chmod`. CI (джоба `backend`): шаг «Shell scripts use LF».
- `scripts/test-backend.ps1` / `.sh`: тесты через `.venv` с пустыми `DATABASE_URL`/`REDIS_URL`. В PowerShell `$env:X=''` удаляет переменную, поэтому `.ps1` запускает Python через `ProcessStartInfo`.
- Удалён локальный `venv/` (12-Q8). README и `docs/BACKEND_TESTS.md` обновлены.
- Проверки: Django 433 теста OK (283 с); `npm run build` и `tsc --noEmit` без ошибок; `pip check` чисто; `git ls-files --eol '*.sh'` везде `i/lf w/lf`.
- Docker на Windows: `down` + `up -d --build` → `backend` и `db` `(healthy)`, `http://localhost` и `/api/v1/listings/` отвечают 200.
- **Первый локальный Playwright: 33 passed, 0 failed, 0 skipped (17,5 с).**

- nginx: ловушка - upstream резолвился один раз при старте, после пересоздания backend/frontend (новый IP) /api/ отдавал 503 до рестарта nginx. Теперь `resolver 127.0.0.11 valid=10s` + `set $backend_upstream`/`$frontend_upstream` в locations и server-redirect (без URI-части, `$request_uri` не меняется), блоки `upstream` удалены. `check-infra.sh nginx` ок (4 режима TLS), живая проверка: recreate backend/frontend без рестарта nginx -> 200. Применение шаблона на dev: `docker compose restart nginx` (up -d не пересоздаёт).
