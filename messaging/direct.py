"""9.71: direct dialogs, not about an ad: who can be written to, how they are shown, what the first writer may send."""
from django.conf import settings
from django.contrib.auth import get_user_model

from core.c2c import c2c_public_posting_enabled
from core.modules import module_enabled
from local_listings.models import LocalListing
from services.models import ProProfile, ProStatus
from users.display import public_display_name

from .exceptions import DirectContentError, DirectRefused
from .models import Conversation, DirectAudience, RecipientRole
from .safety import has_contact_or_address

SUBJECT = 'Особисте повідомлення'
USER_ROLE = 'user'  # the side that wrote first, shown to the one who was written to
ROLE_LABELS = {**dict(RecipientRole.choices), USER_ROLE: 'Користувач'}

SWITCHED_OFF = 'Особисті повідомлення тимчасово вимкнені.'
WAIT_FOR_REPLY = 'Доки співрозмовник не відповість, можна надіслати не більше {limit} повідомлень.'
NO_CONTACTS_YET = (
    'Доки співрозмовник не відповість, не можна надсилати посилання, адреси сайтів, email, телефони та @нікнейми.'
)
NO_PHOTOS_YET = 'Фото можна надсилати після того, як співрозмовник відповість.'


def page_key(initiator_id: int, recipient, role: str) -> str:
    """One dialog per first writer and public page: a master's profile or a seller's page."""
    if role == RecipientRole.MASTER:
        return f'{initiator_id}:m{recipient.pro_profile.pk}'
    return f'{initiator_id}:s{recipient.pk}'


def ads_messaging_open() -> bool:
    """Dialogs about ads. When False, only direct dialogs with masters may still be open."""
    return c2c_public_posting_enabled()


def _is_live(user) -> bool:
    return user.is_active and user.deleted_at is None and user.deletion_scheduled_at is None


def published_master(user):
    """The user's profile when its public page is open now, else None."""
    profile = getattr(user, 'pro_profile', None)
    if (
        profile is None or profile.status != ProStatus.PUBLISHED
        or not _is_live(user) or not module_enabled('services')
    ):
        return None
    return profile


def seller_page_role(user) -> str | None:
    """In what role the user can be written to from their seller page; None when that page gives no way in."""
    if not ads_messaging_open() or not _is_live(user):
        return None
    active = user.local_listings.filter(status=LocalListing.Status.ACTIVE).exists()
    if user.is_verified_dealer and (active or user.reviews_received.exists()):
        return RecipientRole.DEALER
    return RecipientRole.SELLER if active else None


def chosen_audience(user) -> str | None:
    preference = getattr(user, 'messaging_preference', None)
    return preference.direct_messages if preference else None


def accepts_direct(user, role: str) -> bool:
    """Whether a stranger may write to the page of this role: the user's choice, else not to a private seller."""
    choice = chosen_audience(user)
    if choice is not None:
        return choice == DirectAudience.EVERYONE
    return role != RecipientRole.SELLER


def master_page_accepts(user) -> bool:
    """For the card and page of a published master."""
    return module_enabled('direct_messages') and module_enabled('services') and accepts_direct(
        user, RecipientRole.MASTER)


def seller_page_accepts(user) -> bool:
    """For the seller page, by the same rules that `find_recipient` applies to it."""
    if not module_enabled('direct_messages'):
        return False
    role = seller_page_role(user)
    return role is not None and accepts_direct(user, role)


def find_recipient(*, master_id: int | None = None, seller_id: int | None = None):
    """(user, role) of the owner of a public page that is open now, else None. There is no other way in."""
    if not module_enabled('direct_messages'):
        return None
    if master_id is not None:
        if not module_enabled('services'):
            return None
        profile = ProProfile.objects.public().select_related('user').filter(pk=master_id).first()
        return (profile.user, RecipientRole.MASTER) if profile else None
    user = get_user_model().objects.filter(pk=seller_id).first()
    role = seller_page_role(user) if user else None
    return (user, role) if role else None


def identity(conversation, person) -> tuple[str, str]:
    """(name, role) of a participant as the other side sees them; the role is empty in a dialog about an ad.

    Whoever takes part as a master is named by the profile only, never by the account: an unpublished
    profile gives just «Майстер».
    """
    if person.deleted_at is not None or not conversation.direct_key:
        return public_display_name(person), ''
    wrote_first = person.pk == conversation.initiator_id
    as_master = conversation.initiator_is_master if wrote_first else (
        conversation.recipient_role == RecipientRole.MASTER)
    if as_master:
        master = published_master(person)
        return master.display_name if master else ROLE_LABELS[RecipientRole.MASTER], RecipientRole.MASTER
    return public_display_name(person), USER_ROLE if wrote_first else conversation.recipient_role


def name_for(viewer, person) -> str:
    """The name of a person in lists outside a dialog (own blocks): no more than the dialogs have shown."""
    shared = Conversation.objects.filter(participants=viewer).filter(participants=person)
    if shared.filter(direct_key__isnull=True).exists():
        return public_display_name(person)
    names = [identity(conversation, person) for conversation in shared]
    masters = [name for name, role in names if role == RecipientRole.MASTER]
    return masters[0] if masters else public_display_name(person)


def public_page(conversation, person) -> str:
    """Path of the participant's public page that matches the role they are shown in; empty when none."""
    _, role = identity(conversation, person)
    if role == RecipientRole.MASTER:
        master = published_master(person)
        return f'/services/pro/{master.pk}' if master else ''
    if role in (RecipientRole.SELLER, RecipientRole.DEALER):
        return f'/sellers/{person.pk}'
    return ''


def messages_left(sender, conversation) -> int | None:
    """How many messages the first writer may still send before an answer; None when nothing limits them."""
    if not conversation.direct_key or sender.pk != conversation.initiator_id:
        return None
    if conversation.messages.exclude(sender_id=sender.pk).exists():
        return None
    limit = settings.DIRECT_UNANSWERED_MESSAGES
    if limit <= 0:
        return None
    return max(limit - conversation.messages.count(), 0)


def check_direct_message(sender, conversation, text: str, *, has_photos: bool) -> None:
    """The refusals that only direct dialogs have. The count is safe under the lock on the recipient's row."""
    if not conversation.direct_key:
        return
    # Also checked here, not only in the middleware: the kill switch, and sellers while posting is closed.
    if not module_enabled('direct_messages') or (
        conversation.recipient_role != RecipientRole.MASTER and not ads_messaging_open()
    ):
        raise DirectRefused(SWITCHED_OFF)
    if sender.pk != conversation.initiator_id or conversation.messages.exclude(sender_id=sender.pk).exists():
        return
    if messages_left(sender, conversation) == 0:
        raise DirectRefused(WAIT_FOR_REPLY.format(limit=settings.DIRECT_UNANSWERED_MESSAGES))
    if has_photos:
        raise DirectContentError('images', NO_PHOTOS_YET)
    if has_contact_or_address(text):
        raise DirectContentError('text', NO_CONTACTS_YET)
