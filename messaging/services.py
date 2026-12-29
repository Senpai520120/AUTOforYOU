"""
Messenger service layer (non-realtime).

Local listings → buyer ↔ listing author.
Imported listings → buyer ↔ broker (the first broker, otherwise the first admin).
                      Only broker and admin see these dialogs (not just is_staff).
"""
import logging

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from local_listings.submission import delete_written_files
from users.new_account import (
    check_new_dialog,
    check_new_direct_dialog,
    check_same_text,
    is_restricted,
    lock_users,
)

from .direct import (
    accepts_direct,
    ads_messaging_open,
    check_direct_message,
    find_recipient,
    identity,
    page_key,
    published_master,
)
from .exceptions import (
    ContactsInTextError,
    ConversationClosed,
    ConversationRefused,
    ListingUnavailable,
    MessagingBlocked,
    NotParticipant,
    RecipientDeleted,
    RecipientUnavailable,
)
from .models import ContactBlock, Conversation, Message, MessageImage, RecipientRole

logger = logging.getLogger(__name__)

CONVERSATION_CLOSED = 'Діалог закрито: оголошення продане або зняте.'
RECIPIENT_DELETED = 'Користувач видалений'
PHOTO_PREVIEW = 'Фото'  # shown instead of the text of a message that has only photos
# Shown to the blocked side: it does not say who blocked whom, though it is specific to blocking.
BLOCKED = 'Зв’язатися з цим користувачем неможливо.'
BLOCKED_BY_YOU = 'Ви заблокували цього користувача. Розблокуйте, щоб продовжити.'
CANNOT_BLOCK = 'У цьому діалозі блокування недоступне.'
WRITING_TO_SELF = 'Не можна писати самому собі.'

User = get_user_model()


def handles_imports(user) -> bool:
    """Imported dialogs are seen only by broker and admin (06-S9); is_staff without a role — no."""
    return bool(
        getattr(user, 'is_authenticated', False)
        and (user.is_broker or user.is_admin_role)
    )


def lock_contact(user_id: int) -> None:
    """The row a block and a new message or offer queue on: the account of whoever may be blocking.

    Held until the transaction ends. NO KEY, so inserts that only reference the user do not wait for it.
    """
    list(User.objects.select_for_update(no_key=True).filter(pk=user_id).values_list('pk'))


def block_refusal(actor_id: int, other_id: int) -> str | None:
    """Why `actor` may not contact `other`; None when neither has blocked the other."""
    blockers = set(
        ContactBlock.objects.filter(
            Q(blocker_id=actor_id, blocked_id=other_id) | Q(blocker_id=other_id, blocked_id=actor_id),
        ).values_list('blocker_id', flat=True)
    )
    if actor_id in blockers:
        return BLOCKED_BY_YOU
    return BLOCKED if blockers else None


def _ensure_not_blocked(sender, recipient_id: int) -> None:
    sender_id = sender.pk
    if is_restricted(sender):
        lock_users(sender_id, recipient_id)  # 9.26: the daily limits are counted under the sender's own lock too
    else:
        lock_contact(recipient_id)
    refusal = block_refusal(sender_id, recipient_id)
    if refusal:
        raise MessagingBlocked(refusal)


def private_counterpart_id(user, conversation: Conversation) -> int | None:
    """The other private person of the dialog: whom `user` can block here and whose block stops `user`.

    None in the company's channel about imported lots.
    """
    if not conversation.is_private:
        return None
    if user.pk != conversation.initiator_id:
        return conversation.initiator_id
    return next((p.pk for p in conversation.participants.all() if p.pk != user.pk), None)


def hidden_reads_since(user, conversation: Conversation):
    """Since when `user` is not told that their messages were read: the moment the other side blocked them."""
    other_id = private_counterpart_id(user, conversation)
    if other_id is None:
        return None
    return (
        ContactBlock.objects.filter(blocker_id=other_id, blocked_id=user.pk)
        .values_list('created_at', flat=True).first()
    )


