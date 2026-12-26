"""9.22: the ads of a verified dealer follow a CSV file at the address the dealer gave.

New rows go through the import of ``csv_import.py``, changes through the ordinary owner edit, drafts through
``submit_draft``: moderation, limits, antispam and VIN rules are the same as by hand. Only ads the feed has made are
touched. A row is compared with the same row of the file applied last, not with the ad, so what the dealer changed on
the site stays until that very field changes in the file.

The address may hold a key. It never gets into logs, the audit or errors, and neither does an exception of the
download: its text would name the address. Of the file itself only cells of a valid table are repeated, to its owner.
"""
import hashlib
import time
from collections import Counter
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, Throttled, ValidationError

from audit.models import AuditAction
from audit.services import log_action
from core import safe_download
from core.c2c import c2c_public_posting_enabled
from core.modules import module_enabled
from core.safe_download import DownloadRejected, body_chunks, make_client, open_checked
from notifications.models import Notification
from notifications.services import notify
from users.new_account import lock_users

from .csv_import import DUPLICATE, ERROR, REQUIRED_COLUMNS, column_errors, import_row, read_table, row_data
from .models import DealerFeed, DealerFeedItem, DealerFeedRun, DealerFeedRunStatus, DealerFeedTrigger, LocalListing
from .services import PLACE_STATUSES, min_photos
from .submission import (
    SUBMIT_THROTTLES,
    OwnerRequest,
    check_submit_permissions,
    refusal_text,
    save_own_edit,
    submit_draft,
)
from .throttles import enforce_throttles

Status = LocalListing.Status

CABINET_LINK = '/me/local-listings/import'
PERIOD = timedelta(days=1)
FEEDS_PER_TICK = 10
DOWNLOAD_SECONDS = 60
# A run older than this belongs to a killed process. Longer than the time limit of run_dealer_feed.
STALE_AFTER = timedelta(minutes=15)
RUNS_KEPT = 30
PROBLEMS_KEPT = 100
_MESSAGE_MAX = 300

ADDRESS_FORMAT = 'Вкажіть адресу файлу, що починається з https://.'
ADDRESS_PORT = 'Адреса з нестандартним портом не підтримується.'
ADDRESS_LOGIN = 'Приберіть з адреси логін і пароль.'
UNREACHABLE = 'Не вдалося завантажити файл: сервер не відповів. Перевірте адресу.'
TOO_SLOW = 'Файл завантажувався надто довго.'
_REFUSALS = {
    safe_download.HOST: 'Адреса веде туди, звідки файл брати не можна: потрібен https без нестандартного порту.',
    # Not «internal»: the answer must not tell which names exist inside the network of the site.
    safe_download.ADDRESS: UNREACHABLE,
    safe_download.TIME: TOO_SLOW,
    safe_download.REDIRECTS: 'Адреса перенаправляє надто багато разів.',
    safe_download.ENCODING: 'Сервер віддає стиснений файл. Потрібен звичайний CSV.',
}
NO_ID_COLUMN = 'У файлі немає колонки external_id: без неї не видно, який рядок якому оголошенню відповідає.'
VANISHED = (
    'У файлі немає більше половини ваших оголошень ({gone} з {live}), тому його не застосовано і нічого не приховано. '
    'Якщо авто справді продані, позначте їх проданими або приховайте в кабінеті, і файл запрацює.')
INTERNAL = 'Оновлення перервалося через помилку на сайті. Спробуємо ще раз пізніше.'
TOOK_TOO_LONG = 'Оновлення тривало надто довго і перервалося. Решту рядків оброблять наступного разу.'
STOPPED = 'Оновлення зупинено: файл змінено, вимкнено або акаунт більше не має статусу дилера.'
NO_ID = 'Вкажіть external_id: без нього рядок не можна зіставити з оголошенням.'
REPEATED_ID = 'Такий external_id уже є у файлі вище.'
EMPTY_REQUIRED = 'Заповніть цю колонку.'
HIDDEN_BY_OWNER = 'Ви приховали це оголошення: зміни з файлу застосуються, коли повернете його в каталог.'
BLOCKED = 'Оголошення заблоковано модератором: зміни з файлу не застосовано.'

