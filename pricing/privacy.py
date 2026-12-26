"""What the calculator holds about a person, erased with the account (users.services.anonymize_user)."""
from .models import Calculation


def erase_user_data(user) -> None:
    """Unlink the calculations from the account and close their shared links."""
    # A shared link could no longer be revoked by anyone, so it stops with the account and cannot be made again.
    # Lock order «user, then calculation», the same as in pricing.views._locked_calculation.
    Calculation.objects.filter(user=user).update(user=None, share_token=None, is_shareable=False)
