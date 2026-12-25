"""Флаги раздела «Оголошення по Україні» и платежей (задача 6.7). Единственная точка чтения.

Нигде больше `settings.C2C_ENABLED`, `settings.C2C_PUBLIC_POSTING_ENABLED` и `settings.PAYMENTS_ENABLED`
напрямую не читаются. Верхняя граница - переменные окружения,
их смена требует перезапуска backend; администратор может приостановить раздел из админки (9.36, core/switches.py).

Матрица:
- C2C_ENABLED=false: раздел закрыт целиком (404 от middleware), подача невозможна ни у кого, кроме Django Admin;
- C2C_ENABLED=true, C2C_PUBLIC_POSTING_ENABLED=false: режим «засев» - каталог, карточка и телефон авторизованному
  открыты, подача только у staff/admin, переписка/сделки/сохранённые поиски/избранное и жалобы по C2C/promote закрыты;
- оба true: ВОЛНА-2.
PAYMENTS_ENABLED закрывает только создание оплат и от C2C-флагов не зависит.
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
    """Подача открыта обычным пользователям. При выключенном разделе значения не имеет (всё закрыто)."""
    return c2c_enabled() and is_on('C2C_PUBLIC_POSTING_ENABLED')


def c2c_seeding_mode() -> bool:
    """Раздел виден, но подача закрыта («засев»)."""
    return c2c_enabled() and not c2c_public_posting_enabled()


def payments_enabled() -> bool:
    """Открыто ли создание оплат (promote, checkout). Callback LiqPay этим флагом не закрывается."""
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