# Changed together: one of them alone may not fit what the dealer has put on the site by hand.
_PAIRS = (('make_id', 'model_id'), ('region', 'city'), ('price', 'currency'))
# The phone is the dealer's confirmed number, a file does not change it.
_NOT_FOLLOWED = ('contact_phone',)


class FeedProblem(Exception):
    """The file was not applied; the text is for the dealer."""

    def __init__(self, text: str, status: str = DealerFeedRunStatus.FAILED):
        super().__init__(text)
        self.status = status


class FeedSwitchedOff(Exception):
    """An administrator has switched the feed off, so its owner may not remove it (and add it again)."""


class _Stopped(Exception):
    """The feed or the rights of its owner changed while it was running."""


class _RowRefused(Exception):
    def __init__(self, errors: list[dict], status: str = ERROR):
        super().__init__()
        self.errors, self.status = errors, status


def feeds_work() -> bool:
    return module_enabled('dealer_feed') and c2c_public_posting_enabled()


def _allowed_feeds():
    return DealerFeed.objects.filter(
        switched_off=False, user__is_verified_dealer=True, user__is_banned=False,
        user__deleted_at__isnull=True, user__deletion_scheduled_at__isnull=True)


# ─── Settings of the feed ────────────────────────────────────────────────────

def address_error(url: str) -> str:
    """Why this address cannot be asked at all ('' - it can). Where its host leads is checked on every request."""
    try:
        parts = httpx.URL(url)
        urlsplit(url)  # stricter about brackets, and `masked_url` relies on it
    except (httpx.InvalidURL, ValueError):
        return ADDRESS_FORMAT
    if parts.scheme != 'https' or not parts.host:
        return ADDRESS_FORMAT
    if parts.userinfo:
        return ADDRESS_LOGIN
    if parts.port not in (None, safe_download.HTTPS_PORT):
        return ADDRESS_PORT
    return ''


def _audit_view(feed: DealerFeed) -> dict:
    return {'address': feed.masked_url, 'submit_new': feed.submit_new, 'switched_off': feed.switched_off}


@transaction.atomic
def save_feed(user, url: str, submit_new: bool, request=None) -> DealerFeed:
    """The dealer's one feed. A new address keeps the ads it has made; the next run reads the file from scratch."""
    lock_users(user.pk)
    now = timezone.now()
    feed = DealerFeed.objects.select_for_update().filter(user=user).first()
    before = _audit_view(feed) if feed else None
    feed = feed or DealerFeed(user=user)
    feed.url, feed.submit_new, feed.confirmed_at, feed.next_run_at = url, submit_new, now, now
    feed.etag = feed.content_hash = ''
    feed.failures, feed.paused = 0, False
    feed.save()
    log_action(user, AuditAction.DEALER_FEED_CHANGE, feed, request=request, before=before, after=_audit_view(feed))
    return feed


@transaction.atomic
def delete_feed(user, request=None) -> bool:
    lock_users(user.pk)
    feed = DealerFeed.objects.select_for_update().filter(user=user).first()
    if feed is None:
        return False
    if feed.switched_off:
        raise FeedSwitchedOff
    log_action(user, AuditAction.DEALER_FEED_CHANGE, feed, request=request, before=_audit_view(feed))
    feed.delete()
    return True


@transaction.atomic
def switch_feed(feed: DealerFeed, off: bool, actor, request=None) -> bool:
    """The administrator's switch: the dealer cannot turn the feed on again."""
    fresh = DealerFeed.objects.select_for_update().get(pk=feed.pk)
    if fresh.switched_off == off:
        return False
    before = _audit_view(fresh)
    fresh.switched_off = off
    fresh.save(update_fields=['switched_off'])
    log_action(actor, AuditAction.DEALER_FEED_CHANGE, fresh, request=request, before=before, after=_audit_view(fresh))
    return True


