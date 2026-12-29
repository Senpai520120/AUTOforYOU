"""Flags of the section «Оголошення по Україні» (listings across Ukraine) and of payments (task 6.7).
The only read point.

Nowhere else are `settings.C2C_ENABLED`, `settings.C2C_PUBLIC_POSTING_ENABLED` and `settings.PAYMENTS_ENABLED`
read directly. The upper bound is the environment variables; changing them requires a backend restart.
The administrator can pause the section from the admin (9.36, core/switches.py).

Matrix:
- C2C_ENABLED=false: the section is closed entirely (404 from middleware), posting is impossible for everyone
  except Django Admin;
- C2C_ENABLED=true, C2C_PUBLIC_POSTING_ENABLED=false: "seeding" mode - the catalogue, the card and the phone
  are open to authenticated users, posting only for staff/admin; messages/deals/saved searches/favourites
  and complaints about C2C/promote are closed;
- both true: WAVE-2.
PAYMENTS_ENABLED closes only the creation of payments and does not depend on the C2C flags.
"""
from core.switches import allowed_by_environment, is_on

# What else an administrator should know before pausing the section (9.36).
PAUSE_NOTES = {
    'C2C_ENABLED': 'Разом із розділом закриваються подача, повідомлення, угоди й оплата просування. '
                   'Строк уже оплаченого просування під час паузи не зупиняється.',
    'PAYMENTS_ENABLED': 'Нових оплат не буде. Уже початі оплати дораховуються: відповіді LiqPay приймаються як завжди.',
}


def c2c_enabled() -> bool:
    return is_on('C2C_ENABLED')


def c2c_public_posting_enabled() -> bool:
    """Posting is open to ordinary users. When the section is disabled the value does not matter
(everything is closed)."""
    return c2c_enabled() and is_on('C2C_PUBLIC_POSTING_ENABLED')


def c2c_seeding_mode() -> bool:
    """The section is visible, but posting is closed ("seeding")."""
    return c2c_enabled() and not c2c_public_posting_enabled()


def payments_enabled() -> bool:
    """Whether payment creation (promote, checkout) is open. The LiqPay callback is not closed by this flag."""
    return is_on('PAYMENTS_ENABLED')


# The environment itself, for launch_check: a pause is temporary and must not hide a wrong .env.

def c2c_in_environment() -> bool:
    return allowed_by_environment('C2C_ENABLED')


def c2c_public_posting_in_environment() -> bool:
    return c2c_in_environment() and allowed_by_environment('C2C_PUBLIC_POSTING_ENABLED')


def payments_in_environment() -> bool:
    return allowed_by_environment('PAYMENTS_ENABLED')


def switch_states() -> list[tuple[str, str, bool]]:
    """(section, name of its switch, does it work) for the owner's dashboard."""
    return [
        ('Авто в Україні', 'C2C_ENABLED', c2c_enabled()),
        ('Подача оголошень усіма', 'C2C_PUBLIC_POSTING_ENABLED', c2c_public_posting_enabled()),
        ('Оплати', 'PAYMENTS_ENABLED', payments_enabled()),
    ]
