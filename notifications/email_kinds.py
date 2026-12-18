"""Registry of email kinds (task 4.9).

One place that says which emails a user may opt out of with the one-click link and which are transactional
(always delivered, no unsubscribe link). Which kinds count as mailings is a question for the lawyer
(docs/LAUNCH_CHECKLIST.md); change the flag here, nowhere else.
"""
from dataclasses import dataclass

NOT_UNSUBSCRIBABLE_NOTE = 'Від таких листів не можна відписатися'


@dataclass(frozen=True)
class EmailKind:
    code: str
    # Ukrainian phrase after "листів", e.g. "Ви відписалися від листів про <topic>"
    topic: str
    unsubscribable: bool = False


_KINDS = (
    EmailKind('listing_expiring', 'термін дії оголошень', unsubscribable=True),
    EmailKind('saved_search', 'нові авто за збереженими пошуками', unsubscribable=True),
    # Transactional: the user needs them to use the account or the service.
    EmailKind('email_verification', 'підтвердження пошти'),
    EmailKind('password_reset', 'відновлення пароля'),
    EmailKind('moderation_decision', 'рішення модерації'),
    EmailKind('dealer_decision', 'заявку дилера'),
    EmailKind('payment', 'платежі'),
    EmailKind('account', 'акаунт'),
)

KINDS = {kind.code: kind for kind in _KINDS}


def get_kind(code: str) -> EmailKind | None:
    return KINDS.get(code)


def is_unsubscribable(code: str) -> bool:
    kind = KINDS.get(code)
    return bool(kind and kind.unsubscribable)
