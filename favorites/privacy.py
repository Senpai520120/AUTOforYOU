"""What favorites holds about a person, erased with the account (users.services.anonymize_user)."""
from .models import Favorite, PriceDropNotice


def erase_user_data(user) -> None:
    Favorite.objects.filter(user=user).delete()
    PriceDropNotice.objects.filter(user=user).delete()