@transaction.atomic
def set_blocked(user, conversation: Conversation, blocked: bool) -> None:
    """Block or unblock the other participant. Repeating either changes nothing."""
    other_id = private_counterpart_id(user, conversation)
    if other_id is None:
        raise ConversationRefused(CANNOT_BLOCK)
    if blocked:
        lock_contact(user.pk)
        # The unique constraint makes a concurrent double click end with one row.
        ContactBlock.objects.get_or_create(blocker_id=user.pk, blocked_id=other_id)
    else:
        ContactBlock.objects.filter(blocker_id=user.pk, blocked_id=other_id).delete()


def import_dialog_recipient():
    """Recipient of an imported dialog: the first broker, otherwise the first admin. Active accounts only."""
    active = User.objects.filter(is_active=True).order_by('pk')
    return (
        active.filter(role=User.Role.BROKER).first()
        or active.filter(Q(role=User.Role.ADMIN, is_staff=True) | Q(is_superuser=True)).first()
    )


def _open_local_ad_dialog(initiator, listing_id: int):
    """(conversation, created) with the author of a local ad."""
    from local_listings.models import LocalListing
    from local_listings.services import published_ads
    from local_listings.stats import record_listing_event

    try:
        listing = published_ads().get(pk=listing_id)
    except LocalListing.DoesNotExist:
        raise ConversationRefused('Оголошення не знайдено або неактивне.')
    if listing.owner_id == initiator.pk:
        raise ConversationRefused(WRITING_TO_SELF)
    _ensure_not_blocked(initiator, listing.owner_id)
    if not Conversation.objects.filter(initiator=initiator, local_listing=listing).exists():
        check_new_dialog(initiator)

    conv, created = _get_or_create(initiator, local_listing=listing)
    if created:
        conv.participants.set([initiator.pk, listing.owner_id])
        record_listing_event(listing.pk, 'dialog_started')
    return conv, created


def _open_lot_dialog(initiator, listing_id: int):
    """(conversation, created) with the company about an imported lot."""
    from core.modules import module_enabled
    from listings.models import Listing
    from listings.permissions import can_see_wholesale

    if not module_enabled('lots'):
        raise ListingUnavailable('Оголошення не знайдено.')
    try:
        listing = Listing.objects.get(pk=listing_id, is_hidden=False)
    except Listing.DoesNotExist:
        raise ListingUnavailable('Оголошення не знайдено.')
    if listing.channel == Listing.Channel.WHOLESALE and not can_see_wholesale(initiator):
        raise ListingUnavailable('Оголошення не знайдено.')

    conv, created = _get_or_create(initiator, imported_listing=listing)
    if created:
        recipient = import_dialog_recipient()
        conv.participants.set([initiator.pk] + ([recipient.pk] if recipient else []))
    return conv, created


@transaction.atomic
def get_or_create_conversation(initiator, listing_type: str, listing_id: int, first_text: str):
    """
    Returns (conversation, created, message).
    If the dialog already exists, it opens it and sends the first message.
    Raises ConversationRefused: the listing is not found / initiator == owner.
    """
    if listing_type == 'local':
        conv, created = _open_local_ad_dialog(initiator, listing_id)
    elif listing_type == 'imported':
        conv, created = _open_lot_dialog(initiator, listing_id)
    else:
        raise ConversationRefused('Невідомий тип оголошення.')
    msg, _ = _add_message(initiator, conv, first_text)
    return conv, created, msg


@transaction.atomic
def start_direct_conversation(initiator, text: str, *, master_id: int | None = None, seller_id: int | None = None):
    """9.71: (conversation, created). The person is named only by their public page.

    One dialog per first writer and page: a repeated call adds a message to it. Both account rows are locked
    and the page is read again after that, so what changed meanwhile counts.
    """
    page = {'master_id': master_id, 'seller_id': seller_id}
    found = find_recipient(**page)
    if found is None:
        raise RecipientUnavailable()
    locked_id = found[0].pk
    lock_users(initiator.pk, locked_id)
    found = find_recipient(**page)
    if found is None or found[0].pk != locked_id or locked_id == initiator.pk:
        raise RecipientUnavailable()
    recipient, role = found
    key = page_key(initiator.pk, recipient, role)
    existing = Conversation.objects.filter(direct_key=key).first()
    if existing:
        send_message_to_conversation(initiator, existing, text)
        return existing, False
    if block_refusal(initiator.pk, recipient.pk) or not accepts_direct(recipient, role):
        raise RecipientUnavailable()
    check_new_direct_dialog(initiator)
    conv = Conversation.objects.create(
        initiator=initiator, direct_key=key, recipient_role=role,
        initiator_is_master=role == RecipientRole.MASTER and published_master(initiator) is not None,
    )
    conv.participants.set([initiator.pk, recipient.pk])
    _add_message(initiator, conv, text)
    return conv, True


