"""Moderation of private ads in the bot: the same queue, checks and journal as in the admin.

An approved ad appears on the site at once, and in the channel when its autopost is on (`channel.py`).
"""
import logging
from dataclasses import dataclass, field

from aiogram.filters.callback_data import CallbackData

from core.c2c import c2c_enabled
from local_listings.antispam import CONTACT_LABELS, detect_contacts
from local_listings.models import LocalListing, RejectionTemplate
from local_listings.moderation_hints import collect_hints
from local_listings.moderation_notify import listing_title
from local_listings.phone import verified_phone
from local_listings.services import (
    MODERATE_PERM,
    ListingChangedError,
    ListingNotReadyError,
    approve_listing,
    listing_version,
    reject_listing,
)
from telegram_bot.ad_dialog import Screen, button, link_rows, linked_user
from telegram_bot.formatting import esc, format_price
from telegram_bot.models import ACTIVE_POST_STATUSES, ChannelPost
from telegram_bot.phone_verify import mask_phone
from telegram_bot.texts import get_text

logger = logging.getLogger(__name__)

TEXT_MAX = 3500  # a Telegram message holds 4096 characters together with the markup
SHOWN_FIELDS = (
    'year', 'mileage_km', 'engine_cc', 'engine_power_hp', 'fuel_type', 'transmission', 'body_type', 'doors',
    'drive_type', 'color', 'condition', 'customs_cleared', 'accident', 'import_origin', 'was_taxi', 'owners_count',
    'vin', 'plate_number', 'auction_history_url', 'price_type', 'city', 'seller_type', 'exchange', 'exchange_note',
)
# What the site will not show does not go to a chat either; the admin card has it, and the seller's phone.
HIDDEN_BY = {'vin': 'show_vin', 'plate_number': 'show_plate'}


class ModerationButton(CallbackData, prefix='md'):
    action: str
    pk: int = 0
    value: str = ''  # the version of the ad the moderator sees, or the id of a rejection reason


@dataclass
class Card:
    """What is sent for one ad: photos, long texts and the message with the buttons."""
    screen: Screen
    photos: list[bytes] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)


def is_moderator(user) -> bool:
    """`is_staff` as in the admin: taking it away closes both."""
    return user is not None and c2c_enabled() and user.is_staff and user.has_perm(MODERATE_PERM)


def queue():
    return LocalListing.objects.filter(status=LocalListing.Status.PENDING, owner__is_banned=False).order_by('pk')


def _go(key: str, action: str, pk: int = 0, value: str = ''):
    return button(get_text(key), ModerationButton(action=action, pk=pk, value=value))


def run_step(telegram_id: int, action, *args) -> Card:
    """``action(moderator, *args)``: the right is read anew at every press."""
    user = linked_user(telegram_id)
    if not is_moderator(user):
        return Card(Screen(get_text('md_closed'), alert=True))
    result = action(user, *args)
    return result if isinstance(result, Card) else Card(result)


# ─── The card ────────────────────────────────────────────────────────────────

def show_next(user, after: int = 0) -> Card | Screen:
    """The next ad of the queue; after the last one the queue starts over."""
    ads = queue().select_related('city__region', 'owner').prefetch_related('images')
    ad = ads.filter(pk__gt=after).first() or ads.first()
    return _card(ad) if ad else Screen(get_text('md_empty'))


def _shown(ad, name: str) -> str:
    value = getattr(ad, name)
    if value in (None, ''):
        return ''
    if name in HIDDEN_BY and not getattr(ad, HIDDEN_BY[name]):
        return get_text('md_hidden')
    if isinstance(value, bool):
        return get_text('btn_yes' if value else 'btn_no')
    display = getattr(ad, f'get_{name}_display', None)
    return str(display() if display else value)


def _warnings(ad) -> list[str]:
    contacts = {kind for text in (ad.description, ad.exchange_note, f'{ad.make} {ad.model}')
                for kind in detect_contacts(text or '')}
    found = []
    if contacts:
        found.append(get_text('md_warn_contacts', kinds=', '.join(CONTACT_LABELS[kind] for kind in sorted(contacts))))
    if ad.contact_phone and ad.contact_phone != verified_phone(ad.owner):
        found.append(get_text('md_warn_phone', phone=mask_phone(ad.contact_phone)))
    return found + [get_text('md_hint', text=hint) for hint in collect_hints([ad])[ad.pk]]


