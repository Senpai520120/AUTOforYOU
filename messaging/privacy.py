"""What messaging holds about a person, erased with the account (users.services.anonymize_user)."""
from django.db.models import Q

from .models import ContactBlock, MessageImage, MessagingPreference


def erase_user_data(user) -> None:
    """The messages themselves stay: the other side keeps its history."""
    ContactBlock.objects.filter(Q(blocker=user) | Q(blocked=user)).delete()
    MessagingPreference.objects.filter(user=user).delete()
    # 9.14: own photos go like the ad photos (plates, home, papers); the files follow by signal.
    MessageImage.objects.filter(message__sender=user).delete()