def _get_or_create(initiator, **listing):
    """(conversation, created). A double click on «Написати» gives the existing dialog, not a 500 (06-Q9, E6)."""
    conv = Conversation.objects.filter(initiator=initiator, **listing).first()
    if conv:
        return conv, False
    try:
        with transaction.atomic():
            return Conversation.objects.create(initiator=initiator, **listing), True
    except IntegrityError:
        conv = Conversation.objects.filter(initiator=initiator, **listing).first()
        if conv is None:
            raise  # a different limit - not a double-click race
        return conv, False


def incoming_q(user, prefix=''):
    """Which messages are «incoming» for the user (E3).

    The initiator (buyer) reads everything written to them. Others (seller, brokers, admin) — only
    the initiator's messages: replies of a colleague-broker to the buyer are not counted and not marked by
    them.
    """
    initiator = f'{prefix}conversation__initiator'
    return (
        (Q(**{initiator: user}) & ~Q(**{f'{prefix}sender': user}))
        | (~Q(**{initiator: user}) & Q(**{f'{prefix}sender_id': F(f'{initiator}_id')}))
    )


def _counterpart_if_open(sender, conversation: Conversation) -> int | None:
    """Refuses a closed or foreign dialog; returns the private person whose block must be checked, if any."""
    from local_listings.models import LocalListing

    is_participant = conversation.participants.filter(pk=sender.pk).exists()
    is_admin_imported = (
        handles_imports(sender)
        and conversation.imported_listing_id is not None
    )
    if not is_participant and not is_admin_imported:
        raise NotParticipant('Ви не є учасником цього діалогу.')
    if conversation.direct_key:
        if not conversation.participants.exclude(pk=sender.pk).filter(deleted_at__isnull=True).exists():
            raise RecipientDeleted(RECIPIENT_DELETED)
        return private_counterpart_id(sender, conversation)
    # E5: writing is allowed while the listing is active or pending moderation; sold, removed, rejected,
    # expired or deleted (local_listing became NULL) — the dialog is closed. The 4.3 statuses are added here too.
    ll = conversation.local_listing
    if conversation.imported_listing_id is None and (
        ll is None or ll.status not in (LocalListing.Status.ACTIVE, LocalListing.Status.PENDING)
    ):
        raise ConversationClosed(CONVERSATION_CLOSED)
    others = conversation.participants.exclude(pk=sender.pk)
    if conversation.local_listing_id and others.exists() and not others.filter(deleted_at__isnull=True).exists():
        raise RecipientDeleted(RECIPIENT_DELETED)
    return private_counterpart_id(sender, conversation)


def ensure_can_send(sender, conversation: Conversation, text: str, *, has_photos: bool = False) -> None:
    """The refusals of `send_message_to_conversation` without its locks: asked before slow photo processing."""
    other_id = _counterpart_if_open(sender, conversation)
    refusal = block_refusal(sender.pk, other_id) if other_id is not None else ''
    if refusal:
        raise MessagingBlocked(refusal)
    check_direct_message(sender, conversation, text, has_photos=has_photos)
    _refuse_contacts(text)


@transaction.atomic
def send_message_to_conversation(sender, conversation: Conversation, text: str, photos=()):
    """Returns (message, detected_contacts_list). `photos` are pairs made by
local_listings.submission.prepare_photo.

    Raises NotParticipant (not a participant), ConversationClosed (listing sold/removed, E5),
    RecipientDeleted (the interlocutor deleted the account, Q3), ContactsInTextError (anti-spam hard).
    """
    other_id = _counterpart_if_open(sender, conversation)
    if other_id is not None:
        _ensure_not_blocked(sender, other_id)
    return _add_message(sender, conversation, text, photos)