# ─── One run ─────────────────────────────────────────────────────────────────

def due_feeds() -> list[int]:
    """Feeds to run now; each is put off for a day at once, so the next tick does not take it again.

    A feed keeps the time of day it was added at, which spreads them over the day.
    """
    now = timezone.now()
    due = _allowed_feeds().filter(paused=False, next_run_at__lte=now).order_by('next_run_at', 'pk')
    return [
        pk for pk in due.values_list('pk', flat=True)[:FEEDS_PER_TICK]
        if DealerFeed.objects.filter(pk=pk, next_run_at__lte=now).update(next_run_at=now + PERIOD)
    ]


def is_running(feed: DealerFeed) -> bool:
    return feed.running_since is not None and feed.running_since > timezone.now() - STALE_AFTER


def _close_dead_runs(feed: DealerFeed) -> None:
    feed.runs.filter(status=DealerFeedRunStatus.RUNNING).update(
        status=DealerFeedRunStatus.FAILED, error=INTERNAL, finished_at=timezone.now())


@transaction.atomic
def _claim(feed_id: int, trigger: str) -> tuple[DealerFeed | None, DealerFeedRun | None]:
    """The feed and its new run, or nothing when it may not run or is running already."""
    # The row lock and not a conditional UPDATE: the rights of the owner are in another table.
    feed = _allowed_feeds().select_for_update(of=('self',)).select_related('user').filter(pk=feed_id).first()
    if feed is None or is_running(feed) or (feed.paused and trigger == DealerFeedTrigger.DAILY):
        return None, None
    feed.running_since = timezone.now()
    feed.next_run_at = feed.running_since + PERIOD
    feed.save(update_fields=['running_since', 'next_run_at'])
    _close_dead_runs(feed)
    return feed, DealerFeedRun.objects.create(feed=feed, trigger=trigger, started_at=feed.running_since)


def run_feed(feed_id: int, trigger: str) -> DealerFeedRun | None:
    if not feeds_work():
        return None
    feed, run = _claim(feed_id, trigger)
    if feed is None:
        return None
    update = _Update(feed)
    status, error = DealerFeedRunStatus.FAILED, INTERNAL  # what stays if anything unexpected flies through
    try:
        status, error = update.run(), ''
    except FeedProblem as problem:
        status, error = problem.status, str(problem)
    except SoftTimeLimitExceeded:
        error = TOOK_TOO_LONG
    except _Stopped:
        error = STOPPED
    finally:
        _finish(feed, run, status, error, update)
    run.refresh_from_db()
    return run


@transaction.atomic
def _finish(feed: DealerFeed, run: DealerFeedRun, status: str, error: str, update: '_Update') -> None:
    lock_users(feed.user_id)  # before the feed, as an anonymisation does; the notice below refers to the user
    # update() and not save(): the feed may have been deleted meanwhile together with its runs
    DealerFeedRun.objects.filter(pk=run.pk).update(
        status=status, error=error[:500], finished_at=timezone.now(), row_errors=update.problems, **update.counts)
    fresh = DealerFeed.objects.select_for_update().filter(pk=feed.pk, running_since=feed.running_since).first()
    if fresh is None:
        return
    fresh.running_since = None
    if fresh.url == feed.url and error != STOPPED:
        if error:
            _count_failure(fresh, run, status, error[:_MESSAGE_MAX])  # it may quote the header of the file
        else:
            fresh.failures, fresh.paused = 0, False
    fresh.save(update_fields=['running_since', 'failures', 'paused'])
    old = list(fresh.runs.order_by('-started_at', '-pk').values_list('pk', flat=True)[RUNS_KEPT:])
    DealerFeedRun.objects.filter(pk__in=old).delete()


