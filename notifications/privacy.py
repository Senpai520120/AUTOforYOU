"""What notifications holds about a person, erased with the account (users.services.anonymize_user)."""
from .models import DeferredMessage, DeliveryLog, EmailUnsubscribe, Notification, NotificationPreference


def erase_user_data(user) -> None:
    Notification.objects.filter(user=user).delete()
    EmailUnsubscribe.objects.filter(user=user).delete()
    for model in (NotificationPreference, DeferredMessage, DeliveryLog):
        model.objects.filter(user=user).delete()
