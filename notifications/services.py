import logging
import re

from celery.exceptions import SoftTimeLimitExceeded
from django.contrib.auth import get_user_model
from django.db import transaction

from core.links import site_url

from .defaults import DEFAULT_TEMPLATES
from .models import Notification, NotificationTemplate
from .preferences import SITE, group_of, is_enabled, muted_users

logger = logging.getLogger(__name__)


def create_notification(
    user_id: int, ntype: str, title: str, text: str = '', link: str = '', *, group: str | None = None,
) -> Notification | None:
    """Create an in-app notification, unless the user switched this group off for the site.

    `group` overrides the one of the type, where one type serves two groups.
    """
    if not is_enabled(user_id, group or group_of(ntype), SITE):
        return None
    return Notification.objects.create(
        user_id=user_id,
        type=ntype,
        title=title,
        text=text,
        link=link,
    )


def unread_count(user_id: int) -> int:
    return Notification.objects.filter(user_id=user_id, is_read=False).count()


_PLACEHOLDER = re.compile(r'\{([^{}]*)\}')


def _fill(template: str, context: dict) -> str:
    """Substitutes only known {keys}; no format_map (attributes and indexes from the admin are not executed)."""
    def sub(match):
        key = match.group(1)
        if key not in context:
            raise KeyError(key)
        return str(context[key])
    return _PLACEHOLDER.sub(sub, template)


def render_template(code: str, context: dict) -> tuple[str, str]:
    """(title, text) from NotificationTemplate; an empty or broken template means the fallback text and an ERROR
in the log."""
    fallback = DEFAULT_TEMPLATES.get(code, ('Сповіщення', ''))
    tpl = NotificationTemplate.objects.filter(code=code).first()
    if tpl is not None and tpl.title.strip():
        try:
            return _fill(tpl.title, context), _fill(tpl.text, context)
        except KeyError:
            logger.error('notification template broken: code=%s', code)
    try:
        return _fill(fallback[0], context), _fill(fallback[1], context)
    except KeyError:
        logger.error('notification fallback broken: code=%s', code)
        return fallback[0], ''


def _site_button(link: str) -> list[dict]:
    """The page of the notice as a button. None on a dev address: Telegram refuses the whole message with it."""
    site = site_url()
    if not link.startswith('/') or not site.startswith('https://'):
        return []
    from telegram_bot.texts import get_text

    return [{'text': get_text('btn_notice_open'), 'url': site + link}]


def notify(
    user_id: int, ntype: str, context: dict, link: str = '', *, telegram: bool = True,
    override: tuple[str, str] | None = None, listing_id: int | None = None,
) -> None:
    """Single notification send (4.7, 06-Q5/06-Q7).

    In-app - in the current transaction; Telegram - after the commit (transaction.on_commit),
    otherwise a rollback of the action would already have sent the message.
    Errors do not break the action, but are logged (without text or personal data).
    No notification is created for an inactive or anonymized recipient (Q3, E5).
    """
    user = get_user_model().objects.filter(pk=user_id, is_active=True, deleted_at__isnull=True).only('pk').first()
    if user is None:
        return
    # `listing_id`: the message is about this ad being in the catalog; a held one is dropped once it is not.
    # `override`: a (title, text) the caller fixes, so that no template of the admin can add to it.
    title, text = override or render_template(ntype, context)
    try:
        with transaction.atomic():
            create_notification(user_id, ntype, title[:255], text, link[:500])
    except SoftTimeLimitExceeded:
        raise
    except Exception:
        logger.exception('in-app notification failed: type=%s user=%s', ntype, user_id)

    def _send_telegram():
        try:
            from integrations.tasks import send_notification
            group = group_of(ntype)
            # Only what is set: a worker of the previous release does not know these arguments.
            # Named only for the type with a condition of its own while held (notifications/deferred.py).
            kind = ntype if ntype == Notification.Type.FAVORITE_PRICE_DROP else ''
            extra = {key: value for key, value in
                     (('group', group), ('listing_id', listing_id), ('kind', kind), ('buttons', _site_button(link)))
                     if value}
            send_notification.delay(user_id, f'{title}\n{text}', **extra)
        except SoftTimeLimitExceeded:
            raise
        except Exception:
            logger.exception('telegram notification failed: type=%s user=%s', ntype, user_id)

    if telegram:
        transaction.on_commit(_send_telegram)


def notify_site_many(user_ids: list[int], ntype: str, context: dict, link: str = '') -> None:
    """The same site notice to many accounts in a constant number of queries, without Telegram.

    The rules of `notify`: no notice to a dead account or a switched-off group, a failure is only logged.
    """
    recipients = set(
        get_user_model().objects.filter(pk__in=user_ids, is_active=True, deleted_at__isnull=True)
        .values_list('pk', flat=True)
    ) - muted_users(user_ids, group_of(ntype), SITE)
    if not recipients:
        return
    title, text = render_template(ntype, context)
    try:
        with transaction.atomic():
            Notification.objects.bulk_create([
                Notification(user_id=user_id, type=ntype, title=title[:255], text=text, link=link[:500])
                for user_id in sorted(recipients)
            ])
    except SoftTimeLimitExceeded:
        raise
    except Exception:
        logger.exception('in-app notifications failed: type=%s count=%s', ntype, len(recipients))