def mark_as_read(user, conversation: Conversation) -> int:
    """Mark incoming as read. Returns the number of updated ones.

    E3, 06-Q11: «вхідні» (incoming) — by incoming_q; a broker (a participant or not) marks only the
    buyer's messages,
    the colleagues' replies to the buyer stay unread for the buyer.
    """
    return Message.objects.filter(
        incoming_q(user), conversation=conversation, read_at__isnull=True,
    ).update(read_at=timezone.now())


def unread_count_for_user(user) -> int:
    """Total number of unread messages for the user."""
    qs = Message.objects.filter(incoming_q(user), read_at__isnull=True)
    if not ads_messaging_open():
        qs = qs.filter(conversation__direct_key__isnull=False, conversation__participants=user)
    elif handles_imports(user):
        qs = qs.filter(
            Q(conversation__participants=user)
            | Q(conversation__imported_listing__isnull=False)
        )
    else:
        qs = qs.filter(conversation__participants=user)
    return qs.distinct().count()


def _refuse_contacts(text: str) -> list:
    """Contacts found in the text; in the strict mode they stop the message."""
    from local_listings.antispam import check_contacts, contacts_blocked

    detected = check_contacts(text)
    if detected and contacts_blocked():
        raise ContactsInTextError()
    return detected


def _add_message(sender, conversation: Conversation, text: str, photos=()):
    """Returns (message, detected_contacts_list)."""
    check_direct_message(sender, conversation, text, has_photos=bool(photos))
    detected = _refuse_contacts(text)
    check_same_text(sender, conversation, text)

    msg = Message.objects.create(conversation=conversation, sender=sender, text=text)
    images = []
    try:
        for content, thumbnail in photos:
            images.append(MessageImage(message=msg, image=content, thumbnail=thumbnail))
            images[-1].save()
        Conversation.objects.filter(pk=conversation.pk).update(last_message_at=msg.created_at)
        _notify_recipients(sender, conversation, msg)
    except Exception:
        delete_written_files(images)  # the rows roll back, the files would stay
        raise
    return msg, detected


def _notify_recipients(sender, conversation: Conversation, message: Message) -> None:
    """
    Notifications via notifications.notify: the text is the new_message template, Telegram after the
    commit (4.7).
"""
    from notifications.services import notify

    if conversation.local_listing_id and conversation.local_listing:
        ll = conversation.local_listing
        listing_label = f'{ll.make} {ll.model} {ll.year}'
    elif conversation.imported_listing_id:
        listing_label = f'Оголошення #{conversation.imported_listing_id}'
    else:
        listing_label = 'оголошення'
    link = f'/me/messages?conv={conversation.pk}'
    sender_name, _ = identity(conversation, sender)
    # 9.71: a direct message is never quoted: the row is read in the admin and leaves by Telegram. Before the
    # recipient has answered not even the name of the stranger goes out, as it may itself be an advert.
    override = None
    if conversation.direct_key:
        answered = conversation.messages.exclude(sender_id=conversation.initiator_id).exists()
        override = (
            (f'Нове повідомлення від {sender_name}', 'Особисте повідомлення. Відкрийте кабінет, щоб прочитати.')
            if answered else ('Нове особисте повідомлення', 'Відкрийте кабінет, щоб прочитати.')
        )
    context = {'sender': sender_name, 'listing': listing_label, 'preview': message.text[:80] or PHOTO_PREVIEW}

    recipient_ids = set(conversation.participants.exclude(pk=sender.pk).values_list('pk', flat=True))
    # For imported listings — additionally brokers and admins who are not participants
    if conversation.imported_listing_id:
        recipient_ids |= set(
            User.objects.brokers_and_admins().exclude(pk=sender.pk).values_list('pk', flat=True)
        )
    for user_id in sorted(recipient_ids):
        notify(user_id, 'new_message', context, link, override=override)