def _count_failure(feed: DealerFeed, run: DealerFeedRun, status: str, error: str) -> None:
    feed.failures = min(feed.failures + 1, 1000)
    if feed.failures >= settings.DEALER_FEED_MAX_FAILURES and not feed.paused:
        feed.paused = True
        _tell(feed, 'Оновлення з вашого файлу призупинено',
              f'Не вийшло {feed.failures} рази поспіль. {error} Виправте причину й натисніть «Оновити зараз».')
    elif status == DealerFeedRunStatus.REFUSED and not feed.paused:
        previous = feed.runs.exclude(pk=run.pk).first()
        if previous is None or previous.status != DealerFeedRunStatus.REFUSED:  # once, not every day
            _tell(feed, 'Файл з оголошеннями не застосовано', error)


def _tell(feed: DealerFeed, title: str, text: str) -> None:
    notify(feed.user_id, Notification.Type.DEALER_FEED, {}, CABINET_LINK, override=(title, text))


def _fetch(feed: DealerFeed) -> tuple[bytes, str] | None:
    """(body, etag) or None when the server says the file is the same. Raises ``FeedProblem`` only."""
    deadline = time.monotonic() + DOWNLOAD_SECONDS
    headers = {'User-Agent': 'AUTOforYOU-feed/1.0', 'Accept': 'text/csv, */*;q=0.1'}
    if feed.etag:
        headers['If-None-Match'] = feed.etag
    size_limit = settings.DEALER_FEED_MAX_SIZE_MB
    try:
        with make_client() as client, open_checked(
                client, feed.url, lambda url: not address_error(url), deadline=deadline, headers=headers) as answer:
            if answer.status_code == 304 and feed.etag:
                return None
            if answer.status_code != 200:
                raise FeedProblem(f'Сервер з файлом відповів кодом {answer.status_code}.')
            body = b''.join(body_chunks(answer, max_bytes=size_limit * 1024 * 1024, deadline=deadline))
            etag = answer.headers.get('etag', '')
    except DownloadRejected as refusal:
        if refusal.code == safe_download.SIZE:
            raise FeedProblem(f'Файл завеликий: не більше {size_limit} МБ.') from None
        raise FeedProblem(_REFUSALS[refusal.code]) from None
    except httpx.TimeoutException:
        raise FeedProblem(TOO_SLOW) from None
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError):
        raise FeedProblem(UNREACHABLE) from None
    return body, etag if len(etag) <= 200 and etag.isascii() and etag.isprintable() else ''


def _followed_values(values: dict, data: dict) -> dict:
    """What the row says about each of its columns; an empty optional cell means the field is cleared."""
    followed = dict(data)
    for column, cell in values.items():
        if not cell and column not in REQUIRED_COLUMNS and column != 'external_id':
            field = LocalListing._meta.get_field(column)
            followed[column] = None if field.null else field.get_default()
    return {name: value for name, value in followed.items() if name not in _NOT_FOLLOWED}


def _changes(old: dict, new: dict) -> dict:
    changed = {name for name, value in new.items() if name not in old or old[name] != value}
    for pair in _PAIRS:
        if changed & set(pair):
            changed |= set(pair) & set(new)
    return {name: new[name] for name in changed}


