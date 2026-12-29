# Bugs and risks found (outside the scope of the current task)

Checked against the code 2026-12-27.

Format: file:line — scenario — severity (high / medium / low). Fixed by a separate task or by
the owner's decision; what was fixed within a task is not written here (see the commit of the task).

- ~~`telegram_bot/models.py:12` — the Telegram link token is stored in the DB in open form (UUID), task 4.10 requires a hash; if the DB leaks, with a valid token (TTL 10 min) one can link their own Telegram to someone else's account and confirm a phone — medium.~~ — closed: only the SHA-256 of the token is stored (10.32).
- ~~`telegram_bot/models.py:53` — `unlink_telegram` does not reset `verified_phone`/`phone_verified_at`: after `/unlink` the number remains confirmed and taken, ad posting stays open without a linked chat — low (needs the owner's decision).~~ — closed: unlinking also erases the confirmed number.
- ~~`telegram_bot/phone_verify.py:58` — phone confirmation does not take into account `is_banned` and the deletion-cancellation period (`deletion_scheduled_at`): a blocked user can confirm a number and take it — low.~~ — closed: a blocked, deleted or scheduled-for-deletion account does not confirm a number (`LINKABLE_ACCOUNT`).
- `pricing/views.py` (`FORM_DEFAULTS`) — the calculator by default calculates as for a broker (`member_type=broker`), but there is no public fee grid for a broker: the rates are base ones, and the broker must confirm them — medium (owner's decision).
- ~~`pricing/calculator.py:188` — the excise age coefficient without an offset (`age_offset_years=0`) gives 1 year more of "full years" under the common reading of PKU 215.3.1: for a 2015 car in 2026 — 11 instead of 10 (≈ +€356 at 3.6 L) — medium (task 2.19, the broker's decision).~~ — closed: the `age_offset_years` offset defaults to 1, editable in the admin.
- ~~`local_listings/services.py` (`record_price_change`) — the price history is written from the API and the admin (8.6), but the import of ads from Telegram channels (`source_channel`) bypasses it: such ads have no first price record — low.~~ — closed: there is no import of ads from channels in the code; the first price is written by the form, the bot and the admin.
- ~~`deals` (`Review.text`) — the review text is not checked by the contact detector on creation; since 8.6 it is public on the seller's page, reviews with contacts are hidden there (`_public_review_text`), but they remain in the DB and in the admin — low.~~ — closed: a review with contacts is not accepted (`deals/services.py`).
- ~~`frontend/app/ua/loading.tsx` — the skeleton and the catalog in `<div hidden>` without JS (including Bingbot/Twitterbot)~~ — fixed: `loading.tsx` for `/ua` was deleted, the page is delivered in full. `app/listings/loading.tsx` was also deleted.