def _photos(ad) -> list[bytes]:
    photos = []
    for image in ad.images.all():
        try:
            with image.image.open('rb') as file:
                photos.append(file.read())
        except OSError:
            logger.error('moderation photo is missing: listing=%s image=%s', ad.pk, image.pk)
    return photos


def _card(ad, note: str = '') -> Card:
    version = listing_version(ad)  # before the photos are read: a change after this moment is refused
    photos = _photos(ad)
    lines = [get_text('ad_line', label=ad._meta.get_field(name).verbose_name, value=value)
             for name in SHOWN_FIELDS if (value := _shown(ad, name))]
    missing = len(ad.images.all()) - len(photos)
    parts = [
        note, get_text('md_card', count=queue().count(), title=listing_title(ad), price=format_price(ad.price),
                       currency=ad.currency),
        '\n'.join(lines), *_warnings(ad), get_text('md_warn_photos', count=missing) if missing else '',
    ]
    description = ad.description or ''
    approve_row = [] if missing else [_go('btn_md_approve', 'ok', ad.pk, version)]
    return Card(
        Screen('\n\n'.join(filter(None, parts)), [
            [*approve_row, _go('btn_md_reject', 'no', ad.pk)],
            *link_rows('btn_md_admin', f'/admin/local_listings/pendinglocallistingproxy/{ad.pk}/change/'),
            [_go('btn_md_next', 'next', ad.pk)],
        ]),
        photos,
        [esc(description[i:i + TEXT_MAX]) for i in range(0, len(description), TEXT_MAX)],
    )


# ─── Decisions ───────────────────────────────────────────────────────────────

def _pending(pk: int):
    return queue().filter(pk=pk).select_related('city__region', 'owner').prefetch_related('images').first()


def _done(text: str) -> Screen:
    return Screen(text, [[_go('btn_md_more', 'next')]] if queue().exists() else [])


def approve(user, pk: int, version: str) -> Card | Screen:
    ad = _pending(pk)
    if ad is None:
        return _done(get_text('md_gone'))
    try:
        approve_listing(ad, user, seen_versions=[version])
    except ListingChangedError:
        return _card(_pending(pk) or ad, get_text('md_changed'))
    except ListingNotReadyError as exc:
        return _done(esc(str(exc)))
    if ad.status != LocalListing.Status.ACTIVE:  # another moderator or a ban was faster
        return _done(get_text('md_gone'))
    to_channel = ChannelPost.objects.filter(local_listing=ad, status__in=ACTIVE_POST_STATUSES).exists()
    return _done(get_text('md_approved_channel' if to_channel else 'md_approved', title=listing_title(ad)))


def ask_reason(user, pk: int) -> Screen:
    ad = _pending(pk)
    if ad is None:
        return _done(get_text('md_gone'))
    reasons = [[button(reason.title, ModerationButton(action='why', pk=pk, value=str(reason.pk)))]
               for reason in RejectionTemplate.objects.filter(is_active=True)]
    return Screen(get_text('md_ask_reason', title=listing_title(ad)), [
        *reasons, [_go('btn_md_reason_rules', 'why', pk, '0')], [_go('btn_md_back', 'show', pk)]])


def show_again(user, pk: int) -> Card | Screen:
    ad = _pending(pk)
    return _card(ad) if ad else _done(get_text('md_gone'))


def reject(user, pk: int, reason_pk: str) -> Screen:
    ad = _pending(pk)
    if ad is None:
        return _done(get_text('md_gone'))
    reason = ''  # the service has its own general text
    if reason_pk != '0':
        template = RejectionTemplate.objects.filter(
            pk=int(reason_pk) if reason_pk.isdecimal() else None, is_active=True).first()
        if template is None:
            return ask_reason(user, pk)
        reason = template.text
    reject_listing(ad, user, reason)
    if ad.status != LocalListing.Status.REJECTED:
        return _done(get_text('md_gone'))
    return _done(get_text('md_rejected', title=listing_title(ad), reason=ad.rejection_reason))