class _Update:
    """Brings the ads in step with the file. ``counts`` and ``problems`` are kept up to the moment it stops."""

    def __init__(self, feed: DealerFeed):
        self.feed, self.user = feed, feed.user
        self.counts = Counter()
        self.problems: list[dict] = []
        # Something is left for the next day (a limit, a photo, a mistake in a row), so the same file is read again.
        self.unfinished = False
        self.submitting = feed.submit_new

    def run(self) -> str:
        try:
            check_submit_permissions(self.user)
        except PermissionDenied as refusal:
            raise FeedProblem(refusal_text(refusal.detail)) from None
        answer = _fetch(self.feed)
        if answer is None:
            return DealerFeedRunStatus.UNCHANGED
        body, etag = answer
        digest = hashlib.sha256(body).hexdigest()
        if digest == self.feed.content_hash:
            self._remember(etag, digest)
            return DealerFeedRunStatus.UNCHANGED

        rows = self._read(body)
        present = {values['external_id'] for _, values, _ in rows if values.get('external_id')}
        leaving = self._leaving(present)
        self._remember('', '')  # from here on the ads are neither at the old file nor at the new one
        self.counts['total'] = len(rows)
        for item in leaving:  # first: a hidden ad gives its place in the limit to a new one
            self._hide(item)
        seen = set()
        for number, values, extra_cells in rows:
            self._apply_row(number, values, extra_cells, seen)
        if not self.unfinished:
            self._remember(etag, digest)
        return DealerFeedRunStatus.DONE

    def _read(self, body: bytes) -> list:
        try:
            rows, _ = read_table(body, settings.DEALER_FEED_MAX_ROWS)
        except ValidationError as error:
            raise FeedProblem(str(error.detail['file'][0]), DealerFeedRunStatus.REFUSED) from None
        if not any('external_id' in values for _, values, _ in rows):
            raise FeedProblem(NO_ID_COLUMN, DealerFeedRunStatus.REFUSED)
        return rows

    def _leaving(self, present: set) -> list[DealerFeedItem]:
        """Ads whose rows are gone. A file that lost most of them is a broken export, not a day of great sales."""
        items = list(self.feed.items.filter(missing=False).select_related('listing').order_by('pk'))
        leaving = [item for item in items if item.external_id not in present]
        live = sum(item.listing.status in PLACE_STATUSES for item in items)
        gone = sum(item.listing.status in PLACE_STATUSES for item in leaving)
        if gone * 2 > live:
            raise FeedProblem(VANISHED.format(gone=gone, live=live), DealerFeedRunStatus.REFUSED)
        return leaving

    def _remember(self, etag: str, digest: str) -> None:
        # confirmed_at: settings saved meanwhile ask for the file to be read from scratch
        DealerFeed.objects.filter(pk=self.feed.pk, confirmed_at=self.feed.confirmed_at).update(
            etag=etag, content_hash=digest)

    def _lock(self) -> None:
        """Before every write: bans, a lost verification, the switch and a new address stop the run at once."""
        lock_users(self.user.pk)
        if not _allowed_feeds().filter(pk=self.feed.pk, url=self.feed.url).exists():
            raise _Stopped
        self.user.refresh_from_db()

    def _note(self, number: int | None, title: str, errors: list[dict], status: str = ERROR) -> None:
        self.counts['problems'] += 1
        if status == ERROR:
            self.unfinished = True
        if len(self.problems) < PROBLEMS_KEPT:
            self.problems.append({
                'row': number, 'title': title[:120], 'status': status,
                'errors': [{'column': e['column'], 'message': e['message'][:_MESSAGE_MAX]} for e in errors],
            })

    def _hide(self, item: DealerFeedItem) -> None:
        listing = item.listing
        try:
            with transaction.atomic():
                self._lock()
                listing.refresh_from_db(fields=['status'])
                if listing.status == Status.BLOCKED:
                    self.unfinished = True  # looked at again once a moderator gives it back
                    return
                item.missing = True
                if listing.status in PLACE_STATUSES:
                    save_own_edit(self.user, listing.pk, {'status': Status.HIDDEN})
                    item.hidden_by_feed = True
                item.save(update_fields=['missing', 'hidden_by_feed'])
        except APIException as error:
            self._note(None, f'{listing.make} {listing.model} {listing.year}', column_errors(error.detail))
            return
        self.counts['hidden'] += item.hidden_by_feed

    def _apply_row(self, number: int, values: dict, extra_cells: bool, seen: set) -> None:
        title = ' '.join(filter(None, (values.get(name) for name in ('make', 'model', 'year'))))
        external_id = values.get('external_id', '')
        if not external_id or external_id in seen:
            text = REPEATED_ID if external_id else NO_ID
            self._note(number, title, [{'column': 'external_id', 'message': text}])
            return
        seen.add(external_id)
        try:
            with transaction.atomic():
                self._lock()
                item = self.feed.items.select_related('listing').filter(external_id=external_id).first()
                if item is None:
                    done, listing_id = 'created', self._create(values, extra_cells)
                else:
                    done, listing_id = self._change(item, values, extra_cells), item.listing_id
            if done:
                self.counts[done] += 1
            self._submit(listing_id)
        except _RowRefused as refusal:
            self._note(number, title, refusal.errors, refusal.status)
        except Throttled as error:  # the other drafts would be refused too
            self.submitting = False
            self._note(number, title, [{'column': '', 'message': refusal_text(error.detail)}])
        except APIException as error:
            self._note(number, title, column_errors(error.detail))
        except Http404:  # deleted in the admin meanwhile
            return

    def _create(self, values: dict, extra_cells: bool) -> int:
        # both were given for the whole file when the feed was added, see DealerFeed.confirmed_at
        confirmations = {'agreed_to_rules': True, 'legal_confirmed': True}
        status, errors, listing_id = import_row(self.user, values, extra_cells, confirmations, {})
        if listing_id is None:
            raise _RowRefused(errors, DUPLICATE if status == DUPLICATE else ERROR)
        data, _ = row_data(values)
        DealerFeedItem.objects.create(
            feed=self.feed, listing_id=listing_id, external_id=values['external_id'],
            values=_followed_values(values, data))
        return listing_id

    def _change(self, item: DealerFeedItem, values: dict, extra_cells: bool) -> str:
        """The name of the counter, '' when the row asks for nothing."""
        status = item.listing.status
        if status in (Status.SOLD, Status.DELETED):  # the dealer's own decision about the ad
            return ''
        data, errors = row_data(values)
        errors.update({name: EMPTY_REQUIRED for name in REQUIRED_COLUMNS if not values.get(name)})
        if extra_cells:
            errors[''] = 'У рядку більше значень, ніж колонок. Перевірте роздільник і лапки.'
        if errors:
            raise _RowRefused([{'column': name, 'message': text} for name, text in errors.items()])
        followed = _followed_values(values, data)
        edit = _changes(item.values, followed)
        if status == Status.BLOCKED and edit:
            raise _RowRefused([{'column': '', 'message': BLOCKED}])
        if status == Status.HIDDEN:
            if item.hidden_by_feed:
                edit['status'] = Status.ACTIVE
            elif edit:  # an edit sends an ad to moderation, which would bring it back against the dealer's will
                raise _RowRefused([{'column': '', 'message': HIDDEN_BY_OWNER}])
        if edit:
            save_own_edit(self.user, item.listing_id, edit)
        if edit or item.missing:
            item.values = {**item.values, **followed}  # a column gone from the file keeps its last value
            item.missing = item.hidden_by_feed = False
            item.save(update_fields=['values', 'missing', 'hidden_by_feed'])
        return 'updated' if edit else ''

    def _submit(self, listing_id: int) -> None:
        """A draft goes to moderation as soon as it has photos, if the dealer has chosen so."""
        listing = LocalListing.objects.get(pk=listing_id)
        if listing.status != Status.DRAFT:
            return
        # read again: the dealer may have chosen drafts after the run had started
        if not DealerFeed.objects.filter(pk=self.feed.pk, submit_new=True).exists():
            return
        if listing.images.count() < max(1, min_photos()):
            self.unfinished = True
            self.counts['waiting_photos'] += 1
            return
        if not self.submitting:
            self.unfinished = True
            return
        enforce_throttles([throttle() for throttle in SUBMIT_THROTTLES], OwnerRequest(self.user))
        with transaction.atomic():
            self._lock()
            submit_draft(self.user, listing_id)
        self.counts['submitted'] += 1
