"""What saved searches holds about a person, erased with the account (users.services.anonymize_user)."""
from .models import LotAlert, SavedSearch


def erase_user_data(user) -> None:
    SavedSearch.objects.filter(user=user).delete()
    LotAlert.objects.filter(user=user).delete()  # kept by a deleted search, so removed by user
