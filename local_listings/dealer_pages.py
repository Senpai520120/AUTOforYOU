"""State changes of dealer pages (9.21). The views and the admin actions only call these.

Moderation works as for master profiles: any change of a published page hides it until a moderator
has checked the new version.
"""
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from notifications.services import notify

from .models import DealerPage, DealerPageStatus
from .places import slugify_uk
from .services import moderator_ids

CABINET_LINK = '/me/dealer-page'
QUEUE_LINK = '/admin/local_listings/dealerpage/?status__exact=moderation'
# Addresses under /dealers/ taken by the site itself.
RESERVED_SLUGS = frozenset({'apply'})
_SLUG_BASE_LENGTH = 90
_SLUG_ATTEMPTS = 5
# Submitting and withdrawing in a loop must not flood the moderators.
_MODERATOR_NOTICE_INTERVAL_SECONDS = 24 * 3600
_MODERATOR_NOTICE_KEY = 'dealer_page_notice:{}'


class TransitionError(ValidationError):
    pass


def public_slug(user) -> str | None:
    """The address of the user's page when a visitor may open it now.

    The rule of ``DealerPage.objects.public()`` for a user already loaded; C2C is checked by the middleware.
    """
    page = getattr(user, 'dealer_page', None)
    if (
        page is None or page.status != DealerPageStatus.PUBLISHED
        or not user.is_verified_dealer or not user.is_active or user.is_banned
        or user.deleted_at is not None or user.deletion_scheduled_at is not None
    ):
        return None
    return page.slug


def missing_fields(page) -> list:
    """What still has to be filled before the page can go to moderation."""
    missing = []
    if not page.name:
        missing.append('name')
    if not page.city_id:
        missing.append('city')
    return missing


def _send_to_moderation(page):
    page.status = DealerPageStatus.MODERATION
    page.submitted_at = timezone.now()
    page.moderation_comment = ''
    page.save(update_fields=['status', 'submitted_at', 'moderation_comment', 'updated_at'])
    if not cache.add(_MODERATOR_NOTICE_KEY.format(page.pk), 1, timeout=_MODERATOR_NOTICE_INTERVAL_SECONDS):
        return
    for moderator_id in moderator_ids():
        notify(moderator_id, 'moderation_pending', {}, QUEUE_LINK, telegram=False,
               override=('Автосалони: потрібна перевірка', 'Сторінка автосалону чекає перевірки.'))


def submit(page):
    """The dealer's choice to publish."""
    if page.status not in (DealerPageStatus.DRAFT, DealerPageStatus.REJECTED):
        raise TransitionError('Сторінку вже подано.')
    if missing_fields(page):
        raise TransitionError('Вкажіть назву салону та місто перед відправкою.')
    _send_to_moderation(page)


def withdraw(page):
    """The dealer takes the page off the site, or out of the queue."""
    if page.status not in (DealerPageStatus.PUBLISHED, DealerPageStatus.MODERATION):
        raise TransitionError('Сторінка не опублікована.')
    page.status = DealerPageStatus.DRAFT
    page.save(update_fields=['status', 'updated_at'])


def after_owner_edit(page):
    """Call after the dealer has changed anything a visitor sees."""
    page.content_revision += 1
    page.save(update_fields=['content_revision', 'updated_at'])
    if page.status not in (DealerPageStatus.PUBLISHED, DealerPageStatus.MODERATION):
        return
    if missing_fields(page):
        page.status = DealerPageStatus.DRAFT
        page.save(update_fields=['status', 'updated_at'])
    elif page.status == DealerPageStatus.PUBLISHED:
        _send_to_moderation(page)


def _assign_slug(page):
    """Once per page. The unique index decides between two salons of one name."""
    base = slugify_uk(page.name)[:_SLUG_BASE_LENGTH].strip('-') or 'dealer'
    number = 1
    for _ in range(_SLUG_ATTEMPTS):
        taken = set(DealerPage.objects.filter(slug__startswith=base).values_list('slug', flat=True))
        slug = base
        while slug in taken or slug in RESERVED_SLUGS:
            number += 1
            slug = f'{base}-{number}'
        try:
            with transaction.atomic():
                page.slug = slug
                page.save(update_fields=['slug', 'updated_at'])
            return
        except IntegrityError:
            continue
    raise TransitionError('Не вдалося підібрати адресу сторінки. Спробуйте ще раз.')


def _tell_owner(page, ntype, title, text):
    cache.delete(_MODERATOR_NOTICE_KEY.format(page.pk))  # answered: the next submission is news again
    notify(page.user_id, ntype, {}, CABINET_LINK, override=(title, text))


def publish(page):
    if page.status != DealerPageStatus.MODERATION:
        raise TransitionError('Опублікувати можна лише сторінку на модерації.')
    if not page.user.is_verified_dealer:
        raise TransitionError('Власник більше не є перевіреним дилером.')
    if not page.slug:
        _assign_slug(page)
    page.status = DealerPageStatus.PUBLISHED
    page.moderation_comment = ''
    page.save(update_fields=['status', 'moderation_comment', 'updated_at'])
    _tell_owner(page, 'listing_approved', 'Сторінку автосалону опубліковано', page.name)


def _close(page, status, reason: str, title: str):
    page.status = status
    page.moderation_comment = reason[:500]
    page.save(update_fields=['status', 'moderation_comment', 'updated_at'])
    _tell_owner(page, 'listing_rejected', title, page.moderation_comment)


def reject(page, reason: str):
    if page.status not in (DealerPageStatus.MODERATION, DealerPageStatus.PUBLISHED):
        raise TransitionError('Відхилити можна сторінку на модерації або опубліковану.')
    _close(page, DealerPageStatus.REJECTED, reason, 'Сторінку автосалону відхилено')


def block(page, reason: str):
    _close(page, DealerPageStatus.BLOCKED, reason, 'Сторінку автосалону заблоковано')


def unblock(page):
    if page.status != DealerPageStatus.BLOCKED:
        raise TransitionError('Сторінка не заблокована.')
    page.status = DealerPageStatus.DRAFT
    page.save(update_fields=['status', 'updated_at'])
