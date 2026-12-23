from django.db import transaction
from django.utils import timezone

from site_settings.models import SiteSettings
from users.consents import record_consents
from users.models import ConsentDocument, ConsentMethod

from .models import ContactMessage
from .tasks import notify_owner_new_message


def create_message(user, data: dict) -> ContactMessage:
    """Stores a validated form and tells the owner once the row is committed."""
    sender = user if user.is_authenticated else None
    with transaction.atomic():
        message = ContactMessage.objects.create(
            user=sender,
            name=data.get('name', ''),
            reply_to=data['reply_to'],
            topic=data['topic'],
            text=data['text'],
            consent_at=timezone.now(),
            consent_doc_version=SiteSettings.load().legal_docs_version,
        )
        # A guest's consent is proven by the message itself: a journal row without a user points nowhere.
        if sender:
            record_consents(sender, [ConsentDocument.PRIVACY], ConsentMethod.CONTACT_FORM)
        # robust: the message is already saved, so a broker outage must not turn into an error for the sender.
        transaction.on_commit(lambda: notify_owner_new_message.delay(), robust=True)
    return message
