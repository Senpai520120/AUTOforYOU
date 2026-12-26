"""What the contact form holds about a person, erased with the account (users.services.anonymize_user)."""
from .models import ContactMessage


def erase_user_data(user) -> None:
    ContactMessage.objects.filter(user=user).delete()  # nobody else needs them, the text is personal
